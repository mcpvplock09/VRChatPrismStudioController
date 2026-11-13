from __future__ import annotations

from dataclasses import dataclass

from core.camera.types import ClientCameraType


@dataclass(frozen=True)
class CameraProfile:
    camera_type: ClientCameraType
    display_name: str
    zoom_address: str
    aperture_address: str
    focus_address: str
    exposure_address: str
    physical_units: bool = False
    supports_exposure: bool = True
    supports_focus_mode: bool = False
    supports_resolution: bool = False


CAMERA_PROFILES: dict[ClientCameraType, CameraProfile] = {
    ClientCameraType.VRCLENS: CameraProfile(
        ClientCameraType.VRCLENS,
        "VRCLens",
        "/avatar/parameters/VRCLZoomRadial",
        "/avatar/parameters/VRCLApertureRadial",
        "/avatar/parameters/VRCLFocusRadial",
        "/avatar/parameters/VRCLExposureRadial",
    ),
    ClientCameraType.VIRTUALLENS2: CameraProfile(
        ClientCameraType.VIRTUALLENS2,
        "VirtualLens2",
        "/avatar/parameters/VirtualLens2_Zoom",
        "/avatar/parameters/VirtualLens2_Aperture",
        "/avatar/parameters/VirtualLens2_Distance",
        "/avatar/parameters/VirtualLens2_Exposure",
        supports_focus_mode=True,
        supports_resolution=True,
    ),
    ClientCameraType.INTEGRAL: CameraProfile(
        ClientCameraType.INTEGRAL,
        "Integral",
        "/avatar/parameters/Integral_Zoom",
        "/avatar/parameters/Integral_Aperture",
        "/avatar/parameters/Integral_Focus",
        "/avatar/parameters/Integral_Exposure",
        supports_focus_mode=True,
    ),
    ClientCameraType.FLEXFISHEYE: CameraProfile(
        ClientCameraType.FLEXFISHEYE,
        "FlexFishEye",
        "/avatar/parameters/FishEye_SensorSize",
        "/avatar/parameters/FishEye_Aperture",
        "/avatar/parameters/FishEye_FocusLength",
        "/none",
        supports_exposure=False,
    ),
    ClientCameraType.VRCHAT_NATIVE: CameraProfile(
        ClientCameraType.VRCHAT_NATIVE,
        "VRChat Native",
        "/usercamera/Zoom",
        "/usercamera/Aperture",
        "/usercamera/FocalDistance",
        "/usercamera/Exposure",
        physical_units=True,
    ),
}


def get_camera_profile(camera_type: ClientCameraType) -> CameraProfile:
    return CAMERA_PROFILES[camera_type]
