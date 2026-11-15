from __future__ import annotations

from core.camera.adapters.base import CameraAdapter
from core.camera.types import ClientCameraType


class FlexFishEyeAdapter(CameraAdapter):
    camera_type = ClientCameraType.FLEXFISHEYE
    zoom_address = "/avatar/parameters/FishEye_SensorSize"
    aperture_address = "/avatar/parameters/FishEye_Aperture"
    focus_address = "/avatar/parameters/FishEye_FocusLength"
    exposure_address = None
