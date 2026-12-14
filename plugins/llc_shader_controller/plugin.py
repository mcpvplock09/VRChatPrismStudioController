from __future__ import annotations

from collections import deque
from pathlib import Path
import threading
import time
from typing import Any, Mapping, Sequence

from core.plugins.api import (
    PluginHost,
    PluginManifest,
    PluginRuntime,
)
from plugins.llc_shader_controller.manifest import (
    CATALOG,
    CATALOG_BY_ID,
    CATALOG_SCHEMA_VERSION,
    DEFAULT_VALUES,
    DIRECTION_AZIMUTH_KEY,
    DIRECTION_ELEVATION_KEY,
    DIRECTION_ENABLED_KEY,
    LLC_VERSION,
    STANDARD_LIGHT_DIRECTION_KEY,
    display_to_value,
    value_to_display,
)
from plugins.llc_shader_controller.mapping import (
    DirectionMode,
    LLCConfigCapabilities,
    detect_capabilities,
    normalize_parameter_address,
    read_avatar_osc_entries,
    read_latest_avatar_osc_config,
    read_osc_config_entries,
    unavailable_capabilities,
    validate_mapping,
)
from plugins.llc_shader_controller.store import (
    LLCStateStore,
    LLCPreset,
    LLCPresetStore,
    LLCProfile,
    LLCProfileStore,
    PLUGIN_ID,
    PLUGIN_VERSION,
    normalize_values,
)


