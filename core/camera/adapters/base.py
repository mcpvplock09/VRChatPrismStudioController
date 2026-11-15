from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Any, ClassVar, Dict, List, Mapping, Optional, Tuple

from core.camera.calibration import LensCalibrationConfig
from core.camera.types import (
    FOCUS_MODE_ALIASES,
    ClientCameraType,
    FocusMode,
    PrismCameraState,
)
from core.math_utils import clamp01

OscMessage = Tuple[str, Tuple[Any, ...]]


class SettingKind(str, Enum):
    SELECT = "select"
    SLIDER = "slider"
    TOGGLE = "toggle"


@dataclass(frozen=True)
class SettingOption:
    value: Any
    label_key: str


@dataclass(frozen=True)
class SettingCondition:
    key: str
    equals: Any


@dataclass(frozen=True)
class CameraSettingSpec:
    key: str
    label_key: str
    kind: SettingKind
    default: Any
    options: Tuple[SettingOption, ...] = ()
    minimum: Optional[float] = None
    maximum: Optional[float] = None
    step: Optional[float] = None
    visible_when: Optional[SettingCondition] = None


@dataclass(frozen=True)
class CameraSettingsSchema:
    title_key: str
    fields: Tuple[CameraSettingSpec, ...] = ()


@dataclass(frozen=True)
class PoseVectors:
    position: Tuple[float, float, float]
    rotation: Tuple[float, float, float]
    forward: Tuple[float, float, float]
    up: Tuple[float, float, float]


