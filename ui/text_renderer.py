from __future__ import annotations

import base64
import ctypes
import os
from pathlib import Path
import sys
from typing import Dict, List, Optional, Tuple
import numpy as np
from PIL import Image, ImageDraw, ImageFont

# ============================================================================
# 0. 跨平台 UTF-8 / CJK 字形真實性驗證載入器與無重疊渲染引擎
# ============================================================================

_FONT_CACHE: Dict[int, ImageFont.FreeTypeFont | ImageFont.ImageFont] = {}
_FONT_CHAIN_CACHE: Dict[int, List[ImageFont.FreeTypeFont]] = {}
_DISCOVERED_CJK_PATHS: Optional[List[str]] = None
_CHAR_GLYPH_CACHE: Dict[Tuple[int, str], bool] = {}
_NOTDEF_MASKS_CACHE: Dict[int, Tuple[bytes, ...]] = {}

_WIN_CJK_FONT_FILENAMES: Tuple[str, ...] = (
    "msjh.ttc",      # 微軟正黑體 (Microsoft JhengHei)
    "msjhbd.ttc",    # 微軟正黑體 Bold
    "msjhl.ttc",     # 微軟正黑體 Light
    "msyh.ttc",      # 微軟雅黑 (Microsoft YaHei)
    "msyhbd.ttc",    # 微軟雅黑 Bold
    "msyhl.ttc",     # 微軟雅黑 Light
    "mingliu.ttc",   # 細明體 / 新細明體 (MingLiU / PMingLiU)
    "kaiu.ttf",      # 標楷體 (DFKai-SB)
    "simsun.ttc",    # 宋體 (SimSun / NSimSun)
    "simhei.ttf",    # 黑體 (SimHei)
    "deng.ttf",      # 等線 (DengXian)
    "YuGothM.ttc",   # Yu Gothic Medium
    "YuGothR.ttc",   # Yu Gothic Regular
    "meiryo.ttc",    # Meiryo
    "msgothic.ttc",  # MS Gothic
    "malgun.ttf",    # Malgun Gothic
    "arialuni.ttf",  # Arial Unicode MS
)

_POSIX_CJK_FONT_PATHS: Tuple[str, ...] = (
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/noto-cjk/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/wqy/wqy-microhei.ttc",
    "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
    "/usr/share/fonts/truetype/droid/DroidSansFallbackFull.ttf",
    "/usr/share/fonts/truetype/arphic/uming.ttc",
    "/usr/share/fonts/truetype/arphic/ukai.ttc",
    "/System/Library/Fonts/PingFang.ttc",
    "/System/Library/Fonts/STHeiti Medium.ttc",
    "/System/Library/Fonts/STHeiti Light.ttc",
    "/System/Library/Fonts/Hiragino Sans GB.ttc",
    "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
)


def char_has_glyph(font: ImageFont.FreeTypeFont | ImageFont.ImageFont, ch: str) -> bool:
    """檢查字型 `font` 是否具備字元 `ch` 的真實字形，而非回退為 `.notdef` 正方框 (`□`)，並快取結果達到 O(1) 查詢。"""
    if not ch or ch.isspace():
        return True
    fid = id(font)
    cache_key = (fid, ch)
    cached = _CHAR_GLYPH_CACHE.get(cache_key)
    if cached is not None:
        return cached
    try:
        mask_ch = bytes(font.getmask(ch))
        if not mask_ch or not any(mask_ch):
            _CHAR_GLYPH_CACHE[cache_key] = False
            return False
        notdef_masks = _NOTDEF_MASKS_CACHE.get(fid)
        if notdef_masks is None:
            notdef_masks = tuple(bytes(font.getmask(cp)) for cp in ("\uffff", "\ufffe", "\u0378"))
            _NOTDEF_MASKS_CACHE[fid] = notdef_masks
        for nd_m in notdef_masks:
            if nd_m == mask_ch:
                _CHAR_GLYPH_CACHE[cache_key] = False
                return False
        _CHAR_GLYPH_CACHE[cache_key] = True
        return True
    except Exception:
        _CHAR_GLYPH_CACHE[cache_key] = False
        return False