class LLCPlugin(PluginRuntime):
    DIRECT_ECHO_GRACE_SECONDS = 0.35
    MAX_DIRECT_BUNDLE_MESSAGES = 12

    def __init__(
        self,
        host: PluginHost,
        manifest: PluginManifest,
    ) -> None:
        self.host = host
        self.manifest = manifest
        data_dir = host.plugin_data_dir(manifest.plugin_id)
        self.profiles = LLCProfileStore(data_dir / "profiles.json")
        self.profiles.load()
        self.presets = LLCPresetStore(data_dir / "presets.json")
        self.presets.load()
        self.state_store = LLCStateStore(data_dir / "state.json")
        loaded_values = self.state_store.load()
        self._lock = threading.RLock()
        self._values: dict[str, bool | float] = {
            **DEFAULT_VALUES,
            **loaded_values,
        }
        self._known_keys: set[str] = set()
        self._active_avatar_id = "default"
        self._avatar_event_seen = False
        self._startup_detection_attempted = False
        self._capabilities = unavailable_capabilities(
            "Avatar has not been detected."
        )
        self._observed_addresses: set[str] = set()
        self._last_sent_values: dict[
            str,
            tuple[bool | float, float],
        ] = {}
        self._pending_values: dict[str, bool | float] = {}
        self._pending_ui_events: deque[tuple[str, str]] = deque(
            maxlen=4096
        )
        self._send_after_id: str | None = None
        self._save_after_id: str | None = None
        self._view: Any = None
        self._load_cached_profile("default")

    def build_view(self, parent: Any) -> Any:
        if self._view is not None:
            return self._view.widget
        bootstrapped = self.ensure_current_avatar_detected(force=True)
        from plugins.llc_shader_controller.view import LLCControlView

        self._view = LLCControlView(parent, self, self.host)
        if bootstrapped:
            self.restore_state()
        return self._view.widget

    def on_osc(self, address: str, args: Sequence[Any]) -> bool:
        try:
            normalized_address = normalize_parameter_address(address)
        except ValueError:
            return False
        with self._lock:
            self._observed_addresses.add(normalized_address)
            capabilities = self._capabilities
        if not args:
            return False
        control_id = next(
            (
                key
                for key, mapped in capabilities.controls.items()
                if mapped.casefold() == normalized_address.casefold()
            ),
            "",
        )
        if not control_id:
            return False
        if self._ignore_stale_direct_echo(
            normalized_address,
            args[0],
        ):
            return True
        accepted = self._accept_osc_value(
            control_id,
            args[0],
            schedule_save=False,
        )
        if accepted:
            with self._lock:
                self._pending_ui_events.append(
                    (normalized_address.casefold(), control_id)
                )
        return accepted

    def on_ui_event(self, address: str, value: Any) -> None:
        try:
            normalized_address = normalize_parameter_address(address)
        except ValueError:
            return
        with self._lock:
            capabilities = self._capabilities
            control_id = self._pop_pending_ui_control(
                normalized_address.casefold()
            )
            if not control_id:
                control_id = next(
                    (
                        key
                        for key, mapped in capabilities.controls.items()
                        if mapped.casefold()
                        == normalized_address.casefold()
                    ),
                    "",
                )
        if control_id:
            self._accept_ui_value(control_id, value)

    def restore_state(self) -> None:
        self.ensure_current_avatar_detected()
        with self._lock:
            values = dict(self._values)
            capabilities = self._capabilities
        if not capabilities.is_connected:
            return
        self._send_values(values)

    def on_avatar_change(self, avatar_id: str) -> None:
        profile_id = str(avatar_id or "default").strip() or "default"
        with self._lock:
            self._active_avatar_id = profile_id
            self._avatar_event_seen = True
            self._startup_detection_attempted = True
            self._reset_avatar_observation_state_locked()
        if self._load_cached_profile(profile_id):
            self.restore_state()
            self._notify_capabilities_changed(self._capabilities)
        else:
            self.redetect_current_avatar()

    def ensure_current_avatar_detected(
        self,
        *,
        force: bool = False,
    ) -> bool:
        with self._lock:
            if self._avatar_event_seen:
                return False
            if self._startup_detection_attempted and not force:
                return False
            self._startup_detection_attempted = True
        latest = read_latest_avatar_osc_config()
        if latest is None:
            capabilities = unavailable_capabilities(
                "Avatar OSC configuration not found."
            )
            self._set_capabilities(capabilities)
            self._notify_capabilities_changed(capabilities)
            return False
        avatar_id, entries = latest
        with self._lock:
            changed_avatar = avatar_id != self._active_avatar_id
            self._active_avatar_id = avatar_id
            if changed_avatar:
                self._reset_avatar_observation_state_locked()
        if changed_avatar:
            self._load_cached_profile(avatar_id)
        capabilities = detect_capabilities(entries)
        self._set_capabilities(capabilities)
        self._save_detected_profile(avatar_id, capabilities)
        self._notify_capabilities_changed(capabilities)
        return True

    def redetect_current_avatar(self) -> LLCConfigCapabilities:
        with self._lock:
            avatar_id = self._active_avatar_id
            event_seen = self._avatar_event_seen
        if event_seen:
            entries = read_avatar_osc_entries(avatar_id)
            capabilities = (
                detect_capabilities(entries)
                if entries
                else unavailable_capabilities(
                    "Avatar OSC configuration not found."
                )
            )
        else:
            latest = read_latest_avatar_osc_config()
            if latest is None:
                with self._lock:
                    self._startup_detection_attempted = True
                capabilities = unavailable_capabilities(
                    "Avatar OSC configuration not found."
                )
                self._set_capabilities(capabilities)
                self._notify_capabilities_changed(capabilities)
                self.restore_state()
                return capabilities
            avatar_id, entries = latest
            with self._lock:
                changed_avatar = avatar_id != self._active_avatar_id
                self._active_avatar_id = avatar_id
                self._startup_detection_attempted = True
                if changed_avatar:
                    self._reset_avatar_observation_state_locked()
            if changed_avatar:
                self._load_cached_profile(avatar_id)
            capabilities = detect_capabilities(entries)
        self._set_capabilities(capabilities)
        self._save_detected_profile(avatar_id, capabilities)
        self._notify_capabilities_changed(capabilities)
        self.restore_state()
        return capabilities

    def _save_detected_profile(
        self,
        avatar_id: str,
        capabilities: LLCConfigCapabilities,
    ) -> None:
        current = self.profiles.get(avatar_id)
        profile = LLCProfile(
            avatar_id=avatar_id,
            avatar_name=current.avatar_name if current else "",
            capabilities=capabilities,
            updated_at="",
        )
        self.profiles.save(profile)

    def _notify_capabilities_changed(
        self,
        capabilities: LLCConfigCapabilities,
    ) -> None:
        if self._view is not None:
            self._view.on_capabilities_changed(
                capabilities,
                tuple(sorted(self.available_addresses(), key=str.casefold)),
            )

    def set_bool(self, key: str, value: bool) -> None:
        control = CATALOG_BY_ID.get(key)
        if control is None or control.kind != "bool":
            return
        normalized = bool(value)
        self._queue_values({key: normalized})

    def set_float(
        self,
        key: str,
        value: float,
        *,
        immediate: bool = False,
    ) -> None:
        control = CATALOG_BY_ID.get(key)
        if control is None or control.kind != "float":
            return
        normalized = max(0.0, min(1.0, float(value)))
        self._record(key, normalized)
        if immediate:
            self._send_values({key: normalized})
            self._schedule_state_save()
        else:
            self._queue_values({key: normalized}, record=False)

    def set_group_values(
        self,
        values: Mapping[str, bool | float],
    ) -> None:
        """Queue a related set of Direct parameter updates atomically."""
        self._queue_values(values)

    def set_direction(
        self,
        horizontal_value: float,
        vertical_value: float,
    ) -> None:
        with self._lock:
            mode = self._capabilities.direction_mode
        if mode == "advanced":
            self._queue_values(
                {
                    DIRECTION_ENABLED_KEY: True,
                    DIRECTION_AZIMUTH_KEY: horizontal_value,
                    DIRECTION_ELEVATION_KEY: vertical_value,
                }
            )
        elif mode == "standard":
            self.set_float(
                STANDARD_LIGHT_DIRECTION_KEY,
                horizontal_value,
            )

    def set_values(
        self,
        values: Mapping[str, bool | float],
    ) -> None:
        normalized = normalize_values(values)
        with self._lock:
            self._values.update(normalized)
            self._known_keys.update(normalized)
            self._pending_values.clear()
        self.host.cancel_ui(self._send_after_id)
        self._send_after_id = None
        self._send_values(normalized)
        if self._view is not None:
            self._view.sync_all(
                dict(self._values),
                set(self._known_keys),
                self._capabilities,
            )
        self._schedule_state_save()

    def apply_values(self, values: Mapping[str, bool | float]) -> None:
        self.set_values(values)

    def apply_defaults(self) -> None:
        self.set_values(DEFAULT_VALUES)

    def apply_preset(self, preset: LLCPreset) -> int:
        with self._lock:
            supported = set(self._capabilities.available_controls)
        values = {
            key: value
            for key, value in preset.values.items()
            if key in supported
        }
        skipped = len(preset.values) - len(values)
        normalized = dict(DEFAULT_VALUES)
        normalized.update(values)
        self.set_values(normalized)
        self.presets.mark_used(preset.preset_id)
        if self._view is not None:
            self._view.refresh_presets()
        return skipped

    def set_mapping(
        self,
        mapping: Mapping[str, str],
        *,
        avatar_name: str = "",
        save: bool = True,
    ) -> None:
        mapped = validate_mapping(mapping)
        controls = {
            key: address
            for key, address in mapped.items()
            if address
        }
        mode = self._direction_mode_for_controls(set(controls))
        capabilities = LLCConfigCapabilities(
            transport="expanded" if controls else "unavailable",
            direction_mode=mode,
            controls=controls,
            available_controls=frozenset(controls),
            note="Manual parameter mapping.",
        )
        self._set_capabilities(capabilities)
        if save and capabilities.is_connected:
            with self._lock:
                avatar_id = self._active_avatar_id
            current = self.profiles.get(avatar_id)
            self.profiles.save(
                LLCProfile(
                    avatar_id=avatar_id,
                    avatar_name=avatar_name
                    or (current.avatar_name if current else ""),
                    capabilities=capabilities,
                    updated_at="",
                )
            )
        self.restore_state()
        if self._view is not None:
            self._view.on_capabilities_changed(
                capabilities,
                tuple(sorted(self.available_addresses(), key=str.casefold)),
            )

    def detect_mapping(
        self,
        existing: Mapping[str, str] | None = None,
    ) -> dict[str, str]:
        del existing
        entries = read_avatar_osc_entries(self._active_avatar_id)
        capabilities = detect_capabilities(entries)
        if not capabilities.is_connected:
            return self.mapping_snapshot()
        self._set_capabilities(capabilities)
        return self.mapping_snapshot()

    def import_osc_config(self, path: Path) -> tuple[str, ...]:
        entries = read_osc_config_entries(path)
        capabilities = detect_capabilities(entries)
        self._set_capabilities(capabilities)
        with self._lock:
            avatar_id = self._active_avatar_id
        if capabilities.is_connected:
            current = self.profiles.get(avatar_id)
            self.profiles.save(
                LLCProfile(
                    avatar_id=avatar_id,
                    avatar_name=current.avatar_name if current else "",
                    capabilities=capabilities,
                    updated_at="",
                )
            )
        if self._view is not None:
            self._view.on_capabilities_changed(
                capabilities,
                tuple(sorted(self.available_addresses(), key=str.casefold)),
            )
        return tuple(entry.address for entry in entries)

    def available_addresses(self) -> frozenset[str]:
        with self._lock:
            addresses = {
                *self._observed_addresses,
                *self._capabilities.controls.values(),
            }
        return frozenset(addresses)

    def mapping_snapshot(self) -> dict[str, str]:
        with self._lock:
            return {
                spec.control_id: self._capabilities.controls.get(
                    spec.control_id,
                    "",
                )
                for spec in CATALOG
            }

    @property
    def capabilities(self) -> LLCConfigCapabilities:
        with self._lock:
            return self._capabilities

    def mapped_keys(self) -> frozenset[str]:
        with self._lock:
            return self._capabilities.available_controls

    def has_saved_profile(self) -> bool:
        with self._lock:
            avatar_id = self._active_avatar_id
        return self.profiles.get(avatar_id) is not None

    def current_values(self) -> dict[str, bool | float]:
        with self._lock:
            return dict(self._values)

    def known_keys(self) -> set[str]:
        with self._lock:
            return set(self._known_keys)

    def display_value(self, key: str) -> float:
        control = CATALOG_BY_ID[key]
        with self._lock:
            value = float(self._values[key])
        return value_to_display(control, value)

    def display_to_control(self, key: str, value: float) -> float:
        return display_to_value(CATALOG_BY_ID[key], value)

    def refresh_texts(self) -> None:
        if self._view is not None:
            self._view.refresh_texts()

    def apply_theme(self, palette: Any) -> None:
        if self._view is not None:
            self._view.apply_theme(palette)

    def shutdown(self) -> None:
        self.host.cancel_ui(self._send_after_id)
        self._send_after_id = None
        self.host.cancel_ui(self._save_after_id)
        self._save_after_id = None
        self._flush_pending_values()
        self._flush_state()

    def _load_cached_profile(self, avatar_id: str) -> bool:
        profile = self.profiles.get(avatar_id)
        if profile is None:
            return False
        capabilities = profile.capabilities
        if (
            capabilities.llc_version != LLC_VERSION
            or capabilities.catalog_schema_version
            != CATALOG_SCHEMA_VERSION
            or capabilities.note.startswith(
                "Migrated from LLC profile schema v1."
            )
            or capabilities.transport != "expanded"
            or not capabilities.controls
        ):
            return False
        self._set_capabilities(capabilities)
        return True

    def _set_capabilities(
        self,
        capabilities: LLCConfigCapabilities,
    ) -> None:
        with self._lock:
            self._capabilities = capabilities
            supported = capabilities.available_controls
            self._known_keys &= set(supported)
            self._pending_values = {
                key: value
                for key, value in self._pending_values.items()
                if key in supported
            }
            self._last_sent_values.clear()

    def _reset_avatar_observation_state_locked(self) -> None:
        self._known_keys.clear()
        self._observed_addresses.clear()
        self._pending_values.clear()
        self._pending_ui_events.clear()
        self._last_sent_values.clear()

    def _accept_osc_value(
        self,
        key: str,
        raw: Any,
        *,
        schedule_save: bool,
    ) -> bool:
        control = CATALOG_BY_ID.get(key)
        if control is None:
            return False
        try:
            if control.kind == "bool":
                if isinstance(raw, bool):
                    value: bool | float = raw
                elif isinstance(raw, (int, float)) and raw in (0, 1):
                    value = bool(raw)
                else:
                    return False
            else:
                if isinstance(raw, bool) or not isinstance(raw, (int, float)):
                    return False
                value = max(0.0, min(1.0, float(raw)))
        except (TypeError, ValueError):
            return False
        self._record(control.control_id, value)
        if schedule_save:
            self._schedule_state_save()
        return True

    def _accept_ui_value(self, key: str, raw: Any) -> None:
        if not self._accept_osc_value(
            key,
            raw,
            schedule_save=True,
        ):
            return
        if self._view is not None:
            with self._lock:
                value = self._values[key]
            self._view.update_parameter(
                key,
                value,
                set(self.known_keys()),
            )

    def _pop_pending_ui_control(self, address: str) -> str:
        for index, (event_address, control_id) in enumerate(
            self._pending_ui_events
        ):
            if event_address == address:
                del self._pending_ui_events[index]
                return control_id
        return ""

    def _send_values(
        self,
        values: Mapping[str, bool | float],
    ) -> None:
        with self._lock:
            capabilities = self._capabilities
            supported = capabilities.available_controls
        messages: list[tuple[str, bool | int | float]] = []
        for spec in CATALOG:
            if spec.control_id not in values:
                continue
            if spec.control_id not in supported:
                continue
            address = capabilities.direct_address(spec.control_id)
            if address:
                messages.append((address, values[spec.control_id]))
        if not messages:
            return
        send_many = getattr(self.host, "send_parameters", None)
        now = time.monotonic()
        with self._lock:
            for address, value in messages:
                self._last_sent_values[address.casefold()] = (
                    value,
                    now,
                )
        try:
            if callable(send_many):
                for start in range(
                    0,
                    len(messages),
                    self.MAX_DIRECT_BUNDLE_MESSAGES,
                ):
                    send_many(
                        messages[
                            start : start + self.MAX_DIRECT_BUNDLE_MESSAGES
                        ]
                    )
                return
            for address, value in messages:
                self.host.send_parameter(address, value)
        except (OSError, RuntimeError, ValueError):
            pass

    def _ignore_stale_direct_echo(
        self,
        address: str,
        incoming: Any,
    ) -> bool:
        folded = address.casefold()
        with self._lock:
            sent = self._last_sent_values.get(folded)
            if sent is None:
                return False
            expected, sent_at = sent
            if time.monotonic() - sent_at > self.DIRECT_ECHO_GRACE_SECONDS:
                self._last_sent_values.pop(folded, None)
                return False
        if isinstance(expected, bool):
            try:
                matches = bool(incoming) is expected
            except (TypeError, ValueError):
                return True
        else:
            try:
                matches = abs(float(incoming) - float(expected)) <= 1e-5
            except (TypeError, ValueError):
                return True
        return not matches

    def _send_value(self, key: str, value: bool | float) -> None:
        self._send_values({key: value})

    def _queue_values(
        self,
        values: Mapping[str, bool | float],
        *,
        record: bool = True,
    ) -> None:
        normalized: dict[str, bool | float] = {}
        for key, raw in values.items():
            control = CATALOG_BY_ID.get(key)
            if control is None:
                continue
            if control.kind == "bool":
                value: bool | float = bool(raw)
            else:
                value = max(0.0, min(1.0, float(raw)))
            normalized[key] = value
            if record:
                self._record(key, value)
        if not normalized:
            return
        with self._lock:
            self._pending_values.update(normalized)
        if self._send_after_id is None:
            self._send_after_id = self.host.schedule_ui(
                33,
                self._flush_pending_values,
            )
        self._schedule_state_save()

    def _record(self, key: str, value: bool | float) -> None:
        with self._lock:
            self._values[key] = value
            self._known_keys.add(key)

    def _flush_pending_values(self) -> None:
        self._send_after_id = None
        with self._lock:
            pending = dict(self._pending_values)
            self._pending_values.clear()
        if pending:
            self._send_values(pending)

    def _schedule_state_save(self) -> None:
        self.host.cancel_ui(self._save_after_id)
        self._save_after_id = self.host.schedule_ui(
            500,
            self._flush_state,
        )

    def _flush_state(self) -> None:
        self._save_after_id = None
        with self._lock:
            values = dict(self._values)
        try:
            self.state_store.save(values)
        except OSError:
            pass

    @staticmethod
    def _direction_mode_for_controls(
        controls: set[str],
    ) -> DirectionMode:
        advanced = {
            DIRECTION_ENABLED_KEY,
            DIRECTION_AZIMUTH_KEY,
            DIRECTION_ELEVATION_KEY,
        }
        if advanced.issubset(controls):
            return "advanced"
        if STANDARD_LIGHT_DIRECTION_KEY in controls:
            return "standard"
        if controls & advanced:
            return "partial"
        return "unavailable"


PLUGIN = PluginManifest(
    plugin_id=PLUGIN_ID,
    label_key="title",
    version=PLUGIN_VERSION,
    order=30,
    factory=lambda host: LLCPlugin(host, PLUGIN),
)
