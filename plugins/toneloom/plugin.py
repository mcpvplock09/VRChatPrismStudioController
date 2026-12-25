from __future__ import annotations

import threading
from collections import deque
from pathlib import Path
from typing import Any, Mapping, Sequence

from core.plugins.api import PluginHost, PluginManifest, PluginRuntime
from core.plugins.storage import (
    atomic_write_json,
    backup_invalid_file,
    read_json_object,
)
from core.plugins.validation import validate_osc_value
from plugins.toneloom.favorites import Favorite, FavoritesRepository
from plugins.toneloom.manifest import (
    PARAMETERS,
    PARAMETERS_BY_KEY,
    PLUGIN_ID,
    PLUGIN_VERSION,
    direction_activation_values,
    parameter_for_address,
    self_test,
)
from plugins.toneloom.mapping import (
    Capabilities,
    detect_capabilities,
    observe_address,
    read_avatar_osc_entries,
    read_latest_avatar,
)

DEFAULT_VALUES: dict[str, bool | float] = {
    parameter.key: parameter.default for parameter in PARAMETERS
}


class ToneLoomPlugin(PluginRuntime):
    """Experimental native-OSC controller for ToneLoom 1.3.00."""

    SAVE_DELAY_MS = 450

    def __init__(self, host: PluginHost, manifest: PluginManifest) -> None:
        self.host = host
        self.manifest = manifest
        data_dir = Path(host.plugin_data_dir(manifest.plugin_id))
        self._state_path = data_dir / "state.json"
        self.favorites = FavoritesRepository(data_dir / "favorites.json")
        self.favorites.load()
        self._lock = threading.RLock()
        self._values: dict[str, bool | float] = dict(DEFAULT_VALUES)
        self._known_keys: set[str] = set()
        self._profiles: dict[str, dict[str, bool | float]] = {}
        self._active_avatar_id = "default"
        self._avatar_event_seen = False
        self._startup_detection_attempted = False
        self._capabilities = Capabilities()
        self._pending_incoming: deque[tuple[str, bool | float]] = deque(maxlen=4096)
        self._view: Any = None
        self._save_after_id: str | None = None
        self._shutdown_done = False
        self._load_state()

    def build_view(self, parent: Any) -> Any:
        if self._view is not None:
            return self._view.widget
        self.ensure_current_avatar_detected()
        from plugins.toneloom.view import ToneLoomView

        self._view = ToneLoomView(parent, self, self.host)
        return self._view.widget

    def on_osc(self, address: str, args: Sequence[Any]) -> bool:
        if not args:
            return False
        decoded = parameter_for_address(str(address))
        if decoded is None:
            return False
        parameter, _is_raw = decoded
        value = validate_osc_value(
            parameter.kind,
            args[0],
            parameter.minimum,
            parameter.maximum,
        )
        if value is None:
            return False
        value_type = "bool" if parameter.kind == "bool" else "float"
        with self._lock:
            self._capabilities = observe_address(
                self._capabilities,
                str(address),
                value_type,
            )
            self._values[parameter.key] = value
            self._known_keys.add(parameter.key)
            self._pending_incoming.append((parameter.key, value))
        return True

    def on_ui_event(self, address: str, value: Any) -> None:
        decoded = parameter_for_address(str(address))
        if decoded is None:
            return
        parameter, _is_raw = decoded
        validated = validate_osc_value(
            parameter.kind,
            value,
            parameter.minimum,
            parameter.maximum,
        )
        if validated is None:
            return
        with self._lock:
            if self._pending_incoming:
                pending_key, pending_value = self._pending_incoming.popleft()
                if pending_key != parameter.key or pending_value != validated:
                    # A newer state is already present; syncing the snapshot below
                    # is still safe and avoids showing a stale value.
                    pass
            snapshot = dict(self._values)
            capabilities = self._capabilities
        if self._view is not None:
            self._view.sync_all(snapshot, capabilities)
        self._schedule_save()

    def restore_state(self) -> None:
        self.ensure_current_avatar_detected()
        with self._lock:
            supported = self._capabilities.supported_keys
            values = {key: self._values[key] for key in self._known_keys & supported}
        self._send_values(values)

    def on_avatar_change(self, avatar_id: str) -> None:
        profile_id = str(avatar_id or "default").strip() or "default"
        with self._lock:
            self._remember_active_profile_locked()
            self._active_avatar_id = profile_id
            self._avatar_event_seen = True
            self._startup_detection_attempted = True
            self._pending_incoming.clear()
            self._values = {
                **DEFAULT_VALUES,
                **self._profiles.get(profile_id, {}),
            }
            self._known_keys = set(self._profiles.get(profile_id, {}))
        capabilities = detect_capabilities(read_avatar_osc_entries(profile_id))
        with self._lock:
            self._capabilities = capabilities
            supported = capabilities.supported_keys
            restore = {key: self._values[key] for key in self._known_keys & supported}
            snapshot = dict(self._values)
        if self._view is not None:
            self._view.sync_all(snapshot, capabilities, rebuild=True)
        self._send_values(restore)
        self._save_now()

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
        self.host.cancel_ui(self._save_after_id)
        self._save_after_id = None
        self._save_now()
        if self._view is not None:
            self._view.shutdown()

    # Detection and view API ---------------------------------------------

    def ensure_current_avatar_detected(self) -> bool:
        with self._lock:
            if self._startup_detection_attempted or self._avatar_event_seen:
                return False
            self._startup_detection_attempted = True
        found = read_latest_avatar()
        if found is None:
            return False
        avatar_id, capabilities = found
        with self._lock:
            self._active_avatar_id = avatar_id
            self._capabilities = capabilities
            saved = self._profiles.get(avatar_id, {})
            self._values.update(saved)
            self._known_keys.update(saved)
        return True

    def capabilities(self) -> Capabilities:
        with self._lock:
            return self._capabilities

    def supported_keys(self) -> frozenset[str]:
        with self._lock:
            return self._capabilities.supported_keys

    def current_snapshot(self) -> dict[str, bool | float]:
        with self._lock:
            return dict(self._values)

    def status_snapshot(self) -> tuple[bool, int, int]:
        with self._lock:
            return (
                self._capabilities.detected,
                len(self._capabilities.supported_keys),
                self._capabilities.compressed_count,
            )

    def update_values(self, values: Mapping[str, bool | float]) -> bool:
        normalized: dict[str, bool | float] = {}
        with self._lock:
            supported = self._capabilities.supported_keys
            for key, raw in values.items():
                parameter = PARAMETERS_BY_KEY.get(key)
                if parameter is None or key not in supported:
                    continue
                value = validate_osc_value(
                    parameter.kind,
                    raw,
                    parameter.minimum,
                    parameter.maximum,
                )
                if value is not None:
                    normalized[key] = value
            if not normalized:
                return False
            self._values.update(normalized)
            self._known_keys.update(normalized)
        self._send_values(normalized)
        self._schedule_save()
        return True

    def apply_defaults(self) -> int:
        with self._lock:
            supported = self._capabilities.supported_keys
            values = {key: DEFAULT_VALUES[key] for key in supported if key in DEFAULT_VALUES}
        applied, _skipped = self._apply_snapshot(values)
        return applied

    def capture_favorite_values(self) -> dict[str, bool | float]:
        with self._lock:
            supported = self._capabilities.supported_keys
            return {key: self._values[key] for key in supported if key in self._values}

    def add_favorite(self, name: str) -> Favorite:
        return self.favorites.add(name, self.capture_favorite_values())

    def apply_favorite(self, favorite_id: str) -> tuple[int, int]:
        favorite = self.favorites.get(favorite_id)
        applied, skipped = self._apply_snapshot(favorite.values)
        self.favorites.mark_used(favorite_id)
        return applied, skipped

    def rename_favorite(self, favorite_id: str, name: str) -> Favorite:
        return self.favorites.rename(favorite_id, name)

    def duplicate_favorite(self, favorite_id: str) -> Favorite:
        return self.favorites.duplicate(favorite_id)

    def delete_favorite(self, favorite_id: str) -> None:
        self.favorites.delete(favorite_id)

    def reorder_favorites(self, ordered_ids: list[str]) -> None:
        self.favorites.reorder(ordered_ids)

    def import_favorites(self, payload: Mapping[str, Any]) -> int:
        return self.favorites.import_payload(payload)

    def export_favorites(self) -> dict[str, Any]:
        return self.favorites.to_export_payload()

    def send_all_known(self) -> None:
        with self._lock:
            supported = self._capabilities.supported_keys
            values = {key: self._values[key] for key in self._known_keys & supported}
        self._send_values(values)

    def redetect(self) -> None:
        with self._lock:
            avatar_id = self._active_avatar_id
        if avatar_id == "default":
            found = read_latest_avatar()
            if found is None:
                capabilities = Capabilities()
            else:
                avatar_id, capabilities = found
        else:
            capabilities = detect_capabilities(read_avatar_osc_entries(avatar_id))
        with self._lock:
            self._active_avatar_id = avatar_id
            self._capabilities = capabilities
            saved = self._profiles.get(avatar_id, {})
            self._values.update(saved)
            self._known_keys.update(saved)
            snapshot = dict(self._values)
        if self._view is not None:
            self._view.sync_all(snapshot, capabilities, rebuild=True)

    # Outgoing OSC and persistence ---------------------------------------

    def _apply_snapshot(
        self,
        values: Mapping[str, bool | float],
    ) -> tuple[int, int]:
        normalized: dict[str, bool | float] = {}
        with self._lock:
            supported = self._capabilities.supported_keys
            for key, raw in values.items():
                parameter = PARAMETERS_BY_KEY.get(key)
                if parameter is None or key not in supported:
                    continue
                validated = validate_osc_value(
                    parameter.kind,
                    raw,
                    parameter.minimum,
                    parameter.maximum,
                )
                if validated is not None:
                    normalized[key] = validated
            if not normalized:
                return 0, len(values)
            if any(
                key
                in {
                    "ToneLoom/LightDir/Vertical",
                    "ToneLoom/LightDir/Horizontal",
                }
                for key in normalized
            ):
                for gate, enabled in direction_activation_values(
                    supported,
                    {**self._values, **normalized},
                ).items():
                    if gate not in normalized:
                        normalized[gate] = enabled
            applied = sum(key in normalized for key in values)
            skipped = len(values) - applied
            self._values.update(normalized)
            self._known_keys.update(normalized)
            snapshot = dict(self._values)
            capabilities = self._capabilities
        self._send_values(normalized)
        if self._view is not None:
            self._view.sync_all(snapshot, capabilities)
        self._schedule_save()
        return applied, skipped

    def _send_values(self, values: Mapping[str, bool | float]) -> None:
        if not values:
            return
        messages: list[tuple[str, bool | float]] = []
        with self._lock:
            capabilities = self._capabilities
            for key, value in values.items():
                slot = capabilities.slot_for(key)
                if slot is not None:
                    messages.append((slot.address, value))
        if not messages:
            return
        try:
            self.host.send_parameters(messages)
        except (OSError, RuntimeError, ValueError):
            return

    def _remember_active_profile_locked(self) -> None:
        if self._known_keys:
            self._profiles[self._active_avatar_id] = {
                key: self._values[key] for key in self._known_keys
            }

    def _schedule_save(self) -> None:
        if self._shutdown_done or self._save_after_id is not None:
            return
        self._save_after_id = self.host.schedule_ui(
            self.SAVE_DELAY_MS,
            self._save_callback,
        )

    def _save_callback(self) -> None:
        self._save_after_id = None
        self._save_now()

    def _save_now(self) -> None:
        with self._lock:
            self._remember_active_profile_locked()
            payload = {
                "schema_version": 1,
                "plugin_id": PLUGIN_ID,
                "plugin_version": PLUGIN_VERSION,
                "active_avatar": self._active_avatar_id,
                "profiles": {avatar: dict(values) for avatar, values in self._profiles.items()},
            }
        try:
            atomic_write_json(self._state_path, payload)
        except OSError:
            pass

    def _load_state(self) -> None:
        if not self._state_path.exists():
            return
        try:
            raw = read_json_object(self._state_path)
            if (
                raw.get("schema_version") != 1
                or raw.get("plugin_id") != PLUGIN_ID
                or not isinstance(raw.get("profiles"), dict)
            ):
                raise ValueError("unsupported state schema")
            profiles: dict[str, dict[str, bool | float]] = {}
            for avatar, candidate in raw["profiles"].items():
                if not isinstance(avatar, str) or not isinstance(candidate, dict):
                    continue
                clean: dict[str, bool | float] = {}
                for key, value in candidate.items():
                    parameter = PARAMETERS_BY_KEY.get(key)
                    if parameter is None:
                        continue
                    validated = validate_osc_value(
                        parameter.kind,
                        value,
                        parameter.minimum,
                        parameter.maximum,
                    )
                    if validated is not None:
                        clean[key] = validated
                profiles[avatar] = clean
            active = str(raw.get("active_avatar") or "default")
            with self._lock:
                self._profiles = profiles
                self._active_avatar_id = active
        except (OSError, ValueError, TypeError):
            backup_invalid_file(self._state_path, "state")


PLUGIN = PluginManifest(
    plugin_id=PLUGIN_ID,
    label_key="title",
    version=PLUGIN_VERSION,
    order=60,
    factory=lambda host: ToneLoomPlugin(host, PLUGIN),
    self_test=self_test,
)
