"""Camera-specific OSC adapters and declarative settings contracts."""

from __future__ import annotations

import importlib
from typing import Any

from core.camera.adapters.base import (
    CameraAdapter,
    CameraSettingSpec,
    CameraSettingsSchema,
    SettingCondition,
    SettingKind,
    SettingOption,
)

__all__ = [
    "CameraAdapter",
    "CameraSettingSpec",
    "CameraSettingsSchema",
    "FlexFishEyeAdapter",
    "IntegralAdapter",
    "SettingCondition",
    "SettingKind",
    "SettingOption",
    "VL2Resolution",
    "VRCLensAdapter",
    "VRChatNativeAdapter",
    "VirtualLens2Adapter",
]

_LAZY_EXPORTS = {
    "FlexFishEyeAdapter": (
        "core.camera.adapters.flex_fisheye",
        "FlexFishEyeAdapter",
    ),
    "IntegralAdapter": (
        "core.camera.adapters.integral",
        "IntegralAdapter",
    ),
    "VL2Resolution": (
        "core.camera.adapters.virtual_lens2",
        "VL2Resolution",
    ),
    "VirtualLens2Adapter": (
        "core.camera.adapters.virtual_lens2",
        "VirtualLens2Adapter",
    ),
    "VRCLensAdapter": (
        "core.camera.adapters.vrclens",
        "VRCLensAdapter",
    ),
    "VRChatNativeAdapter": (
        "core.camera.adapters.vrchat_native",
        "VRChatNativeAdapter",
    ),
}


def __getattr__(name: str) -> Any:
    target = _LAZY_EXPORTS.get(name)
    if target is None:
        raise AttributeError(name)
    module_name, value_name = target
    value = getattr(importlib.import_module(module_name), value_name)
    globals()[name] = value
    return value
