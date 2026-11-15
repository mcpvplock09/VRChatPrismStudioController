from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Optional, Tuple

from core.math_utils import clamp01

class GuideLineType(str, Enum):
    NONE = "off"
    RULE_OF_THIRDS = "thirds"
    GOLDEN_RATIO = "golden_ratio"
    DIAGONALS = "diagonals"
    CROSSHAIR = "crosshair"
    ALL = "all"

    @property
    def translation_key(self) -> str:
        return f"preview.guide.{self.value}"


@dataclass
class OverlaySettings:
    show_histogram: bool = True
    guide_type: GuideLineType = GuideLineType.RULE_OF_THIRDS
    show_safe_area: bool = False
    show_crosshair: bool = False
    show_hud_info: bool = True
    dual_view_0_and_90: bool = True
    guide_opacity: float = 0.65


@dataclass
class ViewportSubRects:
    rect_0: Tuple[int, int, int, int] = (0, 0, 0, 0)
    rect_90: Tuple[int, int, int, int] = (0, 0, 0, 0)
    dual_mode: bool = True
    main_rect: Tuple[int, int, int, int] = (0, 0, 0, 0)
    pip_rect: Tuple[int, int, int, int] = (0, 0, 0, 0)
    integral_mode: bool = False
    main_is_viewfinder: bool = True
    pip_visible: bool = True
    main_valid: bool = True

    def map_click_to_uv(self, click_x: int, click_y: int) -> Optional[Tuple[float, float]]:
        x0, y0, w0, h0 = self.rect_0
        if w0 > 0 and h0 > 0 and x0 <= click_x <= x0 + w0 and y0 <= click_y <= y0 + h0:
            u = clamp01((click_x - x0) / float(w0))
            v = clamp01((click_y - y0) / float(h0))
            return (u, v)

        if self.dual_mode:
            x90, y90, w90, h90 = self.rect_90
            if w90 > 0 and h90 > 0 and x90 <= click_x <= x90 + w90 and y90 <= click_y <= y90 + h90:
                u90 = clamp01((click_x - x90) / float(w90))
                v90 = clamp01((click_y - y90) / float(h90))
                u = clamp01(1.0 - v90)
                v = clamp01(u90)
                return (u, v)

        return None

    @staticmethod
    def _contains(
        rect: Tuple[int, int, int, int],
        click_x: int,
        click_y: int,
    ) -> bool:
        x, y, width, height = rect
        return (
            width > 0
            and height > 0
            and x <= click_x <= x + width
            and y <= click_y <= y + height
        )

    def pip_contains(self, click_x: int, click_y: int) -> bool:
        return (
            self.integral_mode
            and self.pip_visible
            and self._contains(self.pip_rect, click_x, click_y)
        )

    def map_main_click_to_uv(
        self,
        click_x: int,
        click_y: int,
    ) -> Optional[Tuple[float, float]]:
        if (
            not self.integral_mode
            or not self.main_is_viewfinder
            or not self.main_valid
            or not self._contains(self.main_rect, click_x, click_y)
        ):
            return None
        x, y, width, height = self.main_rect
        return (
            clamp01((click_x - x) / float(width)),
            clamp01((click_y - y) / float(height)),
        )


LAST_VIEWPORT_RECTS = ViewportSubRects()
