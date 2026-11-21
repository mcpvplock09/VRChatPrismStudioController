from __future__ import annotations

import math
import threading
import time
from collections import deque
from typing import Any, Mapping, Sequence

from core.plugins.api import (
    PluginHost,
    PluginManifest,
    PluginRuntime,
)
from core.plugins.validation import validate_osc_value
from plugins.shadowfield.manifest import (
    BUILTIN_PRESETS,
    DEFAULT_VALUES,
    PARAMETERS,
    PARAMETERS_BY_ADDRESS,
    PARAMETERS_BY_KEY,
    PLUGIN_ID,
    PLUGIN_VERSION,
    PRESET_KEYS,
    STATIC_DEFAULTS,
    STATIC_KEYS,
    TRIGGER_KEYS,
    pitch_to_value,
    yaw_to_value,
)
from plugins.shadowfield.mapping import (
    Capabilities,
    detect_capabilities,
    normalize_parameter_address,
    read_avatar_osc_entries,
    read_latest_avatar_osc_entries,
    unavailable_capabilities,
)
from plugins.shadowfield.store import (
    Favorite,
    FavoritesRepository,
    ProfileStateStore,
    ShadowFieldSelfTest,
    normalize_snapshot,
)


class ShadowFieldPlugin(PluginRuntime):
    SEND_INTERVAL_MS = 33
    SAVE_DELAY_MS = 500
    TRIGGER_RELEASE_MS = 180
    ECHO_GRACE_SECONDS = 0.25
    ECHO_EPSILON = 1e-5
    MAX_BATCH_MESSAGES = 16

    def __init__(
        self,
        host: PluginHost,
        manifest: PluginManifest,
    ) -> None:
        self.host = host
        self.manifest = manifest
        data_dir = host.plugin_data_dir(manifest.plugin_id)
        self.favorites = FavoritesRepository(data_dir / "favorites.json")
        self.favorites.load()
        self.state_store = ProfileStateStore(data_dir / "state.json")
        self._lock = threading.RLock()
        self._values: dict[str, bool | float] = dict(DEFAULT_VALUES)
        self._known_keys: set[str] = set()
        self._observed_keys: set[str] = set()
        self._active_avatar_id = "default"
        self._avatar_event_seen = False
        self._startup_detection_attempted = False
        self._capabilities = unavailable_capabilities(
            "Avatar has not been detected."
        )
        self._pending_values: dict[str, bool | float] = {}
        self._last_sent_values: dict[str, tuple[bool | float, float]] = {}
        self._pending_ui_events: deque[tuple[str, str]] = deque(maxlen=4096)
        self._send_after_id: str | None = None
        self._save_after_id: str | None = None
        self._trigger_release_ids: dict[str, str] = {}
        self._view: Any = None
        self._shutdown_done = False
        self._load_profile("default")

    def build_view(self, parent: Any) -> Any:
        if self._view is not None:
            return self._view.widget
        bootstrapped = self.ensure_current_avatar_detected(force=True)
        from plugins.shadowfield.view import ShadowFieldView

        self._view = ShadowFieldView(parent, self, self.host)
        if bootstrapped:
            self.restore_state()
        return self._view.widget

    def on_osc(self, address: str, args: Sequence[Any]) -> bool:
        try:
            normalized_address = normalize_parameter_address(address)
        except ValueError:
            return False
        parameter = PARAMETERS_BY_ADDRESS.get(normalized_address)
        if parameter is None or not args:
            return False
        value = validate_osc_value(parameter.kind, args[0], 0.0, 1.0)
        if value is None:
            return False
        if self._ignore_stale_echo(normalized_address, value):
            return True
        with self._lock:
            self._observed_keys.add(parameter.key)
            self._known_keys.add(parameter.key)
            changed = not self._values_equal(
                self._values.get(parameter.key),
                value,
            )
            self._values[parameter.key] = value
            if changed and parameter.key not in TRIGGER_KEYS:
                self._enqueue_pending_ui_event(
                    (normalized_address, parameter.key)
                )
        return True

    def on_ui_event(self, address: str, value: Any) -> None:
        try:
            normalized_address = normalize_parameter_address(address)
        except ValueError:
            return
        parameter = PARAMETERS_BY_ADDRESS.get(normalized_address)
        if parameter is None or parameter.key in TRIGGER_KEYS:
            return
        validated = validate_osc_value(parameter.kind, value, 0.0, 1.0)
        if validated is None:
            return
        with self._lock:
            if not self._pop_pending_ui_event(parameter.key):
                return
            self._known_keys.add(parameter.key)
            self._observed_keys.add(parameter.key)
            validated = self._values.get(parameter.key, validated)
            known = set(self._known_keys)
        if self._view is not None:
            self._view.update_parameter(
                parameter.key,
                validated,
                known,
            )
        self._schedule_state_save()

    def restore_state(self) -> None:
        self.ensure_current_avatar_detected()
        with self._lock:
            supported = self._capabilities.supported_keys
            values = {
                key: value
                for key, value in self._values.items()
                if key in supported and key in STATIC_KEYS
            }
        if values:
            self._queue_values(values, record=False)

    def on_avatar_change(self, avatar_id: str) -> None:
        profile_id = str(avatar_id or "default").strip() or "default"
        self._cancel_trigger_releases()
        with self._lock:
            self._active_avatar_id = profile_id
            self._avatar_event_seen = True
            self._startup_detection_attempted = True
            self._reset_avatar_state_locked()
        self._load_profile(profile_id)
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
        latest = read_latest_avatar_osc_entries()
        if latest is None:
            capabilities = unavailable_capabilities(
                "Avatar OSC configuration not found."
            )
            self._apply_capabilities(capabilities)
            self._notify_capabilities_changed(capabilities)
            return False
        avatar_id, entries = latest
        with self._lock:
            changed_avatar = avatar_id != self._active_avatar_id
            self._active_avatar_id = avatar_id
            if changed_avatar:
                self._reset_avatar_state_locked()
        if changed_avatar:
            self._load_profile(avatar_id)
        capabilities = detect_capabilities(entries)
        self._apply_capabilities(capabilities)
        self._notify_capabilities_changed(capabilities)
        return True

    def redetect_current_avatar(self) -> Capabilities:
        with self._lock:
            avatar_id = self._active_avatar_id
            event_seen = self._avatar_event_seen
        if event_seen:
            entries = read_avatar_osc_entries(avatar_id)
            capabilities = detect_capabilities(entries)
        else:
            latest = read_latest_avatar_osc_entries()
            if latest is None:
                with self._lock:
                    self._startup_detection_attempted = True
                capabilities = unavailable_capabilities(
                    "Avatar OSC configuration not found."
                )
                self._apply_capabilities(capabilities)
                self._notify_capabilities_changed(capabilities)
                return capabilities
            avatar_id, entries = latest
            with self._lock:
                changed_avatar = avatar_id != self._active_avatar_id
                self._active_avatar_id = avatar_id
                self._startup_detection_attempted = True
                if changed_avatar:
                    self._reset_avatar_state_locked()
            if changed_avatar:
                self._cancel_trigger_releases()
                self._load_profile(avatar_id)
            capabilities = detect_capabilities(entries)
        self._apply_capabilities(capabilities)
        self._notify_capabilities_changed(capabilities)
        self.restore_state()
        return capabilities

    def set_bool(self, key: str, value: bool) -> None:
        parameter = PARAMETERS_BY_KEY.get(key)
        if (
            parameter is None
            or parameter.kind != "bool"
            or parameter.trigger
        ):
            return
        self._queue_values({key: bool(value)})

    def set_float(
        self,
        key: str,
        value: float,
        *,
        immediate: bool = False,
    ) -> None:
        parameter = PARAMETERS_BY_KEY.get(key)
        if parameter is None or parameter.kind != "float":
            return
        try:
            number = float(value)
        except (TypeError, ValueError):
            return
        if not math.isfinite(number):
            return
        normalized = max(0.0, min(1.0, number))
        if immediate:
            self._record(key, normalized)
            self._send_values({key: normalized})
            self._schedule_state_save()
        else:
            self._queue_values({key: normalized})

    def set_direction(self, yaw_degrees: float, pitch_degrees: float) -> None:
        if not math.isfinite(float(yaw_degrees)) or not math.isfinite(
            float(pitch_degrees)
        ):
            return
        self._queue_values(
            {
                "ShF_OffsetYaw": yaw_to_value(yaw_degrees),
                "ShF_OffsetPitch": pitch_to_value(pitch_degrees),
            }
        )

    def trigger(self, key: str) -> None:
        parameter = PARAMETERS_BY_KEY.get(key)
        if parameter is None or not parameter.trigger:
            return
        with self._lock:
            supported = key in self._capabilities.supported_keys
            previous = self._trigger_release_ids.pop(key, None)
        if previous:
            self.host.cancel_ui(previous)
        if not supported:
            return
        self._send_values({key: True})
        after_id = self.host.schedule_ui(
            self.TRIGGER_RELEASE_MS,
            lambda trigger_key=key: self._release_trigger(trigger_key),
        )
        with self._lock:
            self._trigger_release_ids[key] = after_id

    def set_values(
        self,
        values: Mapping[str, bool | float],
    ) -> None:
        normalized = normalize_snapshot(values)
        with self._lock:
            supported = self._capabilities.supported_keys
            applicable = {
                key: value
                for key, value in normalized.items()
                if key in supported
            }
            self._values.update(applicable)
            self._known_keys.update(applicable)
            self._pending_values.clear()
        self.host.cancel_ui(self._send_after_id)
        self._send_after_id = None
        self._send_values(applicable)
        if self._view is not None:
            self._view.sync_all(
                self.current_values(),
                self.known_keys(),
            )
        self._schedule_state_save()

    def apply_defaults(self) -> None:
        self.set_values(STATIC_DEFAULTS)

    def apply_builtin_preset(
        self,
        preset_id: str,
    ) -> int:
        preset = next(
            (
                candidate
                for candidate in BUILTIN_PRESETS
                if candidate.preset_id == preset_id
            ),
            None,
        )
        if preset is None:
            return 0
        with self._lock:
            supported = self._capabilities.supported_keys
            applicable = {
                key: value
                for key, value in preset.values.items()
                if key in supported and key in PRESET_KEYS
            }
            self._values.update(applicable)
            self._known_keys.update(applicable)
            self._pending_values.clear()
        self.host.cancel_ui(self._send_after_id)
        self._send_after_id = None
        self._send_values(applicable)
        if self._view is not None:
            self._view.sync_all(
                self.current_values(),
                self.known_keys(),
            )
        self._schedule_state_save()
        return len(preset.values) - len(applicable)

    def apply_favorite(self, favorite: Favorite) -> int:
        with self._lock:
            supported = self._capabilities.supported_keys
        values = {
            key: value
            for key, value in favorite.values.items()
            if key in supported
        }
        skipped = len(favorite.values) - len(values)
        merged = dict(STATIC_DEFAULTS)
        merged.update(values)
        self.set_values(merged)
        self.favorites.mark_used(favorite.favorite_id)
        if self._view is not None:
            self._view.refresh_favorites()
        return skipped

    def current_values(self) -> dict[str, bool | float]:
        with self._lock:
            return dict(self._values)

    def known_keys(self) -> set[str]:
        with self._lock:
            return set(self._known_keys)

    def snapshot_values(self) -> dict[str, bool | float]:
        with self._lock:
            supported = self._capabilities.supported_keys
            return {
                key: value
                for key, value in self._values.items()
                if key in supported and key in STATIC_KEYS
            }

    def available_addresses(self) -> frozenset[str]:
        with self._lock:
            return frozenset(
                PARAMETERS_BY_KEY[key].address
                for key in self._capabilities.supported_keys
            )

    @property
    def capabilities(self) -> Capabilities:
        with self._lock:
            return self._capabilities

    def refresh_texts(self) -> None:
        if self._view is not None:
            self._view.refresh_texts()

    def apply_theme(self, palette: Any) -> None:
        if self._view is not None:
            self._view.apply_theme(palette)

    def shutdown(self) -> None:
        if self._shutdown_done:
            return
        self._shutdown_done = True
        if self._view is not None:
            try:
                self._view.shutdown()
            except Exception:
                pass
        self.host.cancel_ui(self._send_after_id)
        self._send_after_id = None
        self.host.cancel_ui(self._save_after_id)
        self._save_after_id = None
        self._cancel_trigger_releases()
        self._flush_pending_values()
        self._flush_state()

    def _load_profile(self, avatar_id: str) -> None:
        values = dict(DEFAULT_VALUES)
        stored = normalize_snapshot(self.state_store.load(avatar_id))
        values.update(stored)
        with self._lock:
            self._values = values

    def _apply_capabilities(self, capabilities: Capabilities) -> None:
        with self._lock:
            self._capabilities = capabilities
            supported = capabilities.supported_keys
            self._known_keys &= set(supported)
            self._observed_keys &= set(supported)
            self._pending_values = {
                key: value
                for key, value in self._pending_values.items()
                if key in supported
            }
            self._last_sent_values.clear()

    def _notify_capabilities_changed(
        self,
        capabilities: Capabilities,
    ) -> None:
        if self._view is not None:
            self._view.on_capabilities_changed(
                capabilities,
                self.current_values(),
                self.known_keys(),
            )

    def _reset_avatar_state_locked(self) -> None:
        self._known_keys.clear()
        self._observed_keys.clear()
        self._pending_values.clear()
        self._pending_ui_events.clear()
        self._last_sent_values.clear()

    def _send_values(
        self,
        values: Mapping[str, bool | float],
    ) -> None:
        with self._lock:
            supported = self._capabilities.supported_keys
        messages: list[tuple[str, bool | int | float]] = []
        for parameter in PARAMETERS:
            if parameter.key not in values:
                continue
            if parameter.key not in supported:
                continue
            messages.append((parameter.address, values[parameter.key]))
        if not messages:
            return
        now = time.monotonic()
        with self._lock:
            for address, value in messages:
                self._last_sent_values[address.casefold()] = (value, now)
        try:
            for start in range(0, len(messages), self.MAX_BATCH_MESSAGES):
                self.host.send_parameters(
                    messages[start : start + self.MAX_BATCH_MESSAGES]
                )
        except (OSError, RuntimeError, ValueError):
            pass

    def _queue_values(
        self,
        values: Mapping[str, bool | float],
        *,
        record: bool = True,
    ) -> None:
        normalized: dict[str, bool | float] = {}
        for key, raw in values.items():
            parameter = PARAMETERS_BY_KEY.get(key)
            if (
                parameter is None
                or parameter.trigger
                or key not in STATIC_KEYS
            ):
                continue
            if parameter.kind == "bool":
                value: bool | float = bool(raw)
            else:
                try:
                    number = float(raw)
                except (TypeError, ValueError):
                    continue
                if not math.isfinite(number):
                    continue
                value = max(0.0, min(1.0, number))
            normalized[key] = value
            if record:
                self._record(key, value)
        if not normalized:
            return
        with self._lock:
            self._pending_values.update(normalized)
        if self._send_after_id is None:
            self._send_after_id = self.host.schedule_ui(
                self.SEND_INTERVAL_MS,
                self._flush_pending_values,
            )
        self._schedule_state_save()

    def _record(self, key: str, value: bool | float) -> None:
        with self._lock:
            if key not in STATIC_KEYS:
                return
            self._values[key] = value
            self._known_keys.add(key)

    def _flush_pending_values(self) -> None:
        self._send_after_id = None
        with self._lock:
            pending = dict(self._pending_values)
            self._pending_values.clear()
        if pending:
            self._send_values(pending)

    def _release_trigger(self, key: str) -> None:
        with self._lock:
            self._trigger_release_ids.pop(key, None)
            supported = key in self._capabilities.supported_keys
        if supported:
            self._send_values({key: False})

    def _cancel_trigger_releases(self) -> None:
        with self._lock:
            release_ids = tuple(self._trigger_release_ids.values())
            self._trigger_release_ids.clear()
        for after_id in release_ids:
            self.host.cancel_ui(after_id)

    def _ignore_stale_echo(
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
            if time.monotonic() - sent_at > self.ECHO_GRACE_SECONDS:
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

    @staticmethod
    def _values_equal(
        left: bool | float | None,
        right: bool | float,
    ) -> bool:
        if isinstance(left, bool) or isinstance(right, bool):
            return isinstance(left, bool) and isinstance(right, bool) and (
                left == right
            )
        if left is None:
            return False
        return abs(float(left) - float(right)) <= 1e-5

    def _enqueue_pending_ui_event(self, event: tuple[str, str]) -> None:
        key = event[1]
        for index, (_address, queued_key) in enumerate(
            self._pending_ui_events
        ):
            if queued_key == key:
                del self._pending_ui_events[index]
                break
        self._pending_ui_events.append(event)

    def _pop_pending_ui_event(self, key: str) -> bool:
        for index, (_address, queued_key) in enumerate(
            self._pending_ui_events
        ):
            if queued_key == key:
                del self._pending_ui_events[index]
                return True
        return False

    def _schedule_state_save(self) -> None:
        self.host.cancel_ui(self._save_after_id)
        self._save_after_id = self.host.schedule_ui(
            self.SAVE_DELAY_MS,
            self._flush_state,
        )

    def _flush_state(self) -> None:
        self._save_after_id = None
        with self._lock:
            avatar_id = self._active_avatar_id
            supported = self._capabilities.supported_keys
            values = {
                key: value
                for key, value in self._values.items()
                if key in supported and key in STATIC_KEYS
            }
        try:
            self.state_store.save(avatar_id, values)
        except OSError:
            pass


def self_test() -> tuple[str, ...]:
    return ShadowFieldSelfTest.validate_catalog()


PLUGIN = PluginManifest(
    plugin_id=PLUGIN_ID,
    label_key="title",
    version=PLUGIN_VERSION,
    order=50,
    factory=lambda host: ShadowFieldPlugin(host, PLUGIN),
    self_test=self_test,
)
