from __future__ import annotations

import threading
from typing import Any, Mapping, Sequence

from core.plugins.api import (
    PluginHost,
    PluginManifest,
    PluginRuntime,
)
from plugins.umhl_lighting_enhancer.manifest import (
    COLOR_HUE_KEY,
    COLOR_SATURATION_KEY,
    DEFAULT_AZIMUTH_DEGREES,
    DEFAULT_ELEVATION_DEGREES,
    DEFAULT_HUE_DEGREES,
    DEFAULT_STRENGTH_PERCENT,
    DEFAULT_VALUES,
    DIRECTION_AZIMUTH_KEY,
    DIRECTION_ELEVATION_KEY,
    PARAMETERS,
    PARAMETERS_BY_ADDRESS,
    PARAMETERS_BY_KEY,
    azimuth_to_value,
    elevation_to_value,
    hue_degrees_to_value,
    strength_percent_to_value,
    value_to_azimuth,
    value_to_elevation,
    value_to_hue_degrees,
    value_to_strength_percent,
)
from plugins.umhl_lighting_enhancer.store import (
    Favorite,
    FavoritesRepository,
    ParameterStateStore,
    normalize_snapshot,
)


class UMHLPlugin(PluginRuntime):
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
        self.state_store = ParameterStateStore(data_dir / "state.json")
        self._lock = threading.RLock()
        self._values: dict[str, bool | float] = self.state_store.load()
        self._known_keys: set[str] = set(self._values)
        self._view: Any = None
        self._save_after_id: str | None = None

    def build_view(self, parent: Any) -> Any:
        if self._view is not None:
            return self._view.widget
        from plugins.umhl_lighting_enhancer.view import UMHLView

        self._view = UMHLView(parent, self, self.host)
        return self._view.widget

    def on_osc(self, address: str, args: Sequence[Any]) -> bool:
        parameter = PARAMETERS_BY_ADDRESS.get(address)
        if parameter is None or not args:
            return False
        try:
            if parameter.kind == "bool":
                raw = args[0]
                if isinstance(raw, bool):
                    value: bool | float = raw
                elif isinstance(raw, (int, float)) and raw in (0, 1):
                    value = bool(raw)
                else:
                    return False
            else:
                raw = args[0]
                if isinstance(raw, bool) or not isinstance(raw, (int, float)):
                    return False
                value = max(0.0, min(1.0, float(raw)))
        except (TypeError, ValueError):
            return False

        with self._lock:
            self._values[parameter.key] = value
            self._known_keys.add(parameter.key)
        return True

    def on_ui_event(self, address: str, value: Any) -> None:
        parameter = PARAMETERS_BY_ADDRESS.get(address)
        if parameter is None:
            return
        if parameter.kind == "bool":
            normalized: bool | float = bool(value)
        else:
            normalized = max(0.0, min(1.0, float(value)))
        with self._lock:
            self._values[parameter.key] = normalized
            self._known_keys.add(parameter.key)
        if self._view is not None:
            self._view.update_parameter(
                parameter.key,
                normalized,
                set(self._known_keys),
            )
        self._schedule_state_save()

    def restore_state(self) -> None:
        with self._lock:
            values = dict(self._values)
        if values:
            self._send_values(values)

    def on_avatar_change(self, _avatar_id: str) -> None:
        self.restore_state()

    def set_bool(self, key: str, value: bool) -> None:
        parameter = PARAMETERS_BY_KEY.get(key)
        if parameter is None or parameter.kind != "bool":
            return
        self._record(key, bool(value))
        self._send(key, bool(value))
        self._schedule_state_save()

    def set_float(self, key: str, value: float) -> None:
        parameter = PARAMETERS_BY_KEY.get(key)
        if parameter is None or parameter.kind != "float":
            return
        normalized = max(0.0, min(1.0, float(value)))
        self._record(key, normalized)
        self._send(key, normalized)
        self._schedule_state_save()

    def set_direction(
        self,
        elevation_degrees: float,
        azimuth_degrees: float,
    ) -> None:
        elevation_value = elevation_to_value(elevation_degrees)
        azimuth_value = azimuth_to_value(azimuth_degrees)
        self._record(DIRECTION_ELEVATION_KEY, elevation_value)
        self._record(DIRECTION_AZIMUTH_KEY, azimuth_value)
        self._send(DIRECTION_ELEVATION_KEY, elevation_value)
        self._send(DIRECTION_AZIMUTH_KEY, azimuth_value)
        self._schedule_state_save()

    def direction_degrees(self) -> tuple[float, float]:
        with self._lock:
            elevation_value = self._values.get(DIRECTION_ELEVATION_KEY)
            azimuth_value = self._values.get(DIRECTION_AZIMUTH_KEY)
        elevation = (
            value_to_elevation(elevation_value)
            if elevation_value is not None
            else DEFAULT_ELEVATION_DEGREES
        )
        azimuth = (
            value_to_azimuth(azimuth_value)
            if azimuth_value is not None
            else DEFAULT_AZIMUTH_DEGREES
        )
        return elevation, azimuth

    def set_color(
        self,
        hue_degrees: float,
        strength_percent: float,
    ) -> None:
        hue_value = hue_degrees_to_value(hue_degrees)
        strength_value = strength_percent_to_value(strength_percent)
        self._record(COLOR_HUE_KEY, hue_value)
        self._record(COLOR_SATURATION_KEY, strength_value)
        self._send(COLOR_HUE_KEY, hue_value)
        self._send(COLOR_SATURATION_KEY, strength_value)
        self._schedule_state_save()

    def color_values(self) -> tuple[float, float]:
        with self._lock:
            hue_value = self._values.get(COLOR_HUE_KEY)
            strength_value = self._values.get(COLOR_SATURATION_KEY)
        hue = (
            value_to_hue_degrees(hue_value)
            if hue_value is not None
            else DEFAULT_HUE_DEGREES
        )
        strength = (
            value_to_strength_percent(strength_value)
            if strength_value is not None
            else DEFAULT_STRENGTH_PERCENT
        )
        return hue, strength

    def apply_defaults(self) -> None:
        self.apply_values(DEFAULT_VALUES)

    def snapshot_values(self) -> dict[str, bool | float] | None:
        with self._lock:
            if set(self._known_keys) != set(PARAMETERS_BY_KEY):
                return None
            return normalize_snapshot(self._values)

    def known_keys(self) -> set[str]:
        with self._lock:
            return set(self._known_keys)

    def current_values(self) -> dict[str, bool | float]:
        with self._lock:
            return dict(self._values)

    def apply_favorite(self, favorite: Favorite) -> None:
        self.apply_values(favorite.values)
        self.favorites.mark_used(favorite.favorite_id)
        if self._view is not None:
            self._view.refresh_favorites()

    def apply_values(self, values: Mapping[str, bool | float]) -> None:
        normalized = normalize_snapshot(values)
        with self._lock:
            self._values.update(normalized)
            self._known_keys.update(normalized)
        self._send_values(normalized)
        if self._view is not None:
            self._view.sync_all(self._values, set(self._known_keys))
        self._schedule_state_save()

    def send_all_known(self) -> None:
        with self._lock:
            values = dict(self._values)
        self._send_values(values)

    def refresh_texts(self) -> None:
        if self._view is not None:
            self._view.refresh_texts()

    def apply_theme(self, palette: Any) -> None:
        if self._view is not None:
            self._view.apply_theme(palette)

    def shutdown(self) -> None:
        self.host.cancel_ui(self._save_after_id)
        self._save_after_id = None
        self._flush_state()

    def _send_values(
        self,
        values: Mapping[str, bool | float],
    ) -> None:
        for parameter in PARAMETERS:
            if parameter.key not in values:
                continue
            self.host.send_parameter(parameter.address, values[parameter.key])

    def _record(self, key: str, value: bool | float) -> None:
        with self._lock:
            self._values[key] = value
            self._known_keys.add(key)

    def _send(self, key: str, value: bool | float) -> None:
        parameter = PARAMETERS_BY_KEY.get(key)
        if parameter is not None:
            self.host.send_parameter(parameter.address, value)

    def _schedule_state_save(self) -> None:
        self.host.cancel_ui(self._save_after_id)
        self._save_after_id = self.host.schedule_ui(500, self._flush_state)

    def _flush_state(self) -> None:
        self._save_after_id = None
        with self._lock:
            values = dict(self._values)
        try:
            self.state_store.save(values)
        except OSError:
            pass


PLUGIN = PluginManifest(
    plugin_id="umhl_lighting_enhancer",
    label_key="plugins.umhl_lighting_enhancer.title",
    version="1.2.2",
    order=20,
    factory=lambda host: UMHLPlugin(host, PLUGIN),
)
