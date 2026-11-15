from __future__ import annotations

from typing import Callable, Dict, Optional, Tuple
import numpy as np
from PIL import Image

from core.camera.types import FocusMode
from core.math_utils import clamp, clamp01, wrap_angle_180
from core.preview.types import (
    LAST_VIEWPORT_RECTS,
    GuideLineType,
    OverlaySettings,
    ViewportSubRects,
)
from ui.text_renderer import draw_utf8_text
from ui.theme import OBSThemePalette, OBS_YAMI_DARK_PALETTE


def _coerce_focus_mode(value: FocusMode | str | None) -> Optional[FocusMode]:
    if isinstance(value, FocusMode):
        return value
    if not isinstance(value, str):
        return None
    for mode in FocusMode:
        if value in (mode.value, mode.display_name):
            return mode
    return None


def _draw_focus_reticle_box(
    view_rgb: np.ndarray,
    u: float,
    v: float,
) -> None:
    h, w, _ = view_rgb.shape
    if h < 20 or w < 20:
        return
    cx = int(round(clamp01(u) * (w - 1)))
    cy = int(round(clamp01(v) * (h - 1)))
    half = max(10, min(w, h) // 14)
    corner = max(4, half // 2)

    x0 = max(1, cx - half)
    x1 = min(w - 2, cx + half)
    y0 = max(1, cy - half)
    y1 = min(h - 2, cy + half)

    shadow = (15, 25, 15)
    fg = (40, 255, 120)

    view_rgb[y0 - 1:y0 + 1, x0:x1 + 1] = shadow
    view_rgb[y1:y1 + 2, x0:x1 + 1] = shadow
    view_rgb[y0:y1 + 1, x0 - 1:x0 + 1] = shadow
    view_rgb[y0:y1 + 1, x1:x1 + 2] = shadow

    for dy in (0, 1):
        if y0 + dy < h:
            view_rgb[y0 + dy, x0:min(x1, x0 + corner)] = fg
            view_rgb[y0 + dy, max(x0, x1 - corner):x1 + 1] = fg
        if y1 - dy >= 0:
            view_rgb[y1 - dy, x0:min(x1, x0 + corner)] = fg
            view_rgb[y1 - dy, max(x0, x1 - corner):x1 + 1] = fg

    for dx in (0, 1):
        if x0 + dx < w:
            view_rgb[y0:min(y1, y0 + corner), x0 + dx] = fg
            view_rgb[max(y0, y1 - corner):y1 + 1, x0 + dx] = fg
        if x1 - dx >= 0:
            view_rgb[y0:min(y1, y0 + corner), x1 - dx] = fg
            view_rgb[max(y0, y1 - corner):y1 + 1, x1 - dx] = fg

    c_arm = max(2, half // 5)
    view_rgb[cy, max(0, cx - c_arm):min(w, cx + c_arm + 1)] = fg
    view_rgb[max(0, cy - c_arm):min(h, cy + c_arm + 1), cx] = fg


_HEADER_STRIP_CACHE: Dict[Tuple[int, int, int, Tuple[int, int, int]], np.ndarray] = {}
_OSD_STRIP_CACHE: Dict[Tuple[int, int, str, str, Tuple[int, int, int], Tuple[int, int, int], Tuple[int, int, int]], np.ndarray] = {}


def _fast_resize_rgb(img_rgb: np.ndarray, new_w: int, new_h: int) -> np.ndarray:
    return np.array(
        Image.fromarray(img_rgb).resize((new_w, new_h), Image.Resampling.BILINEAR),
        dtype=np.uint8,
        copy=True,
    )


def _fast_rotate_90_ccw(img_rgb: np.ndarray) -> np.ndarray:
    rotated = Image.fromarray(img_rgb).transpose(Image.Transpose.ROTATE_90)
    return np.array(rotated, dtype=np.uint8, copy=True)


def _draw_guides_on_view(
    view_rgb: np.ndarray,
    settings: OverlaySettings,
    draw_histogram: bool = False,
    focus_uv: Optional[Tuple[float, float]] = None,
    in_place: bool = False,
) -> np.ndarray:
    out = view_rgb if in_place else view_rgb.copy()
    h, w, _ = out.shape
    if h < 16 or w < 16:
        return out
    alpha = clamp01(settings.guide_opacity)
    w_new = int(round(alpha * 256.0))
    w_old = 256 - w_new

    def _blend_line_hv(y_pos: Optional[int] = None, x_pos: Optional[int] = None, color: Tuple[int, int, int] = (235, 235, 235)) -> None:
        c_u16 = np.array(color, dtype=np.uint16)
        if y_pos is not None and 0 <= y_pos < h:
            out[y_pos, :] = ((out[y_pos, :].astype(np.uint16) * w_old + c_u16 * w_new) >> 8).astype(np.uint8)
        if x_pos is not None and 0 <= x_pos < w:
            out[:, x_pos] = ((out[:, x_pos].astype(np.uint16) * w_old + c_u16 * w_new) >> 8).astype(np.uint8)

    if settings.guide_type in (GuideLineType.RULE_OF_THIRDS, GuideLineType.ALL):
        for frac in (1.0 / 3.0, 2.0 / 3.0):
            _blend_line_hv(y_pos=int(h * frac), color=(240, 240, 240))
            _blend_line_hv(x_pos=int(w * frac), color=(240, 240, 240))

    if settings.guide_type in (GuideLineType.GOLDEN_RATIO, GuideLineType.ALL):
        for frac in (0.381966, 0.618034):
            _blend_line_hv(y_pos=int(h * frac), color=(255, 215, 90))
            _blend_line_hv(x_pos=int(w * frac), color=(255, 215, 90))

    if settings.guide_type in (GuideLineType.DIAGONALS, GuideLineType.ALL):
        xs = np.arange(w)
        ys1 = np.clip((xs * h) // max(1, w), 0, h - 1)
        ys2 = np.clip(h - 1 - ys1, 0, h - 1)
        c_diag = np.array([120, 220, 255], dtype=np.uint16)
        out[ys1, xs] = ((out[ys1, xs].astype(np.uint16) * w_old + c_diag * w_new) >> 8).astype(np.uint8)
        out[ys2, xs] = ((out[ys2, xs].astype(np.uint16) * w_old + c_diag * w_new) >> 8).astype(np.uint8)

    if settings.show_crosshair or settings.guide_type in (GuideLineType.CROSSHAIR, GuideLineType.ALL):
        cx, cy = w // 2, h // 2
        arm = max(6, min(w, h) // 24)
        c_cross = np.array([80, 255, 140], dtype=np.uint16)
        x0, x1 = max(0, cx - arm), min(w, cx + arm + 1)
        y0, y1 = max(0, cy - arm), min(h, cy + arm + 1)
        out[cy, x0:x1] = ((out[cy, x0:x1].astype(np.uint16) * w_old + c_cross * w_new) >> 8).astype(np.uint8)
        out[y0:y1, cx] = ((out[y0:y1, cx].astype(np.uint16) * w_old + c_cross * w_new) >> 8).astype(np.uint8)

    if settings.show_safe_area:
        mx, my = int(w * 0.05), int(h * 0.05)
        c_safe = np.array([255, 140, 100], dtype=np.uint16)
        out[my, mx:w - mx] = ((out[my, mx:w - mx].astype(np.uint16) * w_old + c_safe * w_new) >> 8).astype(np.uint8)
        out[h - 1 - my, mx:w - mx] = ((out[h - 1 - my, mx:w - mx].astype(np.uint16) * w_old + c_safe * w_new) >> 8).astype(np.uint8)
        out[my:h - my, mx] = ((out[my:h - my, mx].astype(np.uint16) * w_old + c_safe * w_new) >> 8).astype(np.uint8)
        out[my:h - my, w - 1 - mx] = ((out[my:h - my, w - 1 - mx].astype(np.uint16) * w_old + c_safe * w_new) >> 8).astype(np.uint8)

    if focus_uv is not None:
        _draw_focus_reticle_box(out, focus_uv[0], focus_uv[1])

    if draw_histogram and settings.show_histogram and w >= 80 and h >= 60:
        hist_w = min(200, max(48, w // 3))
        hist_h = min(88, max(32, h // 4))
        pad = max(4, min(10, w // 40))
        x_start = max(0, w - hist_w - pad)
        y_start = pad
        roi = out[y_start:y_start + hist_h, x_start:x_start + hist_w]
        roi[:] = ((roi.astype(np.uint16) >> 2) + 18).astype(np.uint8)

        sample = view_rgb[::4, ::4]
        r_s = sample[:, :, 0]
        g_s = sample[:, :, 1]
        b_s = sample[:, :, 2]
        luma = ((77 * r_s.astype(np.uint16) + 150 * g_s.astype(np.uint16) + 29 * b_s.astype(np.uint16)) >> 8).astype(np.uint8)

        bins = max(8, hist_w - 4)
        bin_idx = (np.arange(256) * bins) // 256
        inner_h = hist_h - 4
        row_grid = np.arange(inner_h, dtype=np.int32)[:, None]
        canvas_roi = roi[2:2 + inner_h, 2:2 + bins]

        for ch_data, ch_color in (
            (luma, (220, 220, 220)),
            (r_s, (255, 85, 85)),
            (g_s, (85, 245, 115)),
            (b_s, (95, 165, 255)),
        ):
            raw_counts = np.bincount(ch_data.ravel(), minlength=256)
            counts = np.bincount(bin_idx, weights=raw_counts, minlength=bins)
            max_c = float(counts.max()) if counts.size > 0 else 1.0
            if max_c < 1.0:
                max_c = 1.0
            norm_h = np.clip((counts / max_c) * (inner_h - 2), 0, inner_h).astype(np.int32)
            mask = row_grid >= (inner_h - norm_h[None, :])
            c_arr = np.array(ch_color, dtype=np.uint8)
            canvas_roi[mask] = np.maximum(canvas_roi[mask], c_arr)

        roi[0, :] = (110, 120, 135)
        roi[-1, :] = (110, 120, 135)
        roi[:, 0] = (110, 120, 135)
        roi[:, -1] = (110, 120, 135)

    return out


def _get_cached_header_strip(
    target_width: int,
    start_x0: int,
    start_x90: int,
    bg_rgb: Tuple[int, int, int],
    language: str,
    translate: Callable[..., str],
) -> np.ndarray:
    key = (target_width, start_x0, start_x90, bg_rgb, language)
    cached = _HEADER_STRIP_CACHE.get(key)
    if cached is not None:
        return cached
    if len(_HEADER_STRIP_CACHE) > 16:
        _HEADER_STRIP_CACHE.clear()
    strip = np.empty((22, target_width, 3), dtype=np.uint8)
    strip[:, :] = bg_rgb

    span_0 = max(20, start_x90 - start_x0 - 6)
    span_90 = max(20, target_width - start_x90 - 4)
    label_0 = translate("preview.landscape") if span_0 >= 85 else "0°"
    label_90 = translate("preview.portrait") if span_90 >= 85 else "90°"

    pil_0 = Image.fromarray(np.full((22, span_0, 3), bg_rgb, dtype=np.uint8))
    draw_utf8_text(pil_0, (2, 2), label_0, fill=(150, 210, 255), size=12, max_width=span_0 - 2)
    arr_0 = np.array(pil_0, dtype=np.uint8)
    x0_end = min(target_width, start_x0 + span_0)
    strip[:, start_x0:x0_end] = arr_0[:, :x0_end - start_x0]

    pil_90 = Image.fromarray(np.full((22, span_90, 3), bg_rgb, dtype=np.uint8))
    draw_utf8_text(pil_90, (2, 2), label_90, fill=(255, 215, 130), size=12, max_width=span_90 - 2)
    arr_90 = np.array(pil_90, dtype=np.uint8)
    x90_end = min(target_width, start_x90 + span_90)
    strip[:, start_x90:x90_end] = arr_90[:, :x90_end - start_x90]

    _HEADER_STRIP_CACHE[key] = strip
    return strip


def _get_cached_osd_strip(
    out_w: int,
    bar_h: int,
    line1: str,
    line2: str,
    bg_rgb: Tuple[int, int, int],
    text_rgb: Tuple[int, int, int],
    subtext_rgb: Tuple[int, int, int],
) -> np.ndarray:
    key = (out_w, bar_h, line1, line2, bg_rgb, text_rgb, subtext_rgb)
    cached = _OSD_STRIP_CACHE.get(key)
    if cached is not None:
        return cached
    if len(_OSD_STRIP_CACHE) > 24:
        _OSD_STRIP_CACHE.clear()
    strip = np.empty((bar_h, out_w, 3), dtype=np.uint8)
    strip[:, :] = bg_rgb

    sz_main = 12 if out_w >= 560 else 10
    sz_sub = 11 if out_w >= 560 else 9

    if bar_h >= 50 and line2:
        row1_h = 26
        row2_h = bar_h - row1_h
        pil_r1 = Image.fromarray(np.full((row1_h, out_w, 3), bg_rgb, dtype=np.uint8))
        draw_utf8_text(pil_r1, (10, 4), line1, fill=text_rgb, size=sz_main, max_width=out_w - 16)
        strip[:row1_h, :] = np.array(pil_r1, dtype=np.uint8)

        pil_r2 = Image.fromarray(np.full((row2_h, out_w, 3), bg_rgb, dtype=np.uint8))
        draw_utf8_text(pil_r2, (10, 3), line2, fill=subtext_rgb, size=sz_sub, max_width=out_w - 16)
        strip[row1_h:, :] = np.array(pil_r2, dtype=np.uint8)
    else:
        pil_single = Image.fromarray(strip)
        draw_utf8_text(pil_single, (10, 4), line1, fill=text_rgb, size=sz_main, max_width=out_w - 16)
        strip = np.array(pil_single, dtype=np.uint8, copy=True)

    _OSD_STRIP_CACHE[key] = strip
    return strip


def build_dual_0_and_90_canvas(
    frame_rgb: np.ndarray,
    settings: OverlaySettings,
    target_width: int = 860,
    target_height: int = 440,
    focus_uv_0: Optional[Tuple[float, float]] = None,
    palette: Optional[OBSThemePalette] = None,
    language: str = "en",
    translate: Callable[..., str] | None = None,
) -> np.ndarray:
    target_width = max(160, int(target_width))
    target_height = max(100, int(target_height))

    pal = palette or OBS_YAMI_DARK_PALETTE
    canvas = np.empty((target_height, target_width, 3), dtype=np.uint8)
    canvas[:, :] = pal.preview_canvas_rgb
    header_h = 26 if target_height >= 180 else 4
    footer_h = (54 if target_height >= 240 else 28) if settings.show_hud_info else 4
    avail_h = max(32, target_height - header_h - footer_h - 4)
    gap = max(6, min(14, target_width // 70))
    avail_w = max(64, target_width - gap * 3)

    h0, w0, _ = frame_rgb.shape
    h90, w90 = w0, h0
    aspect_0 = w0 / max(1.0, float(h0))
    aspect_90 = w90 / max(1.0, float(h90))

    fit_h = max(24, int(min(avail_h, avail_w / max(0.1, aspect_0 + aspect_90))))
    fit_w0 = max(24, int(round(fit_h * aspect_0)))
    fit_w90 = max(24, int(round(fit_h * aspect_90)))

    resized_0 = _fast_resize_rgb(frame_rgb, fit_w0, fit_h)
    pre_90 = _fast_resize_rgb(resized_0, fit_h, fit_w90)
    resized_90 = _fast_rotate_90_ccw(pre_90)

    focus_uv_90: Optional[Tuple[float, float]] = None
    if focus_uv_0 is not None:
        focus_uv_90 = (focus_uv_0[1], 1.0 - focus_uv_0[0])

    view_0 = _draw_guides_on_view(resized_0, settings, draw_histogram=True, focus_uv=focus_uv_0, in_place=True)
    view_90 = _draw_guides_on_view(resized_90, settings, draw_histogram=False, focus_uv=focus_uv_90, in_place=True)

    total_used_w = fit_w0 + gap + fit_w90
    start_x0 = max(4, (target_width - total_used_w) // 2)
    start_x90 = start_x0 + fit_w0 + gap
    start_y = header_h + max(0, (avail_h - fit_h) // 2)

    if header_h >= 22 and start_y >= 24:
        tr = translate or (lambda key, **_: key)
        hdr_strip = _get_cached_header_strip(
            target_width,
            start_x0,
            start_x90,
            pal.preview_canvas_rgb,
            language,
            tr,
        )
        hy = max(0, start_y - 24)
        canvas[hy:hy + 22, :] = hdr_strip

    b0 = pal.view0_border_rgb
    b90 = pal.view90_border_rgb
    y_top = max(0, start_y - 1)
    y_bot = min(target_height - 1, start_y + fit_h)
    x0_l = max(0, start_x0 - 1)
    x0_r = min(target_width - 1, start_x0 + fit_w0)
    x90_l = max(0, start_x90 - 1)
    x90_r = min(target_width - 1, start_x90 + fit_w90)

    canvas[y_top:y_bot + 1, x0_l] = b0
    canvas[y_top:y_bot + 1, x0_r] = b0
    canvas[y_top, x0_l:x0_r + 1] = b0
    canvas[y_bot, x0_l:x0_r + 1] = b0

    canvas[y_top:y_bot + 1, x90_l] = b90
    canvas[y_top:y_bot + 1, x90_r] = b90
    canvas[y_top, x90_l:x90_r + 1] = b90
    canvas[y_bot, x90_l:x90_r + 1] = b90

    canvas[start_y:start_y + fit_h, start_x0:start_x0 + fit_w0] = view_0
    canvas[start_y:start_y + fit_h, start_x90:start_x90 + fit_w90] = view_90

    LAST_VIEWPORT_RECTS.rect_0 = (start_x0, start_y, fit_w0, fit_h)
    LAST_VIEWPORT_RECTS.rect_90 = (start_x90, start_y, fit_w90, fit_h)
    LAST_VIEWPORT_RECTS.dual_mode = True

    return canvas


def _draw_preview_label(
    canvas: np.ndarray,
    x: int,
    y: int,
    width: int,
    text: str,
    palette: OBSThemePalette,
    color: Optional[Tuple[int, int, int]] = None,
) -> None:
    if width < 20 or y < 0 or y >= canvas.shape[0]:
        return
    height = 24
    x0 = max(0, int(x))
    y0 = max(0, int(y))
    x1 = min(canvas.shape[1], x0 + int(width))
    y1 = min(canvas.shape[0], y0 + height)
    if x1 <= x0 or y1 <= y0:
        return
    strip = Image.new(
        "RGB",
        (x1 - x0, y1 - y0),
        palette.osd_bar_rgb,
    )
    draw_utf8_text(
        strip,
        (6, 4),
        text,
        fill=color or palette.osd_text_rgb,
        size=12,
        max_width=max(1, x1 - x0 - 12),
    )
    canvas[y0:y1, x0:x1] = np.array(strip, dtype=np.uint8)


def _fill_preview_placeholder(
    canvas: np.ndarray,
    rect: Tuple[int, int, int, int],
    message: str,
    palette: OBSThemePalette,
) -> None:
    x, y, width, height = rect
    if width <= 0 or height <= 0:
        return
    canvas[y:y + height, x:x + width] = (31, 34, 43)
    strip = Image.new("RGB", (width, height), (31, 34, 43))
    draw_utf8_text(
        strip,
        (max(8, width // 12), max(8, height // 3)),
        message,
        fill=palette.osd_subtext_rgb,
        size=max(10, min(16, width // 28)),
        max_width=max(1, width - max(16, width // 6)),
    )
    canvas[y:y + height, x:x + width] = np.array(strip, dtype=np.uint8)


def render_integral_dual_preview(
    main_frame: Optional[np.ndarray],
    secondary_frame: Optional[np.ndarray],
    settings: OverlaySettings,
    *,
    main_is_viewfinder: bool = True,
    pip_visible: bool = True,
    viewfinder_status: str = "",
    result_status: str = "",
    focal_mm: float = 50.0,
    aperture_f: float = 2.8,
    exposure_ev: float = 0.0,
    focus_mode_str: str = "Point AF",
    focus_point_xy: Optional[Tuple[float, float]] = None,
    focus_box_active: bool = False,
    world_name: str = "Unknown World",
    world_id: str = "",
    camera_pose: Optional[Tuple[float, float, float, float, float, float]] = None,
    target_width: Optional[int] = None,
    target_height: Optional[int] = None,
    palette: Optional[OBSThemePalette] = None,
    ai_status_text: str = "",
    language: str = "en",
    translate: Callable[..., str] | None = None,
    focus_mode: FocusMode | str | None = None,
) -> np.ndarray:
    tr = translate or (lambda key, **_: key)
    out_w = max(320, int(target_width)) if target_width is not None else 860
    out_h = max(180, int(target_height)) if target_height is not None else 500
    pal = palette or OBS_YAMI_DARK_PALETTE
    canvas = np.empty((out_h, out_w, 3), dtype=np.uint8)
    canvas[:, :] = pal.preview_canvas_rgb

    footer_h = (54 if out_h >= 240 else 28) if settings.show_hud_info else 0
    content_h = max(32, out_h - footer_h)
    main_rect = (0, 0, out_w, content_h)
    viewfinder_label = tr("preview.integral.viewfinder")
    result_label = tr("preview.integral.result")
    viewfinder_message = tr("preview.integral.waiting_viewfinder")
    result_message = tr("preview.integral.waiting_result")

    if main_frame is not None and main_frame.size:
        h_in, w_in = main_frame.shape[:2]
        aspect = w_in / max(1.0, float(h_in))
        fit_w = out_w
        fit_h = max(32, int(round(fit_w / max(0.1, aspect))))
        if fit_h > content_h:
            fit_h = content_h
            fit_w = max(32, int(round(fit_h * aspect)))
        sx = max(0, (out_w - fit_w) // 2)
        sy = max(0, (content_h - fit_h) // 2)
        main_rect = (sx, sy, fit_w, fit_h)
        resized = _fast_resize_rgb(main_frame, fit_w, fit_h)
        focus_uv: Optional[Tuple[float, float]] = None
        resolved_focus_mode = _coerce_focus_mode(
            focus_mode if focus_mode is not None else focus_mode_str
        )
        if (
            main_is_viewfinder
            and focus_box_active
            and focus_point_xy is not None
            and resolved_focus_mode
            in (FocusMode.POINT_AF, FocusMode.MANUAL_FOCUS)
        ):
            fx, fy = focus_point_xy
            focus_uv = (
                clamp01((float(fx) + 1.0) * 0.5),
                clamp01((1.0 - float(fy)) * 0.5),
            )
        if main_is_viewfinder:
            main_view = _draw_guides_on_view(
                resized,
                settings,
                draw_histogram=True,
                focus_uv=focus_uv,
                in_place=True,
            )
        else:
            main_view = resized
        canvas[sy:sy + fit_h, sx:sx + fit_w] = main_view
    else:
        _fill_preview_placeholder(
            canvas,
            main_rect,
            viewfinder_message if main_is_viewfinder else result_message,
            pal,
        )

    border = (
        pal.view0_border_rgb if main_is_viewfinder else pal.view90_border_rgb
    )
    x, y, width, height = main_rect
    if width > 1 and height > 1:
        canvas[y:y + height, x:x + 1] = border
        canvas[y:y + height, x + width - 1:x + width] = border
        canvas[y:y + 1, x:x + width] = border
        canvas[y + height - 1:y + height, x:x + width] = border
        main_status = viewfinder_status if main_is_viewfinder else result_status
        _draw_preview_label(
            canvas,
            x + 8,
            y + 8,
            max(120, min(width - 16, out_w // 2)),
            f"{viewfinder_label if main_is_viewfinder else result_label}"
            + (f" · {main_status}" if main_status else ""),
            pal,
        )

    pip_rect = (0, 0, 0, 0)
    if pip_visible and out_w >= 420 and content_h >= 180:
        pip_w = int(clamp(out_w * 0.28, 180, 380))
        if secondary_frame is not None and secondary_frame.size:
            secondary_h, secondary_w = secondary_frame.shape[:2]
            aspect = secondary_w / max(1.0, float(secondary_h))
        else:
            aspect = 16.0 / 9.0
        header_h = 24
        image_h = max(80, int(round(pip_w / max(0.1, aspect))))
        pip_h = header_h + image_h
        margin = max(8, out_w // 100)
        pip_x = max(margin, out_w - pip_w - margin)
        pip_y = margin
        if pip_h > content_h - margin * 2:
            pip_h = max(100, content_h - margin * 2)
            image_h = max(60, pip_h - header_h)
        pip_rect = (pip_x, pip_y, pip_w, pip_h)
        secondary_is_viewfinder = not main_is_viewfinder
        pip_border = (
            pal.view0_border_rgb
            if secondary_is_viewfinder
            else pal.view90_border_rgb
        )
        secondary_status = (
            viewfinder_status if secondary_is_viewfinder else result_status
        )
        secondary_label = (
            viewfinder_label if secondary_is_viewfinder else result_label
        )
        _draw_preview_label(
            canvas,
            pip_x,
            pip_y,
            pip_w,
            f"{secondary_label}" + (
                f" · {secondary_status}" if secondary_status else ""
            ),
            pal,
            color=pip_border,
        )
        image_rect = (pip_x, pip_y + header_h, pip_w, image_h)
        if secondary_frame is not None and secondary_frame.size:
            fitted = _fast_resize_rgb(secondary_frame, pip_w, image_h)
            canvas[
                image_rect[1]:image_rect[1] + image_h,
                pip_x:pip_x + pip_w,
            ] = fitted
        else:
            _fill_preview_placeholder(
                canvas,
                image_rect,
                viewfinder_message
                if secondary_is_viewfinder
                else result_message,
                pal,
            )
        canvas[pip_y:pip_y + pip_h, pip_x:pip_x + 2] = pip_border
        canvas[pip_y:pip_y + pip_h, pip_x + pip_w - 2:pip_x + pip_w] = pip_border
        canvas[pip_y:pip_y + 2, pip_x:pip_x + pip_w] = pip_border
        canvas[
            pip_y + pip_h - 2:pip_y + pip_h,
            pip_x:pip_x + pip_w,
        ] = pip_border

    if settings.show_hud_info and footer_h:
        pose_text = ""
        if camera_pose is not None and out_w >= 640:
            px, py, pz, pitch, yaw, roll = camera_pose
            pose_text = "  |  " + tr(
                "preview.osd_pose",
                x=px,
                y=py,
                z=pz,
                pitch=pitch,
                yaw=yaw,
                roll=roll,
            )
        line1 = tr(
            "preview.osd_main",
            status=tr("preview.integral.dual_status"),
            focal=focal_mm,
            aperture=aperture_f,
            exposure=exposure_ev,
            focus=focus_mode_str,
            world=f"{world_name} ({world_id})" if world_id else world_name,
        )
        line1 += pose_text
        line2 = ai_status_text or tr("preview.integral.swap_hint")
        canvas[out_h - footer_h:out_h, :] = _get_cached_osd_strip(
            out_w,
            footer_h,
            line1,
            line2,
            pal.osd_bar_rgb,
            pal.osd_text_rgb,
            pal.osd_subtext_rgb,
        )

    LAST_VIEWPORT_RECTS.rect_0 = main_rect
    LAST_VIEWPORT_RECTS.rect_90 = (0, 0, 0, 0)
    LAST_VIEWPORT_RECTS.dual_mode = False
    LAST_VIEWPORT_RECTS.main_rect = main_rect
    LAST_VIEWPORT_RECTS.pip_rect = pip_rect
    LAST_VIEWPORT_RECTS.integral_mode = True
    LAST_VIEWPORT_RECTS.main_is_viewfinder = bool(main_is_viewfinder)
    LAST_VIEWPORT_RECTS.pip_visible = bool(pip_visible and pip_rect[2] > 0)
    LAST_VIEWPORT_RECTS.main_valid = main_frame is not None and main_frame.size > 0
    return canvas


def render_camera_overlays(
    frame_rgb: np.ndarray,
    settings: OverlaySettings,
    focal_mm: float = 50.0,
    aperture_f: float = 2.8,
    exposure_ev: float = 0.0,
    focus_mode_str: str = "Point AF",
    focus_point_xy: Optional[Tuple[float, float]] = None,
    focus_box_active: bool = False,
    world_name: str = "Unknown World",
    world_id: str = "wrld_unknown",
    camera_pose: Optional[Tuple[float, float, float, float, float, float]] = None,
    spout_status: str = "Preview",
    target_width: Optional[int] = None,
    target_height: Optional[int] = None,
    palette: Optional[OBSThemePalette] = None,
    ai_status_text: str = "",
    language: str = "en",
    translate: Callable[..., str] | None = None,
    focus_mode: FocusMode | str | None = None,
) -> np.ndarray:
    tr = translate or (lambda key, **_: key)
    h_in, w_in, _ = frame_rgb.shape
    out_w = max(160, int(target_width)) if target_width is not None else max(860, w_in)
    out_h = max(100, int(target_height)) if target_height is not None else max(500, h_in)

    resolved_focus_mode = _coerce_focus_mode(focus_mode if focus_mode is not None else focus_mode_str)
    focus_uv_0: Optional[Tuple[float, float]] = None
    if (
        focus_box_active
        and focus_point_xy is not None
        and resolved_focus_mode in (FocusMode.POINT_AF, FocusMode.MANUAL_FOCUS)
    ):
        fx, fy = focus_point_xy
        u0 = clamp01((float(fx) + 1.0) * 0.5)
        v0 = clamp01((1.0 - float(fy)) * 0.5)
        focus_uv_0 = (u0, v0)

    pal = palette or OBS_YAMI_DARK_PALETTE
    if settings.dual_view_0_and_90:
        out = build_dual_0_and_90_canvas(
            frame_rgb,
            settings,
            target_width=out_w,
            target_height=out_h,
            focus_uv_0=focus_uv_0,
            palette=pal,
            language=language,
            translate=tr,
        )
    else:
        footer_h = (54 if out_h >= 240 else 28) if settings.show_hud_info else 0
        avail_h = max(32, out_h - footer_h)
        aspect = w_in / max(1.0, float(h_in))
        fit_h = min(avail_h, int(round(out_w / max(0.1, aspect))))
        fit_w = max(32, int(round(fit_h * aspect)))
        resized = _fast_resize_rgb(frame_rgb, fit_w, fit_h)
        guided = _draw_guides_on_view(resized, settings, draw_histogram=True, focus_uv=focus_uv_0, in_place=True)
        out = np.empty((out_h, out_w, 3), dtype=np.uint8)
        out[:, :] = pal.preview_canvas_rgb
        sx = max(0, (out_w - fit_w) // 2)
        sy = max(0, (avail_h - fit_h) // 2)
        out[sy:sy + fit_h, sx:sx + fit_w] = guided
        LAST_VIEWPORT_RECTS.rect_0 = (sx, sy, fit_w, fit_h)
        LAST_VIEWPORT_RECTS.rect_90 = (0, 0, 0, 0)
        LAST_VIEWPORT_RECTS.dual_mode = False

    h, w, _ = out.shape
    if settings.show_hud_info:
        bar_h = 54 if h >= 240 else 28
        if h > bar_h:
            pose_text = ""
            if camera_pose is not None and w >= 640:
                px, py, pz, pitch, yaw, roll = camera_pose
                pose_text = "  |  " + tr(
                    "preview.osd_pose",
                    x=px,
                    y=py,
                    z=pz,
                    pitch=pitch,
                    yaw=yaw,
                    roll=roll,
                )

            line1 = tr(
                "preview.osd_main",
                status=spout_status,
                focal=focal_mm,
                aperture=aperture_f,
                exposure=exposure_ev,
                focus=focus_mode_str,
                world=f"{world_name} ({world_id})" if world_id else world_name,
            )
            line1 += pose_text
            if ai_status_text:
                line2 = ai_status_text
            else:
                line2 = tr("preview.osd_controls") if bar_h >= 48 else ""

            osd_strip = _get_cached_osd_strip(
                w, bar_h, line1, line2, pal.osd_bar_rgb, pal.osd_text_rgb, pal.osd_subtext_rgb
            )
            out[h - bar_h:h, :] = osd_strip

    return out
