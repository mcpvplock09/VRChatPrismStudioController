from __future__ import annotations

from dataclasses import dataclass, field
import math
from typing import List, Optional, Tuple

def clamp(value: float, low: float, high: float) -> float:
    return max(float(low), min(float(high), float(value)))


def clamp01(value: float) -> float:
    return clamp(value, 0.0, 1.0)


def wrap_angle_180(angle_deg: float) -> float:
    a = (float(angle_deg) + 180.0) % 360.0 - 180.0
    return 180.0 if a == -180.0 and angle_deg > 0 else a


def lerp(min_val: float, max_val: float, t: float) -> float:
    t_clamped = clamp01(t)
    return float(min_val) + (float(max_val) - float(min_val)) * t_clamped


def inverse_lerp(min_val: float, max_val: float, value: float) -> float:
    span = float(max_val) - float(min_val)
    if abs(span) < 1e-9:
        return 0.0
    return clamp01((float(value) - float(min_val)) / span)


def log_lerp(min_val: float, max_val: float, t: float) -> float:
    """
    對數(指數)插值：對應 VRChat 遊戲內鏡頭 (VirtualLens2 / VRCLens) 的真實光學曲線
    `f(t) = min_val * exp(t * ln(max_val / min_val)) = min_val * (max_val / min_val) ** t`。
    """
    t_clamped = clamp01(t)
    lo = float(min_val)
    hi = float(max_val)
    if lo <= 1e-6 or hi <= 1e-6 or abs(hi - lo) < 1e-9:
        return lerp(lo, hi, t_clamped)
    return lo * math.exp(t_clamped * math.log(hi / lo))


def inverse_log_lerp(min_val: float, max_val: float, value: float) -> float:
    """反向對數(指數)插值：`t = ln(value / min_val) / ln(max_val / min_val)`。"""
    lo = float(min_val)
    hi = float(max_val)
    val = float(value)
    if lo <= 1e-6 or hi <= 1e-6 or val <= 1e-6 or abs(hi - lo) < 1e-9:
        return inverse_lerp(lo, hi, val)
    denom = math.log(hi / lo)
    if abs(denom) < 1e-9:
        return 0.0
    return clamp01(math.log(val / lo) / denom)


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


def euler_unity_basis_vectors(
    pitch_deg: float,
    yaw_deg: float,
    roll_deg: float,
) -> Tuple[Tuple[float, float, float], Tuple[float, float, float], Tuple[float, float, float]]:
    rx = math.radians(float(pitch_deg))
    ry = math.radians(float(yaw_deg))
    rz = math.radians(float(roll_deg))

    cx, sx = math.cos(rx), math.sin(rx)
    cy, sy = math.cos(ry), math.sin(ry)
    cz, sz = math.cos(rz), math.sin(rz)

    right_x = cy * cz + sy * sx * sz
    right_y = cx * sz
    right_z = -sy * cz + cy * sx * sz

    up_x = -cy * sz + sy * sx * cz
    up_y = cx * cz
    up_z = sy * sz + cy * sx * cz

    fwd_x = sy * cx
    fwd_y = -sx
    fwd_z = cy * cx

    return (right_x, right_y, right_z), (up_x, up_y, up_z), (fwd_x, fwd_y, fwd_z)


def euler_unity_to_vectors(
    pitch_deg: float,
    yaw_deg: float,
    roll_deg: float,
    forward_distance: float = 50.0,
) -> Tuple[Tuple[float, float, float], Tuple[float, float, float]]:
    _, point_up, (fx, fy, fz) = euler_unity_basis_vectors(pitch_deg, yaw_deg, roll_deg)
    point_forward = (
        fx * forward_distance,
        fy * forward_distance,
        fz * forward_distance,
    )
    return point_forward, point_up


def vectors_to_euler_unity(
    point_forward: Tuple[float, float, float],
    point_up: Tuple[float, float, float] = (0.0, 1.0, 0.0),
    fallback_yaw_deg: Optional[float] = None,
) -> Tuple[float, float, float]:
    fx, fy, fz = point_forward
    f_norm = math.sqrt(fx * fx + fy * fy + fz * fz)
    if f_norm < 1e-8:
        return (0.0, 0.0, 0.0)
    fx, fy, fz = fx / f_norm, fy / f_norm, fz / f_norm

    pitch = math.degrees(math.asin(max(-1.0, min(1.0, -fy))))
    yaw = math.degrees(math.atan2(fx, fz))

    ux, uy, uz = point_up
    u_norm = math.sqrt(ux * ux + uy * uy + uz * uz)
    if u_norm < 1e-8:
        return (pitch, yaw, 0.0)
    ux, uy, uz = ux / u_norm, uy / u_norm, uz / u_norm

    ry = math.radians(yaw)
    rx = math.radians(pitch)
    cy, sy = math.cos(ry), math.sin(ry)
    cx = math.cos(rx)
    if abs(cx) < 1e-6:
        if fallback_yaw_deg is None:
            roll = 0.0
        else:
            # At a vertical pole, forward cannot distinguish yaw from roll.
            # Keep yaw continuous, then recover roll from the normalized up vector.
            yaw = wrap_angle_180(float(fallback_yaw_deg))
            if pitch >= 0.0:
                roll = yaw - math.degrees(math.atan2(ux, uz))
            else:
                roll = math.degrees(math.atan2(-ux, -uz)) - yaw
            roll = wrap_angle_180(roll)
    else:
        sin_rz = -cy * ux + sy * uz
        cos_rz = uy / cx
        roll = math.degrees(math.atan2(sin_rz, cos_rz))
    return (pitch, yaw, roll)
