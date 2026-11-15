from __future__ import annotations

from core.camera.adapters.base import CameraAdapter
from core.camera.registry import CAMERA_ADAPTERS, get_camera_adapter
from core.camera.types import ClientCameraType

CameraProfile = CameraAdapter
CAMERA_PROFILES = CAMERA_ADAPTERS


def get_camera_profile(camera_type: ClientCameraType) -> CameraProfile:
    return get_camera_adapter(camera_type)
