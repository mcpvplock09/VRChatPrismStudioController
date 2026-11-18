from __future__ import annotations

from collections import deque
import threading
import time
from typing import Any, Mapping, Sequence

from core.plugins.api import (
    PluginHost,
    PluginManifest,
    PluginRuntime,
)
from core.plugins.validation import validate_osc_value
from plugins.ochikage.manifest import (
    AZIMUTH_KEY,
    BRIDGE_KEYS,
    BUILTIN_PRESETS_BY_ID,
    COLOR_A_KEY,
    COLOR_B_KEY,
    COLOR_G_KEY,
    COLOR_KEYS,
    COLOR_R_KEY,
    DEFAULT_VALUES,
    DIRECTION_TRIGGER_KEY,
    ELEVATION_KEY,
    OFFSET_X_KEY,
    OFFSET_Y_KEY,
    OFFSET_Z_KEY,
    PARAMETERS,
    PARAMETERS_BY_ADDRESS,
    PARAMETERS_BY_KEY,
    PERSISTENT_KEYS,
    PLUGIN_ID,
    PLUGIN_VERSION,
    POSITION_KEYS,
    SCALE_KEY,
    VISIBLE_KEYS,
    azimuth_to_value,
    centimeters_to_value,
    elevation_to_value,
    scale_to_value,
    self_test,
    value_to_azimuth,
    value_to_centimeters,
    value_to_elevation,
    value_to_scale,
)
from plugins.ochikage.mapping import (
    Capabilities,
    detect_capabilities,
    normalize_parameter_address,
    read_avatar_osc_entries,
    read_latest_avatar_osc_entries,
    unavailable_capabilities,
)
from plugins.ochikage.store import (
    Favorite,
    FavoritesRepository,
    ProfileStateStore,
    normalize_snapshot,
)


