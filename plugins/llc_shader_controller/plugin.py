from __future__ import annotations

from pathlib import Path
import threading
from typing import Any, Mapping, Sequence

from core.plugins.api import (
    PluginHost,
    PluginManifest,
    PluginRuntime,
)
from plugins.llc_shader_controller.manifest import (
    CONTROLS,
    CONTROLS_BY_KEY,
    DEFAULT_VALUES,
    value_to_display,
)
from plugins.llc_shader_controller.mapping import (
    auto_detect_mapping,
    mapped_control_keys,
    normalize_parameter_address,
    read_osc_config,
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
        self._mapping = {
            control.key: self._default_address(control.aliases)
            for control in CONTROLS
        }
        self._mapping_confirmed = False
        self._observed_addresses: set[str] = set()
        self._imported_addresses: set[str] = set()
        self._pending_floats: dict[str, float] = {}
        self._send_after_id: str | None = None
        self._save_after_id: str | None = None
        self._view: Any = None
        self._load_profile("default")

    def build_view(self, parent: Any) -> Any:
        if self._view is not None:
            return self._view.widget
        from plugins.llc_shader_controller.view import LLCControlView

        self._view = LLCControlView(parent, self, self.host)
        return self._view.widget

    def on_osc(self, address: str, args: Sequence[Any]) -> bool:
        try:
            normalized_address = normalize_parameter_address(address)
        except ValueError:
            return False
        with self._lock:
            if len(self._observed_addresses) < 10000:
                self._observed_addresses.add(normalized_address)
            control = next(
                (
                    item
                    for item in CONTROLS
                    if self._mapping.get(item.key, "").casefold()
                    == normalized_address.casefold()
                ),
                None,
            )
        if control is None or not args:
            return False
        raw = args[0]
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
                value = max(
                    control.osc_min,
                    min(control.osc_max, float(raw)),
                )
        except (TypeError, ValueError):
            return False
        with self._lock:
            self._values[control.key] = value
            self._known_keys.add(control.key)
        return True

    def on_ui_event(self, address: str, value: Any) -> None:
        try:
            normalized_address = normalize_parameter_address(address)
        except ValueError:
            return
        with self._lock:
            control = next(
                (
                    item
                    for item in CONTROLS
                    if self._mapping.get(item.key, "").casefold()
                    == normalized_address.casefold()
                ),
                None,
            )
        if control is None:
            return
        try:
            if control.kind == "bool":
                normalized: bool | float = bool(value)
            else:
                normalized = max(
                    control.osc_min,
                    min(control.osc_max, float(value)),
                )
        except (TypeError, ValueError):
            return
        with self._lock:
            self._values[control.key] = normalized
            self._known_keys.add(control.key)
        if self._view is not None:
            self._view.update_parameter(
                control.key,
                normalized,
                set(self.known_keys()),
            )
        self._schedule_state_save()

    def restore_state(self) -> None:
        with self._lock:
            confirmed = self._mapping_confirmed
        if not confirmed:
            return
        with self._lock:
            values = dict(self._values)
        self._send_values(values)

    def on_avatar_change(self, avatar_id: str) -> None:
        profile_id = str(avatar_id or "default").strip() or "default"
        with self._lock:
            self._active_avatar_id = profile_id
        self._load_profile(profile_id)
        self.restore_state()
        if self._view is not None:
            self._view.on_mapping_changed(
                dict(self._mapping),
                tuple(sorted(self.available_addresses(), key=str.casefold)),
            )

    def set_bool(self, key: str, value: bool) -> None:
        control = CONTROLS_BY_KEY.get(key)
        if control is None or control.kind != "bool":
            return
        normalized = bool(value)
        self._record(key, normalized)
        self._send_value(key, normalized)
        self._schedule_state_save()

    def set_float(
        self,
        key: str,
        value: float,
        *,
        immediate: bool = False,
    ) -> None:
        control = CONTROLS_BY_KEY.get(key)
        if control is None or control.kind != "float":
            return
        normalized = max(
            control.osc_min,
            min(control.osc_max, float(value)),
        )
        self._record(key, normalized)
        if immediate:
            self._send_value(key, normalized)
        else:
            with self._lock:
                self._pending_floats[key] = normalized
                if self._send_after_id is None:
                    self._send_after_id = self.host.schedule_ui(
                        33,
                        self._flush_pending_floats,
                    )
        self._schedule_state_save()

    def set_direction(
        self,
        horizontal_value: float,
        vertical_value: float,
    ) -> None:
        self.set_float(
            "direction_horizontal",
            horizontal_value,
            immediate=False,
        )
        self.set_float(
            "direction_vertical",
            vertical_value,
            immediate=False,
        )

    def apply_defaults(self) -> None:
        self.apply_values(DEFAULT_VALUES)

    def apply_values(self, values: Mapping[str, bool | float]) -> None:
        normalized = normalize_values(values)
        with self._lock:
            self._values.update(normalized)
            self._known_keys.update(normalized)
            self._pending_floats.clear()
        self.host.cancel_ui(self._send_after_id)
        self._send_after_id = None
        self._send_values(normalized)
        if self._view is not None:
            self._view.sync_all(
                dict(self._values),
                set(self.known_keys()),
                dict(self._mapping),
            )
        self._schedule_state_save()

    def apply_preset(self, preset: LLCPreset) -> None:
        self.apply_values(preset.values)
        self.presets.mark_used(preset.preset_id)
        if self._view is not None:
            self._view.refresh_presets()

    def set_mapping(
        self,
        mapping: Mapping[str, str],
        *,
        avatar_name: str = "",
        save: bool = True,
    ) -> None:
        validated = validate_mapping(mapping)
        with self._lock:
            self._mapping = validated
            self._mapping_confirmed = True
            self._pending_floats.clear()
            self._known_keys &= mapped_control_keys(validated)
            avatar_id = self._active_avatar_id
        self.host.cancel_ui(self._send_after_id)
        self._send_after_id = None
        if save:
            current = self.profiles.get(avatar_id)
            profile = LLCProfile(
                avatar_id=avatar_id,
                avatar_name=avatar_name or (
                    current.avatar_name if current is not None else ""
                ),
                mapping=validated,
                updated_at="",
            )
            self.profiles.save(profile)
        self.restore_state()
        if self._view is not None:
            self._view.on_mapping_changed(
                dict(validated),
                tuple(sorted(self.available_addresses(), key=str.casefold)),
            )

    def detect_mapping(
        self,
        existing: Mapping[str, str] | None = None,
    ) -> dict[str, str]:
        return auto_detect_mapping(
            self.available_addresses(),
            existing if existing is not None else self._mapping,
        )

    def import_osc_config(self, path: Path) -> tuple[str, ...]:
        addresses = read_osc_config(path)
        with self._lock:
            self._imported_addresses.update(addresses)
        return addresses

    def available_addresses(self) -> frozenset[str]:
        with self._lock:
            addresses = {
                *self._observed_addresses,
                *self._imported_addresses,
                *(
                    address
                    for address in self._mapping.values()
                    if address
                ),
            }
        return frozenset(addresses)

    def mapping_snapshot(self) -> dict[str, str]:
        with self._lock:
            return dict(self._mapping)

    def mapped_keys(self) -> frozenset[str]:
        with self._lock:
            return mapped_control_keys(self._mapping)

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
        control = CONTROLS_BY_KEY[key]
        with self._lock:
            value = float(self._values[key])
        return value_to_display(control, value)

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
        self._flush_pending_floats()
        self._flush_state()

    def _load_profile(self, avatar_id: str) -> None:
        profile = self.profiles.get(avatar_id)
        if profile is not None:
            mapping = validate_mapping(profile.mapping)
        else:
            mapping = {
                control.key: self._default_address(control.aliases)
                for control in CONTROLS
            }
        with self._lock:
            self._mapping = mapping
            self._mapping_confirmed = profile is not None

    @staticmethod
    def _default_address(aliases: Sequence[str]) -> str:
        return (
            f"/avatar/parameters/{aliases[0]}"
            if aliases
            else ""
        )

    def _send_values(
        self,
        values: Mapping[str, bool | float],
    ) -> None:
        for control in CONTROLS:
            if control.key in values:
                self._send_value(control.key, values[control.key])

    def _send_value(self, key: str, value: bool | float) -> None:
        with self._lock:
            address = self._mapping.get(key, "")
        if not address:
            return
        try:
            self.host.send_parameter(address, value)
        except (OSError, RuntimeError, ValueError):
            return

    def _record(self, key: str, value: bool | float) -> None:
        with self._lock:
            self._values[key] = value
            self._known_keys.add(key)

    def _flush_pending_floats(self) -> None:
        self._send_after_id = None
        with self._lock:
            pending = dict(self._pending_floats)
            self._pending_floats.clear()
        for key, value in pending.items():
            self._send_value(key, value)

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


PLUGIN = PluginManifest(
    plugin_id=PLUGIN_ID,
    label_key="plugins.llc_shader_controller.title",
    version=PLUGIN_VERSION,
    order=30,
    factory=lambda host: LLCPlugin(host, PLUGIN),
)
