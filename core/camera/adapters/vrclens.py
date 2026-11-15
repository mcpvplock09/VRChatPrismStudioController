from __future__ import annotations

from core.camera.adapters.base import CameraAdapter
from core.camera.types import ClientCameraType


class VRCLensAdapter(CameraAdapter):
    camera_type = ClientCameraType.VRCLENS
    zoom_address = "/avatar/parameters/VRCLZoomRadial"
    aperture_address = "/avatar/parameters/VRCLApertureRadial"
    focus_address = "/avatar/parameters/VRCLFocusRadial"
    exposure_address = "/avatar/parameters/VRCLExposureRadial"