class OchikagePlugin(PluginRuntime):
    SEND_INTERVAL_MS = 33
    SAVE_DELAY_MS = 500
    DIRECTION_RELEASE_MS = 180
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
        self._direction_release_after_id: str | None = None
        self._view: Any = None
        self._shutdown_done = False
        self._load_profile("default")

    def build_view(self, parent: Any) -> Any:
        if self._view is not None:
            return self._view.widget
        bootstrapped = self.ensure_current_avatar_detected(force=True)
        from plugins.ochikage.view import OchikageView

        self._view = OchikageView(parent, self, self.host)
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
        if self._ignore_stale_echo(parameter.key, value):
            return True
        with self._lock:
            self._known_keys.add(parameter.key)
            self._observed_keys.add(parameter.key)
            changed = not self._values_equal(
                self._values.get(parameter.key),
                value,
            )
            if changed:
                self._values[parameter.key] = value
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
        if parameter is None:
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
            supported = self._current_supported_keys()
            values = {
                key: value
                for key, value in self._values.items()
                if key in supported
                and key in PERSISTENT_KEYS
                and key in VISIBLE_KEYS
            }
        if values:
            self._queue_values(values, record=False)

    def on_avatar_change(self, avatar_id: str) -> None:
        profile_id = str(avatar_id or "default").strip() or "default"
        with self._lock:
            self._active_avatar_id = profile_id
            self._avatar_event_seen = True
            self._startup_detection_attempted = True
            self._observed_keys.clear()
            self._known_keys.clear()
            self._pending_values.clear()
            self._last_sent_values.clear()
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
            return False
        avatar_id, entries = latest
        with self._lock:
            changed_avatar = avatar_id != self._active_avatar_id
            self._active_avatar_id = avatar_id
        if changed_avatar:
            with self._lock:
                self._observed_keys.clear()
                self._pending_values.clear()
                self._last_sent_values.clear()
            self._load_profile(avatar_id)
        self._apply_capabilities(detect_capabilities(entries))
        return True

    def redetect_current_avatar(self) -> Capabilities:
        with self._lock:
            avatar_id = self._active_avatar_id
            event_seen = self._avatar_event_seen
        if not event_seen:
            latest = read_latest_avatar_osc_entries()
            if latest is not None:
                avatar_id, entries = latest
                with self._lock:
                    changed_avatar = avatar_id != self._active_avatar_id
                    self._active_avatar_id = avatar_id
                    self._startup_detection_attempted = True
                if changed_avatar:
                    with self._lock:
                        self._observed_keys.clear()
                        self._pending_values.clear()
                        self._last_sent_values.clear()
                    self._load_profile(avatar_id)
                capabilities = detect_capabilities(entries)
            else:
                with self._lock:
                    self._startup_detection_attempted = True
                capabilities = unavailable_capabilities(
                    "Avatar OSC configuration not found."
                )
        else:
            entries = read_avatar_osc_entries(avatar_id)
            capabilities = (
                detect_capabilities(entries)
                if entries
                else unavailable_capabilities(
                    "Avatar OSC configuration not found."
                )
            )
        self._apply_capabilities(capabilities)
        self.restore_state()
        return capabilities

    def _apply_capabilities(self, capabilities: Capabilities) -> None:
        with self._lock:
            self._capabilities = capabilities
            self._known_keys &= self._current_supported_keys()
            self._pending_values = {
                key: value
                for key, value in self._pending_values.items()
                if key in self._current_supported_keys()
            }
        if self._view is not None:
            self._view.on_capabilities_changed(
                capabilities,
                self.current_values(),
                self.known_keys(),
            )

    def set_bool(self, key: str, value: bool) -> None:
        parameter = PARAMETERS_BY_KEY.get(key)
        if parameter is None or parameter.kind != "bool":
            return
        if not self._is_supported(key):
            return
        if not self._record(key, bool(value)):
            return
        self._queue_values({key: bool(value)}, record=False)
        self._schedule_state_save()

    def set_float(self, key: str, value: float) -> None:
        parameter = PARAMETERS_BY_KEY.get(key)
        if parameter is None or parameter.kind != "float":
            return
        if not self._is_supported(key):
            return
        normalized = validate_osc_value("float", value, 0.0, 1.0)
        if normalized is None:
            return
        if not self._record(key, normalized):
            return
        self._queue_values({key: normalized}, record=False)
        self._schedule_state_save()

    def set_direction(
        self,
        azimuth_degrees: float,
        elevation_degrees: float,
    ) -> None:
        if not self.bridge_ready:
            return
        values = {
            AZIMUTH_KEY: azimuth_to_value(azimuth_degrees),
            ELEVATION_KEY: elevation_to_value(elevation_degrees),
        }
        if not self._record_values(values):
            return
        self._queue_values(values, record=False)
        self._schedule_state_save()

    def set_position(
        self,
        x_centimeters: float,
        y_centimeters: float,
        z_centimeters: float,
    ) -> None:
        if not self.bridge_ready:
            return
        values = {
            OFFSET_X_KEY: centimeters_to_value(x_centimeters),
            OFFSET_Y_KEY: centimeters_to_value(y_centimeters),
            OFFSET_Z_KEY: centimeters_to_value(z_centimeters),
        }
        if not self._record_values(values):
            return
        self._queue_values(values, record=False)
        self._schedule_state_save()

    def set_scale(self, scale: float) -> None:
        if not self.bridge_ready:
            return
        value = scale_to_value(scale)
        if not self._record(SCALE_KEY, value):
            return
        self._queue_values({SCALE_KEY: value}, record=False)
        self._schedule_state_save()

    def set_color(
        self,
        red: float,
        green: float,
        blue: float,
        alpha: float,
    ) -> None:
        values = {
            COLOR_R_KEY: max(0.0, min(1.0, float(red))),
            COLOR_G_KEY: max(0.0, min(1.0, float(green))),
            COLOR_B_KEY: max(0.0, min(1.0, float(blue))),
            COLOR_A_KEY: max(0.0, min(1.0, float(alpha))),
        }
        if not self._record_values(values):
            return
        self._queue_values(values, record=False)
        self._schedule_state_save()

    def trigger_native_direction(self) -> None:
        if self.bridge_ready or not self._is_supported(
            DIRECTION_TRIGGER_KEY
        ):
            return
        self.host.cancel_ui(self._direction_release_after_id)
        try:
            self.host.send_parameter(
                PARAMETERS_BY_KEY[DIRECTION_TRIGGER_KEY].address,
                True,
            )
        except (OSError, RuntimeError, ValueError):
            return
        self._direction_release_after_id = self.host.schedule_ui(
            self.DIRECTION_RELEASE_MS,
            self._release_native_direction,
        )

    def direction_degrees(self) -> tuple[float, float]:
        with self._lock:
            azimuth = value_to_azimuth(self._values.get(AZIMUTH_KEY, 0.5))
            elevation = value_to_elevation(
                self._values.get(ELEVATION_KEY, 0.5)
            )
        return azimuth, elevation

    def position_centimeters(self) -> tuple[float, float, float]:
        with self._lock:
            values = tuple(
                value_to_centimeters(self._values.get(key, 0.5))
                for key in POSITION_KEYS
            )
        return values[0], values[1], values[2]

    def scale_value(self) -> float:
        with self._lock:
            return value_to_scale(self._values.get(SCALE_KEY, 0.0))

    def color_values(self) -> tuple[float, float, float, float]:
        with self._lock:
            return tuple(
                float(self._values.get(key, DEFAULT_VALUES[key]))
                for key in COLOR_KEYS
            )  # type: ignore[return-value]

    def apply_defaults(self) -> None:
        with self._lock:
            supported = set(self._current_supported_keys())
        values = {
            key: value
            for key, value in DEFAULT_VALUES.items()
            if key in PERSISTENT_KEYS
            and key in VISIBLE_KEYS
            and key in supported
        }
        self.apply_values(values)

    def apply_builtin_preset(self, preset_id: str) -> bool:
        preset = BUILTIN_PRESETS_BY_ID.get(str(preset_id))
        if preset is None:
            return False
        _label_key, values = preset
        self.apply_values(values)
        return True

    def apply_favorite(self, favorite: Favorite) -> int:
        with self._lock:
            supported = set(self._current_supported_keys())
        applicable = {
            key: value
            for key, value in favorite.values.items()
            if key in supported and key in PERSISTENT_KEYS
        }
        skipped = len(favorite.values) - len(applicable)
        self.apply_values(applicable)
        self.favorites.mark_used(favorite.favorite_id)
        if self._view is not None:
            self._view.refresh_favorites()
        return skipped

    def apply_values(self, values: Mapping[str, bool | float]) -> None:
        normalized = normalize_snapshot(values)
        with self._lock:
            supported = set(self._current_supported_keys())
        applicable = {
            key: value
            for key, value in normalized.items()
            if key in supported
            and key in PERSISTENT_KEYS
            and key in VISIBLE_KEYS
        }
        if not applicable:
            return
        if not self._record_values(applicable):
            return
        self._queue_values(applicable, record=False)
        if self._view is not None:
            self._view.sync_all(
                self.current_values(),
                self.known_keys(),
            )
        self._schedule_state_save()

    def snapshot_values(self) -> dict[str, bool | float]:
        with self._lock:
            supported = set(self._current_supported_keys())
            return {
                key: value
                for key, value in self._values.items()
                if key in supported
                and key in PERSISTENT_KEYS
                and key in VISIBLE_KEYS
            }

    def current_values(self) -> dict[str, bool | float]:
        with self._lock:
            return dict(self._values)

    def known_keys(self) -> set[str]:
        with self._lock:
            return set(self._known_keys)

    @property
    def capabilities(self) -> Capabilities:
        with self._lock:
            return self._capabilities

    @property
    def bridge_ready(self) -> bool:
        with self._lock:
            return self._capabilities.bridge_ready

    def supported_keys(self) -> frozenset[str]:
        with self._lock:
            return frozenset(self._current_supported_keys())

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
        self.host.cancel_ui(self._send_after_id)
        self._send_after_id = None
        self.host.cancel_ui(self._save_after_id)
        self._save_after_id = None
        self.host.cancel_ui(self._direction_release_after_id)
        self._direction_release_after_id = None
        self._flush_pending_values()
        self._flush_state()
        if self._view is not None:
            try:
                self._view.shutdown()
            except Exception:
                pass

    def _release_native_direction(self) -> None:
        self._direction_release_after_id = None
        if not self._is_supported(DIRECTION_TRIGGER_KEY):
            return
        try:
            self.host.send_parameter(
                PARAMETERS_BY_KEY[DIRECTION_TRIGGER_KEY].address,
                False,
            )
        except (OSError, RuntimeError, ValueError):
            pass

    def _load_profile(self, avatar_id: str) -> None:
        profile = self.state_store.load(avatar_id)
        with self._lock:
            self._values = {**DEFAULT_VALUES, **profile}
            self._known_keys = set(profile)

    def _record(self, key: str, value: bool | float) -> bool:
        with self._lock:
            if self._values_equal(self._values.get(key), value):
                return False
            self._values[key] = value
            self._known_keys.add(key)
            return True

    def _record_values(
        self,
        values: Mapping[str, bool | float],
    ) -> bool:
        with self._lock:
            changed = {
                key: value
                for key, value in values.items()
                if not self._values_equal(self._values.get(key), value)
            }
            if not changed:
                return False
            self._values.update(changed)
            self._known_keys.update(changed)
            return True

    def _queue_values(
        self,
        values: Mapping[str, bool | float],
        *,
        record: bool = True,
    ) -> None:
        normalized = normalize_snapshot(values)
        if record:
            self._record_values(normalized)
        with self._lock:
            self._pending_values.update(normalized)
        if self._send_after_id is None:
            self._send_after_id = self.host.schedule_ui(
                self.SEND_INTERVAL_MS,
                self._flush_pending_values,
            )

    def _flush_pending_values(self) -> None:
        self._send_after_id = None
        with self._lock:
            pending = dict(self._pending_values)
            self._pending_values.clear()
            supported = set(self._current_supported_keys())
        values = {
            key: value
            for key, value in pending.items()
            if key in supported
            and key in VISIBLE_KEYS
            and key != DIRECTION_TRIGGER_KEY
        }
        self._send_values(values)

    def _send_values(
        self,
        values: Mapping[str, bool | float],
    ) -> None:
        messages = [
            (
                parameter.address,
                parameter.key,
                values[parameter.key],
            )
            for parameter in PARAMETERS
            if parameter.key in values
            and parameter.visible
            and parameter.key != DIRECTION_TRIGGER_KEY
        ]
        if not messages:
            return
        now = time.monotonic()
        with self._lock:
            for _address, key, value in messages:
                if key in BRIDGE_KEYS:
                    self._last_sent_values[key] = (value, now)
        send_many = getattr(self.host, "send_parameters", None)
        try:
            if callable(send_many):
                for start in range(0, len(messages), self.MAX_BATCH_MESSAGES):
                    send_many(
                        [
                            (address, value)
                            for address, _key, value in messages[
                                start : start + self.MAX_BATCH_MESSAGES
                            ]
                        ]
                    )
                return
            for address, _key, value in messages:
                self.host.send_parameter(address, value)
        except (OSError, RuntimeError, ValueError):
            pass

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
            values = {
                key: value
                for key, value in self._values.items()
                if key in self._known_keys
                and key in PERSISTENT_KEYS
                and key in VISIBLE_KEYS
            }
        try:
            self.state_store.save(avatar_id, values)
        except (OSError, ValueError, TypeError):
            pass

    def _current_supported_keys(self) -> set[str]:
        return set(self._capabilities.supported_keys) | set(
            self._observed_keys
        )

    def _is_supported(self, key: str) -> bool:
        with self._lock:
            return self._is_supported_locked(key)

    def _is_supported_locked(self, key: str) -> bool:
        return (
            key in self._capabilities.supported_keys
            or key in self._observed_keys
        )

    def _ignore_stale_echo(self, key: str, value: bool | float) -> bool:
        if key not in BRIDGE_KEYS:
            return False
        now = time.monotonic()
        with self._lock:
            sent = self._last_sent_values.get(key)
            if sent is None:
                return False
            expected, sent_at = sent
            if now - sent_at > self.ECHO_GRACE_SECONDS:
                self._last_sent_values.pop(key, None)
                return False
            return not self._values_equal(expected, value)

    def _values_equal(
        self,
        left: bool | float | None,
        right: bool | float,
    ) -> bool:
        if isinstance(left, bool) or isinstance(right, bool):
            return isinstance(left, bool) and isinstance(right, bool) and (
                left == right
            )
        if left is None:
            return False
        return abs(float(left) - float(right)) <= self.ECHO_EPSILON

    def _pop_pending_ui_event(self, key: str) -> bool:
        for index, (_address, queued_key) in enumerate(
            self._pending_ui_events
        ):
            if queued_key == key:
                del self._pending_ui_events[index]
                return True
        return False

    def _enqueue_pending_ui_event(
        self,
        event: tuple[str, str],
    ) -> None:
        key = event[1]
        for index, (_address, queued_key) in enumerate(
            self._pending_ui_events
        ):
            if queued_key == key:
                del self._pending_ui_events[index]
                break
        self._pending_ui_events.append(event)


PLUGIN = PluginManifest(
    plugin_id=PLUGIN_ID,
    label_key="title",
    version=PLUGIN_VERSION,
    order=40,
    factory=lambda host: OchikagePlugin(host, PLUGIN),
    self_test=self_test,
)
