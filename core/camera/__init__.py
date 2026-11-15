"""Camera state, calibration, OSC transport, and profiles."""

from core.camera.adapters.base import (
    CameraAdapter,
    CameraSettingSpec,
    CameraSettingsSchema,
    SettingKind,
    SettingOption,
)
from core.camera.controller import CameraController, VRCPrismOSCController
from core.camera.registry import CAMERA_ADAPTERS, get_camera_adapter
from core.camera.types import ClientCameraType, FocusMode, PrismCameraState

__all__ = [
    "CAMERA_ADAPTERS",
    "CameraAdapter",
    "CameraSettingSpec",
    "CameraSettingsSchema",
    "CameraController",
    "ClientCameraType",
    "FocusMode",
    "PrismCameraState",
    "SettingKind",
    "SettingOption",
    "VRCPrismOSCController",
    "get_camera_adapter",
]
