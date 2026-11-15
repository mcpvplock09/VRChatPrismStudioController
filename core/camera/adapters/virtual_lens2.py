from __future__ import annotations

from enum import Enum
from typing import Any, Dict, List, Mapping, Optional

from core.camera.adapters.base import (
    CameraAdapter,
    CameraSettingSpec,
    CameraSettingsSchema,
    OscMessage,
    SettingCondition,
    SettingKind,
    SettingOption,
)
from core.camera.calibration import LensCalibrationConfig
from core.camera.types import ClientCameraType, FocusMode, PrismCameraState


class VL2Resolution(str, Enum):
    FHD_1080P = "1080p"
    QHD_1440P = "1440p"
    UHD_4K_2160P = "4k"
    UHD_8K_4320P = "8k"

    @property
    def display_name(self) -> str:
        return {
            self.FHD_1080P: "1080p (1920x1080)",
            self.QHD_1440P: "1440p (2560x1440)",
            self.UHD_4K_2160P: "4K (3840x2160)",
            self.UHD_8K_4320P: "8K (7680x4320)",
        }[self]


VL2_RESOLUTION_ALIASES: Mapping[str, VL2Resolution] = {
    "1080p": VL2Resolution.FHD_1080P,
    "FHD (1080p, 1920x1080)": VL2Resolution.FHD_1080P,
    "1440p": VL2Resolution.QHD_1440P,
    "QHD (1440p, 2560x1440)": VL2Resolution.QHD_1440P,
    "4k": VL2Resolution.UHD_4K_2160P,
    "4K (2160p, 3840x2160)": VL2Resolution.UHD_4K_2160P,
    "8k": VL2Resolution.UHD_8K_4320P,
    "8K (4320p, 7680x4320)": VL2Resolution.UHD_8K_4320P,
}


