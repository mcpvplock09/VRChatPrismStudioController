from __future__ import annotations

from typing import Any, Dict, List, Mapping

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


class IntegralAdapter(CameraAdapter):
    camera_type = ClientCameraType.INTEGRAL
    zoom_address = "/avatar/parameters/Integral_Zoom"
    aperture_address = "/avatar/parameters/Integral_Aperture"
    focus_address = "/avatar/parameters/Integral_Focus"
    exposure_address = "/avatar/parameters/Integral_Exposure"
    FOCUS_MODE_PATH = "/avatar/parameters/Integral_FocusMode"

    def settings_schema(self) -> CameraSettingsSchema:
        return CameraSettingsSchema(
            "camera.adapter.integral",
            (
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

    def normalize_settings(self, raw: Mapping[str, Any]) -> Dict[str, Any]:
        values = super().normalize_settings(raw)
        if values.get("focus_mode") not in (
            FocusMode.POINT_AF.value,
            FocusMode.MANUAL_FOCUS.value,
        ):
            values["focus_mode"] = FocusMode.POINT_AF.value
        return values

    def write_setting(
        self,
        key: str,
        value: Any,
        state: PrismCameraState,
        calibration: LensCalibrationConfig,
    ) -> bool:
        if key == "focus_mode" and value not in (
            FocusMode.POINT_AF,
            FocusMode.MANUAL_FOCUS,
            FocusMode.POINT_AF.value,
            FocusMode.MANUAL_FOCUS.value,
        ):
            return False
        return super().write_setting(key, value, state, calibration)

    def extra_property_messages(
        self,
        state: PrismCameraState,
        calibration: LensCalibrationConfig,
    ) -> List[OscMessage]:
        return [
            (
                self.FOCUS_MODE_PATH,
                (1 if state.focus_mode == FocusMode.MANUAL_FOCUS else 0,),
            )
        ]

    def handle_extra_incoming(
        self,
        address: str,
        value: Any,
        state: PrismCameraState,
        calibration: LensCalibrationConfig,
    ) -> bool:
        if address != self.FOCUS_MODE_PATH:
            return False
        mode_index = int(round(float(value)))
        if mode_index == 1:
            state.focus_mode = FocusMode.MANUAL_FOCUS
        elif state.focus_mode != FocusMode.MANUAL_FOCUS:
            state.focus_mode = FocusMode.POINT_AF
        return True
