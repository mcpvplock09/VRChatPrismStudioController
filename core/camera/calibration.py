from __future__ import annotations

from dataclasses import dataclass

from core.math_utils import clamp01, inverse_log_lerp, inverse_lerp, lerp, log_lerp

@dataclass
class LensCalibrationConfig:
    """
    用戶自訂的鏡頭焦距 (mm)、光圈 (f-stop)、對焦距離 (m) 與曝光補償 (EV) 設定：
      - 焦距：對數(指數)插值 (`f = min_focal_mm * exp(x * ln(max_focal_mm / min_focal_mm))`)，完全對齊遊戲內實測數值
      - 光圈：對數(指數)插值 (UI 滑條 `s = 0.0` 對應 `min_aperture_f`、`s = 1.0` 對應 `max_aperture_f`；遊戲 OSC `aperture_radial = 1.0 - s`)
      - 曝光 (Exposure EV)：以 `50% (0.5)` 為基準 `0.0 EV`、`0% (0.0)` 為 `-3.0 EV`、`100% (1.0)` 為 `+3.0 EV`。
    """
    min_focal_mm: float = 12.0
    max_focal_mm: float = 300.0
    min_aperture_f: float = 1.2
    max_aperture_f: float = 22.0
    min_focus_m: float = 0.0
    max_focus_m: float = 10.0
    min_exposure_ev: float = -3.0
    max_exposure_ev: float = 3.0

    def radial_to_focal_mm(self, zoom_radial: float) -> float:
        return log_lerp(self.min_focal_mm, self.max_focal_mm, zoom_radial)

    def focal_mm_to_radial(self, focal_mm: float) -> float:
        return inverse_log_lerp(self.min_focal_mm, self.max_focal_mm, focal_mm)

    def radial_to_aperture_f(self, aperture_radial: float) -> float:
        return log_lerp(self.min_aperture_f, self.max_aperture_f, 1.0 - clamp01(aperture_radial))

    def aperture_f_to_radial(self, aperture_f: float) -> float:
        return 1.0 - inverse_log_lerp(self.min_aperture_f, self.max_aperture_f, aperture_f)

    def slider_to_aperture_f(self, slider_pos: float) -> float:
        """UI 光圈滑條 (0.0 靠前 -> 最小 f 值 min_aperture_f；1.0 靠後 -> 最大 f 值 max_aperture_f)。"""
        return log_lerp(self.min_aperture_f, self.max_aperture_f, slider_pos)

    def aperture_f_to_slider(self, aperture_f: float) -> float:
        """根據光圈 f 值計算 UI 光圈滑條位置 (0.0 靠前 -> min_aperture_f；1.0 靠後 -> max_aperture_f)。"""
        return inverse_log_lerp(self.min_aperture_f, self.max_aperture_f, aperture_f)

    def radial_to_focus_m(self, focus_radial: float) -> float:
        return lerp(self.min_focus_m, self.max_focus_m, focus_radial)

    def focus_m_to_radial(self, focus_m: float) -> float:
        return inverse_lerp(self.min_focus_m, self.max_focus_m, focus_m)

    def radial_to_exposure_ev(self, exposure_radial: float) -> float:
        return lerp(self.min_exposure_ev, self.max_exposure_ev, exposure_radial)

    def exposure_ev_to_radial(self, exposure_ev: float) -> float:
        return inverse_lerp(self.min_exposure_ev, self.max_exposure_ev, exposure_ev)
