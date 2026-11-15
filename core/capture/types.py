from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Sequence, Tuple

import numpy as np

from core.math_utils import clamp01


DEFAULT_INTEGRAL_CROP = (0.655, 0.015, 0.985, 0.325)


@dataclass(frozen=True)
class NormalizedCrop:
    left: float
    top: float
    right: float
    bottom: float

    @classmethod
    def from_values(
        cls,
        value: Any,
        default: Sequence[float] = DEFAULT_INTEGRAL_CROP,
    ) -> "NormalizedCrop":
        values = value if isinstance(value, (list, tuple)) else default
        if len(values) != 4:
            values = default
        try:
            numbers = [clamp01(float(item)) for item in values]
        except (TypeError, ValueError):
            numbers = [clamp01(float(item)) for item in default]
        left, top, right, bottom = numbers
        if right <= left:
            left, right = min(left, right), max(left, right)
            if right - left < 0.02:
                right = clamp01(left + 0.02)
                left = clamp01(right - 0.02)
        if bottom <= top:
            top, bottom = min(top, bottom), max(top, bottom)
            if bottom - top < 0.02:
                bottom = clamp01(top + 0.02)
                top = clamp01(bottom - 0.02)
        return cls(left, top, right, bottom)

    def pixel_rect(self, width: int, height: int) -> Tuple[int, int, int, int]:
        safe_w = max(1, int(width))
        safe_h = max(1, int(height))
        x0 = min(safe_w - 1, int(round(self.left * safe_w)))
        y0 = min(safe_h - 1, int(round(self.top * safe_h)))
        x1 = max(x0 + 1, min(safe_w, int(round(self.right * safe_w))))
        y1 = max(y0 + 1, min(safe_h, int(round(self.bottom * safe_h))))
        return x0, y0, x1, y1

    def as_tuple(self) -> Tuple[float, float, float, float]:
        return (self.left, self.top, self.right, self.bottom)


@dataclass(frozen=True)
class CapturedFrame:
    sequence: int
    rgb: np.ndarray
    captured_at: float
    source_size: Tuple[int, int]


@dataclass(frozen=True)
class WindowTarget:
    hwnd: int
    pid: int
    title: str
    class_name: str
    process_name: str

    @property
    def display_name(self) -> str:
        return self.title or self.process_name or f"HWND {self.hwnd}"