class VirtualLens2Adapter(CameraAdapter):
    camera_type = ClientCameraType.VIRTUALLENS2
    zoom_address = "/avatar/parameters/VirtualLens2_Zoom"
    aperture_address = "/avatar/parameters/VirtualLens2_Aperture"
    focus_address = "/avatar/parameters/VirtualLens2_Distance"
    exposure_address = "/avatar/parameters/VirtualLens2_Exposure"

    AF_MODE_PATH = "/avatar/parameters/VirtualLens2_AFMode"
    RESOLUTION_PATH = "/avatar/parameters/VirtualLens2_Resolution"
    TOUCH_OVERRIDE_PATH = "/avatar/parameters/VirtualLens2_TouchOverride"
    TOUCH_OVERRIDE_X_PATH = "/avatar/parameters/VirtualLens2_TouchOverrideX"
    TOUCH_OVERRIDE_Y_PATH = "/avatar/parameters/VirtualLens2_TouchOverrideY"

    AF_MODE_VALUES: Mapping[FocusMode, float] = {
        FocusMode.POINT_AF: 0.0,
        FocusMode.FACE_DETECTION: 1.0,
        FocusMode.SELFIE_AF: 2.0,
        FocusMode.MANUAL_FOCUS: 0.0,
    }
    resolution_values: Mapping[VL2Resolution, int] = {
        VL2Resolution.FHD_1080P: 0,
        VL2Resolution.QHD_1440P: 1,
        VL2Resolution.UHD_4K_2160P: 2,
        VL2Resolution.UHD_8K_4320P: 3,
    }
    index_to_resolution: Mapping[int, VL2Resolution] = {
        index: resolution for resolution, index in resolution_values.items()
    }

    def settings_schema(self) -> CameraSettingsSchema:
        return CameraSettingsSchema(
            "camera.adapter.virtual_lens2",
            (
                CameraSettingSpec(
                    key="resolution",
                    label_key="camera.setting.resolution",
                    kind=SettingKind.SELECT,
                    default=VL2Resolution.FHD_1080P.value,
                    options=tuple(
                        SettingOption(
                            resolution.value,
                            f"camera.setting.resolution.{resolution.value}",
                        )
                        for resolution in VL2Resolution
                    ),
                ),
                CameraSettingSpec(
                    key="focus_mode",
                    label_key="dock.focus_mode",
                    kind=SettingKind.SELECT,
                    default=FocusMode.POINT_AF.value,
                    options=(
                        SettingOption(
                            FocusMode.POINT_AF.value,
                            "camera.focus.point_af",
                        ),
                        SettingOption(
                            FocusMode.FACE_DETECTION.value,
                            "camera.focus.face_detection",
                        ),
                        SettingOption(
                            FocusMode.SELFIE_AF.value,
                            "camera.focus.selfie_af",
                        ),
                        SettingOption(
                            FocusMode.MANUAL_FOCUS.value,
                            "camera.focus.manual",
                        ),
                    ),
                ),
                CameraSettingSpec(
                    key="exposure",
                    label_key="dock.exposure",
                    kind=SettingKind.SLIDER,
                    default=0.5,
                    minimum=0.0,
                    maximum=1.0,
                    step=0.01,
                ),
                CameraSettingSpec(
                    key="focus_distance",
                    label_key="dock.focus_slider",
                    kind=SettingKind.SLIDER,
                    default=0.25,
                    minimum=0.0,
                    maximum=1.0,
                    step=0.01,
                    visible_when=SettingCondition(
                        "focus_mode",
                        FocusMode.MANUAL_FOCUS.value,
                    ),
                ),
            ),
        )

    def default_settings(self) -> Dict[str, Any]:
        values = super().default_settings()
        values["resolution"] = VL2Resolution.FHD_1080P.value
        return values

    def normalize_settings(self, raw: Mapping[str, Any]) -> Dict[str, Any]:
        values = super().normalize_settings(raw)
        resolution = self.resolve_resolution(raw.get("resolution"))
        if resolution is not None:
            values["resolution"] = resolution.value
        return values

    def read_setting(
        self,
        key: str,
        state: PrismCameraState,
        calibration: LensCalibrationConfig,
    ) -> Any:
        if key == "resolution":
            resolution = self.resolve_resolution(
                state.adapter_values.get("resolution")
            )
            return (resolution or VL2Resolution.FHD_1080P).value
        return super().read_setting(key, state, calibration)

    def write_setting(
        self,
        key: str,
        value: Any,
        state: PrismCameraState,
        calibration: LensCalibrationConfig,
    ) -> bool:
        if key == "resolution":
            resolution = self.resolve_resolution(value)
            if resolution is None:
                return False
            state.adapter_values[key] = resolution.value
            return True
        return super().write_setting(key, value, state, calibration)

    def extra_property_messages(
        self,
        state: PrismCameraState,
        calibration: LensCalibrationConfig,
    ) -> List[OscMessage]:
        touch_override = (
            1.0
            if state.focus_box_active
            and state.focus_mode in (FocusMode.POINT_AF, FocusMode.MANUAL_FOCUS)
            else 0.0
        )
        resolution = self.resolve_resolution(
            state.adapter_values.get("resolution")
        )
        return [
            (
                self.AF_MODE_PATH,
                (float(self.AF_MODE_VALUES.get(state.focus_mode, 0.0)),),
            ),
            (
                self.RESOLUTION_PATH,
                (int(self.resolution_values.get(resolution, 0)),),
            ),
            (self.TOUCH_OVERRIDE_PATH, (float(touch_override),)),
            (self.TOUCH_OVERRIDE_X_PATH, (float(state.focus_x),)),
            (self.TOUCH_OVERRIDE_Y_PATH, (float(state.focus_y),)),
        ]

    def handle_extra_incoming(
        self,
        address: str,
        value: Any,
        state: PrismCameraState,
        calibration: LensCalibrationConfig,
    ) -> bool:
        if address == self.AF_MODE_PATH:
            mode_index = int(round(float(value)))
            if mode_index == 0 and state.focus_mode != FocusMode.MANUAL_FOCUS:
                state.focus_mode = FocusMode.POINT_AF
            elif mode_index == 1:
                state.focus_mode = FocusMode.FACE_DETECTION
                state.focus_box_active = False
            elif mode_index == 2:
                state.focus_mode = FocusMode.SELFIE_AF
                state.focus_box_active = False
            return True
        if address == self.RESOLUTION_PATH:
            resolution_index = int(round(float(value)))
            resolution = self.index_to_resolution.get(resolution_index)
            if resolution is not None:
                state.adapter_values["resolution"] = resolution.value
            return True
        return False

    def resolve_resolution(
        self,
        resolution: VL2Resolution | str | int | None,
    ) -> Optional[VL2Resolution]:
        if isinstance(resolution, VL2Resolution):
            return resolution
        if isinstance(resolution, int):
            return self.index_to_resolution.get(resolution)
        if isinstance(resolution, str):
            if resolution in VL2_RESOLUTION_ALIASES:
                return VL2_RESOLUTION_ALIASES[resolution]
            try:
                return VL2Resolution(resolution)
            except ValueError:
                return None
        return None
