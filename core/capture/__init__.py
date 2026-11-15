"""Local capture types and Windows Graphics Capture sources."""

from __future__ import annotations

import importlib
from typing import Any

from core.capture.types import CapturedFrame, NormalizedCrop, WindowTarget

__all__ = [
    "CapturedFrame",
    "NormalizedCrop",
    "VRChatWindowFrameSource",
    "WindowTarget",
    "find_process_window",
]


def __getattr__(name: str) -> Any:
    if name not in {"VRChatWindowFrameSource", "find_process_window"}:
        raise AttributeError(name)
    module = importlib.import_module("core.capture.window")
    value = getattr(module, name)
    globals()[name] = value
    return value