class CameraAdapter:
    """The OSC contract implemented independently by each camera module."""

    camera_type: ClassVar[ClientCameraType]
    zoom_address: ClassVar[str]
    aperture_address: ClassVar[str]
    focus_address: ClassVar[str]
    exposure_address: ClassVar[Optional[str]] = None
    physical_units: ClassVar[bool] = False

    @property
    def display_name(self) -> str:
        return self.camera_type.display_name

    def settings_schema(self) -> CameraSettingsSchema:
        """Return camera-specific settings without importing a UI toolkit."""
        return CameraSettingsSchema("dock.adapter_section")

    def default_settings(self) -> Dict[str, Any]:
        return {
            "focus_mode": FocusMode.POINT_AF.value,
            "focus_distance": 0.25,
            "exposure": 0.5,
            "focus_x": 0.0,
            "focus_y": 0.0,
            "focus_box_active": False,
        }

    def normalize_settings(self, raw: Mapping[str, Any]) -> Dict[str, Any]:
        values = self.default_settings()
        focus_value = raw.get("focus_mode")
        if focus_value is not None:
            if isinstance(focus_value, FocusMode):
                values["focus_mode"] = focus_value.value
            else:
                focus = FOCUS_MODE_ALIASES.get(str(focus_value))
                if focus is not None:
                    values["focus_mode"] = focus.value
        for key in ("focus_distance", "exposure"):
            if key in raw:
                try:
                    values[key] = clamp01(float(raw[key]))
                except (TypeError, ValueError):
                    pass
        for key in ("focus_x", "focus_y"):
            if key in raw:
                try:
                    values[key] = max(-1.0, min(1.0, float(raw[key])))
                except (TypeError, ValueError):
                    pass
        if isinstance(raw.get("focus_box_active"), bool):
            values["focus_box_active"] = raw["focus_box_active"]
        for field in self.settings_schema().fields:
            if field.key in raw:
                values[field.key] = self._normalize_setting_value(
                    field,
                    raw[field.key],
                )
        return values

    def read_setting(
        self,
        key: str,
        state: PrismCameraState,
        calibration: LensCalibrationConfig,
    ) -> Any:
        if key == "focus_mode":
            return state.focus_mode.value
        if key == "focus_distance":
            return state.focus_radial
        if key == "exposure":
            return state.exposure_radial
        return state.adapter_values.get(key)

    def write_setting(
        self,
        key: str,
        value: Any,
        state: PrismCameraState,
        calibration: LensCalibrationConfig,
    ) -> bool:
        if key == "focus_mode":
            try:
                mode = value if isinstance(value, FocusMode) else FocusMode(str(value))
            except ValueError:
                return False
            state.focus_mode = mode
            if mode in (FocusMode.FACE_DETECTION, FocusMode.SELFIE_AF):
                state.focus_box_active = False
            return True
        if key == "focus_distance":
            try:
                state.focus_radial = clamp01(float(value))
            except (TypeError, ValueError):
                return False
            return True
        if key == "exposure":
            try:
                state.exposure_radial = clamp01(float(value))
            except (TypeError, ValueError):
                return False
            return True
        field = self._find_setting_spec(key)
        if field is None:
            return False
        state.adapter_values[key] = self._normalize_setting_value(field, value)
        return True

    def format_setting(
        self,
        key: str,
        value: Any,
        calibration: LensCalibrationConfig,
    ) -> str:
        if key == "focus_distance":
            return f"{clamp01(float(value)) * 100:.0f}%"
        if key == "exposure":
            return f"{calibration.radial_to_exposure_ev(float(value)):+.2f} EV"
        return str(value)

    def setting_is_visible(
        self,
        field: CameraSettingSpec,
        state: PrismCameraState,
        calibration: LensCalibrationConfig,
    ) -> bool:
        condition = field.visible_when
        if condition is None:
            return True
        current = self.read_setting(condition.key, state, calibration)
        return current == condition.equals or str(current) == str(condition.equals)

    def capture_settings(
        self,
        state: PrismCameraState,
        calibration: LensCalibrationConfig,
    ) -> Dict[str, Any]:
        values = {
            "focus_mode": state.focus_mode.value,
            "focus_distance": state.focus_radial,
            "exposure": state.exposure_radial,
            "focus_x": state.focus_x,
            "focus_y": state.focus_y,
            "focus_box_active": state.focus_box_active,
        }
        for field in self.settings_schema().fields:
            values[field.key] = self.read_setting(field.key, state, calibration)
        for key, value in state.adapter_values.items():
            values.setdefault(key, value)
        return values

    def apply_settings(
        self,
        raw: Mapping[str, Any],
        state: PrismCameraState,
        calibration: LensCalibrationConfig,
    ) -> Dict[str, Any]:
        values = self.normalize_settings(raw)
        focus = FOCUS_MODE_ALIASES.get(str(values.get("focus_mode")))
        if focus is not None:
            state.focus_mode = focus
            if focus in (FocusMode.FACE_DETECTION, FocusMode.SELFIE_AF):
                state.focus_box_active = False
        state.focus_radial = clamp01(float(values.get("focus_distance", 0.25)))
        state.exposure_radial = clamp01(float(values.get("exposure", 0.5)))
        state.focus_x = max(-1.0, min(1.0, float(values.get("focus_x", 0.0))))
        state.focus_y = max(-1.0, min(1.0, float(values.get("focus_y", 0.0))))
        state.focus_box_active = bool(values.get("focus_box_active", False))
        common = {
            "focus_mode",
            "focus_distance",
            "exposure",
            "focus_x",
            "focus_y",
            "focus_box_active",
        }
        state.adapter_values = {
            key: value for key, value in values.items() if key not in common
        }
        return values

    def _find_setting_spec(self, key: str) -> Optional[CameraSettingSpec]:
        return next(
            (field for field in self.settings_schema().fields if field.key == key),
            None,
        )

    @staticmethod
    def _normalize_setting_value(
        field: CameraSettingSpec,
        raw: Any,
    ) -> Any:
        if field.kind == SettingKind.SELECT:
            for option in field.options:
                if raw == option.value or str(raw) == str(option.value):
                    return option.value
            return field.default
        if field.kind == SettingKind.SLIDER:
            try:
                value = float(raw)
            except (TypeError, ValueError):
                return field.default
            if field.minimum is not None:
                value = max(field.minimum, value)
            if field.maximum is not None:
                value = min(field.maximum, value)
            return value
        if field.kind == SettingKind.TOGGLE:
            return bool(raw)
        return raw

    def build_property_messages(
        self,
        state: PrismCameraState,
        calibration: LensCalibrationConfig,
    ) -> List[OscMessage]:
        effective_focus = (
            clamp01(state.focus_radial)
            if state.focus_mode == FocusMode.MANUAL_FOCUS
            else 0.0
        )
        if self.physical_units:
            zoom: Any = calibration.radial_to_focal_mm(state.zoom_radial)
            aperture: Any = calibration.radial_to_aperture_f(state.aperture_radial)
            focus: Any = calibration.radial_to_focus_m(effective_focus)
            exposure: Any = calibration.radial_to_exposure_ev(state.exposure_radial)
        else:
            zoom = clamp01(state.zoom_radial)
            aperture = clamp01(state.aperture_radial)
            focus = effective_focus
            exposure = clamp01(state.exposure_radial)

        messages: List[OscMessage] = [
            (self.zoom_address, (float(zoom),)),
            (self.aperture_address, (float(aperture),)),
            (self.focus_address, (float(focus),)),
        ]
        messages.extend(self.extra_property_messages(state, calibration))
        if self.exposure_address is not None:
            messages.append((self.exposure_address, (float(exposure),)))
        return messages

    def extra_property_messages(
        self,
        state: PrismCameraState,
        calibration: LensCalibrationConfig,
    ) -> List[OscMessage]:
        """Camera-specific messages inserted after the common lens properties."""
        return []

    def build_pose_messages(
        self,
        state: PrismCameraState,
        vectors: PoseVectors,
    ) -> List[OscMessage]:
        """Camera-specific pose messages sent after the common Prism pose."""
        return []

    def handle_incoming(
        self,
        address: str,
        value: Any,
        state: PrismCameraState,
        calibration: LensCalibrationConfig,
    ) -> bool:
        if address == self.zoom_address:
            state.zoom_radial = (
                calibration.focal_mm_to_radial(float(value))
                if self.physical_units
                else clamp01(float(value))
            )
            return True
        if address == self.aperture_address:
            state.aperture_radial = (
                calibration.aperture_f_to_radial(float(value))
                if self.physical_units
                else clamp01(float(value))
            )
            return True
        if address == self.focus_address:
            focus_radial = clamp01(float(value))
            state.focus_radial = focus_radial
            if focus_radial > 1e-4:
                state.focus_mode = FocusMode.MANUAL_FOCUS
            return True
        if self.exposure_address is not None and address == self.exposure_address:
            state.exposure_radial = (
                calibration.exposure_ev_to_radial(float(value))
                if self.physical_units
                else clamp01(float(value))
            )
            return True
        return self.handle_extra_incoming(address, value, state, calibration)

    def handle_extra_incoming(
        self,
        address: str,
        value: Any,
        state: PrismCameraState,
        calibration: LensCalibrationConfig,
    ) -> bool:
        return False