def font_supports_cjk(
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    sample_chars: str = "視角焦距光圈對焦橫直",
) -> bool:
    """嚴格檢查字型是否真正支援繁體/簡體中文字形 (防止載入 `segoeui.ttf` 或 `DejaVuSans.ttf` 等無中文字形的字型)。"""
    try:
        masks: List[bytes] = []
        for ch in sample_chars:
            if not char_has_glyph(font, ch):
                return False
            masks.append(bytes(font.getmask(ch)))
        return len(set(masks)) >= min(3, len(sample_chars))
    except Exception:
        return False


def _discover_cjk_font_paths(extra_dirs: Optional[List[str | Path]] = None) -> List[str]:
    """跨平台探索系統中所有可用的 CJK 字型檔案路徑。"""
    candidates: List[str] = []
    seen: Set[str] = set()

    def _add_path(p: str | Path) -> None:
        ps = str(p).strip()
        if not ps:
            return
        norm = os.path.normcase(os.path.abspath(ps))
        if norm not in seen and os.path.isfile(ps):
            seen.add(norm)
            candidates.append(ps)

    font_dirs: List[Path] = []
    if extra_dirs:
        for d in extra_dirs:
            if d:
                font_dirs.append(Path(d))

    windir = os.environ.get("WINDIR") or os.environ.get("SystemRoot") or r"C:\Windows"
    font_dirs.append(Path(windir) / "Fonts")

    local_appdata = os.environ.get("LOCALAPPDATA", "")
    if local_appdata:
        font_dirs.append(Path(local_appdata) / "Microsoft" / "Windows" / "Fonts")

    font_dirs.append(Path.home() / "AppData" / "Local" / "Microsoft" / "Windows" / "Fonts")

    for fdir in font_dirs:
        for fname in _WIN_CJK_FONT_FILENAMES:
            _add_path(fdir / fname)

    for fname in _WIN_CJK_FONT_FILENAMES:
        _add_path(Path(r"C:\Windows\Fonts") / fname)
    for posix_p in _POSIX_CJK_FONT_PATHS:
        _add_path(posix_p)

    if sys.platform == "win32":
        try:
            import winreg  # type: ignore
            reg_keywords = (
                "jhenghei", "正黑", "yahei", "雅黑", "mingliu", "細明",
                "simsun", "宋", "simhei", "黑體", "kaiu", "標楷", "dengxian",
                "yugoth", "meiryo", "msgothic", "malgun", "noto", "cjk", "unicode",
            )
            for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
                try:
                    with winreg.OpenKey(hive, r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Fonts") as k:
                        idx = 0
                        while True:
                            try:
                                name, val, _ = winreg.EnumValue(k, idx)
                                idx += 1
                                name_low = str(name).lower()
                                val_str = str(val)
                                if any(kw in name_low or kw in val_str.lower() for kw in reg_keywords):
                                    p_val = Path(val_str)
                                    if not p_val.is_absolute():
                                        p_val = Path(windir) / "Fonts" / val_str
                                    _add_path(p_val)
                            except OSError:
                                break
                except OSError:
                    continue
        except Exception:
            pass

    for fdir in font_dirs:
        if fdir.is_dir():
            try:
                for p in sorted(fdir.glob("*.ttc")):
                    _add_path(p)
            except Exception:
                pass

    return candidates


def get_utf8_font_chain(
    size: int = 13,
    extra_dirs: Optional[List[str | Path]] = None,
) -> List[ImageFont.FreeTypeFont]:
    """取得指定像素大小、且通過 `font_supports_cjk()` 驗證的 CJK TrueType 字型鏈。"""
    global _DISCOVERED_CJK_PATHS
    sz = max(9, int(size))
    if extra_dirs is None and sz in _FONT_CHAIN_CACHE and _FONT_CHAIN_CACHE[sz]:
        return _FONT_CHAIN_CACHE[sz]

    if extra_dirs is not None:
        paths = _discover_cjk_font_paths(extra_dirs=extra_dirs)
    else:
        if _DISCOVERED_CJK_PATHS is None:
            _DISCOVERED_CJK_PATHS = _discover_cjk_font_paths()
        paths = _DISCOVERED_CJK_PATHS

    valid_chain: List[ImageFont.FreeTypeFont] = []
    for font_path in paths:
        try:
            font_obj = ImageFont.truetype(font_path, sz, index=0)
            if font_supports_cjk(font_obj):
                valid_chain.append(font_obj)
                if len(valid_chain) >= 5:
                    break
        except Exception:
            continue

    if extra_dirs is None and valid_chain:
        _FONT_CHAIN_CACHE[sz] = valid_chain
    return valid_chain


def get_utf8_font(
    size: int = 13,
    extra_dirs: Optional[List[str | Path]] = None,
) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    """取得支援 UTF-8 繁體中文/簡體中文/日文/英文的 TrueType 字型並快取。"""
    sz = max(9, int(size))
    if extra_dirs is None and sz in _FONT_CACHE:
        return _FONT_CACHE[sz]

    chain = get_utf8_font_chain(sz, extra_dirs=extra_dirs)
    if chain:
        if extra_dirs is None:
            _FONT_CACHE[sz] = chain[0]
        return chain[0]

    try:
        fallback = ImageFont.load_default(size=sz)  # type: ignore[call-arg]
    except TypeError:
        fallback = ImageFont.load_default()
    if extra_dirs is None:
        _FONT_CACHE[sz] = fallback
    return fallback


def _render_text_win32_gdi(
    text: str,
    font_size: int,
    fill_rgb: Tuple[int, int, int],
) -> Optional[Image.Image]:
    """Windows 原生 GDI (`CreateFontW` + `TextOutW`) 文字渲染備援。"""
    if sys.platform != "win32" or not text:
        return None
    try:
        gdi32 = ctypes.windll.gdi32
        user32 = ctypes.windll.user32

        hdc_screen = user32.GetDC(0)
        if not hdc_screen:
            return None
        hdc_mem = gdi32.CreateCompatibleDC(hdc_screen)

        hfont = gdi32.CreateFontW(
            -int(font_size * 1.25), 0, 0, 0, 400, 0, 0, 0,
            1,  # DEFAULT_CHARSET
            0, 0,
            4,  # ANTIALIASED_QUALITY
            0,
            "Microsoft JhengHei UI",
        )
        old_font = gdi32.SelectObject(hdc_mem, hfont)

        class SIZE(ctypes.Structure):
            _fields_ = [("cx", ctypes.c_long), ("cy", ctypes.c_long)]

        sz_struct = SIZE()
        gdi32.GetTextExtentPoint32W(hdc_mem, text, len(text), ctypes.byref(sz_struct))
        tw = max(8, int(sz_struct.cx) + 6)
        th = max(8, int(sz_struct.cy) + 4)

        class BITMAPINFOHEADER(ctypes.Structure):
            _fields_ = [
                ("biSize", ctypes.c_uint32),
                ("biWidth", ctypes.c_int32),
                ("biHeight", ctypes.c_int32),
                ("biPlanes", ctypes.c_uint16),
                ("biBitCount", ctypes.c_uint16),
                ("biCompression", ctypes.c_uint32),
                ("biSizeImage", ctypes.c_uint32),
                ("biXPelsPerMeter", ctypes.c_int32),
                ("biYPelsPerMeter", ctypes.c_int32),
                ("biClrUsed", ctypes.c_uint32),
                ("biClrImportant", ctypes.c_uint32),
            ]

        bmi = BITMAPINFOHEADER()
        bmi.biSize = ctypes.sizeof(BITMAPINFOHEADER)
        bmi.biWidth = tw
        bmi.biHeight = -th
        bmi.biPlanes = 1
        bmi.biBitCount = 32
        bmi.biCompression = 0

        pv_bits = ctypes.c_void_p()
        hbmp = gdi32.CreateDIBSection(hdc_mem, ctypes.byref(bmi), 0, ctypes.byref(pv_bits), None, 0)
        old_bmp = gdi32.SelectObject(hdc_mem, hbmp)

        gdi32.SetBkMode(hdc_mem, 2)
        gdi32.SetBkColor(hdc_mem, 0x00000000)
        gdi32.SetTextColor(hdc_mem, 0x00FFFFFF)
        gdi32.TextOutW(hdc_mem, 0, 0, text, len(text))
        gdi32.GdiFlush()

        buf_len = tw * th * 4
        raw = ctypes.string_at(pv_bits, buf_len)
        arr = np.frombuffer(raw, dtype=np.uint8).reshape((th, tw, 4))
        alpha = arr[:, :, 0].copy()

        rgba = np.zeros((th, tw, 4), dtype=np.uint8)
        rgba[:, :, 0] = fill_rgb[0]
        rgba[:, :, 1] = fill_rgb[1]
        rgba[:, :, 2] = fill_rgb[2]
        rgba[:, :, 3] = alpha

        gdi32.SelectObject(hdc_mem, old_bmp)
        gdi32.DeleteObject(hbmp)
        gdi32.SelectObject(hdc_mem, old_font)
        gdi32.DeleteObject(hfont)
        gdi32.DeleteDC(hdc_mem)
        user32.ReleaseDC(0, hdc_screen)

        return Image.fromarray(rgba, mode="RGBA")
    except Exception:
        return None


def draw_utf8_text(
    pil_img: Image.Image,
    xy: Tuple[int, int],
    text: str,
    fill: Tuple[int, int, int] = (240, 248, 255),
    size: int = 13,
    max_width: Optional[int] = None,
) -> None:
    """
    在 `pil_img` 上單次繪製 UTF-8 多國語言文字，嚴格保證不重疊、不雙重繪製且不出現 `.notdef` 正方框 (`□`)。
    """
    if not text:
        return
    draw = ImageDraw.Draw(pil_img)
    chain = get_utf8_font_chain(size)

    if chain:
        primary = chain[0]
        if all(char_has_glyph(primary, ch) for ch in text):
            draw.text(xy, text, fill=fill, font=primary)
            return

        resolved_pairs: List[Tuple[str, ImageFont.FreeTypeFont]] = []
        all_resolved = True
        for ch in text:
            if ch.isspace():
                resolved_pairs.append((ch, primary))
                continue
            picked: Optional[ImageFont.FreeTypeFont] = None
            for cand_font in chain:
                if char_has_glyph(cand_font, ch):
                    picked = cand_font
                    break
            if picked is None:
                all_resolved = False
                break
            resolved_pairs.append((ch, picked))

        if all_resolved and resolved_pairs:
            cur_x = float(xy[0])
            cur_y = int(round(xy[1]))
            limit_x = (float(xy[0]) + float(max_width)) if max_width is not None else float("inf")

            run_chars = [resolved_pairs[0][0]]
            run_font = resolved_pairs[0][1]

            def _flush_run(r_str: str, r_fnt: ImageFont.FreeTypeFont, x_pos: float) -> float:
                if not r_str or x_pos >= limit_x:
                    return x_pos
                draw.text((int(round(x_pos)), cur_y), r_str, fill=fill, font=r_fnt)
                try:
                    adv = float(draw.textlength(r_str, font=r_fnt))
                except Exception:
                    bbox = r_fnt.getbbox(r_str)
                    adv = float((bbox[2] - bbox[0]) if bbox else len(r_str) * size)
                return x_pos + max(1.0, adv)

            for ch, fnt in resolved_pairs[1:]:
                if fnt is run_font:
                    run_chars.append(ch)
                else:
                    cur_x = _flush_run("".join(run_chars), run_font, cur_x)
                    run_chars = [ch]
                    run_font = fnt
            _flush_run("".join(run_chars), run_font, cur_x)
            return

        if sys.platform == "win32":
            gdi_layer = _render_text_win32_gdi(text, size, fill)
            if gdi_layer is not None:
                pil_img.paste(gdi_layer, (int(xy[0]), int(xy[1])), gdi_layer)
                return

        sanitized = "".join(ch if (ch.isspace() or char_has_glyph(primary, ch)) else " " for ch in text)
        draw.text(xy, sanitized, fill=fill, font=primary)
        return

    if sys.platform == "win32":
        gdi_layer = _render_text_win32_gdi(text, size, fill)
        if gdi_layer is not None:
            pil_img.paste(gdi_layer, (int(xy[0]), int(xy[1])), gdi_layer)
            return

    fallback_font = get_utf8_font(size)
    draw.text(xy, text, fill=fill, font=fallback_font)
