from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Dict, Optional

# ============================================================================
# 2. 原生輕量級 OSC 封包編解碼器與雙向控制器 (VRCPrismStudio OSC Protocol)
# ============================================================================

class ClientCameraType(str, Enum):
    VRCLENS = "vrclens"
    VIRTUALLENS2 = "virtual_lens2"
    INTEGRAL = "integral"
    FLEXFISHEYE = "flex_fisheye"
    VRCHAT_NATIVE = "vrchat_native"

    @property
    def display_name(self) -> str:
        return {
            self.VRCLENS: "VRCLens",
            self.VIRTUALLENS2: "VirtualLens2",
            self.INTEGRAL: "Integral",
            self.FLEXFISHEYE: "FlexFishEye",
            self.VRCHAT_NATIVE: "VRChat Native",
        }[self]


class FocusMode(str, Enum):
    POINT_AF = "point_af"
    FACE_DETECTION = "face_detection"
    SELFIE_AF = "selfie_af"
    MANUAL_FOCUS = "manual_focus"

    @property
    def display_name(self) -> str:
        return {
            self.POINT_AF: "Point AF",
            self.FACE_DETECTION: "Face Detection",
            self.SELFIE_AF: "Selfie AF",
            self.MANUAL_FOCUS: "Manual Focus",
        }[self]

    @property
    def translation_key(self) -> str:
        return {
            self.POINT_AF: "camera.focus.point_af",
            self.FACE_DETECTION: "camera.focus.face_detection",
            self.SELFIE_AF: "camera.focus.selfie_af",
            self.MANUAL_FOCUS: "camera.focus.manual",
        }[self]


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


class TransmitMode(str, Enum):
    VALUE_CHANGED = "ValueChanged"
    EVERY_FRAME = "EveryFrame"
    VALUE_CHANGED_WITH_EVERY_SECOND = "ValueChangedWithEverySecond"


CLIENT_CAMERA_TYPE_ALIASES: Dict[str, ClientCameraType] = {
    "vrclens": ClientCameraType.VRCLENS,
    "VRCLens": ClientCameraType.VRCLENS,
    "virtual_lens2": ClientCameraType.VIRTUALLENS2,
    "VirtualLens2": ClientCameraType.VIRTUALLENS2,
    "integral": ClientCameraType.INTEGRAL,
    "Integral": ClientCameraType.INTEGRAL,
    "flex_fisheye": ClientCameraType.FLEXFISHEYE,
    "FlexFishEye": ClientCameraType.FLEXFISHEYE,
    "vrchat_native": ClientCameraType.VRCHAT_NATIVE,
    "VRChatNative": ClientCameraType.VRCHAT_NATIVE,
}


FOCUS_MODE_ALIASES: Dict[str, FocusMode] = {
    "point_af": FocusMode.POINT_AF,
    "Point AF": FocusMode.POINT_AF,
    "face_detection": FocusMode.FACE_DETECTION,
    "Face Detection": FocusMode.FACE_DETECTION,
    "selfie_af": FocusMode.SELFIE_AF,
    "Selfie AF": FocusMode.SELFIE_AF,
    "manual_focus": FocusMode.MANUAL_FOCUS,
    "Manual Focus": FocusMode.MANUAL_FOCUS,
}


VL2_RESOLUTION_ALIASES: Dict[str, VL2Resolution] = {
    "1080p": VL2Resolution.FHD_1080P,
    "FHD (1080p, 1920x1080)": VL2Resolution.FHD_1080P,
    "1440p": VL2Resolution.QHD_1440P,
    "QHD (1440p, 2560x1440)": VL2Resolution.QHD_1440P,
    "4k": VL2Resolution.UHD_4K_2160P,
    "4K (2160p, 3840x2160)": VL2Resolution.UHD_4K_2160P,
    "8k": VL2Resolution.UHD_8K_4320P,
    "8K (4320p, 7680x4320)": VL2Resolution.UHD_8K_4320P,
}

@dataclass
class PrismCameraState:
    zoom_radial: float = 0.38
    aperture_radial: float = 0.62
    focus_mode: FocusMode = FocusMode.POINT_AF
    vl2_resolution: VL2Resolution = VL2Resolution.FHD_1080P
    focus_radial: float = 0.25
    exposure_radial: float = 0.50
    focus_x: float = 0.0
    focus_y: float = 0.0
    focus_box_active: bool = False
    incognito: bool = False

    pos_x: float = 0.0
    pos_y: float = 1.5
    pos_z: float = 2.0
    pitch_deg: float = 0.0
    yaw_deg: float = 180.0
    roll_deg: float = 0.0
    point_forward_distance: float = 50.0

    camera_root_pos_active: float = 1.0
    camera_root_rot_active: float = 1.0
    anchor_bone: str = "world"
    lookat_active: float = 0.0
    lookat_offset_x: float = 0.0
    lookat_offset_y: float = 0.0
    lookat_offset_z: float = 0.0


@dataclass
class HotkeyControlConfig:
    """WASD 移動、RF 高度、QE 翻滾、滑鼠滾輪焦距、右鍵 FPS 視角運鏡與全域靈敏度設定。"""
    sensitivity: float = 1.0
    min_sensitivity: float = 0.05
    max_sensitivity: float = 3.00
    wheel_sensitivity_step: float = 0.05
    move_speed_mps: float = 2.5
    sprint_multiplier: float = 3.0
    roll_speed_dps: float = 45.0
    wheel_zoom_step_radial: float = 0.04
    look_speed_dps: float = 60.0
    mouse_sensitivity: float = 0.22


@dataclass(frozen=True)
class CameraSettings:
    pos_x: Optional[float] = None
    pos_y: Optional[float] = None
    pos_z: Optional[float] = None
    pitch_deg: Optional[float] = None
    yaw_deg: Optional[float] = None
    roll_deg: Optional[float] = None
    zoom_radial: Optional[float] = None
    aperture_radial: Optional[float] = None
    exposure_radial: Optional[float] = None
    focus_radial: Optional[float] = None
    focus_x: Optional[float] = None
    focus_y: Optional[float] = None
    focus_box_active: Optional[bool] = None
    focus_mode: Optional[FocusMode] = None
    vl2_resolution: Optional[VL2Resolution] = None
