#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
VRChatPrismStudioController (VRC PSC)
=====================================
獨立運行的桌面端 VRChat 攝影控制與監看中心，完整相容並可替代 VRCPrismStudio Unity 專案：
  - OBS Studio 官方主題配色 (OBS Yami Dark / OBS Light) 與系統深色模式自動偵測：
    * 內建跨平台系統深淺色自動偵測 (`detect_system_dark_mode`)：支援 Windows 登錄檔 (`AppsUseLightTheme`)、macOS (`AppleInterfaceStyle`) 與 Linux (`gsettings` / `GTK_THEME`)，並支援 Windows DWM 原生深色標題列。
    * 自動依據系統深色/淺色狀態切換為 **OBS Yami 深色主題** (`#1d1f26` 視窗底色、`#272a33` Dock 面板、`#3c404d` 控制項、`#284cb8` OBS 標誌性海軍藍強調色) 或 **OBS Light 淺色主題** (`#e4e6ec` 視窗底色、`#f2f4f8` Dock 面板、`#dfe3ec` 控制項)，亦可在介面隨時手動切換並自動記憶於 `config.json`。
  - UTF-8 中文字型 OSD 渲染與不重疊排版：
    * 自動載入系統 UTF-8 / CJK TrueType 字型 (Windows 微軟正黑體 `msjh.ttc` / 雅黑 `msyh.ttc`、Linux `NotoSansCJK`、macOS `PingFang`)，
      徹底解決上方監看畫面 OSD 狀態列中文亂碼 (`□`) 與字體擠壓重疊問題。
  - 滑鼠左鍵點擊對焦 (Point AF / Manual Focus) 與監看畫面對焦方框顯示：
    * 當處於手動指定對焦模式 (`Point AF` 或 `Manual Focus`) 時，用滑鼠左鍵點擊上方監看畫面 (無論點在 0° 橫向視窗或 90° 直向視窗)，
      立即將點擊座標轉換為 `[-1.0, 1.0]` 的 `(ps_fx, ps_fy)` 與 `VirtualLens2_TouchOverrideX/Y` 發送至 VRChat，
      並在監看畫面上留下清晰的相機對焦方框 (AF Focus Box)；若切換為 `Face Detection` 或 `Selfie AF` 則自動隱藏對焦方框。
  - 鏡頭光學控制與對焦/曝光系統：
    * 光圈反向線性插值：`0% (0.0)` 對應最大 f-stop (`max_aperture_f`，小光圈)，`100% (1.0)` 對應最小 f-stop (`min_aperture_f`，大光圈)。
    * 曝光補償 (Exposure EV) 控制：以 `50% (0.5)` 為基準 `0.0 EV`、`0% (0.0)` 為 `-3.0 EV`、`100% (1.0)` 為 `+3.0 EV`，
      透過 OSC 即時同步並自動寫入照片 EXIF (`0x9204 ExposureBiasValue`) 與 XMP 標籤。
    * 對焦模式 (Focus Modes) 控制：支援 `Point AF`、`Face Detection`、`Selfie AF`、`Manual Focus` 四種模式；
      當且僅當選擇 `Manual Focus` 時自動激活下方的 `Focus` 對焦控制條。
    * VirtualLens2 內部解析度 (`VirtualLens2_Resolution`) 控制：支援透過 OSC `/avatar/parameters/VirtualLens2_Resolution`
      直接切換 `0: FHD (1080p)`、`1: QHD (1440p)`、`2: 4K (2160p)`、`3: 8K (4320p)` 四種解析度並雙向同步。
  - 一鍵重置相機位置與角度 (`reset_camera_pose`)：
    * 控制中心新增「重置相機位置 (Home)」按鈕與即時座標/角度顯示，點擊 (或按 `Home` 鍵) 即可將相機 3D 座標 (`ps_x`, `ps_y`, `ps_z`) 與旋轉角度 (`Pitch`, `Yaw`, `Roll`) 歸零重置並透過 OSC 立即同步至 VRChat。
  - 相機規格 IFD0 / EXIF / XMP 照片 Metadata 寫入、VRChat API 世界資訊同步與 `config.json` 自動持久化。

依賴套件安裝：
  pip install numpy opencv-python Pillow SpoutGL
"""

from __future__ import annotations

import base64
import ctypes
import dataclasses
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
import html
import json
import math
import os
from pathlib import Path
import re
import socket
import struct
import subprocess
import sys
import threading
import time
from typing import Any, Callable, Dict, List, Optional, Set, Tuple
import urllib.error
import urllib.parse
import urllib.request

import numpy as np
from PIL import Image, ImageDraw, ImageFont, PngImagePlugin

try:
    import cv2
    HAS_CV2 = True
except ImportError:
    HAS_CV2 = False

# 保護 PyInstaller --noconsole 模式下 sys.stdout / sys.stderr 為 None 的情況
if sys.stdout is None:
    try:
        sys.stdout = open(os.devnull, "w", encoding="utf-8")
    except Exception:
        pass
if sys.stderr is None:
    try:
        sys.stderr = open(os.devnull, "w", encoding="utf-8")
    except Exception:
        pass

try:
    import SpoutGL  # type: ignore
    HAS_SPOUTGL = True
except ImportError:
    HAS_SPOUTGL = False


# ============================================================================
# 0. 跨平台 UTF-8 / CJK 字形真實性驗證載入器與多字型回退渲染引擎 (徹底消除 □ 正方框)
# ============================================================================

_FONT_CACHE: Dict[int, ImageFont.FreeTypeFont | ImageFont.ImageFont] = {}
_FONT_CHAIN_CACHE: Dict[int, List[ImageFont.FreeTypeFont]] = {}
_DISCOVERED_CJK_PATHS: Optional[List[str]] = None

# 優先順序：繁體中文 -> 簡體中文 -> 日韓漢字/泛 CJK 字型 (絕不將純英文 segoeui.ttf 排在前面)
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
    # Linux Noto CJK / 文泉驛 / Droid Fallback
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/noto-cjk/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/wqy/wqy-microhei.ttc",
    "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
    "/usr/share/fonts/truetype/droid/DroidSansFallbackFull.ttf",
    "/usr/share/fonts/truetype/arphic/uming.ttc",
    "/usr/share/fonts/truetype/arphic/ukai.ttc",
    # macOS 繁簡日韓系統字型
    "/System/Library/Fonts/PingFang.ttc",
    "/System/Library/Fonts/STHeiti Medium.ttc",
    "/System/Library/Fonts/STHeiti Light.ttc",
    "/System/Library/Fonts/Hiragino Sans GB.ttc",
    "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
)

# 監看畫面 OSD 必備字元集，用於驗證字型是否具備真實字形而非 .notdef 正方框 (□)
_OSD_REQUIRED_CJK_SAMPLE = "橫向直向視角焦距光圈曝光對焦世界座標角度操作設定重置位置"


_CHAR_GLYPH_CACHE: Dict[Tuple[int, str], bool] = {}
_NOTDEF_MASKS_CACHE: Dict[int, Tuple[bytes, ...]] = {}


def char_has_glyph(font: ImageFont.FreeTypeFont | ImageFont.ImageFont, ch: str) -> bool:
    """
    檢查字型 `font` 是否具備字元 `ch` 的真實字形，而非回退為 `.notdef` 正方框 (`□`)，並快取結果達到 O(1) 查詢。
    """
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
    """
    嚴格檢查字型是否真正支援繁體/簡體中文字形 (防止載入 `segoeui.ttf` 或 `DejaVuSans.ttf` 等僅有英文字形的字型導致中文顯示為 `□`)。
    """
    try:
        masks: List[bytes] = []
        for ch in sample_chars:
            if not char_has_glyph(font, ch):
                return False
            masks.append(bytes(font.getmask(ch)))
        # 確保不同中文字渲染出的點陣彼此不同 (非同一個替代方框)
        return len(set(masks)) >= min(3, len(sample_chars))
    except Exception:
        return False


def _discover_cjk_font_paths(extra_dirs: Optional[List[str | Path]] = None) -> List[str]:
    """
    跨平台探索系統中所有可用的 CJK 字型檔案路徑 (支援 Windows `C:\Windows\Fonts`、
    使用者字型目錄 `%LOCALAPPDATA%\Microsoft\Windows\Fonts`、Windows 登錄檔以及 Linux/macOS 字型目錄)。
    """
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

    # 1. 按優先順序檢查 Windows CJK 字型檔名 (不反轉順序，確保 msjh.ttc / msyh.ttc 排最前)
    for fdir in font_dirs:
        for fname in _WIN_CJK_FONT_FILENAMES:
            _add_path(fdir / fname)

    # 2. 檢查 Windows 標準路徑與 Linux / macOS 路徑
    for fname in _WIN_CJK_FONT_FILENAMES:
        _add_path(Path(r"C:\Windows\Fonts") / fname)
    for posix_p in _POSIX_CJK_FONT_PATHS:
        _add_path(posix_p)

    # 3. 從 Windows 登錄檔尋找包含 JhengHei / YaHei / MingLiU / SimSun / Gothic / CJK / Noto 的字型
    if sys.platform == "win32":
        try:
            import winreg  # type: ignore
            reg_keywords = (
                "jhenghei", "正黑", "yahei", "雅黑", "雅黑", "mingliu", "細明",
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

    # 4. 掃描字型資料夾中的 .ttc 字型集合 (Windows/Linux 的中日韓系統字型幾乎皆為 .ttc)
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
    """
    取得指定像素大小、且通過 `font_supports_cjk()` 驗證的 CJK TrueType 字型鏈 (用於主字型與罕見字回退)。
    """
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
    """
    取得支援 UTF-8 繁體中文/簡體中文/日文/英文的 TrueType 字型並快取。
    強制透過 `font_supports_cjk()` 驗證字形，絕不誤載入 `segoeui.ttf` 或 `DejaVuSans.ttf` 等無中文字形的字型。
    """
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
    """
    Windows 原生 GDI (`CreateFontW` + `TextOutW`) 文字渲染備援：
    當極端精簡版 Windows 找不到對應字型檔時，由 Windows GDI 自動啟用系統級 Font Linking 渲染透明背景文字圖層。
    """
    if sys.platform != "win32" or not text:
        return None
    try:
        gdi32 = ctypes.windll.gdi32
        user32 = ctypes.windll.user32

        hdc_screen = user32.GetDC(0)
        if not hdc_screen:
            return None
        hdc_mem = gdi32.CreateCompatibleDC(hdc_screen)

        # 建立支援系統自動字型連結的微軟正黑體 / 系統預設 CJK 字型
        hfont = gdi32.CreateFontW(
            -int(font_size * 1.3), 0, 0, 0, 400, 0, 0, 0,
            1,  # DEFAULT_CHARSET (啟用 GDI 自動跨字型回退)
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
        bmi.biHeight = -th  # top-down DIB
        bmi.biPlanes = 1
        bmi.biBitCount = 32
        bmi.biCompression = 0

        pv_bits = ctypes.c_void_p()
        hbmp = gdi32.CreateDIBSection(hdc_mem, ctypes.byref(bmi), 0, ctypes.byref(pv_bits), None, 0)
        old_bmp = gdi32.SelectObject(hdc_mem, hbmp)

        gdi32.SetBkMode(hdc_mem, 2)  # OPAQUE black background
        gdi32.SetBkColor(hdc_mem, 0x00000000)
        gdi32.SetTextColor(hdc_mem, 0x00FFFFFF)  # White text as alpha mask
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
) -> None:
    """
    在 `pil_img` 上繪製 UTF-8 多國語言文字 (繁中/簡中/日文/韓文/英文)，保證不出現 `.notdef` 正方框 (`□`)：
      1. 優先使用經過 `font_supports_cjk()` 驗證的主 CJK 字型；
      2. 若文字中包含罕見日韓漢字或特殊字元導致主字型缺字，自動逐字回退至 `get_utf8_font_chain()` 中的其他 CJK 字型；
      3. 若在 Windows 環境下仍有缺字，自動呼叫 `_render_text_win32_gdi()` 由作業系統 GDI Font Linking 渲染。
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

        # 逐字回退繪製：針對每個字元挑選字型鏈中第一個擁有該字形的字型
        cur_x, cur_y = float(xy[0]), float(xy[1])
        unresolved = False
        for ch in text:
            chosen_font = primary
            found = False
            for cand_font in chain:
                if char_has_glyph(cand_font, ch):
                    chosen_font = cand_font
                    found = True
                    break
            if not found and not ch.isspace():
                unresolved = True
                break
            draw.text((int(round(cur_x)), int(round(cur_y))), ch, fill=fill, font=chosen_font)
            try:
                adv = chosen_font.getlength(ch)
            except Exception:
                bbox = chosen_font.getbbox(ch)
                adv = float((bbox[2] - bbox[0]) if bbox else size)
            cur_x += max(1.0, float(adv))

        if not unresolved:
            return

    # Windows GDI Font Linking 最終回退
    if sys.platform == "win32":
        gdi_layer = _render_text_win32_gdi(text, size, fill)
        if gdi_layer is not None:
            pil_img.paste(gdi_layer, (int(xy[0]), int(xy[1])), gdi_layer)
            return

    fallback_font = get_utf8_font(size)
    draw.text(xy, text, fill=fill, font=fallback_font)


# ============================================================================
# 0.5 OBS Studio 主題配色系統 (Yami Dark / Light) 與系統深淺色自動偵測
# ============================================================================

class ThemeMode(str, Enum):
    """應用程式主題配色模式 (啟動時自動偵測作業系統深色模式/淺色模式)。"""
    AUTO = "自動偵測"
    OBS_YAMI_DARK = "深色模式"
    OBS_LIGHT = "淺色模式"


@dataclass(frozen=True)
class OBSThemePalette:
    """
    OBS Studio 標準配色結構 (參考 OBS Studio 28+ 預設 Yami 深色主題與 Light 淺色主題)。
    """
    name: str
    is_dark: bool
    bg_window: str
    bg_preview_well: str
    bg_dock: str
    bg_dock_header: str
    bg_control: str
    bg_control_hover: str
    bg_control_active: str
    bg_input: str
    fg_primary: str
    fg_secondary: str
    fg_disabled: str
    accent: str
    accent_light: str
    border: str
    status_bg: str
    preview_canvas_rgb: Tuple[int, int, int]
    osd_bar_rgb: Tuple[int, int, int]
    osd_text_rgb: Tuple[int, int, int]
    osd_subtext_rgb: Tuple[int, int, int]
    view0_border_rgb: Tuple[int, int, int]
    view90_border_rgb: Tuple[int, int, int]


# OBS Studio 28+ 預設 Yami 深色主題 (Navy-tinted Dark Studio Palette)
OBS_YAMI_DARK_PALETTE = OBSThemePalette(
    name="深色模式",
    is_dark=True,
    bg_window="#1d1f26",
    bg_preview_well="#0f1014",
    bg_dock="#272a33",
    bg_dock_header="#1f2229",
    bg_control="#3c404d",
    bg_control_hover="#4c5263",
    bg_control_active="#284cb8",
    bg_input="#15171e",
    fg_primary="#ebedf2",
    fg_secondary="#9da3b4",
    fg_disabled="#5e6472",
    accent="#284cb8",
    accent_light="#4772f5",
    border="#363a47",
    status_bg="#15171e",
    preview_canvas_rgb=(21, 23, 30),
    osd_bar_rgb=(19, 21, 27),
    osd_text_rgb=(238, 242, 250),
    osd_subtext_rgb=(145, 185, 255),
    view0_border_rgb=(71, 114, 245),
    view90_border_rgb=(235, 175, 75),
)

# OBS Studio Light 淺色主題 (Inverted Yami Palette for Light Desktops)
OBS_LIGHT_PALETTE = OBSThemePalette(
    name="淺色模式",
    is_dark=False,
    bg_window="#e4e6ec",
    bg_preview_well="#191b22",
    bg_dock="#f2f4f8",
    bg_dock_header="#d9dde7",
    bg_control="#dfe3ec",
    bg_control_hover="#cfd5e2",
    bg_control_active="#284cb8",
    bg_input="#ffffff",
    fg_primary="#1c1e26",
    fg_secondary="#4e5568",
    fg_disabled="#969db0",
    accent="#284cb8",
    accent_light="#3b66e6",
    border="#c2c8d6",
    status_bg="#d9dde7",
    preview_canvas_rgb=(32, 35, 44),
    osd_bar_rgb=(26, 29, 36),
    osd_text_rgb=(242, 245, 252),
    osd_subtext_rgb=(155, 198, 255),
    view0_border_rgb=(59, 102, 230),
    view90_border_rgb=(215, 145, 40),
)


def detect_system_dark_mode() -> bool:
    """
    自動偵測作業系統目前是否處於深色模式 (Dark Mode)：
      - Windows：讀取登錄檔 `HKCU\Software\Microsoft\Windows\CurrentVersion\Themes\Personalize` 的 `AppsUseLightTheme` (`0` = 深色, `1` = 淺色)
      - macOS：執行 `defaults read -g AppleInterfaceStyle` 檢查是否為 `Dark`
      - Linux：檢查環境變數 (`GTK_THEME`, `QT_STYLE_OVERRIDE`) 與 `gsettings get org.gnome.desktop.interface color-scheme`
      - 若在無桌面環境下無法判斷，預設回傳 `True` (OBS Yami 深色模式)。
    """
    # 支援環境變數覆寫 (方便自動化測試與自訂環境)
    env_override = os.environ.get("VRC_PSC_SYSTEM_DARK_MODE", "").strip().lower()
    if env_override in ("1", "true", "dark", "yes"):
        return True
    if env_override in ("0", "false", "light", "no"):
        return False

    if sys.platform == "win32":
        try:
            import winreg  # type: ignore
            key_path = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path) as key:
                try:
                    val, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
                    return int(val) == 0
                except FileNotFoundError:
                    val, _ = winreg.QueryValueEx(key, "SystemUsesLightTheme")
                    return int(val) == 0
        except Exception:
            return True

    if sys.platform == "darwin":
        try:
            proc = subprocess.run(
                ["defaults", "read", "-g", "AppleInterfaceStyle"],
                capture_output=True,
                text=True,
                timeout=1.5,
                check=False,
            )
            return proc.returncode == 0 and "dark" in (proc.stdout or "").strip().lower()
        except Exception:
            return True

    # Linux / FreeBSD / XDG Desktop
    for env_key in ("GTK_THEME", "QT_STYLE_OVERRIDE"):
        env_val = os.environ.get(env_key, "").strip().lower()
        if env_val:
            if "light" in env_val:
                return False
            if "dark" in env_val:
                return True

    try:
        proc = subprocess.run(
            ["gsettings", "get", "org.gnome.desktop.interface", "color-scheme"],
            capture_output=True,
            text=True,
            timeout=1.0,
            check=False,
        )
        if proc.returncode == 0 and proc.stdout:
            out = proc.stdout.strip().lower()
            if "prefer-dark" in out or "dark" in out:
                return True
            if "prefer-light" in out or "light" in out:
                return False
    except Exception:
        pass

    return True


def resolve_obs_palette(theme_mode: ThemeMode | str = ThemeMode.AUTO) -> OBSThemePalette:
    """根據選擇的 `ThemeMode` 或系統深淺色狀態回傳對應的 `OBSThemePalette`。"""
    try:
        mode = ThemeMode(theme_mode) if not isinstance(theme_mode, ThemeMode) else theme_mode
    except ValueError:
        mode = ThemeMode.AUTO

    if mode == ThemeMode.OBS_YAMI_DARK:
        return OBS_YAMI_DARK_PALETTE
    if mode == ThemeMode.OBS_LIGHT:
        return OBS_LIGHT_PALETTE
    return OBS_YAMI_DARK_PALETTE if detect_system_dark_mode() else OBS_LIGHT_PALETTE


def apply_win32_titlebar_dark_mode(hwnd: int, is_dark: bool) -> None:
    """在 Windows 10/11 上透過 DWM API 同步切換原生標題列的深色/淺色外觀。"""
    if sys.platform != "win32" or not hwnd:
        return
    try:
        dwmapi = ctypes.windll.dwmapi
        val = ctypes.c_int(1 if is_dark else 0)
        # DWMWA_USE_IMMERSIVE_DARK_MODE = 20 (Windows 11 / Win10 20H1+), fallback 19
        res = dwmapi.DwmSetWindowAttribute(ctypes.c_void_p(hwnd), 20, ctypes.byref(val), ctypes.sizeof(val))
        if res != 0:
            dwmapi.DwmSetWindowAttribute(ctypes.c_void_p(hwnd), 19, ctypes.byref(val), ctypes.sizeof(val))
    except Exception:
        pass


def disable_windows_background_throttling() -> bool:
    """
    解除 Windows 10/11 對背景執行緒與 OpenGL / Spout2 的節流策略 (EcoQoS / Power Throttling / Timer Coalescing)：
      1. 呼叫 `winmm.timeBeginPeriod(1)` 將系統計時器解析度鎖定為 1ms，防止切換至 VRChat 視窗時背景排程被合併降頻；
      2. 呼叫 `SetPriorityClass(..., ABOVE_NORMAL_PRIORITY_CLASS)` 提升程序排程優先權，防止被前景 3D 遊戲餓死；
      3. 呼叫 `SetProcessInformation(..., ProcessPowerThrottling)` 關閉 `EXECUTION_SPEED` 與 `IGNORE_TIMER_RESOLUTION` 省電節流；
      4. 設定 `__GL_Yield=0` 避免顯卡驅動在背景休眠 OpenGL 執行緒。
    """
    os.environ.setdefault("__GL_Yield", "0")
    if sys.platform != "win32":
        return False
    try:
        kernel32 = ctypes.windll.kernel32
        try:
            ctypes.windll.winmm.timeBeginPeriod(1)
        except Exception:
            pass

        current_proc = kernel32.GetCurrentProcess()
        # ABOVE_NORMAL_PRIORITY_CLASS = 0x00008000
        kernel32.SetPriorityClass(current_proc, 0x00008000)

        class PROCESS_POWER_THROTTLING_STATE(ctypes.Structure):
            _fields_ = [
                ("Version", ctypes.c_uint32),
                ("ControlMask", ctypes.c_uint32),
                ("StateMask", ctypes.c_uint32),
            ]

        # PROCESS_POWER_THROTTLING_EXECUTION_SPEED (0x1) | PROCESS_POWER_THROTTLING_IGNORE_TIMER_RESOLUTION (0x4)
        ppt = PROCESS_POWER_THROTTLING_STATE()
        ppt.Version = 1
        ppt.ControlMask = 0x1 | 0x4
        ppt.StateMask = 0x0  # 0 代表明確停用背景節流 (Disable Throttling)
        # ProcessPowerThrottling = 4
        kernel32.SetProcessInformation(
            current_proc,
            4,
            ctypes.byref(ppt),
            ctypes.sizeof(ppt),
        )
        return True
    except Exception:
        return False


# ============================================================================
# 1. 數學與線性插值換算模組 (Focal Length / Inverted Aperture / Exposure EV / 3D Math)
# ============================================================================

def clamp(value: float, low: float, high: float) -> float:
    """將數值限制在 [low, high] 範圍內。"""
    return max(float(low), min(float(high), float(value)))


def clamp01(value: float) -> float:
    """將數值限制在 [0.0, 1.0] 範圍內。"""
    return clamp(value, 0.0, 1.0)


def wrap_angle_180(angle_deg: float) -> float:
    """將角度正規化至 [-180.0, 180.0] 區間。"""
    a = (float(angle_deg) + 180.0) % 360.0 - 180.0
    return 180.0 if a == -180.0 and angle_deg > 0 else a


def lerp(min_val: float, max_val: float, t: float) -> float:
    """線性插值：根據歸一化參數 t (0.0~1.0) 計算對應的物理數值。"""
    t_clamped = clamp01(t)
    return float(min_val) + (float(max_val) - float(min_val)) * t_clamped


def inverse_lerp(min_val: float, max_val: float, value: float) -> float:
    """反向線性插值：根據物理數值計算歸一化參數 t (0.0~1.0)。"""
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
        roll = 0.0
    else:
        sin_rz = -cy * ux + sy * uz
        cos_rz = uy / cx
        roll = math.degrees(math.atan2(sin_rz, cos_rz))
    return (pitch, yaw, roll)


# ============================================================================
# 2. 原生輕量級 OSC 封包編解碼器與雙向控制器 (VRCPrismStudio OSC Protocol)
# ============================================================================

class ClientCameraType(str, Enum):
    """對應 VRCPrismStudio `CameraProperty.cs` 支援的鏡頭模式 (同時作為照片 IFD0 Model 名稱)。"""
    VRCLENS = "VRCLens"
    VIRTUALLENS2 = "VirtualLens2"
    INTEGRAL = "Integral"
    FLEXFISHEYE = "FlexFishEye"
    VRCHAT_NATIVE = "VRChatNative"


class FocusMode(str, Enum):
    """
    相機對焦模式 (Focus Modes)：
      - `Point AF`：單點對焦 (支援滑鼠左鍵點擊畫面設定對焦點 `ps_fx`/`ps_fy` 並顯示對焦方框)
      - `Face Detection`：人臉偵測自動對焦 (`VirtualLens2_AFMode = 1`)
      - `Selfie AF`：自拍自動對焦 (`VirtualLens2_AFMode = 2`)
      - `Manual Focus`：手動對焦 (激活下方 Focus 對焦距離控制條，亦支援點擊畫面輔助顯示對焦框)
    """
    POINT_AF = "Point AF"
    FACE_DETECTION = "Face Detection"
    SELFIE_AF = "Selfie AF"
    MANUAL_FOCUS = "Manual Focus"


class VL2Resolution(str, Enum):
    """
    VirtualLens2 內部渲染解析度 (`/avatar/parameters/VirtualLens2_Resolution`，Non-synchronized Read/Write)：
      - `0` -> FHD (1080p, 1920x1080)
      - `1` -> QHD (1440p, 2560x1440)
      - `2` -> 4K (2160p, 3840x2160)
      - `3` -> 8K (4320p, 7680x4320)
    """
    FHD_1080P = "FHD (1080p, 1920x1080)"
    QHD_1440P = "QHD (1440p, 2560x1440)"
    UHD_4K_2160P = "4K (2160p, 3840x2160)"
    UHD_8K_4320P = "8K (4320p, 7680x4320)"


class TransmitMode(str, Enum):
    """對應 VRCPrismStudio `StudioSystem.cs` 的發送頻率模式。"""
    VALUE_CHANGED = "ValueChanged"
    EVERY_FRAME = "EveryFrame"
    VALUE_CHANGED_WITH_EVERY_SECOND = "ValueChangedWithEverySecond"


def _osc_pad4(data: bytes) -> bytes:
    rem = len(data) % 4
    pad_len = 4 - rem if rem != 0 else 4
    return data + (b"\x00" * pad_len)


def encode_osc_message(address: str, *args: Any) -> bytes:
    if not address.startswith("/"):
        address = "/" + address
    addr_bytes = _osc_pad4(address.encode("utf-8"))

    type_tags = [","]
    arg_payloads: List[bytes] = []

    for arg in args:
        if isinstance(arg, bool):
            type_tags.append("T" if arg else "F")
        elif isinstance(arg, int):
            type_tags.append("i")
            arg_payloads.append(struct.pack(">i", arg))
        elif isinstance(arg, float):
            type_tags.append("f")
            arg_payloads.append(struct.pack(">f", arg))
        elif isinstance(arg, str):
            type_tags.append("s")
            arg_payloads.append(_osc_pad4(arg.encode("utf-8")))
        else:
            raise TypeError(f"不支援的 OSC 參數型別: {type(arg)}")

    tag_bytes = _osc_pad4("".join(type_tags).encode("ascii"))
    return addr_bytes + tag_bytes + b"".join(arg_payloads)


def _read_osc_string(buf: bytes, offset: int) -> Tuple[str, int]:
    end = buf.find(b"\x00", offset)
    if end == -1:
        raise ValueError("無效的 OSC 字串：缺少 null 結尾")
    s = buf[offset:end].decode("utf-8", errors="replace")
    next_offset = (end + 4) & ~3
    return s, next_offset


def decode_osc_packet(packet: bytes) -> List[Tuple[str, List[Any]]]:
    if not packet:
        return []
    if packet.startswith(b"#bundle\x00"):
        results: List[Tuple[str, List[Any]]] = []
        offset = 16
        while offset + 4 <= len(packet):
            elem_size = struct.unpack(">i", packet[offset:offset + 4])[0]
            offset += 4
            if elem_size <= 0 or offset + elem_size > len(packet):
                break
            elem_data = packet[offset:offset + elem_size]
            results.extend(decode_osc_packet(elem_data))
            offset += elem_size
        return results

    address, offset = _read_osc_string(packet, 0)
    if offset >= len(packet):
        return [(address, [])]
    type_tag, offset = _read_osc_string(packet, offset)
    if not type_tag.startswith(","):
        return [(address, [])]

    args: List[Any] = []
    for tag in type_tag[1:]:
        if tag == "f":
            val = struct.unpack(">f", packet[offset:offset + 4])[0]
            args.append(float(val))
            offset += 4
        elif tag == "i":
            val = struct.unpack(">i", packet[offset:offset + 4])[0]
            args.append(int(val))
            offset += 4
        elif tag == "T":
            args.append(True)
        elif tag == "F":
            args.append(False)
        elif tag == "N":
            args.append(None)
        elif tag == "s":
            s_val, offset = _read_osc_string(packet, offset)
            args.append(s_val)
        elif tag == "d":
            val = struct.unpack(">d", packet[offset:offset + 8])[0]
            args.append(float(val))
            offset += 8
    return [(address, args)]


@dataclass
class PrismCameraState:
    """保存 VRCPrismStudio 相機當前的完整狀態。"""
    zoom_radial: float = 0.38
    aperture_radial: float = 0.62
    focus_mode: FocusMode = FocusMode.POINT_AF
    vl2_resolution: VL2Resolution = VL2Resolution.FHD_1080P
    focus_radial: float = 0.25
    exposure_radial: float = 0.50  # 50% 對應 0.0 EV
    focus_x: float = 0.0           # 對焦點 X 座標 (-1.0 左 ~ +1.0 右)
    focus_y: float = 0.0           # 對焦點 Y 座標 (-1.0 下 ~ +1.0 上)
    focus_box_active: bool = False # 是否已在監看畫面上透過滑鼠點擊留下對焦方框
    incognito: bool = False

    pos_x: float = 0.0
    pos_y: float = 1.5
    pos_z: float = 2.0
    pitch_deg: float = 0.0
    yaw_deg: float = 180.0
    roll_deg: float = 0.0
    point_forward_distance: float = 50.0

    camera_root_pos_active: float = 1.0
    camera_root_rot_active: float = 1.0
    anchor_bone: str = "world"
    lookat_active: float = 0.0
    lookat_offset_x: float = 0.0
    lookat_offset_y: float = 0.0
    lookat_offset_z: float = 0.0


@dataclass
class HotkeyControlConfig:
    """WASD 移動、RF 高度、QE 翻滾、滑鼠滾輪焦距、右鍵 FPS 視角運鏡與全域靈敏度設定。"""
    sensitivity: float = 1.0
    min_sensitivity: float = 0.05
    max_sensitivity: float = 3.00
    wheel_sensitivity_step: float = 0.05
    move_speed_mps: float = 2.5
    sprint_multiplier: float = 3.0
    roll_speed_dps: float = 45.0
    wheel_zoom_step_radial: float = 0.04
    look_speed_dps: float = 60.0
    mouse_sensitivity: float = 0.22


class VRCPrismOSCController:
    """VRCPrismStudio 雙向 OSC 核心控制器。"""

    ZOOM_ADDRESS_MAP: Dict[ClientCameraType, str] = {
        ClientCameraType.VRCLENS: "/avatar/parameters/VRCLZoomRadial",
        ClientCameraType.VIRTUALLENS2: "/avatar/parameters/VirtualLens2_Zoom",
        ClientCameraType.INTEGRAL: "/avatar/parameters/Integral_Zoom",
        ClientCameraType.FLEXFISHEYE: "/avatar/parameters/FishEye_SensorSize",
        ClientCameraType.VRCHAT_NATIVE: "/usercamera/Zoom",
    }

    APERTURE_ADDRESS_MAP: Dict[ClientCameraType, str] = {
        ClientCameraType.VRCLENS: "/avatar/parameters/VRCLApertureRadial",
        ClientCameraType.VIRTUALLENS2: "/avatar/parameters/VirtualLens2_Aperture",
        ClientCameraType.INTEGRAL: "/avatar/parameters/Integral_Aperture",
        ClientCameraType.FLEXFISHEYE: "/avatar/parameters/FishEye_Aperture",
        ClientCameraType.VRCHAT_NATIVE: "/usercamera/Aperture",
    }

    FOCUS_ADDRESS_MAP: Dict[ClientCameraType, str] = {
        ClientCameraType.VRCLENS: "/avatar/parameters/VRCLFocusRadial",
        ClientCameraType.VIRTUALLENS2: "/avatar/parameters/VirtualLens2_Distance",
        ClientCameraType.INTEGRAL: "/avatar/parameters/Integral_Focus",
        ClientCameraType.FLEXFISHEYE: "/avatar/parameters/FishEye_FocusLength",
        ClientCameraType.VRCHAT_NATIVE: "/usercamera/FocalDistance",
    }

    EXPOSURE_ADDRESS_MAP: Dict[ClientCameraType, str] = {
        ClientCameraType.VRCLENS: "/avatar/parameters/VRCLExposureRadial",
        ClientCameraType.VIRTUALLENS2: "/avatar/parameters/VirtualLens2_Exposure",
        ClientCameraType.INTEGRAL: "/avatar/parameters/Integral_Exposure",
        ClientCameraType.FLEXFISHEYE: "/none",
        ClientCameraType.VRCHAT_NATIVE: "/usercamera/Exposure",
    }

    VL2_AF_MODE_VALUES: Dict[FocusMode, float] = {
        FocusMode.POINT_AF: 0.0,
        FocusMode.FACE_DETECTION: 1.0,
        FocusMode.SELFIE_AF: 2.0,
        FocusMode.MANUAL_FOCUS: 0.0,
    }

    VL2_RESOLUTION_VALUES: Dict[VL2Resolution, int] = {
        VL2Resolution.FHD_1080P: 0,
        VL2Resolution.QHD_1440P: 1,
        VL2Resolution.UHD_4K_2160P: 2,
        VL2Resolution.UHD_8K_4320P: 3,
    }

    VL2_INDEX_TO_RESOLUTION: Dict[int, VL2Resolution] = {
        0: VL2Resolution.FHD_1080P,
        1: VL2Resolution.QHD_1440P,
        2: VL2Resolution.UHD_4K_2160P,
        3: VL2Resolution.UHD_8K_4320P,
    }

    BONE_SUFFIXES = ("root", "head", "chest", "hips", "lhand", "rhand", "lfoot", "rfoot")

    def __init__(
        self,
        sender_ip: str = "127.0.0.1",
        sender_port: int = 9000,
        listen_ip: str = "127.0.0.1",
        listen_port: int = 9001,
        camera_type: ClientCameraType = ClientCameraType.VRCLENS,
        calibration: Optional[LensCalibrationConfig] = None,
        hotkey_config: Optional[HotkeyControlConfig] = None,
        on_state_updated: Optional[Callable[[PrismCameraState], None]] = None,
    ) -> None:
        self.sender_ip = sender_ip
        self.sender_port = int(sender_port)
        self.listen_ip = listen_ip
        self.listen_port = int(listen_port)
        self.camera_type = camera_type
        self.calibration = calibration or LensCalibrationConfig()
        self.hotkey_config = hotkey_config or HotkeyControlConfig()
        self.state = PrismCameraState()
        self.on_state_updated = on_state_updated

        self._tx_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._rx_sock: Optional[socket.socket] = None
        self._rx_thread: Optional[threading.Thread] = None
        self._running = False
        self._lock = threading.Lock()
        self._last_sent_values: Dict[str, Any] = {}
        self._recv_forward_vec = [0.0, 0.0, 50.0]
        self._recv_up_vec = [0.0, 1.0, 0.0]

    @property
    def current_focal_length_mm(self) -> float:
        with self._lock:
            return self.calibration.radial_to_focal_mm(self.state.zoom_radial)

    @property
    def current_aperture_f(self) -> float:
        with self._lock:
            return self.calibration.radial_to_aperture_f(self.state.aperture_radial)

    @property
    def current_aperture_slider_pos(self) -> float:
        """UI 顯示用的光圈滑條位置 (0.0 靠前 = 最小 f 值 min_aperture_f，1.0 靠後 = 最大 f 值 max_aperture_f)。"""
        with self._lock:
            return clamp01(1.0 - self.state.aperture_radial)

    def set_aperture_slider_pos(self, slider_pos: float, send_now: bool = True) -> float:
        """
        從 UI 光圈滑條位置 (0.0 靠前 = 最小 f 值，1.0 靠後 = 最大 f 值) 更新內部反向 OSC `aperture_radial` (`1.0 - slider_pos`)。
        """
        with self._lock:
            s_pos = clamp01(slider_pos)
            self.state.aperture_radial = clamp01(1.0 - s_pos)
            f_val = self.calibration.radial_to_aperture_f(self.state.aperture_radial)
        if send_now:
            self.send_camera_properties(immediate=True)
        return f_val

    @property
    def current_focus_distance_m(self) -> float:
        with self._lock:
            if self.state.focus_mode != FocusMode.MANUAL_FOCUS:
                return 0.0
            return self.calibration.radial_to_focus_m(self.state.focus_radial)

    @property
    def current_exposure_ev(self) -> float:
        with self._lock:
            return self.calibration.radial_to_exposure_ev(self.state.exposure_radial)

    def set_focal_length_mm(self, focal_mm: float, send_now: bool = True) -> float:
        with self._lock:
            self.state.zoom_radial = self.calibration.focal_mm_to_radial(focal_mm)
            radial = self.state.zoom_radial
        if send_now:
            self.send_camera_properties(immediate=True)
        return radial

    def set_aperture_f(self, aperture_f: float, send_now: bool = True) -> float:
        with self._lock:
            self.state.aperture_radial = self.calibration.aperture_f_to_radial(aperture_f)
            radial = self.state.aperture_radial
        if send_now:
            self.send_camera_properties(immediate=True)
        return radial

    def set_exposure_ev(self, exposure_ev: float, send_now: bool = True) -> float:
        with self._lock:
            self.state.exposure_radial = self.calibration.exposure_ev_to_radial(exposure_ev)
            radial = self.state.exposure_radial
        if send_now:
            self.send_camera_properties(immediate=True)
        return radial

    def set_focus_mode(self, mode: FocusMode | str, send_now: bool = True) -> FocusMode:
        """
        切換對焦模式：
          - 若切換至自動偵測模式 (`Face Detection` 或 `Selfie AF`)，自動關閉手動點擊對焦方框 (`focus_box_active = False`)。
        """
        resolved = FocusMode(mode) if not isinstance(mode, FocusMode) else mode
        with self._lock:
            self.state.focus_mode = resolved
            if resolved in (FocusMode.FACE_DETECTION, FocusMode.SELFIE_AF):
                self.state.focus_box_active = False
        if send_now:
            self.send_camera_properties(immediate=True)
        return resolved

    def set_vl2_resolution(self, resolution: VL2Resolution | str | int, send_now: bool = True) -> VL2Resolution:
        """
        設定 VirtualLens2 的內部渲染解析度 (`/avatar/parameters/VirtualLens2_Resolution`)：
          - `0` / `FHD (1080p, 1920x1080)`
          - `1` / `QHD (1440p, 2560x1440)`
          - `2` / `4K (2160p, 3840x2160)`
          - `3` / `8K (4320p, 7680x4320)`
        """
        if isinstance(resolution, VL2Resolution):
            resolved = resolution
        elif isinstance(resolution, int):
            resolved = self.VL2_INDEX_TO_RESOLUTION.get(int(resolution), VL2Resolution.FHD_1080P)
        else:
            resolved = VL2Resolution(resolution)
        with self._lock:
            self.state.vl2_resolution = resolved
        if send_now:
            self.send_camera_properties(immediate=True)
        return resolved

    def set_focus_radial(self, focus_radial: float, send_now: bool = True) -> float:
        with self._lock:
            self.state.focus_radial = clamp01(focus_radial)
            val = self.state.focus_radial
        if send_now:
            self.send_camera_properties(immediate=True)
        return val

    def set_focus_point_uv(self, u: float, v: float, send_now: bool = True) -> Optional[Tuple[float, float]]:
        """
        當處於手動指定對焦模式 (`Point AF` 或 `Manual Focus`) 時，
        根據監看畫面上的點擊位置 `u, v` (範圍 0.0~1.0，左上角為 0,0) 設定對焦點並留下對焦方框：
          - 換算為 VRCPrismStudio / VirtualLens2 的 `focus_x` (`-1.0 ~ +1.0`) 與 `focus_y` (`-1.0 ~ +1.0`)
          - 若當前為 `Face Detection` 或 `Selfie AF`，則忽略點擊 (回傳 `None`)。
        """
        with self._lock:
            if self.state.focus_mode not in (FocusMode.POINT_AF, FocusMode.MANUAL_FOCUS):
                return None
            u_clamped = clamp01(u)
            v_clamped = clamp01(v)
            fx = clamp(2.0 * u_clamped - 1.0, -1.0, 1.0)
            fy = clamp(1.0 - 2.0 * v_clamped, -1.0, 1.0)
            self.state.focus_x = fx
            self.state.focus_y = fy
            self.state.focus_box_active = True

        if send_now:
            self.send_camera_properties(immediate=True)
        return (fx, fy)

    def clear_focus_point(self, send_now: bool = True) -> None:
        """清除監看畫面上的對焦方框並將對焦點歸零。"""
        with self._lock:
            self.state.focus_x = 0.0
            self.state.focus_y = 0.0
            self.state.focus_box_active = False
        if send_now:
            self.send_camera_properties(immediate=True)

    def set_pose(
        self,
        pos_x: Optional[float] = None,
        pos_y: Optional[float] = None,
        pos_z: Optional[float] = None,
        pitch_deg: Optional[float] = None,
        yaw_deg: Optional[float] = None,
        roll_deg: Optional[float] = None,
        send_now: bool = True,
    ) -> None:
        with self._lock:
            if pos_x is not None:
                self.state.pos_x = float(pos_x)
            if pos_y is not None:
                self.state.pos_y = float(pos_y)
            if pos_z is not None:
                self.state.pos_z = float(pos_z)
            if pitch_deg is not None:
                self.state.pitch_deg = clamp(float(pitch_deg), -89.9, 89.9)
            if yaw_deg is not None:
                self.state.yaw_deg = wrap_angle_180(float(yaw_deg))
            if roll_deg is not None:
                self.state.roll_deg = wrap_angle_180(float(roll_deg))
        if send_now:
            self.send_camera_point(immediate=True)

    def reset_camera_pose(
        self,
        pos_x: float = 0.0,
        pos_y: float = 0.0,
        pos_z: float = 0.0,
        pitch_deg: float = 0.0,
        yaw_deg: float = 0.0,
        roll_deg: float = 0.0,
        send_now: bool = True,
    ) -> Tuple[float, float, float, float, float, float]:
        """
        一鍵重置相機 3D 位置 (`ps_x`, `ps_y`, `ps_z`) 與旋轉角度 (`Pitch`, `Yaw`, `Roll`) 至初始預設位置，
        並立即透過 OSC 發送相機座標與旋轉向量 (`ps_rx/ry/rz`, `ps_ux/uy/uz`) 至 VRChat。
        """
        with self._lock:
            self.state.pos_x = float(pos_x)
            self.state.pos_y = float(pos_y)
            self.state.pos_z = float(pos_z)
            self.state.pitch_deg = clamp(float(pitch_deg), -89.9, 89.9)
            self.state.yaw_deg = wrap_angle_180(float(yaw_deg))
            self.state.roll_deg = wrap_angle_180(float(roll_deg))
            fwd, up = euler_unity_to_vectors(
                self.state.pitch_deg,
                self.state.yaw_deg,
                self.state.roll_deg,
                forward_distance=self.state.point_forward_distance,
            )
            self._recv_forward_vec = [float(fwd[0]), float(fwd[1]), float(fwd[2])]
            self._recv_up_vec = [float(up[0]), float(up[1]), float(up[2])]
            pose = (
                self.state.pos_x,
                self.state.pos_y,
                self.state.pos_z,
                self.state.pitch_deg,
                self.state.yaw_deg,
                self.state.roll_deg,
            )
        if send_now:
            self.send_camera_point(immediate=True)
        return pose

    @property
    def current_sensitivity(self) -> float:
        with self._lock:
            return clamp(
                self.hotkey_config.sensitivity,
                self.hotkey_config.min_sensitivity,
                self.hotkey_config.max_sensitivity,
            )

    def set_sensitivity(self, sensitivity: float) -> float:
        """設定運鏡與視角靈敏度倍率 (範圍 `min_sensitivity` ~ `max_sensitivity`)。"""
        with self._lock:
            cfg = self.hotkey_config
            cfg.sensitivity = round(clamp(float(sensitivity), cfg.min_sensitivity, cfg.max_sensitivity), 3)
            return cfg.sensitivity

    def apply_ctrl_wheel_sensitivity(self, wheel_steps: float) -> float:
        """透過 `Ctrl + 滑鼠滾輪` 增加或減少靈敏度。"""
        with self._lock:
            cfg = self.hotkey_config
            new_val = cfg.sensitivity + float(wheel_steps) * cfg.wheel_sensitivity_step
            cfg.sensitivity = round(clamp(new_val, cfg.min_sensitivity, cfg.max_sensitivity), 3)
            return cfg.sensitivity

    def apply_keyboard_controls(
        self,
        pressed_keys: Set[str],
        dt: float,
        send_now: bool = True,
    ) -> Tuple[bool, bool]:
        if dt <= 0.0 or not pressed_keys:
            return (False, False)

        keys = {k.lower() for k in pressed_keys}
        cfg = self.hotkey_config
        sens_scale = clamp(cfg.sensitivity, cfg.min_sensitivity, cfg.max_sensitivity)
        speed_mult = cfg.sprint_multiplier if ("shift_l" in keys or "shift_r" in keys or "shift" in keys) else 1.0
        move_step = cfg.move_speed_mps * sens_scale * speed_mult * dt
        roll_step = cfg.roll_speed_dps * sens_scale * dt
        look_step = cfg.look_speed_dps * sens_scale * dt

        pose_changed = False
        lens_changed = False

        with self._lock:
            if "up" in keys:
                self.state.pitch_deg = clamp(self.state.pitch_deg - look_step, -89.9, 89.9)
                pose_changed = True
            if "down" in keys:
                self.state.pitch_deg = clamp(self.state.pitch_deg + look_step, -89.9, 89.9)
                pose_changed = True
            if "left" in keys:
                self.state.yaw_deg = wrap_angle_180(self.state.yaw_deg - look_step)
                pose_changed = True
            if "right" in keys:
                self.state.yaw_deg = wrap_angle_180(self.state.yaw_deg + look_step)
                pose_changed = True

            if "q" in keys:
                self.state.roll_deg = wrap_angle_180(self.state.roll_deg + roll_step)
                pose_changed = True
            if "e" in keys:
                self.state.roll_deg = wrap_angle_180(self.state.roll_deg - roll_step)
                pose_changed = True

            fwd_input = (1.0 if "w" in keys else 0.0) - (1.0 if "s" in keys else 0.0)
            right_input = (1.0 if "d" in keys else 0.0) - (1.0 if "a" in keys else 0.0)
            height_input = (1.0 if "r" in keys else 0.0) - (1.0 if "f" in keys else 0.0)

            if abs(fwd_input) > 1e-6 or abs(right_input) > 1e-6 or abs(height_input) > 1e-6:
                right_vec, _, fwd_vec = euler_unity_basis_vectors(
                    self.state.pitch_deg, self.state.yaw_deg, self.state.roll_deg
                )
                dx = (fwd_vec[0] * fwd_input + right_vec[0] * right_input) * move_step
                dy = (fwd_vec[1] * fwd_input + right_vec[1] * right_input + height_input) * move_step
                dz = (fwd_vec[2] * fwd_input + right_vec[2] * right_input) * move_step
                self.state.pos_x += dx
                self.state.pos_y += dy
                self.state.pos_z += dz
                pose_changed = True

        if send_now and pose_changed:
            self.send_camera_point(immediate=True)

        return (pose_changed, lens_changed)

    def apply_mouse_wheel_zoom(self, wheel_steps: float, send_now: bool = True) -> float:
        step = self.hotkey_config.wheel_zoom_step_radial
        with self._lock:
            self.state.zoom_radial = clamp01(self.state.zoom_radial + float(wheel_steps) * step)
            focal_mm = self.calibration.radial_to_focal_mm(self.state.zoom_radial)
        if send_now:
            self.send_camera_properties(immediate=True)
        return focal_mm

    def apply_mouse_look(self, delta_x: float, delta_y: float, send_now: bool = True) -> None:
        cfg = self.hotkey_config
        sens = cfg.mouse_sensitivity * clamp(cfg.sensitivity, cfg.min_sensitivity, cfg.max_sensitivity)
        with self._lock:
            self.state.yaw_deg = wrap_angle_180(self.state.yaw_deg + float(delta_x) * sens)
            self.state.pitch_deg = clamp(self.state.pitch_deg + float(delta_y) * sens, -89.9, 89.9)
        if send_now:
            self.send_camera_point(immediate=True)

    def build_camera_point_messages(self) -> List[Tuple[str, Tuple[Any, ...]]]:
        with self._lock:
            px, py, pz = self.state.pos_x, self.state.pos_y, self.state.pos_z
            pitch, yaw, roll = self.state.pitch_deg, self.state.yaw_deg, self.state.roll_deg
            dist = self.state.point_forward_distance
            cam_type = self.camera_type

        fwd, up = euler_unity_to_vectors(pitch, yaw, roll, forward_distance=dist)
        messages: List[Tuple[str, Tuple[Any, ...]]] = [
            ("/avatar/parameters/ps_x", (float(px),)),
            ("/avatar/parameters/ps_y", (float(py),)),
            ("/avatar/parameters/ps_z", (float(pz),)),
            ("/avatar/parameters/ps_rx", (float(fwd[0]),)),
            ("/avatar/parameters/ps_ry", (float(fwd[1]),)),
            ("/avatar/parameters/ps_rz", (float(fwd[2]),)),
            ("/avatar/parameters/ps_ux", (float(up[0]),)),
            ("/avatar/parameters/ps_uy", (float(up[1]),)),
            ("/avatar/parameters/ps_uz", (float(up[2]),)),
        ]
        if cam_type == ClientCameraType.VRCHAT_NATIVE:
            messages.append(
                ("/usercamera/Pose", (float(px), float(py), float(pz), float(pitch), float(yaw), float(roll)))
            )
        return messages

    def build_camera_property_messages(self) -> List[Tuple[str, Tuple[Any, ...]]]:
        """依據 `CameraProperty.cs` 建立焦距、光圈、曝光、對焦模式與對焦點 (`ps_fx`/`ps_fy`) OSC 訊息列表。"""
        with self._lock:
            s = dataclasses.replace(self.state)
            cam_type = self.camera_type
            cal = dataclasses.replace(self.calibration)

        zoom_addr = self.ZOOM_ADDRESS_MAP[cam_type]
        aperture_addr = self.APERTURE_ADDRESS_MAP[cam_type]
        focus_addr = self.FOCUS_ADDRESS_MAP[cam_type]
        exposure_addr = self.EXPOSURE_ADDRESS_MAP[cam_type]

        effective_focus_radial = clamp01(s.focus_radial) if s.focus_mode == FocusMode.MANUAL_FOCUS else 0.0

        if cam_type == ClientCameraType.VRCHAT_NATIVE:
            zoom_val = cal.radial_to_focal_mm(s.zoom_radial)
            aperture_val = cal.radial_to_aperture_f(s.aperture_radial)
            focus_val = cal.radial_to_focus_m(effective_focus_radial)
            exposure_val = cal.radial_to_exposure_ev(s.exposure_radial)
        else:
            zoom_val = clamp01(s.zoom_radial)
            aperture_val = clamp01(s.aperture_radial)
            focus_val = effective_focus_radial
            exposure_val = clamp01(s.exposure_radial)

        vl2_af_mode_val = self.VL2_AF_MODE_VALUES.get(s.focus_mode, 0.0)
        vl2_res_val = self.VL2_RESOLUTION_VALUES.get(s.vl2_resolution, 0)
        integral_focus_mode_val = 1 if s.focus_mode == FocusMode.MANUAL_FOCUS else 0
        touch_override = 1.0 if (s.focus_box_active and s.focus_mode in (FocusMode.POINT_AF, FocusMode.MANUAL_FOCUS)) else 0.0

        messages: List[Tuple[str, Tuple[Any, ...]]] = [
            (zoom_addr, (float(zoom_val),)),
            (aperture_addr, (float(aperture_val),)),
            (focus_addr, (float(focus_val),)),
            ("/avatar/parameters/VirtualLens2_AFMode", (float(vl2_af_mode_val),)),
            ("/avatar/parameters/VirtualLens2_Resolution", (int(vl2_res_val),)),
            ("/avatar/parameters/Integral_FocusMode", (int(integral_focus_mode_val),)),
            ("/avatar/parameters/ps_fx", (float(s.focus_x),)),
            ("/avatar/parameters/ps_fy", (float(s.focus_y),)),
            ("/avatar/parameters/VirtualLens2_TouchOverride", (float(touch_override),)),
            ("/avatar/parameters/VirtualLens2_TouchOverrideX", (float(s.focus_x),)),
            ("/avatar/parameters/VirtualLens2_TouchOverrideY", (float(s.focus_y),)),
            ("/avatar/parameters/ps_incognito", (bool(s.incognito),)),
            ("/avatar/parameters/ps_rp", (float(s.camera_root_pos_active),)),
            ("/avatar/parameters/ps_rr", (float(s.camera_root_rot_active),)),
            ("/avatar/parameters/ps_l", (float(s.lookat_active),)),
            ("/avatar/parameters/ps_lx", (float(s.lookat_offset_x),)),
            ("/avatar/parameters/ps_ly", (float(s.lookat_offset_y),)),
            ("/avatar/parameters/ps_lz", (float(s.lookat_offset_z),)),
        ]
        if exposure_addr != "/none":
            messages.append((exposure_addr, (float(exposure_val),)))

        for bone in self.BONE_SUFFIXES:
            active_val = 1.0 if s.anchor_bone == bone else 0.0
            messages.append((f"/avatar/parameters/ps_rp_{bone}", (active_val,)))
            messages.append((f"/avatar/parameters/ps_rr_{bone}", (active_val,)))

        return messages

    def _send_messages(self, messages: List[Tuple[str, Tuple[Any, ...]]], immediate: bool) -> int:
        sent_count = 0
        target = (self.sender_ip, self.sender_port)
        for addr, args in messages:
            if not immediate and self._last_sent_values.get(addr) == args:
                continue
            pkt = encode_osc_message(addr, *args)
            self._tx_sock.sendto(pkt, target)
            self._last_sent_values[addr] = args
            sent_count += 1
        return sent_count

    def send_camera_point(self, immediate: bool = True) -> int:
        return self._send_messages(self.build_camera_point_messages(), immediate=immediate)

    def send_camera_properties(self, immediate: bool = True) -> int:
        return self._send_messages(self.build_camera_property_messages(), immediate=immediate)

    def send_all(self, immediate: bool = True) -> int:
        c1 = self.send_camera_point(immediate=immediate)
        c2 = self.send_camera_properties(immediate=immediate)
        return c1 + c2

    def trigger_vrchat_capture(self) -> None:
        pkt_true = encode_osc_message("/usercamera/Capture", True)
        self._tx_sock.sendto(pkt_true, (self.sender_ip, self.sender_port))

    def enable_vrchat_spout_stream(self, enabled: bool = True) -> None:
        pkt = encode_osc_message("/usercamera/Streaming", bool(enabled))
        self._tx_sock.sendto(pkt, (self.sender_ip, self.sender_port))

    def handle_incoming_osc(self, address: str, args: List[Any]) -> bool:
        if not args:
            return False
        val = args[0]
        updated = False

        with self._lock:
            if address in (
                "/avatar/parameters/VRCLZoomRadial",
                "/avatar/parameters/VirtualLens2_Zoom",
                "/avatar/parameters/Integral_Zoom",
                "/avatar/parameters/FishEye_SensorSize",
            ):
                self.state.zoom_radial = clamp01(float(val))
                updated = True
            elif address == "/usercamera/Zoom":
                self.state.zoom_radial = self.calibration.focal_mm_to_radial(float(val))
                updated = True
            elif address in (
                "/avatar/parameters/VRCLApertureRadial",
                "/avatar/parameters/VirtualLens2_Aperture",
                "/avatar/parameters/Integral_Aperture",
                "/avatar/parameters/FishEye_Aperture",
            ):
                self.state.aperture_radial = clamp01(float(val))
                updated = True
            elif address == "/usercamera/Aperture":
                self.state.aperture_radial = self.calibration.aperture_f_to_radial(float(val))
                updated = True
            elif address in (
                "/avatar/parameters/VRCLFocusRadial",
                "/avatar/parameters/VirtualLens2_Distance",
                "/avatar/parameters/Integral_Focus",
                "/avatar/parameters/FishEye_FocusLength",
            ):
                f_val = clamp01(float(val))
                self.state.focus_radial = f_val
                if f_val > 1e-4:
                    self.state.focus_mode = FocusMode.MANUAL_FOCUS
                updated = True
            elif address == "/avatar/parameters/VirtualLens2_AFMode":
                mode_idx = int(round(float(val)))
                if mode_idx == 0 and self.state.focus_mode != FocusMode.MANUAL_FOCUS:
                    self.state.focus_mode = FocusMode.POINT_AF
                elif mode_idx == 1:
                    self.state.focus_mode = FocusMode.FACE_DETECTION
                    self.state.focus_box_active = False
                elif mode_idx == 2:
                    self.state.focus_mode = FocusMode.SELFIE_AF
                    self.state.focus_box_active = False
                updated = True
            elif address == "/avatar/parameters/VirtualLens2_Resolution":
                res_idx = int(round(float(val)))
                if res_idx in self.VL2_INDEX_TO_RESOLUTION:
                    self.state.vl2_resolution = self.VL2_INDEX_TO_RESOLUTION[res_idx]
                    updated = True
            elif address == "/avatar/parameters/ps_fx":
                self.state.focus_x = clamp(float(val), -1.0, 1.0)
                updated = True
            elif address == "/avatar/parameters/ps_fy":
                self.state.focus_y = clamp(float(val), -1.0, 1.0)
                updated = True
            elif address in (
                "/avatar/parameters/VRCLExposureRadial",
                "/avatar/parameters/VirtualLens2_Exposure",
                "/avatar/parameters/Integral_Exposure",
            ):
                self.state.exposure_radial = clamp01(float(val))
                updated = True
            elif address == "/usercamera/Exposure":
                self.state.exposure_radial = self.calibration.exposure_ev_to_radial(float(val))
                updated = True
            elif address == "/avatar/parameters/ps_x":
                self.state.pos_x = float(val)
                updated = True
            elif address == "/avatar/parameters/ps_y":
                self.state.pos_y = float(val)
                updated = True
            elif address == "/avatar/parameters/ps_z":
                self.state.pos_z = float(val)
                updated = True
            elif address in ("/avatar/parameters/ps_rx", "/avatar/parameters/ps_ry", "/avatar/parameters/ps_rz"):
                idx = {"ps_rx": 0, "ps_ry": 1, "ps_rz": 2}[address.rsplit("/", 1)[-1]]
                self._recv_forward_vec[idx] = float(val)
                pitch, yaw, roll = vectors_to_euler_unity(
                    tuple(self._recv_forward_vec), tuple(self._recv_up_vec)  # type: ignore[arg-type]
                )
                self.state.pitch_deg, self.state.yaw_deg, self.state.roll_deg = pitch, yaw, roll
                updated = True
            elif address in ("/avatar/parameters/ps_ux", "/avatar/parameters/ps_uy", "/avatar/parameters/ps_uz"):
                idx = {"ps_ux": 0, "ps_uy": 1, "ps_uz": 2}[address.rsplit("/", 1)[-1]]
                self._recv_up_vec[idx] = float(val)
                pitch, yaw, roll = vectors_to_euler_unity(
                    tuple(self._recv_forward_vec), tuple(self._recv_up_vec)  # type: ignore[arg-type]
                )
                self.state.pitch_deg, self.state.yaw_deg, self.state.roll_deg = pitch, yaw, roll
                updated = True

            snapshot = dataclasses.replace(self.state) if updated else None

        if updated and snapshot is not None and self.on_state_updated is not None:
            self.on_state_updated(snapshot)
        return updated

    def start_listener(self) -> None:
        if self._running:
            return
        self._rx_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._rx_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._rx_sock.bind((self.listen_ip, self.listen_port))
        self._rx_sock.settimeout(0.2)
        self._running = True
        self._rx_thread = threading.Thread(target=self._listen_loop, daemon=True)
        self._rx_thread.start()

    def _listen_loop(self) -> None:
        while self._running and self._rx_sock is not None:
            try:
                data, _ = self._rx_sock.recvfrom(65535)
                for addr, args in decode_osc_packet(data):
                    self.handle_incoming_osc(addr, args)
            except socket.timeout:
                continue
            except OSError:
                break

    def stop(self) -> None:
        self._running = False
        if self._rx_sock is not None:
            try:
                self._rx_sock.close()
            except OSError:
                pass
            self._rx_sock = None
        if self._rx_thread is not None and self._rx_thread.is_alive():
            self._rx_thread.join(timeout=1.0)
        try:
            self._tx_sock.close()
        except OSError:
            pass


# ============================================================================
# 3. Spout2 畫面捕獲器、點擊對焦座標轉換與 UTF-8 0°/90° 雙視角渲染引擎
# ============================================================================

class GuideLineType(str, Enum):
    """攝影構圖參考線類型。"""
    NONE = "無參考線 (Off)"
    RULE_OF_THIRDS = "三分法九宮格 (Rule of Thirds)"
    GOLDEN_RATIO = "黃金分割線 (Phi 1:0.618:1)"
    DIAGONALS = "對角線構圖 (Diagonals)"
    CROSSHAIR = "中心十字準星 (Crosshair)"
    ALL = "全部顯示 (All Guides)"


@dataclass
class OverlaySettings:
    """畫面疊加輸出開關設定。"""
    show_histogram: bool = True
    guide_type: GuideLineType = GuideLineType.RULE_OF_THIRDS
    show_safe_area: bool = False
    show_crosshair: bool = False
    show_hud_info: bool = True
    dual_view_0_and_90: bool = True
    guide_opacity: float = 0.65


@dataclass
class ViewportSubRects:
    """記錄當前預覽畫布中 0° 視窗與 90° 視窗的像素邊界，供滑鼠左鍵點擊對焦精準換算座標。"""
    rect_0: Tuple[int, int, int, int] = (0, 0, 0, 0)   # (x, y, w, h)
    rect_90: Tuple[int, int, int, int] = (0, 0, 0, 0)  # (x, y, w, h)
    dual_mode: bool = True

    def map_click_to_uv(self, click_x: int, click_y: int) -> Optional[Tuple[float, float]]:
        """
        將畫布上的滑鼠點擊像素座標 `(click_x, click_y)` 轉換為原始 0° 畫面的正規化 `(u, v)` 座標 (`[0.0, 1.0]`)：
          - 若點擊在 0° 橫向視窗內：`u = (x - x0) / w0`, `v = (y - y0) / h0`
          - 若點擊在 90° 逆時針旋轉視窗內：`u_90 = (x - x90) / w90`, `v_90 = (y - y90) / h90`
            反推回 0° 畫面：`u = 1.0 - v_90`, `v = u_90`
        """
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


LAST_VIEWPORT_RECTS = ViewportSubRects()


class _Win32GLContext:
    """
    在 Windows 環境下建立獨立的 1x1 隱藏背景視窗與 OpenGL Context 供 `SpoutGL` 使用：
      - 徹底與 Tkinter 可見視窗 (`video_label` / `root`) 的 GDI `HDC` 隔離，
        避免拖曳視窗或將視窗從螢幕外移入中間時引發 OpenGL 雙緩衝區與 GDI 重繪的剪裁區 (Clip Region) 鎖定卡頓。
      - 僅在當前執行緒尚未綁定 Context 時呼叫 `wglMakeCurrent`，消除每幀重複切換 Context 的管線停頓。
    """

    def __init__(self, hwnd: Optional[int] = None) -> None:
        self.hwnd = hwnd
        self._dummy_hwnd: Optional[int] = None
        self.hdc: Optional[int] = None
        self.hglrc: Optional[int] = None
        self.initialized = False

    def ensure_current(self, hwnd: Optional[int] = None) -> bool:
        if sys.platform != "win32":
            return False
        try:
            opengl32 = ctypes.windll.opengl32
            if self.initialized and self.hglrc:
                if opengl32.wglGetCurrentContext() == self.hglrc:
                    return True
                ctypes.windll.opengl32.wglMakeCurrent(self.hdc, self.hglrc)
                return True

            user32 = ctypes.windll.user32
            gdi32 = ctypes.windll.gdi32
            kernel32 = ctypes.windll.kernel32

            if opengl32.wglGetCurrentContext() != 0:
                self.initialized = True
                return True

            # 建立位於螢幕 (0, 0) 的 1x1 極透明穿透 ToolWindow 作為 OpenGL Context 載體：
            # 1) 不使用 (-32000, -32000) 最小化座標，防止切換至 VRChat 前景時顯卡驅動判定視窗被遮擋/最小化而凍結 WGL_NV_DX_interop (Spout2)；
            # 2) 與 Tkinter 主視窗完全獨立，拖動主視窗時絕不觸發 OpenGL / GDI 剪裁區互鎖。
            WS_POPUP = 0x80000000
            WS_VISIBLE = 0x10000000
            WS_EX_TOPMOST = 0x00000008
            WS_EX_TRANSPARENT = 0x00000020
            WS_EX_TOOLWINDOW = 0x00000080
            WS_EX_LAYERED = 0x00080000
            WS_EX_NOACTIVATE = 0x08000000
            hinst = kernel32.GetModuleHandleW(None)
            dummy_hwnd = user32.CreateWindowExW(
                WS_EX_TOPMOST | WS_EX_TRANSPARENT | WS_EX_TOOLWINDOW | WS_EX_LAYERED | WS_EX_NOACTIVATE,
                "STATIC",
                "VRCPSC_ActiveGL",
                WS_POPUP | WS_VISIBLE,
                0,
                0,
                1,
                1,
                0,
                0,
                hinst,
                0,
            )
            if dummy_hwnd:
                try:
                    # LWA_ALPHA = 0x2, alpha = 1 (肉眼完全不可見且滑鼠完全穿透，但 GPU 驅動視為螢幕前景常駐可見表面)
                    user32.SetLayeredWindowAttributes(dummy_hwnd, 0, 1, 0x2)
                except Exception:
                    pass
            target_hwnd = dummy_hwnd or hwnd or self.hwnd or user32.GetDesktopWindow()
            hdc = user32.GetDC(target_hwnd)
            if not hdc:
                return False

            class PIXELFORMATDESCRIPTOR(ctypes.Structure):
                _fields_ = [
                    ("nSize", ctypes.c_ushort),
                    ("nVersion", ctypes.c_ushort),
                    ("dwFlags", ctypes.c_uint),
                    ("iPixelType", ctypes.c_ubyte),
                    ("cColorBits", ctypes.c_ubyte),
                    ("cRedBits", ctypes.c_ubyte),
                    ("cRedShift", ctypes.c_ubyte),
                    ("cGreenBits", ctypes.c_ubyte),
                    ("cGreenShift", ctypes.c_ubyte),
                    ("cBlueBits", ctypes.c_ubyte),
                    ("cBlueShift", ctypes.c_ubyte),
                    ("cAlphaBits", ctypes.c_ubyte),
                    ("cAlphaShift", ctypes.c_ubyte),
                    ("cAccumBits", ctypes.c_ubyte),
                    ("cAccumRedBits", ctypes.c_ubyte),
                    ("cAccumGreenBits", ctypes.c_ubyte),
                    ("cAccumBlueBits", ctypes.c_ubyte),
                    ("cAccumAlphaBits", ctypes.c_ubyte),
                    ("cDepthBits", ctypes.c_ubyte),
                    ("cStencilBits", ctypes.c_ubyte),
                    ("cAuxBuffers", ctypes.c_ubyte),
                    ("iLayerType", ctypes.c_ubyte),
                    ("bReserved", ctypes.c_ubyte),
                    ("dwLayerMask", ctypes.c_uint),
                    ("dwVisibleMask", ctypes.c_uint),
                    ("dwDamageMask", ctypes.c_uint),
                ]

            pfd = PIXELFORMATDESCRIPTOR()
            pfd.nSize = ctypes.sizeof(PIXELFORMATDESCRIPTOR)
            pfd.nVersion = 1
            pfd.dwFlags = 0x00000004 | 0x00000020  # PFD_DRAW_TO_WINDOW | PFD_SUPPORT_OPENGL (單緩衝離屏讀取最快)
            pfd.iPixelType = 0
            pfd.cColorBits = 32
            pfd.cAlphaBits = 8
            pfd.cDepthBits = 16

            pf = gdi32.ChoosePixelFormat(hdc, ctypes.byref(pfd))
            if pf:
                gdi32.SetPixelFormat(hdc, pf, ctypes.byref(pfd))

            hglrc = opengl32.wglCreateContext(hdc)
            if hglrc and opengl32.wglMakeCurrent(hdc, hglrc):
                self._dummy_hwnd = dummy_hwnd
                self.hwnd = target_hwnd
                self.hdc = hdc
                self.hglrc = hglrc
                self.initialized = True
                return True
        except Exception:
            pass
        return False

    def release(self) -> None:
        if sys.platform == "win32":
            if self.hglrc:
                try:
                    ctypes.windll.opengl32.wglMakeCurrent(0, 0)
                    ctypes.windll.opengl32.wglDeleteContext(self.hglrc)
                except Exception:
                    pass
                self.hglrc = None
            if self._dummy_hwnd:
                try:
                    if self.hdc:
                        ctypes.windll.user32.ReleaseDC(self._dummy_hwnd, self.hdc)
                    ctypes.windll.user32.DestroyWindow(self._dummy_hwnd)
                except Exception:
                    pass
                self._dummy_hwnd = None
                self.hdc = None
            self.initialized = False


class Spout2FrameReceiver:
    """
    高效能零拷貝 Spout2 畫面捕獲器：
      - 連線穩定後不再每幀呼叫 `getSenderList()` 鎖定共享記憶體 (僅於未連線時每 1.5 秒掃描一次)
      - 直接使用預先配置的連續 `np.ndarray (H, W, 4)` 緩衝區接收 OpenGL RGBA 紋理，並以 `::16` 稀疏抽樣取代全緩衝區掃描
      - 直接回傳 `rgba[:, :, :3]` 視圖供 OpenCV SIMD 縮放使用，消除每幀數 MB 的多餘記憶體複製。
    """

    PREFERRED_VRC_SENDERS = ("VRCSender1", "VRCSender2", "VRCSender3", "VRCSender4", "VRChat", "VL2_Spout")

    def __init__(self, sender_name: str = "VRCSender1", width: int = 640, height: int = 360) -> None:
        self.sender_name = sender_name
        self.connected_sender: str = ""
        self.width = width
        self.height = height
        self.is_receiving_live = False

        self._gl_ctx = _Win32GLContext()
        self._spout: Any = None
        self._rgba_buf: Optional[np.ndarray] = None
        self._last_valid_frame: Optional[np.ndarray] = None
        self._frame_idx = 0
        self._hwnd: Optional[int] = None
        self._last_sender_scan_ts: float = 0.0
        self._grid_cache: Optional[Tuple[int, int, np.ndarray, np.ndarray]] = None

        self._init_spout()

    def bind_window_handle(self, hwnd: int) -> None:
        self._hwnd = hwnd
        self._gl_ctx.ensure_current(hwnd)

    def _init_spout(self) -> None:
        if not HAS_SPOUTGL:
            return
        try:
            self._gl_ctx.ensure_current(self._hwnd)
            if self._spout is not None:
                try:
                    self._spout.releaseReceiver()
                except Exception:
                    pass
            self._spout = SpoutGL.SpoutReceiver()
            if self.sender_name and self.sender_name.lower() != "auto":
                self.connected_sender = self.sender_name
                self._spout.setReceiverName(self.sender_name)
        except Exception:
            self._spout = None

    def list_available_senders(self) -> List[str]:
        if self._spout is None:
            return []
        try:
            self._gl_ctx.ensure_current(self._hwnd)
            if hasattr(self._spout, "getSenderList"):
                senders = list(self._spout.getSenderList() or [])
                return [str(s) for s in senders if s]
        except Exception:
            pass
        return []

    def auto_select_vrc_sender(self) -> Optional[str]:
        senders = self.list_available_senders()
        if not senders:
            return None
        for pref in self.PREFERRED_VRC_SENDERS:
            if pref in senders:
                return pref
        for s in senders:
            if "vrc" in s.lower() or "spout" in s.lower() or "prism" in s.lower():
                return s
        return senders[0]

    def set_sender_name(self, sender_name: str) -> None:
        self.sender_name = sender_name.strip()
        self.connected_sender = ""
        self._rgba_buf = None
        self.is_receiving_live = False
        self._last_sender_scan_ts = 0.0
        self._init_spout()

    def receive_frame(
        self,
        focal_mm: float = 50.0,
        aperture_f: float = 2.8,
        camera_pose: Tuple[float, float, float, float, float, float] = (0.0, 1.5, 2.0, 0.0, 180.0, 0.0),
        exposure_ev: float = 0.0,
    ) -> np.ndarray:
        if self._spout is not None:
            try:
                self._gl_ctx.ensure_current(self._hwnd)

                # 僅在尚未成功接收畫面時，每 1.5 秒探測一次發送端列表 (避免每幀呼叫 getSenderList 造成卡頓)
                now = time.perf_counter()
                if not self.is_receiving_live and (now - self._last_sender_scan_ts) >= 1.5:
                    self._last_sender_scan_ts = now
                    available = self.list_available_senders()
                    if available:
                        target_name = self.sender_name
                        if not target_name or target_name.lower() == "auto" or target_name not in available:
                            picked = self.auto_select_vrc_sender()
                            if picked and picked != self.connected_sender:
                                self.connected_sender = picked
                                self._spout.setReceiverName(picked)
                                self._rgba_buf = None
                        elif target_name != self.connected_sender:
                            self.connected_sender = target_name
                            self._spout.setReceiverName(target_name)
                            self._rgba_buf = None

                if self._rgba_buf is None or self._rgba_buf.shape[:2] != (self.height, self.width):
                    self._rgba_buf = np.empty((self.height, self.width, 4), dtype=np.uint8)

                gl_rgba = getattr(SpoutGL.enums, "GL_RGBA", 0x1908)
                ok = self._spout.receiveImage(memoryview(self._rgba_buf), gl_rgba, False, 0)
                if ok:
                    if self._spout.isUpdated():
                        new_w = int(self._spout.getSenderWidth())
                        new_h = int(self._spout.getSenderHeight())
                        if new_w > 0 and new_h > 0 and (new_w != self.width or new_h != self.height):
                            self.width, self.height = new_w, new_h
                            self._rgba_buf = np.empty((self.height, self.width, 4), dtype=np.uint8)
                            self._spout.receiveImage(memoryview(self._rgba_buf), gl_rgba, False, 0)

                    # 以 16x16 稀疏取樣快速判斷緩衝區非全黑 (僅檢查 <0.4% 像素，耗時 <0.02ms)
                    if bool(np.any(self._rgba_buf[::16, ::16, :3])):
                        rgb_view = self._rgba_buf[:, :, :3]
                        self._last_valid_frame = rgb_view
                        self.is_receiving_live = True
                        return rgb_view

                if self._last_valid_frame is not None and self.is_receiving_live:
                    return self._last_valid_frame
            except Exception:
                self.is_receiving_live = False

        self.is_receiving_live = False
        return self._generate_preview_frame(focal_mm, aperture_f, camera_pose, exposure_ev)

    def _generate_preview_frame(
        self,
        focal_mm: float,
        aperture_f: float,
        camera_pose: Tuple[float, float, float, float, float, float],
        exposure_ev: float = 0.0,
    ) -> np.ndarray:
        self._frame_idx += 1
        h, w = self.height, self.width
        px, py, pz, pitch, yaw, roll = camera_pose

        if self._grid_cache is None or self._grid_cache[:2] != (h, w):
            yg = np.linspace(-0.5, 0.5, h, dtype=np.float32)[:, None]
            xg = np.linspace(-0.5, 0.5, w, dtype=np.float32)[None, :]
            self._grid_cache = (h, w, yg, xg)
        y_grid, x_grid = self._grid_cache[2], self._grid_cache[3]

        roll_rad = math.radians(roll)
        cr, sr = math.cos(roll_rad), math.sin(roll_rad)
        rx_grid = x_grid * cr - y_grid * sr
        ry_grid = x_grid * sr + y_grid * cr

        zoom_scale = max(0.3, min(3.5, focal_mm / 50.0))
        shift_x = ((yaw - 180.0) / 90.0) * 0.25 + px * 0.04
        shift_y = (pitch / 45.0) * 0.25 - (py - 1.5) * 0.04

        cx = (rx_grid - shift_x) / zoom_scale
        cy = (ry_grid - shift_y) / zoom_scale
        r2 = cx * cx + cy * cy

        bokeh_radius = max(0.02, min(0.18, 0.22 / max(1.0, math.sqrt(aperture_f))))
        wave = 0.5 + 0.5 * np.sin((cx * 8.0 + pz * 0.5 + self._frame_idx * 0.04)) * np.cos(cy * 8.0)

        ev_gain = float(2.0 ** (exposure_ev * 0.35))
        r_ch = np.clip((28 + 110 * (0.5 - ry_grid) + 75 * wave * np.exp(-r2 / (bokeh_radius * 4.0))) * ev_gain, 0, 255)
        g_ch = np.clip((38 + 125 * (0.5 + ry_grid) + 90 * np.exp(-r2 / (bokeh_radius * 3.0))) * ev_gain, 0, 255)
        b_ch = np.clip((68 + 140 * (0.5 + rx_grid) + 60 * wave) * ev_gain, 0, 255)

        frame = np.stack([r_ch, g_ch, b_ch], axis=-1).astype(np.uint8)
        return frame

    def close(self) -> None:
        if self._spout is not None:
            try:
                self._spout.releaseReceiver()
            except Exception:
                pass
            self._spout = None
        self._gl_ctx.release()


def _draw_focus_reticle_box(
    view_rgb: np.ndarray,
    u: float,
    v: float,
) -> None:
    """在 `view_rgb` 的正規化位置 `(u, v)` 繪製相機風格的對焦方框 (AF Focus Reticle Box)。"""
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

    # 先畫深色外陰影確保在亮部清晰可見，再畫翠綠色對焦框線與中心準星點
    shadow = (15, 25, 15)
    fg = (40, 255, 120)

    # 上下左右外框暗線
    view_rgb[y0 - 1:y0 + 1, x0:x1 + 1] = shadow
    view_rgb[y1:y1 + 2, x0:x1 + 1] = shadow
    view_rgb[y0:y1 + 1, x0 - 1:x0 + 1] = shadow
    view_rgb[y0:y1 + 1, x1:x1 + 2] = shadow

    # 四角加粗L型對焦框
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

    # 中心十字小點
    c_arm = max(2, half // 5)
    view_rgb[cy, max(0, cx - c_arm):min(w, cx + c_arm + 1)] = fg
    view_rgb[max(0, cy - c_arm):min(h, cy + c_arm + 1), cx] = fg


_HEADER_STRIP_CACHE: Dict[Tuple[int, int, int, Tuple[int, int, int]], np.ndarray] = {}
_OSD_STRIP_CACHE: Dict[Tuple[int, int, str, str, Tuple[int, int, int], Tuple[int, int, int], Tuple[int, int, int]], np.ndarray] = {}


def _fast_resize_rgb(img_rgb: np.ndarray, new_w: int, new_h: int) -> np.ndarray:
    """優先使用 OpenCV SIMD (`cv2.resize`) 進行高速影像縮放，速度較 PIL 快約 8~10 倍。"""
    if HAS_CV2:
        return cv2.resize(img_rgb, (new_w, new_h), interpolation=cv2.INTER_LINEAR)
    return np.array(
        Image.fromarray(img_rgb).resize((new_w, new_h), Image.Resampling.BILINEAR),
        dtype=np.uint8,
        copy=True,
    )


def _fast_rotate_90_ccw(img_rgb: np.ndarray) -> np.ndarray:
    """優先使用 OpenCV `cv2.rotate` 對縮放後的小圖進行逆時針 90° 旋轉。"""
    if HAS_CV2:
        return cv2.rotate(img_rgb, cv2.ROTATE_90_COUNTERCLOCKWISE)
    return np.ascontiguousarray(np.rot90(img_rgb, k=1))


def _draw_guides_on_view(
    view_rgb: np.ndarray,
    settings: OverlaySettings,
    draw_histogram: bool = False,
    focus_uv: Optional[Tuple[float, float]] = None,
    in_place: bool = False,
) -> np.ndarray:
    """在單一視角畫面上使用純整數向量化運算繪製攝影參考線、對焦方框與高速直方圖。"""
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

    # 繪製對焦方框 (AF Focus Box)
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
) -> np.ndarray:
    """快取頂部『0° 橫向視角 / 90° 直向視角』20px 標題列點陣，避免每幀重複渲染 TrueType 字型。"""
    key = (target_width, start_x0, start_x90, bg_rgb)
    cached = _HEADER_STRIP_CACHE.get(key)
    if cached is not None:
        return cached
    if len(_HEADER_STRIP_CACHE) > 16:
        _HEADER_STRIP_CACHE.clear()
    strip = np.empty((20, target_width, 3), dtype=np.uint8)
    strip[:, :] = bg_rgb
    pil_strip = Image.fromarray(strip)
    draw_utf8_text(pil_strip, (start_x0 + 2, 2), "0° 橫向視角 (Landscape)", fill=(150, 210, 255), size=12)
    draw_utf8_text(pil_strip, (start_x90 + 2, 2), "90° 直向視角 (Portrait)", fill=(255, 215, 130), size=12)
    res = np.array(pil_strip, dtype=np.uint8, copy=True)
    _HEADER_STRIP_CACHE[key] = res
    return res


def _get_cached_osd_strip(
    out_w: int,
    bar_h: int,
    line1: str,
    line2: str,
    bg_rgb: Tuple[int, int, int],
    text_rgb: Tuple[int, int, int],
    subtext_rgb: Tuple[int, int, int],
) -> np.ndarray:
    """快取底部 OSD 狀態列點陣，當文字與寬度未變動時直接 0 成本貼上。"""
    key = (out_w, bar_h, line1, line2, bg_rgb, text_rgb, subtext_rgb)
    cached = _OSD_STRIP_CACHE.get(key)
    if cached is not None:
        return cached
    if len(_OSD_STRIP_CACHE) > 24:
        _OSD_STRIP_CACHE.clear()
    strip = np.empty((bar_h, out_w, 3), dtype=np.uint8)
    strip[:, :] = bg_rgb
    pil_strip = Image.fromarray(strip)
    sz_main = 13 if out_w >= 560 else 11
    sz_sub = 12 if out_w >= 560 else 10
    draw_utf8_text(pil_strip, (10, 6), line1, fill=text_rgb, size=sz_main)
    if bar_h >= 48 and line2:
        draw_utf8_text(pil_strip, (10, 28), line2, fill=subtext_rgb, size=sz_sub)
    res = np.array(pil_strip, dtype=np.uint8, copy=True)
    _OSD_STRIP_CACHE[key] = res
    return res


def build_dual_0_and_90_canvas(
    frame_rgb: np.ndarray,
    settings: OverlaySettings,
    target_width: int = 860,
    target_height: int = 440,
    focus_uv_0: Optional[Tuple[float, float]] = None,
    palette: Optional[OBSThemePalette] = None,
) -> np.ndarray:
    """
    高速將 Spout2 畫面分成「0° 橫向」與「90° 直向」兩個視窗並排顯示：
      - 先將原圖縮放至預覽尺寸 `fit_w0 x fit_h`，再從小圖縮放並旋轉為 90° 視角 (減少 97% 旋轉像素量)
      - 直接在 NumPy 陣列上繪製邊框與貼上快取標題列，省去全畫布 `Image.fromarray` 轉換。
    """
    target_width = max(160, int(target_width))
    target_height = max(100, int(target_height))

    pal = palette or OBS_YAMI_DARK_PALETTE
    canvas = np.empty((target_height, target_width, 3), dtype=np.uint8)
    canvas[:, :] = pal.preview_canvas_rgb
    header_h = 24 if target_height >= 180 else 4
    footer_h = (52 if target_height >= 240 else 28) if settings.show_hud_info else 4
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

    # 先縮放 0° 視角，再由已縮放的小圖產生 90° 直向視角 (大幅消除 1080p/4K 原圖旋轉瓶頸)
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

    if header_h >= 20 and start_y >= 20:
        hdr_strip = _get_cached_header_strip(target_width, start_x0, start_x90, pal.preview_canvas_rgb)
        hy = max(0, start_y - 20)
        canvas[hy:hy + 20, :] = hdr_strip

    # 直接在 NumPy 畫布上繪製 1px 邊框並填入兩個視角畫面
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
) -> np.ndarray:
    """
    在 RGB 畫面上高速繪製 0°/90° 雙視角、對焦方框、直方圖、構圖參考線與快取式 UTF-8 底部 OSD 狀態列。
    """
    h_in, w_in, _ = frame_rgb.shape
    out_w = max(160, int(target_width)) if target_width is not None else max(860, w_in)
    out_h = max(100, int(target_height)) if target_height is not None else max(500, h_in)

    focus_uv_0: Optional[Tuple[float, float]] = None
    if focus_box_active and focus_point_xy is not None and focus_mode_str in (FocusMode.POINT_AF.value, FocusMode.MANUAL_FOCUS.value):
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
        )
    else:
        footer_h = (52 if out_h >= 240 else 28) if settings.show_hud_info else 0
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
        bar_h = 52 if h >= 240 else 28
        if h > bar_h:
            pose_text = ""
            if camera_pose is not None and w >= 640:
                px, py, pz, pitch, yaw, roll = camera_pose
                pose_text = f"  |  座標: ({px:.1f}, {py:.1f}, {pz:.1f})m  角度: ({pitch:.0f}°, {yaw:.0f}°, {roll:.0f}°)"

            line1 = (
                f"[{spout_status}]  焦距: {focal_mm:.1f}mm   光圈: f/{aperture_f:.2f}   "
                f"曝光: {exposure_ev:+.1f}EV   對焦: {focus_mode_str}  |  世界: {world_name} ({world_id}){pose_text}"
            )
            line2 = (
                "操作：左鍵點擊 = 對焦點  |  按住右鍵 = 視角旋轉  |  WASD = 移動  |  "
                "R/F = 升降  |  Q/E = 翻滾  |  滾輪 = 焦距  |  Ctrl+滾輪 = 靈敏度  |  Home = 重置位置"
            ) if bar_h >= 48 else ""

            osd_strip = _get_cached_osd_strip(
                w, bar_h, line1, line2, pal.osd_bar_rgb, pal.osd_text_rgb, pal.osd_subtext_rgb
            )
            out[h - bar_h:h, :] = osd_strip

    return out


# ============================================================================
# 4. 設定檔自動記錄與載入管理器 (支援 PyInstaller --onefile 同目錄自動建立 config.json)
# ============================================================================

def get_app_base_dir() -> Path:
    """
    取得應用程式真實所在目錄 (完整支援 PyInstaller `--onefile` / `--onedir` 打包與直接執行腳本)：
      - 當透過 PyInstaller `--onefile` 打包執行時 (`getattr(sys, 'frozen', False)` 為 `True` 或存在 `sys._MEIPASS`)，
        `__file__` 會指向 `%TEMP%\_MEIxxxxxx` 臨時解壓縮目錄 (關閉程式即被刪除)；
        此時必須使用 `Path(sys.executable).resolve().parent` 取得 `.exe` 執行檔所在的真實資料夾。
      - 當直接以 Python 腳本執行時，回傳 `vrc_psc.py` 所在的資料夾 `Path(__file__).resolve().parent`。
    """
    if getattr(sys, "frozen", False) or hasattr(sys, "_MEIPASS"):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def get_default_config_path() -> Path:
    """動態取得與 `.exe` 執行檔 (或 `.py` 腳本) 同目錄下的 `config.json` 絕對路徑。"""
    return get_app_base_dir() / "config.json"


DEFAULT_CONFIG_PATH = get_default_config_path()


@dataclass
class AppConfigData:
    """儲存在程式同目錄下 `config.json` 的完整本地配置結構。"""
    sender_ip: str = "127.0.0.1"
    sender_port: int = 9000
    listen_ip: str = "127.0.0.1"
    listen_port: int = 9001
    camera_type: str = ClientCameraType.VRCLENS.value

    min_focal_mm: float = 12.0
    max_focal_mm: float = 300.0
    min_aperture_f: float = 1.2
    max_aperture_f: float = 22.0
    zoom_radial: float = 0.38
    aperture_radial: float = 0.62
    exposure_radial: float = 0.50
    focus_mode: str = FocusMode.POINT_AF.value
    vl2_resolution: str = VL2Resolution.FHD_1080P.value
    focus_radial: float = 0.25
    focus_x: float = 0.0
    focus_y: float = 0.0
    focus_box_active: bool = False
    pos_x: float = 0.0
    pos_y: float = 0.0
    pos_z: float = 0.0
    pitch_deg: float = 0.0
    yaw_deg: float = 0.0
    roll_deg: float = 0.0

    spout_sender_name: str = "VRCSender1"
    dual_view_0_and_90: bool = True
    show_histogram: bool = True
    guide_type: str = GuideLineType.RULE_OF_THIRDS.value
    show_crosshair: bool = False
    show_safe_area: bool = False
    show_hud_info: bool = True

    sensitivity: float = 1.0
    move_speed_mps: float = 2.5
    sprint_multiplier: float = 3.0
    roll_speed_dps: float = 45.0
    wheel_zoom_step_radial: float = 0.04
    mouse_sensitivity: float = 0.22

    vrchat_api_enabled: bool = True
    vrchat_username: str = ""
    vrchat_password: str = ""
    vrchat_auth_cookie: str = ""
    vrchat_twofactor_cookie: str = ""
    vrchat_user_agent: str = "VRCPrismStudioController/1.7 (https://github.com/github-harunadev/VRCPrismStudio)"
    vrchat_api_poll_interval_sec: float = 15.0
    last_known_world_id: str = "wrld_unknown"
    last_known_world_name: str = "Unknown World"
    world_name_cache: Dict[str, str] = field(default_factory=dict)

    photo_dir: str = field(default_factory=lambda: str(Path.home() / "Pictures" / "VRChat"))
    vrchat_log_dir: str = ""
    window_geometry: str = "1120x800"
    theme_mode: str = ThemeMode.AUTO.value


class AppConfigManager:
    """負責在 `.exe` 執行檔 (或 `.py` 腳本) 同目錄下自動建立、讀取與儲存 `config.json`。"""

    def __init__(self, config_path: Optional[str | Path] = None) -> None:
        self.config_path = Path(config_path).resolve() if config_path is not None else get_default_config_path()
        self.data = AppConfigData()
        self._lock = threading.Lock()
        if not self.config_path.exists():
            self.save()

    def load(self) -> AppConfigData:
        if not self.config_path.exists():
            self.save()
            return self.data

        try:
            raw = json.loads(self.config_path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                valid_fields = {f.name for f in dataclasses.fields(AppConfigData)}
                filtered = {k: v for k, v in raw.items() if k in valid_fields}
                if "world_name_cache" in filtered and not isinstance(filtered["world_name_cache"], dict):
                    filtered["world_name_cache"] = {}
                self.data = AppConfigData(**filtered)
        except Exception:
            self.save()
        return self.data

    def save(self, data: Optional[AppConfigData] = None) -> None:
        with self._lock:
            if data is not None:
                self.data = data
            payload_text = json.dumps(dataclasses.asdict(self.data), indent=2, ensure_ascii=False)
            try:
                self.config_path.parent.mkdir(parents=True, exist_ok=True)
                self.config_path.write_text(payload_text, encoding="utf-8")
            except OSError:
                # 若執行檔所在目錄無寫入權限，自動回退至當前工作目錄建立 config.json
                try:
                    fallback_path = Path.cwd().resolve() / "config.json"
                    fallback_path.write_text(payload_text, encoding="utf-8")
                    self.config_path = fallback_path
                except OSError:
                    pass


# ============================================================================
# 5. VRChat API 客戶端 (`GET /auth/user` & `GET /worlds/{id}`) 與本地 Log 雙重世界追蹤器
# ============================================================================

@dataclass
class VRChatWorldInfo:
    """當前所在的 VRChat 世界資訊。"""
    world_id: str = "wrld_unknown"
    world_name: str = "Unknown World"
    instance_id: str = ""
    source: str = "init"
    updated_at: str = ""


class VRChatAPIClient:
    """透過 VRChat API (`GET /api/1/auth/user` 與 `GET /api/1/worlds/{worldId}`) 取得當前使用者所在的世界資訊。"""

    BASE_URL = "https://api.vrchat.cloud/api/1"
    RE_WRLD_ID = re.compile(r"(wrld_[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12})")

    def __init__(
        self,
        config_manager: Optional[AppConfigManager] = None,
        http_opener: Optional[Callable[[urllib.request.Request, float], Tuple[int, Dict[str, str], bytes]]] = None,
    ) -> None:
        self.config_manager = config_manager or AppConfigManager()
        self._http_opener = http_opener or self._default_http_opener
        self.last_error: str = ""
        self.requires_2fa_methods: List[str] = []

    @staticmethod
    def _default_http_opener(req: urllib.request.Request, timeout: float = 8.0) -> Tuple[int, Dict[str, str], bytes]:
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                status = int(getattr(resp, "status", 200))
                cookies: List[str] = []
                if hasattr(resp, "headers"):
                    for k, v in resp.headers.items():
                        if k.lower() == "set-cookie":
                            cookies.append(v)
                headers_dict = dict(resp.headers.items()) if hasattr(resp, "headers") else {}
                if cookies:
                    headers_dict["Set-Cookie"] = "; ".join(cookies)
                return status, headers_dict, resp.read()
        except urllib.error.HTTPError as e:
            body = e.read() if hasattr(e, "read") else b""
            headers_dict = dict(e.headers.items()) if e.headers else {}
            return int(e.code), headers_dict, body

    @staticmethod
    def build_basic_auth_header(username: str, password: str) -> str:
        u_enc = urllib.parse.quote(username.strip(), safe="")
        p_enc = urllib.parse.quote(password, safe="")
        token = base64.b64encode(f"{u_enc}:{p_enc}".encode("utf-8")).decode("ascii")
        return f"Basic {token}"

    def _build_headers(self, include_basic_auth: bool = False) -> Dict[str, str]:
        cfg = self.config_manager.data
        headers: Dict[str, str] = {
            "User-Agent": cfg.vrchat_user_agent or "VRCPrismStudioController/1.7",
            "Accept": "application/json",
        }
        cookie_parts: List[str] = []
        if cfg.vrchat_auth_cookie:
            c_val = cfg.vrchat_auth_cookie.strip()
            cookie_parts.append(c_val if c_val.startswith("auth=") else f"auth={c_val}")
        if cfg.vrchat_twofactor_cookie:
            tf_val = cfg.vrchat_twofactor_cookie.strip()
            cookie_parts.append(tf_val if tf_val.startswith("twoFactorAuth=") else f"twoFactorAuth={tf_val}")
        if cookie_parts:
            headers["Cookie"] = "; ".join(cookie_parts)

        if include_basic_auth and cfg.vrchat_username and cfg.vrchat_password:
            headers["Authorization"] = self.build_basic_auth_header(cfg.vrchat_username, cfg.vrchat_password)
        return headers

    def _extract_and_save_cookies(self, resp_headers: Dict[str, str]) -> None:
        set_cookie_raw = ""
        for k, v in resp_headers.items():
            if k.lower() == "set-cookie":
                set_cookie_raw += "; " + v
        if not set_cookie_raw:
            return

        cfg = self.config_manager.data
        changed = False
        m_auth = re.search(r"(?:^|[\s;])auth=([^;\s]+)", set_cookie_raw)
        if m_auth:
            cfg.vrchat_auth_cookie = m_auth.group(1).strip()
            changed = True
        m_2fa = re.search(r"(?:^|[\s;])twoFactorAuth=([^;\s]+)", set_cookie_raw)
        if m_2fa:
            cfg.vrchat_twofactor_cookie = m_2fa.group(1).strip()
            changed = True
        if changed:
            self.config_manager.save(cfg)

    def get_current_user(self, force_basic_auth: bool = False) -> Optional[Dict[str, Any]]:
        cfg = self.config_manager.data
        use_basic = force_basic_auth or (not cfg.vrchat_auth_cookie and bool(cfg.vrchat_username and cfg.vrchat_password))
        if not cfg.vrchat_auth_cookie and not use_basic:
            self.last_error = "尚未設定 VRChat auth Cookie 或帳號密碼"
            return None

        req = urllib.request.Request(
            f"{self.BASE_URL}/auth/user",
            headers=self._build_headers(include_basic_auth=use_basic),
            method="GET",
        )
        try:
            status, resp_headers, body = self._http_opener(req, 8.0)
            self._extract_and_save_cookies(resp_headers)

            if status == 401 and not use_basic and cfg.vrchat_username and cfg.vrchat_password:
                req_retry = urllib.request.Request(
                    f"{self.BASE_URL}/auth/user",
                    headers=self._build_headers(include_basic_auth=True),
                    method="GET",
                )
                status, resp_headers, body = self._http_opener(req_retry, 8.0)
                self._extract_and_save_cookies(resp_headers)

            data = json.loads(body.decode("utf-8", errors="replace")) if body else {}
            if status == 200 and isinstance(data, dict):
                if "requiresTwoFactorAuth" in data:
                    self.requires_2fa_methods = list(data.get("requiresTwoFactorAuth") or [])
                    self.last_error = f"需要雙重驗證 (2FA): {', '.join(self.requires_2fa_methods)}"
                    return data
                self.requires_2fa_methods = []
                self.last_error = ""
                return data

            self.last_error = f"HTTP {status}: {data.get('error', {}).get('message', '認證失敗') if isinstance(data, dict) else '未知錯誤'}"
            return None
        except Exception as e:
            self.last_error = f"VRChat API 連線錯誤: {e}"
            return None

    def verify_2fa(self, code: str, method: str = "totp") -> bool:
        clean_method = method.strip().lower()
        if clean_method not in ("totp", "emailotp", "otp"):
            clean_method = "totp"
        payload = json.dumps({"code": code.strip()}).encode("utf-8")
        headers = self._build_headers(include_basic_auth=False)
        headers["Content-Type"] = "application/json"

        req = urllib.request.Request(
            f"{self.BASE_URL}/auth/twofactorauth/{clean_method}/verify",
            data=payload,
            headers=headers,
            method="POST",
        )
        try:
            status, resp_headers, body = self._http_opener(req, 8.0)
            self._extract_and_save_cookies(resp_headers)
            data = json.loads(body.decode("utf-8", errors="replace")) if body else {}
            if status == 200 and isinstance(data, dict) and data.get("verified", False):
                self.requires_2fa_methods = []
                self.last_error = ""
                return True
            self.last_error = f"2FA 驗證失敗 (HTTP {status})"
            return False
        except Exception as e:
            self.last_error = f"2FA 請求錯誤: {e}"
            return False

    @classmethod
    def extract_world_and_instance_from_user(cls, user_data: Dict[str, Any]) -> Tuple[Optional[str], str]:
        if not isinstance(user_data, dict):
            return None, ""

        candidates: List[str] = []
        instance_id = str(user_data.get("instanceId") or "")

        presence = user_data.get("presence")
        if isinstance(presence, dict):
            if presence.get("instance") and not instance_id:
                instance_id = str(presence.get("instance"))
            for pk in ("world", "travelingToWorld"):
                pval = str(presence.get(pk) or "")
                if pval:
                    candidates.append(pval)

        for tk_key in ("location", "travelingToLocation", "worldId", "travelingToWorld"):
            tval = str(user_data.get(tk_key) or "")
            if tval:
                candidates.append(tval)

        for cand in candidates:
            m = cls.RE_WRLD_ID.search(cand)
            if m:
                wid = m.group(1)
                if ":" in cand and not instance_id:
                    instance_id = cand.split(":", 1)[1]
                return wid, instance_id

        return None, instance_id

    def fetch_world_name(self, world_id: str) -> Optional[str]:
        if not world_id or not world_id.startswith("wrld_"):
            return None

        cfg = self.config_manager.data
        if world_id in cfg.world_name_cache and cfg.world_name_cache[world_id]:
            return cfg.world_name_cache[world_id]

        req = urllib.request.Request(
            f"{self.BASE_URL}/worlds/{urllib.parse.quote(world_id, safe='')}",
            headers=self._build_headers(include_basic_auth=False),
            method="GET",
        )
        try:
            status, resp_headers, body = self._http_opener(req, 8.0)
            self._extract_and_save_cookies(resp_headers)
            if status == 200 and body:
                data = json.loads(body.decode("utf-8", errors="replace"))
                if isinstance(data, dict) and data.get("name"):
                    w_name = str(data["name"]).strip()
                    cfg.world_name_cache[world_id] = w_name
                    self.config_manager.save(cfg)
                    return w_name
        except Exception:
            pass
        return None


class VRChatLogWorldTracker:
    """強化版 VRChat 本地日誌與 API 雙重世界追蹤器。"""

    RE_ENTERING_ROOM = re.compile(r"(?:Entering Room|Joining or Creating Room):\s*(.+)$")
    RE_JOINING_WORLD = re.compile(
        r"(?:Joining|Destination fetching:)\s+(wrld_[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12})(?::([^\s]+))?"
    )

    def __init__(
        self,
        log_dir: Optional[str | Path] = None,
        config_manager: Optional[AppConfigManager] = None,
        api_client: Optional[VRChatAPIClient] = None,
    ) -> None:
        self.config_manager = config_manager or AppConfigManager()
        self.api_client = api_client or VRChatAPIClient(config_manager=self.config_manager)

        cfg = self.config_manager.data
        if log_dir is not None and str(log_dir).strip():
            self.log_dir = Path(log_dir)
        elif cfg.vrchat_log_dir:
            self.log_dir = Path(cfg.vrchat_log_dir)
        else:
            self.log_dir = self._detect_default_log_dir()

        self.current_world = VRChatWorldInfo(
            world_id=cfg.last_known_world_id or "wrld_unknown",
            world_name=cfg.last_known_world_name or "Unknown World",
        )
        self._last_api_poll_ts: float = 0.0

    @staticmethod
    def _detect_default_log_dir() -> Path:
        candidates = []
        local_appdata = os.environ.get("LOCALAPPDATA", "")
        if local_appdata:
            candidates.append(Path(local_appdata).parent / "LocalLow" / "VRChat" / "VRChat")
        appdata = os.environ.get("APPDATA", "")
        if appdata:
            candidates.append(Path(appdata).parent / "LocalLow" / "VRChat" / "VRChat")
        candidates.append(Path.home() / "AppData" / "LocalLow" / "VRChat" / "VRChat")
        for c in candidates:
            if c.exists():
                return c
        return candidates[-1]

    def parse_log_text(self, text: str) -> VRChatWorldInfo:
        world_id = self.current_world.world_id
        world_name = self.current_world.world_name
        instance_id = self.current_world.instance_id

        for raw_line in text.splitlines():
            line = raw_line.strip()
            m_room = self.RE_ENTERING_ROOM.search(line)
            if m_room:
                world_name = m_room.group(1).strip()
                continue
            m_wrld = self.RE_JOINING_WORLD.search(line)
            if m_wrld:
                world_id = m_wrld.group(1).strip()
                instance_id = (m_wrld.group(2) or "").strip()

        cfg = self.config_manager.data
        if world_id.startswith("wrld_"):
            if world_name and world_name != "Unknown World":
                cfg.world_name_cache[world_id] = world_name
            elif world_id in cfg.world_name_cache:
                world_name = cfg.world_name_cache[world_id]

        self.current_world = VRChatWorldInfo(
            world_id=world_id,
            world_name=world_name,
            instance_id=instance_id,
            source="log",
            updated_at=datetime.now().isoformat(timespec="seconds"),
        )
        self._persist_world_to_config()
        return self.current_world

    def _persist_world_to_config(self) -> None:
        cfg = self.config_manager.data
        if self.current_world.world_id != "wrld_unknown" or self.current_world.world_name != "Unknown World":
            cfg.last_known_world_id = self.current_world.world_id
            cfg.last_known_world_name = self.current_world.world_name
            if self.current_world.world_id.startswith("wrld_") and self.current_world.world_name != "Unknown World":
                cfg.world_name_cache[self.current_world.world_id] = self.current_world.world_name
            self.config_manager.save(cfg)

    def refresh_from_api(self, force: bool = False) -> Optional[VRChatWorldInfo]:
        cfg = self.config_manager.data
        if not cfg.vrchat_api_enabled:
            return None
        if not cfg.vrchat_auth_cookie and not (cfg.vrchat_username and cfg.vrchat_password):
            return None

        now = time.time()
        if not force and (now - self._last_api_poll_ts) < max(3.0, float(cfg.vrchat_api_poll_interval_sec)):
            return None
        self._last_api_poll_ts = now

        user_data = self.api_client.get_current_user()
        if not user_data:
            return None

        world_id, instance_id = self.api_client.extract_world_and_instance_from_user(user_data)
        if not world_id:
            return None

        world_name = self.api_client.fetch_world_name(world_id)
        if not world_name:
            world_name = cfg.world_name_cache.get(world_id) or self.current_world.world_name or "Unknown World"

        self.current_world = VRChatWorldInfo(
            world_id=world_id,
            world_name=world_name,
            instance_id=instance_id,
            source="vrchat_api",
            updated_at=datetime.now().isoformat(timespec="seconds"),
        )
        self._persist_world_to_config()
        return self.current_world

    def refresh_from_latest_log(self, allow_api: bool = True, force_api: bool = False) -> VRChatWorldInfo:
        if self.log_dir.exists():
            candidates = sorted(
                self.log_dir.glob("output_log_*.txt"),
                key=lambda p: p.stat().st_mtime,
                reverse=True,
            )
            for log_file in candidates[:2]:
                try:
                    content = log_file.read_text(encoding="utf-8", errors="replace")
                    if "Entering Room:" in content or "Joining wrld_" in content or "Joining or Creating Room:" in content:
                        self.parse_log_text(content)
                        break
                except OSError:
                    continue

        if allow_api:
            api_info = self.refresh_from_api(force=force_api)
            if api_info is not None:
                return api_info

            if (
                self.current_world.world_id.startswith("wrld_")
                and self.current_world.world_name in ("", "Unknown World")
                and self.config_manager.data.vrchat_api_enabled
            ):
                fetched_name = self.api_client.fetch_world_name(self.current_world.world_id)
                if fetched_name:
                    self.current_world.world_name = fetched_name
                    self._persist_world_to_config()

        return self.current_world


# ============================================================================
# 6. 相機規格 IFD0 / EXIF (含 ExposureBiasValue EV) / XMP 照片 Metadata 寫入器
# ============================================================================

@dataclass
class PhotoCaptureMetadata:
    """寫入 VRChat 照片檔案的完整拍攝參數與世界資訊。"""
    world_id: str
    world_name: str
    focal_length_mm: float
    aperture_f: float
    exposure_ev: float = 0.0
    focus_mode: str = FocusMode.POINT_AF.value
    camera_model: str = ClientCameraType.VRCLENS.value
    camera_make: str = "VRChat"
    zoom_radial: float = 0.0
    aperture_radial: float = 0.0
    exposure_radial: float = 0.5
    focus_radial: float = 0.0
    camera_position: Tuple[float, float, float] = (0.0, 0.0, 0.0)
    camera_rotation: Tuple[float, float, float] = (0.0, 0.0, 0.0)
    captured_at: str = field(default_factory=lambda: datetime.now().strftime("%Y:%m:%d %H:%M:%S"))

    def to_json(self) -> str:
        return json.dumps(
            {
                "application": "VRChatPrismStudioController",
                "camera_make": self.camera_make,
                "camera_model": self.camera_model,
                "world_id": self.world_id,
                "world_name": self.world_name,
                "focal_length_mm": round(float(self.focal_length_mm), 2),
                "aperture_f": round(float(self.aperture_f), 2),
                "exposure_ev": round(float(self.exposure_ev), 2),
                "focus_mode": self.focus_mode,
                "zoom_radial": round(float(self.zoom_radial), 4),
                "aperture_radial": round(float(self.aperture_radial), 4),
                "exposure_radial": round(float(self.exposure_radial), 4),
                "focus_radial": round(float(self.focus_radial), 4),
                "camera_position": [round(float(x), 4) for x in self.camera_position],
                "camera_rotation": [round(float(x), 2) for x in self.camera_rotation],
                "captured_at": self.captured_at,
            },
            ensure_ascii=False,
        )


def build_exif_bytes(meta: PhotoCaptureMetadata) -> bytes:
    """建構標準 Little-Endian (`II*\\0`) TIFF/EXIF 二進位資料，將基礎拍攝與世界訊息寫入 IFD0 與 Exif SubIFD。"""
    summary_str = (
        f"World: {meta.world_name} ({meta.world_id}) | "
        f"Camera: {meta.camera_model} | "
        f"FocalLength: {meta.focal_length_mm:.1f}mm | Aperture: f/{meta.aperture_f:.2f} | "
        f"Exposure: {meta.exposure_ev:+.2f} EV | Focus: {meta.focus_mode}"
    )
    img_desc = summary_str.encode("utf-8") + b"\x00"
    make_str = (meta.camera_make or "VRChat").encode("utf-8") + b"\x00"
    model_str = (meta.camera_model or ClientCameraType.VRCLENS.value).encode("utf-8") + b"\x00"
    software_str = b"VRChatPrismStudioController\x00"
    dt_str = (meta.captured_at[:19].encode("ascii", errors="replace") + b"\x00")
    artist_str = f"{meta.world_name} ({meta.world_id})".encode("utf-8") + b"\x00"
    copyright_str = f"{meta.world_id}".encode("utf-8") + b"\x00"
    lens_make_str = b"VRCPrismStudio\x00"
    lens_model_str = f"{meta.camera_model} {meta.focal_length_mm:.1f}mm f/{meta.aperture_f:.2f}".encode("utf-8") + b"\x00"

    def _utf16le_nt(text: str) -> bytes:
        return text.encode("utf-16le") + b"\x00\x00"

    xp_title = _utf16le_nt(f"{meta.world_name} ({meta.world_id})")
    xp_comment = _utf16le_nt(summary_str)
    xp_author = _utf16le_nt(meta.camera_model)
    xp_keywords = _utf16le_nt(
        f"VRChat;{meta.camera_model};{meta.world_id};{meta.world_name};{meta.focal_length_mm:.0f}mm;f/{meta.aperture_f:.1f};{meta.exposure_ev:+.1f}EV"
    )
    xp_subject = _utf16le_nt(
        f"{meta.world_name} [{meta.world_id}] - {meta.focal_length_mm:.1f}mm f/{meta.aperture_f:.2f} {meta.exposure_ev:+.1f}EV"
    )

    fnumber_num = max(10, int(round(meta.aperture_f * 100)))
    fnumber_den = 100

    apex_val = 2.0 * math.log2(max(0.5, meta.aperture_f))
    apex_num = max(0, int(round(apex_val * 100)))
    apex_den = 100

    ev_num = int(round(float(meta.exposure_ev) * 100))
    ev_den = 100

    focal_num = max(10, int(round(meta.focal_length_mm * 100)))
    focal_den = 100
    focal_35mm = max(1, min(65535, int(round(meta.focal_length_mm))))

    user_comment_payload = b"ASCII\x00\x00\x00" + meta.to_json().encode("utf-8")

    def _pad2(b: bytes) -> bytes:
        return b + (b"\x00" if len(b) % 2 == 1 else b"")

    ifd0_tags = [
        (0x010E, 2, len(img_desc), img_desc),
        (0x010F, 2, len(make_str), make_str),
        (0x0110, 2, len(model_str), model_str),
        (0x0112, 3, 1, struct.pack("<HH", 1, 0)),
        (0x011A, 5, 1, struct.pack("<II", 72, 1)),
        (0x011B, 5, 1, struct.pack("<II", 72, 1)),
        (0x0128, 3, 1, struct.pack("<HH", 2, 0)),
        (0x0131, 2, len(software_str), software_str),
        (0x0132, 2, len(dt_str), dt_str),
        (0x013B, 2, len(artist_str), artist_str),
        (0x8298, 2, len(copyright_str), copyright_str),
        (0x829D, 5, 1, struct.pack("<II", fnumber_num, fnumber_den)),
        (0x8769, 4, 1, None),
        (0x9204, 10, 1, struct.pack("<ii", ev_num, ev_den)),
        (0x920A, 5, 1, struct.pack("<II", focal_num, focal_den)),
        (0x9C9B, 1, len(xp_title), xp_title),
        (0x9C9C, 1, len(xp_comment), xp_comment),
        (0x9C9D, 1, len(xp_author), xp_author),
        (0x9C9E, 1, len(xp_keywords), xp_keywords),
        (0x9C9F, 1, len(xp_subject), xp_subject),
    ]

    exif_tags = [
        (0x829D, 5, 1, struct.pack("<II", fnumber_num, fnumber_den)),
        (0x9000, 7, 4, b"0232"),
        (0x9003, 2, len(dt_str), dt_str),
        (0x9004, 2, len(dt_str), dt_str),
        (0x9101, 7, 4, b"\x01\x02\x03\x00"),
        (0x9202, 5, 1, struct.pack("<II", apex_num, apex_den)),
        (0x9204, 10, 1, struct.pack("<ii", ev_num, ev_den)),
        (0x920A, 5, 1, struct.pack("<II", focal_num, focal_den)),
        (0x9286, 7, len(user_comment_payload), user_comment_payload),
        (0xA000, 7, 4, b"0100"),
        (0xA001, 3, 1, struct.pack("<HH", 1, 0)),
        (0xA405, 3, 1, struct.pack("<HH", focal_35mm, 0)),
        (0xA433, 2, len(lens_make_str), lens_make_str),
        (0xA434, 2, len(lens_model_str), lens_model_str),
    ]

    type_unit_map = {1: 1, 2: 1, 3: 2, 4: 4, 5: 8, 7: 1, 9: 4, 10: 8}

    ifd0_size = 2 + len(ifd0_tags) * 12 + 4
    ifd0_data_start = 8 + ifd0_size

    ifd0_data_blobs: List[bytes] = []
    cur_offset = ifd0_data_start

    resolved_ifd0: List[Tuple[int, int, int, bytes]] = []
    exif_ifd_ptr_index = -1

    for idx, (tag, ttype, count, raw_val) in enumerate(ifd0_tags):
        if tag == 0x8769:
            exif_ifd_ptr_index = idx
            resolved_ifd0.append((tag, ttype, count, b"\x00\x00\x00\x00"))
            continue
        assert raw_val is not None
        type_unit = type_unit_map[ttype]
        total_bytes = count * type_unit
        if total_bytes <= 4:
            inline = raw_val.ljust(4, b"\x00")[:4]
            resolved_ifd0.append((tag, ttype, count, inline))
        else:
            padded = _pad2(raw_val)
            off = cur_offset
            ifd0_data_blobs.append(padded)
            cur_offset += len(padded)
            resolved_ifd0.append((tag, ttype, count, struct.pack("<I", off)))

    exif_ifd_offset = cur_offset
    resolved_ifd0[exif_ifd_ptr_index] = (0x8769, 4, 1, struct.pack("<I", exif_ifd_offset))

    exif_ifd_size = 2 + len(exif_tags) * 12 + 4
    cur_offset += exif_ifd_size
    exif_data_blobs: List[bytes] = []
    resolved_exif: List[Tuple[int, int, int, bytes]] = []

    for tag, ttype, count, raw_val in exif_tags:
        assert raw_val is not None
        type_unit = type_unit_map[ttype]
        total_bytes = count * type_unit
        if total_bytes <= 4:
            inline = raw_val.ljust(4, b"\x00")[:4]
            resolved_exif.append((tag, ttype, count, inline))
        else:
            padded = _pad2(raw_val)
            off = cur_offset
            exif_data_blobs.append(padded)
            cur_offset += len(padded)
            resolved_exif.append((tag, ttype, count, struct.pack("<I", off)))

    ifd0_buf = bytearray()
    ifd0_buf += struct.pack("<H", len(resolved_ifd0))
    for tag, ttype, count, val4 in resolved_ifd0:
        ifd0_buf += struct.pack("<HHI", tag, ttype, count) + val4
    ifd0_buf += struct.pack("<I", 0)

    exif_buf = bytearray()
    exif_buf += struct.pack("<H", len(resolved_exif))
    for tag, ttype, count, val4 in resolved_exif:
        exif_buf += struct.pack("<HHI", tag, ttype, count) + val4
    exif_buf += struct.pack("<I", 0)

    tiff_header = b"II\x2a\x00" + struct.pack("<I", 8)
    body = (
        tiff_header
        + bytes(ifd0_buf)
        + b"".join(ifd0_data_blobs)
        + bytes(exif_buf)
        + b"".join(exif_data_blobs)
    )
    return b"Exif\x00\x00" + body


def build_xmp_packet(meta: PhotoCaptureMetadata) -> str:
    """建構標準 Adobe XMP (`XML:com.adobe.xmp`) 封包。"""
    w_name = html.escape(meta.world_name)
    w_id = html.escape(meta.world_id)
    c_make = html.escape(meta.camera_make or "VRChat")
    c_model = html.escape(meta.camera_model or "VRCLens")
    f_num = max(10, int(round(meta.aperture_f * 100)))
    foc_num = max(10, int(round(meta.focal_length_mm * 100)))
    ev_num = int(round(float(meta.exposure_ev) * 100))
    foc_35 = max(1, int(round(meta.focal_length_mm)))
    iso_dt = meta.captured_at.replace(":", "-", 2).replace(" ", "T")
    desc = html.escape(
        f"World: {meta.world_name} ({meta.world_id}) | Camera: {meta.camera_model} | "
        f"Focal: {meta.focal_length_mm:.1f}mm | Aperture: f/{meta.aperture_f:.2f} | "
        f"Exposure: {meta.exposure_ev:+.2f} EV | Focus: {meta.focus_mode}"
    )

    return (
        '<?xpacket begin="\ufeff" id="W5M0MpCehiHzreSzNTczkc9d"?>\n'
        '<x:xmpmeta xmlns:x="adobe:ns:meta/">\n'
        ' <rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">\n'
        '  <rdf:Description rdf:about=""\n'
        '    xmlns:tiff="http://ns.adobe.com/tiff/1.0/"\n'
        '    xmlns:exif="http://ns.adobe.com/exif/1.0/"\n'
        '    xmlns:aux="http://ns.adobe.com/exif/1.0/aux/"\n'
        '    xmlns:xmp="http://ns.adobe.com/xap/1.0/"\n'
        '    xmlns:dc="http://purl.org/dc/elements/1.1/">\n'
        f'   <tiff:Make>{c_make}</tiff:Make>\n'
        f'   <tiff:Model>{c_model}</tiff:Model>\n'
        '   <tiff:Software>VRChatPrismStudioController</tiff:Software>\n'
        f'   <exif:FNumber>{f_num}/100</exif:FNumber>\n'
        f'   <exif:FocalLength>{foc_num}/100</exif:FocalLength>\n'
        f'   <exif:ExposureBiasValue>{ev_num}/100</exif:ExposureBiasValue>\n'
        f'   <exif:FocalLengthIn35mmFilm>{foc_35}</exif:FocalLengthIn35mmFilm>\n'
        f'   <exif:DateTimeOriginal>{iso_dt}</exif:DateTimeOriginal>\n'
        f'   <xmp:CreateDate>{iso_dt}</xmp:CreateDate>\n'
        f'   <aux:Lens>{c_model} {meta.focal_length_mm:.1f}mm f/{meta.aperture_f:.2f}</aux:Lens>\n'
        f'   <dc:title><rdf:Alt><rdf:li xml:lang="x-default">{w_name} ({w_id})</rdf:li></rdf:Alt></dc:title>\n'
        f'   <dc:description><rdf:Alt><rdf:li xml:lang="x-default">{desc}</rdf:li></rdf:Alt></dc:description>\n'
        '   <dc:subject><rdf:Bag>\n'
        f'    <rdf:li>VRChat</rdf:li>\n'
        f'    <rdf:li>{c_model}</rdf:li>\n'
        f'    <rdf:li>{w_id}</rdf:li>\n'
        f'    <rdf:li>{w_name}</rdf:li>\n'
        '   </rdf:Bag></dc:subject>\n'
        '  </rdf:Description>\n'
        ' </rdf:RDF>\n'
        '</x:xmpmeta>\n'
        '<?xpacket end="w"?>'
    )


class PhotoMetadataWriter:
    """負責將世界 ID、世界名稱、相機模組 (`IFD0 Model`)、焦距、光圈與曝光 EV 寫入照片檔案。"""

    @staticmethod
    def write_metadata(image_path: str | Path, meta: PhotoCaptureMetadata) -> None:
        path = Path(image_path)
        if not path.exists():
            raise FileNotFoundError(f"找不到照片檔案: {path}")

        exif_bytes = build_exif_bytes(meta)
        xmp_xml = build_xmp_packet(meta)
        suffix = path.suffix.lower()

        with Image.open(path) as img:
            if suffix == ".png":
                pnginfo = PngImagePlugin.PngInfo()
                for k, v in (img.info or {}).items():
                    if (
                        isinstance(k, str)
                        and isinstance(v, str)
                        and not k.startswith("VRC_")
                        and k not in ("XML:com.adobe.xmp", "Description", "Title", "Author", "Comment", "Software")
                    ):
                        pnginfo.add_itxt(k, v)

                desc_text = (
                    f"World: {meta.world_name} ({meta.world_id}) | "
                    f"Camera: {meta.camera_model} | "
                    f"FocalLength: {meta.focal_length_mm:.1f}mm | Aperture: f/{meta.aperture_f:.2f} | "
                    f"Exposure: {meta.exposure_ev:+.2f} EV | Focus: {meta.focus_mode}"
                )
                pnginfo.add_itxt("XML:com.adobe.xmp", xmp_xml)
                pnginfo.add_itxt("Title", f"{meta.world_name} ({meta.world_id})")
                pnginfo.add_itxt("Author", meta.camera_model)
                pnginfo.add_itxt("Description", desc_text)
                pnginfo.add_itxt("Comment", desc_text)
                pnginfo.add_itxt("Software", "VRChatPrismStudioController")
                pnginfo.add_itxt("VRC_CameraModel", meta.camera_model)
                pnginfo.add_itxt("VRC_WorldID", meta.world_id)
                pnginfo.add_itxt("VRC_WorldName", meta.world_name)
                pnginfo.add_itxt("VRC_FocalLength", f"{meta.focal_length_mm:.2f} mm")
                pnginfo.add_itxt("VRC_Aperture", f"f/{meta.aperture_f:.2f}")
                pnginfo.add_itxt("VRC_ExposureEV", f"{meta.exposure_ev:+.2f} EV")
                pnginfo.add_itxt("VRC_FocusMode", meta.focus_mode)
                pnginfo.add_itxt("VRC_MetadataJSON", meta.to_json())
                img.save(path, format="PNG", pnginfo=pnginfo, exif=exif_bytes)
            elif suffix in (".jpg", ".jpeg"):
                rgb = img.convert("RGB")
                rgb.save(path, format="JPEG", quality=95, exif=exif_bytes)
            else:
                img.save(path, exif=exif_bytes)

    @staticmethod
    def read_metadata(image_path: str | Path) -> Dict[str, Any]:
        path = Path(image_path)
        result: Dict[str, Any] = {}
        with Image.open(path) as img:
            info = dict(img.info or {})
            for key in (
                "VRC_CameraModel",
                "VRC_WorldID",
                "VRC_WorldName",
                "VRC_FocalLength",
                "VRC_Aperture",
                "VRC_ExposureEV",
                "VRC_FocusMode",
                "VRC_MetadataJSON",
                "Description",
                "XML:com.adobe.xmp",
            ):
                if key in info:
                    result[key] = info[key]
            if "VRC_MetadataJSON" in result:
                try:
                    result["parsed_json"] = json.loads(result["VRC_MetadataJSON"])
                except json.JSONDecodeError:
                    pass

            exif_obj = img.getexif()
            if exif_obj:
                result["ifd0_make"] = exif_obj.get(0x010F)
                result["ifd0_model"] = exif_obj.get(0x0110)
                result["ifd0_image_description"] = exif_obj.get(0x010E)
                result["ifd0_software"] = exif_obj.get(0x0131)
                result["ifd0_datetime"] = exif_obj.get(0x0132)
                result["ifd0_artist"] = exif_obj.get(0x013B)
                result["ifd0_copyright"] = exif_obj.get(0x8298)
                if 0x829D in exif_obj:
                    result["ifd0_fnumber"] = float(exif_obj[0x829D])
                if 0x9204 in exif_obj:
                    result["ifd0_exposure_bias_ev"] = float(exif_obj[0x9204])
                if 0x920A in exif_obj:
                    result["ifd0_focal_length_mm"] = float(exif_obj[0x920A])
                if 0x9C9B in exif_obj and isinstance(exif_obj[0x9C9B], bytes):
                    result["ifd0_xp_title"] = exif_obj[0x9C9B].decode("utf-16le", errors="replace").rstrip("\x00")
                if 0x9C9C in exif_obj and isinstance(exif_obj[0x9C9C], bytes):
                    result["ifd0_xp_comment"] = exif_obj[0x9C9C].decode("utf-16le", errors="replace").rstrip("\x00")
                if 0x9C9D in exif_obj and isinstance(exif_obj[0x9C9D], bytes):
                    result["ifd0_xp_author"] = exif_obj[0x9C9D].decode("utf-16le", errors="replace").rstrip("\x00")

                result["exif_make"] = result["ifd0_make"]
                result["exif_model"] = result["ifd0_model"]
                result["exif_image_description"] = result["ifd0_image_description"]

                exif_ifd = exif_obj.get_ifd(0x8769)
                if exif_ifd:
                    if 0x920A in exif_ifd:
                        result["exif_focal_length_mm"] = float(exif_ifd[0x920A])
                    if 0x829D in exif_ifd:
                        result["exif_fnumber"] = float(exif_ifd[0x829D])
                    if 0x9204 in exif_ifd:
                        result["exif_exposure_bias_ev"] = float(exif_ifd[0x9204])
                    if 0xA405 in exif_ifd:
                        result["exif_focal_35mm"] = int(exif_ifd[0xA405])
                    if 0xA434 in exif_ifd:
                        result["exif_lens_model"] = exif_ifd[0xA434]
                    if 0x9286 in exif_ifd:
                        raw_uc = exif_ifd[0x9286]
                        if isinstance(raw_uc, bytes) and raw_uc.startswith(b"ASCII\x00\x00\x00"):
                            uc_text = raw_uc[8:].decode("utf-8", errors="replace")
                            result["exif_user_comment"] = uc_text
                            if "parsed_json" not in result:
                                try:
                                    result["parsed_json"] = json.loads(uc_text)
                                except json.JSONDecodeError:
                                    pass
        return result


class VRChatPhotoWatcher:
    """監聽 VRChat 原生拍照資料夾並自動寫入 IFD0 / EXIF (含 Exposure EV) / PNG Metadata。"""

    def __init__(
        self,
        photo_dir: Optional[str | Path] = None,
        osc_controller: Optional[VRCPrismOSCController] = None,
        world_tracker: Optional[VRChatLogWorldTracker] = None,
        on_photo_tagged: Optional[Callable[[Path, PhotoCaptureMetadata], None]] = None,
        poll_interval_sec: float = 0.5,
    ) -> None:
        if photo_dir is not None and str(photo_dir).strip():
            self.photo_dir = Path(photo_dir)
        else:
            self.photo_dir = self._detect_default_photo_dir()
        self.osc_controller = osc_controller
        self.world_tracker = world_tracker or VRChatLogWorldTracker()
        self.on_photo_tagged = on_photo_tagged
        self.poll_interval_sec = poll_interval_sec

        self._known_files: set[Path] = set()
        self._retry_counts: Dict[Path, int] = {}
        self._running = False
        self._thread: Optional[threading.Thread] = None

    @staticmethod
    def _detect_default_photo_dir() -> Path:
        vrc_cfg = VRChatLogWorldTracker._detect_default_log_dir() / "config.json"
        if vrc_cfg.exists():
            try:
                raw = json.loads(vrc_cfg.read_text(encoding="utf-8", errors="replace"))
                custom_folder = raw.get("picture_output_folder")
                if custom_folder and Path(custom_folder).exists():
                    return Path(custom_folder)
            except Exception:
                pass
        candidates = [
            Path.home() / "Pictures" / "VRChat",
            Path.home() / "OneDrive" / "Pictures" / "VRChat",
        ]
        for c in candidates:
            if c.exists():
                return c
        return candidates[0]

    def _list_photo_files(self) -> set[Path]:
        if not self.photo_dir.exists():
            return set()
        files: set[Path] = set()
        for ext in ("*.png", "*.jpg", "*.jpeg"):
            files.update(self.photo_dir.rglob(ext))
        return files

    def initialize_baseline(self) -> None:
        self._known_files = self._list_photo_files()

    def build_current_metadata(self, force_api: bool = False) -> PhotoCaptureMetadata:
        world_info = self.world_tracker.refresh_from_latest_log(allow_api=True, force_api=force_api)
        if self.osc_controller is not None:
            focal_mm = self.osc_controller.current_focal_length_mm
            aperture_f = self.osc_controller.current_aperture_f
            exposure_ev = self.osc_controller.current_exposure_ev
            cam_model = self.osc_controller.camera_type.value
            with self.osc_controller._lock:
                s = dataclasses.replace(self.osc_controller.state)
            pos = (s.pos_x, s.pos_y, s.pos_z)
            rot = (s.pitch_deg, s.yaw_deg, s.roll_deg)
            z_rad, a_rad, e_rad, f_rad = s.zoom_radial, s.aperture_radial, s.exposure_radial, s.focus_radial
            f_mode = s.focus_mode.value
        else:
            focal_mm, aperture_f, exposure_ev = 50.0, 2.8, 0.0
            cam_model = ClientCameraType.VRCLENS.value
            pos = (0.0, 0.0, 0.0)
            rot = (0.0, 0.0, 0.0)
            z_rad, a_rad, e_rad, f_rad = 0.38, 0.62, 0.50, 0.0
            f_mode = FocusMode.POINT_AF.value

        return PhotoCaptureMetadata(
            world_id=world_info.world_id,
            world_name=world_info.world_name,
            focal_length_mm=focal_mm,
            aperture_f=aperture_f,
            exposure_ev=exposure_ev,
            focus_mode=f_mode,
            camera_model=cam_model,
            camera_make="VRChat",
            zoom_radial=z_rad,
            aperture_radial=a_rad,
            exposure_radial=e_rad,
            focus_radial=f_rad,
            camera_position=pos,
            camera_rotation=rot,
        )

    def tag_latest_photo_manually(self) -> Optional[Tuple[Path, PhotoCaptureMetadata]]:
        all_files = sorted(self._list_photo_files(), key=lambda p: p.stat().st_mtime, reverse=True)
        if not all_files:
            return None
        latest_file = all_files[0]
        meta = self.build_current_metadata(force_api=True)
        PhotoMetadataWriter.write_metadata(latest_file, meta)
        self._known_files.add(latest_file)
        if self.on_photo_tagged is not None:
            self.on_photo_tagged(latest_file, meta)
        return latest_file, meta

    def scan_once(self) -> List[Tuple[Path, PhotoCaptureMetadata]]:
        current_files = self._list_photo_files()
        new_files = sorted(current_files - self._known_files, key=lambda p: p.stat().st_mtime)
        tagged: List[Tuple[Path, PhotoCaptureMetadata]] = []

        for file_path in new_files:
            try:
                if file_path.stat().st_size == 0:
                    continue
                meta = self.build_current_metadata(force_api=False)
                PhotoMetadataWriter.write_metadata(file_path, meta)
                self._known_files.add(file_path)
                self._retry_counts.pop(file_path, None)
                tagged.append((file_path, meta))
                if self.on_photo_tagged is not None:
                    self.on_photo_tagged(file_path, meta)
            except Exception:
                retries = self._retry_counts.get(file_path, 0) + 1
                self._retry_counts[file_path] = retries
                if retries >= 10:
                    self._known_files.add(file_path)
                continue

        return tagged

    def start(self) -> None:
        if self._running:
            return
        self.initialize_baseline()
        self._running = True
        self._thread = threading.Thread(target=self._watch_loop, daemon=True)
        self._thread.start()

    def _watch_loop(self) -> None:
        while self._running:
            self.scan_once()
            time.sleep(self.poll_interval_sec)

    def stop(self) -> None:
        self._running = False
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=1.0)


# ============================================================================
# 7. OBS Studio 風格「上畫面、下控制中心」自縮放桌面介面與動態深淺色主題引擎
# ============================================================================

def apply_obs_ttk_theme(
    root: Any,
    style: Any,
    palette: OBSThemePalette,
    dock_canvas: Any = None,
    video_label: Any = None,
    status_bar: Any = None,
) -> None:
    """
    將 OBS Studio 主題配色 (`OBS_YAMI_DARK_PALETTE` 或 `OBS_LIGHT_PALETTE`) 套用至整個 Tkinter / ttk 視窗與所有控制中心元件。
    """
    try:
        if "clam" in style.theme_names():
            style.theme_use("clam")
    except Exception:
        pass

    root.configure(bg=palette.bg_window)
    try:
        apply_win32_titlebar_dark_mode(root.winfo_id(), palette.is_dark)
    except Exception:
        pass

    # Combobox 下拉選單 (Listbox) 全域配色
    root.option_add("*TCombobox*Listbox*Background", palette.bg_input)
    root.option_add("*TCombobox*Listbox*Foreground", palette.fg_primary)
    root.option_add("*TCombobox*Listbox*selectBackground", palette.accent)
    root.option_add("*TCombobox*Listbox*selectForeground", "#ffffff")

    style.configure(
        ".",
        background=palette.bg_dock,
        foreground=palette.fg_primary,
        fieldbackground=palette.bg_input,
        troughcolor=palette.bg_window,
        bordercolor=palette.border,
        darkcolor=palette.bg_dock_header,
        lightcolor=palette.bg_control,
        focuscolor=palette.accent_light,
    )
    style.configure("TPanedwindow", background=palette.bg_window)
    style.configure("Sash", sashthickness=5, gripcount=10, background=palette.border)
    style.configure("TFrame", background=palette.bg_dock)
    style.configure("Preview.TFrame", background=palette.bg_preview_well)

    style.configure(
        "TLabelframe",
        background=palette.bg_dock,
        foreground=palette.fg_primary,
        bordercolor=palette.border,
        lightcolor=palette.border,
        darkcolor=palette.border,
        borderwidth=1,
        relief="solid",
    )
    style.configure(
        "TLabelframe.Label",
        background=palette.bg_dock_header,
        foreground=palette.fg_primary,
        padding=(6, 2),
    )
    style.configure("TLabel", background=palette.bg_dock, foreground=palette.fg_primary)
    style.configure(
        "Secondary.TLabel",
        background=palette.bg_dock,
        foreground=palette.fg_secondary,
    )
    style.configure(
        "StatusBar.TLabel",
        background=palette.status_bg,
        foreground=palette.fg_secondary,
        bordercolor=palette.border,
        padding=(6, 3),
    )

    style.configure(
        "TButton",
        background=palette.bg_control,
        foreground=palette.fg_primary,
        bordercolor=palette.border,
        lightcolor=palette.bg_control,
        darkcolor=palette.bg_control,
        padding=(6, 3),
        relief="flat",
    )
    style.map(
        "TButton",
        background=[
            ("pressed", palette.bg_control_active),
            ("active", palette.bg_control_hover),
            ("disabled", palette.bg_dock),
        ],
        foreground=[
            ("pressed", "#ffffff"),
            ("active", palette.fg_primary),
            ("disabled", palette.fg_disabled),
        ],
    )

    style.configure(
        "Accent.TButton",
        background=palette.accent,
        foreground="#ffffff",
        bordercolor=palette.accent_light,
        padding=(6, 3),
    )
    style.map(
        "Accent.TButton",
        background=[
            ("pressed", palette.accent_light),
            ("active", palette.accent_light),
        ],
        foreground=[("pressed", "#ffffff"), ("active", "#ffffff")],
    )

    style.configure(
        "TCheckbutton",
        background=palette.bg_dock,
        foreground=palette.fg_primary,
        indicatorbackground=palette.bg_input,
        indicatorforeground=palette.accent_light,
    )
    style.map(
        "TCheckbutton",
        background=[("active", palette.bg_dock)],
        foreground=[("disabled", palette.fg_disabled)],
        indicatorbackground=[
            ("selected", palette.accent),
            ("active", palette.bg_control_hover),
        ],
    )

    style.configure(
        "TEntry",
        fieldbackground=palette.bg_input,
        foreground=palette.fg_primary,
        insertcolor=palette.fg_primary,
        bordercolor=palette.border,
        lightcolor=palette.border,
        darkcolor=palette.border,
        padding=(4, 2),
    )

    style.configure(
        "TCombobox",
        fieldbackground=palette.bg_input,
        background=palette.bg_control,
        foreground=palette.fg_primary,
        arrowcolor=palette.fg_primary,
        bordercolor=palette.border,
        lightcolor=palette.border,
        darkcolor=palette.border,
        padding=(4, 2),
    )
    style.map(
        "TCombobox",
        fieldbackground=[("readonly", palette.bg_input), ("disabled", palette.bg_dock)],
        background=[("active", palette.bg_control_hover), ("readonly", palette.bg_control)],
        foreground=[("readonly", palette.fg_primary), ("disabled", palette.fg_disabled)],
        selectbackground=[("readonly", palette.bg_input)],
        selectforeground=[("readonly", palette.fg_primary)],
    )

    style.configure(
        "Horizontal.TScale",
        background=palette.bg_dock,
        troughcolor=palette.bg_input,
        bordercolor=palette.border,
        lightcolor=palette.accent,
        darkcolor=palette.accent,
    )
    style.map(
        "Horizontal.TScale",
        background=[("active", palette.accent_light), ("!disabled", palette.accent), ("disabled", palette.fg_disabled)],
        troughcolor=[("disabled", palette.bg_window)],
    )

    style.configure(
        "Vertical.TScrollbar",
        background=palette.bg_control,
        troughcolor=palette.bg_window,
        bordercolor=palette.border,
        arrowcolor=palette.fg_secondary,
    )

    if dock_canvas is not None:
        dock_canvas.configure(bg=palette.bg_window)
    if video_label is not None:
        video_label.configure(bg=palette.bg_preview_well)
    if status_bar is not None:
        status_bar.configure(style="StatusBar.TLabel")


def launch_desktop_gui(config_path: Optional[str | Path] = None) -> None:
    """啟動 VRChatPrismStudioController (VRC PSC) 桌面應用程式。"""
    import tkinter as tk
    from tkinter import filedialog, messagebox, simpledialog, ttk
    from PIL import ImageTk

    cfg_manager = AppConfigManager(config_path=config_path)
    cfg_data = cfg_manager.load()

    # 啟動時自動解除 Windows 10/11 對背景程序與計時器的節流策略，確保在 VRChat 遊戲內操作時 Spout2 不會凍結
    disable_windows_background_throttling()

    # 僅在啟動應用程式時自動檢測一次系統深色模式 / 淺色模式
    startup_palette: OBSThemePalette = resolve_obs_palette(ThemeMode.AUTO)

    root = tk.Tk()
    root.title(f"VRChatPrismStudioController (VRC PSC) - {startup_palette.name}")
    try:
        root.geometry(cfg_data.window_geometry or "1120x800")
    except tk.TclError:
        root.geometry("1120x800")
    root.minsize(480, 420)
    ttk_style = ttk.Style(root)

    calibration = LensCalibrationConfig(
        min_focal_mm=cfg_data.min_focal_mm,
        max_focal_mm=cfg_data.max_focal_mm,
        min_aperture_f=cfg_data.min_aperture_f,
        max_aperture_f=cfg_data.max_aperture_f,
    )
    hotkey_cfg = HotkeyControlConfig(
        sensitivity=cfg_data.sensitivity,
        move_speed_mps=cfg_data.move_speed_mps,
        sprint_multiplier=cfg_data.sprint_multiplier,
        roll_speed_dps=cfg_data.roll_speed_dps,
        wheel_zoom_step_radial=cfg_data.wheel_zoom_step_radial,
        mouse_sensitivity=cfg_data.mouse_sensitivity,
    )
    try:
        init_cam_type = ClientCameraType(cfg_data.camera_type)
    except ValueError:
        init_cam_type = ClientCameraType.VRCLENS
    try:
        init_focus_mode = FocusMode(cfg_data.focus_mode)
    except ValueError:
        init_focus_mode = FocusMode.POINT_AF
    try:
        init_vl2_res = VL2Resolution(cfg_data.vl2_resolution)
    except ValueError:
        init_vl2_res = VL2Resolution.FHD_1080P

    osc_ctrl = VRCPrismOSCController(
        sender_ip=cfg_data.sender_ip,
        sender_port=cfg_data.sender_port,
        listen_ip=cfg_data.listen_ip,
        listen_port=cfg_data.listen_port,
        camera_type=init_cam_type,
        calibration=calibration,
        hotkey_config=hotkey_cfg,
    )
    osc_ctrl.state.zoom_radial = clamp01(cfg_data.zoom_radial)
    osc_ctrl.state.aperture_radial = clamp01(cfg_data.aperture_radial)
    osc_ctrl.state.exposure_radial = clamp01(cfg_data.exposure_radial)
    osc_ctrl.state.focus_mode = init_focus_mode
    osc_ctrl.state.vl2_resolution = init_vl2_res
    osc_ctrl.state.focus_radial = clamp01(cfg_data.focus_radial)
    osc_ctrl.state.focus_x = clamp(cfg_data.focus_x, -1.0, 1.0)
    osc_ctrl.state.focus_y = clamp(cfg_data.focus_y, -1.0, 1.0)
    osc_ctrl.state.focus_box_active = bool(
        cfg_data.focus_box_active and init_focus_mode in (FocusMode.POINT_AF, FocusMode.MANUAL_FOCUS)
    )
    osc_ctrl.state.pos_x = float(cfg_data.pos_x)
    osc_ctrl.state.pos_y = float(cfg_data.pos_y)
    osc_ctrl.state.pos_z = float(cfg_data.pos_z)
    osc_ctrl.state.pitch_deg = clamp(float(cfg_data.pitch_deg), -89.9, 89.9)
    osc_ctrl.state.yaw_deg = wrap_angle_180(float(cfg_data.yaw_deg))
    osc_ctrl.state.roll_deg = wrap_angle_180(float(cfg_data.roll_deg))

    api_client = VRChatAPIClient(config_manager=cfg_manager)
    world_tracker = VRChatLogWorldTracker(
        log_dir=cfg_data.vrchat_log_dir or None,
        config_manager=cfg_manager,
        api_client=api_client,
    )
    world_tracker.refresh_from_latest_log(allow_api=True, force_api=False)

    status_var = tk.StringVar(
        value=(
            f"外觀: {startup_palette.name} | 設定檔: {cfg_manager.config_path.name} | "
            f"當前世界: {world_tracker.current_world.world_name} ({world_tracker.current_world.world_id}) | "
            f"左鍵點擊預覽畫面可設定對焦點"
        )
    )

    def _on_photo_tagged_cb(path: Path, meta: PhotoCaptureMetadata) -> None:
        status_var.set(
            f"已寫入 IFD0/EXIF 詳情: {path.name} "
            f"[Model:{meta.camera_model} | {meta.world_name} | {meta.focal_length_mm:.1f}mm f/{meta.aperture_f:.2f} {meta.exposure_ev:+.1f}EV]"
        )

    photo_watcher = VRChatPhotoWatcher(
        photo_dir=cfg_data.photo_dir,
        osc_controller=osc_ctrl,
        world_tracker=world_tracker,
        on_photo_tagged=_on_photo_tagged_cb,
    )
    spout_receiver = Spout2FrameReceiver(sender_name=cfg_data.spout_sender_name, width=640, height=360)
    try:
        init_guide = GuideLineType(cfg_data.guide_type)
    except ValueError:
        init_guide = GuideLineType.RULE_OF_THIRDS

    overlay_settings = OverlaySettings(
        show_histogram=cfg_data.show_histogram,
        guide_type=init_guide,
        show_safe_area=cfg_data.show_safe_area,
        show_crosshair=cfg_data.show_crosshair,
        show_hud_info=cfg_data.show_hud_info,
        dual_view_0_and_90=cfg_data.dual_view_0_and_90,
    )

    osc_ctrl.start_listener()
    photo_watcher.start()

    # ---- 上下分割：上方畫面預覽區自動延展 (weight=1)，下方所有 Dock 預設貼近視窗底部 (weight=0) ----
    main_pane = ttk.PanedWindow(root, orient=tk.VERTICAL)
    main_pane.pack(fill=tk.BOTH, expand=True, padx=4, pady=(4, 0))

    top_preview_frame = ttk.Frame(main_pane, style="Preview.TFrame")
    bottom_dock_outer = ttk.Frame(main_pane, height=272)
    main_pane.add(top_preview_frame, weight=1)
    main_pane.add(bottom_dock_outer, weight=0)

    video_label = tk.Label(
        top_preview_frame,
        bg=startup_palette.bg_preview_well,
        takefocus=1,
        cursor="crosshair",
    )
    video_label.pack(fill=tk.BOTH, expand=True)

    root.update_idletasks()
    # Spout2 OpenGL Context 由專屬背景擷取執行緒獨立初始化與持有，不綁定於主執行緒的 video_label

    viewport_size = [860, 440]

    def _on_preview_resize(event: tk.Event) -> None:  # type: ignore[type-arg]
        if event.width > 60 and event.height > 60:
            viewport_size[0] = event.width
            viewport_size[1] = event.height

    video_label.bind("<Configure>", _on_preview_resize)

    # ---- 下方控制中心底座 (預設貼齊視窗底部，並鎖定欄位寬度防止數字變動擠壓邊框) ----
    dock_canvas = tk.Canvas(bottom_dock_outer, highlightthickness=0, height=268)
    dock_vscroll = ttk.Scrollbar(bottom_dock_outer, orient=tk.VERTICAL, command=dock_canvas.yview)
    dock_inner = ttk.Frame(dock_canvas)

    dock_window_id = dock_canvas.create_window((0, 0), window=dock_inner, anchor="nw")
    dock_canvas.configure(yscrollcommand=dock_vscroll.set)

    dock_canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
    dock_vscroll.pack(side=tk.RIGHT, fill=tk.Y)

    dock_panels: List[ttk.LabelFrame] = []
    last_dock_layout_mode = [0]
    last_canvas_geom = [(0, 0, 0)]

    def _sync_dock_canvas_window(canvas_w: Optional[int] = None, canvas_h: Optional[int] = None) -> None:
        cw = canvas_w if canvas_w is not None else dock_canvas.winfo_width()
        ch = canvas_h if canvas_h is not None else dock_canvas.winfo_height()
        if cw <= 10:
            return
        req_h = dock_inner.winfo_reqheight()
        state_tuple = (cw, ch, req_h)
        if state_tuple == last_canvas_geom[0]:
            return
        last_canvas_geom[0] = state_tuple
        # 當下方區域高度大於內容高度時，將 dock_inner 貼齊底部放置
        y_offset = max(0, ch - req_h) if ch > req_h else 0
        dock_canvas.coords(dock_window_id, 0, y_offset)
        dock_canvas.itemconfig(dock_window_id, width=cw)
        dock_canvas.configure(scrollregion=(0, 0, cw, max(ch, req_h)))

    def _relayout_docks(width: int) -> None:
        if not dock_panels:
            return
        target_mode = 3 if width >= 780 else (2 if width >= 520 else 1)
        if target_mode == last_dock_layout_mode[0]:
            return
        last_dock_layout_mode[0] = target_mode

        for p in dock_panels:
            p.grid_forget()
        for c in range(3):
            dock_inner.columnconfigure(c, weight=0, uniform="")
        for r in range(3):
            dock_inner.rowconfigure(r, weight=0)

        if target_mode == 3:
            dock_inner.rowconfigure(0, weight=1)
            for idx, p in enumerate(dock_panels):
                p.grid(row=0, column=idx, sticky="nsew", padx=4, pady=(2, 2))
                # 使用 uniform="dock_col" 鎖定三欄寬度比例，防止 Dock 1 內數字變化導致框體向右擠壓
                dock_inner.columnconfigure(idx, weight=1, uniform="dock_col")
        elif target_mode == 2:
            dock_panels[0].grid(row=0, column=0, sticky="nsew", padx=4, pady=2)
            dock_panels[1].grid(row=0, column=1, sticky="nsew", padx=4, pady=2)
            dock_panels[2].grid(row=1, column=0, columnspan=2, sticky="nsew", padx=4, pady=2)
            dock_inner.columnconfigure(0, weight=1, uniform="dock_col2")
            dock_inner.columnconfigure(1, weight=1, uniform="dock_col2")
        else:
            for idx, p in enumerate(dock_panels):
                p.grid(row=idx, column=0, sticky="nsew", padx=4, pady=2)
            dock_inner.columnconfigure(0, weight=1)

    def _on_dock_canvas_configure(event: tk.Event) -> None:  # type: ignore[type-arg]
        _relayout_docks(event.width)
        _sync_dock_canvas_window(event.width, event.height)

    dock_inner.bind("<Configure>", lambda _e: _sync_dock_canvas_window())
    dock_canvas.bind("<Configure>", _on_dock_canvas_configure)

    # UI 變數宣告
    min_focal_var = tk.DoubleVar(value=calibration.min_focal_mm)
    max_focal_var = tk.DoubleVar(value=calibration.max_focal_mm)
    min_ap_var = tk.DoubleVar(value=calibration.min_aperture_f)
    max_ap_var = tk.DoubleVar(value=calibration.max_aperture_f)
    cam_type_var = tk.StringVar(value=osc_ctrl.camera_type.value)
    vl2_res_var = tk.StringVar(value=osc_ctrl.state.vl2_resolution.value)

    zoom_radial_var = tk.DoubleVar(value=osc_ctrl.state.zoom_radial)
    ap_slider_var = tk.DoubleVar(value=osc_ctrl.current_aperture_slider_pos)
    exp_radial_var = tk.DoubleVar(value=osc_ctrl.state.exposure_radial)
    focus_mode_var = tk.StringVar(value=osc_ctrl.state.focus_mode.value)
    focus_radial_var = tk.DoubleVar(value=osc_ctrl.state.focus_radial)
    sens_var = tk.DoubleVar(value=osc_ctrl.current_sensitivity)

    focal_label_var = tk.StringVar(value=f"{osc_ctrl.current_focal_length_mm:.1f} mm")
    ap_label_var = tk.StringVar(value=f"f/{osc_ctrl.current_aperture_f:.2f}")
    exp_label_var = tk.StringVar(value=f"{osc_ctrl.current_exposure_ev:+.2f} EV")
    focus_label_var = tk.StringVar(
        value=f"{osc_ctrl.state.focus_radial * 100:.0f}%"
        if osc_ctrl.state.focus_mode == FocusMode.MANUAL_FOCUS
        else "AF 自動"
    )
    sens_label_var = tk.StringVar(value=f"{osc_ctrl.current_sensitivity:.2f}x")

    spout_name_var = tk.StringVar(value=spout_receiver.sender_name)
    dual_view_var = tk.BooleanVar(value=overlay_settings.dual_view_0_and_90)
    hist_var = tk.BooleanVar(value=overlay_settings.show_histogram)
    cross_var = tk.BooleanVar(value=overlay_settings.show_crosshair)
    safe_var = tk.BooleanVar(value=overlay_settings.show_safe_area)
    hud_var = tk.BooleanVar(value=overlay_settings.show_hud_info)
    guide_var = tk.StringVar(value=overlay_settings.guide_type.value)
    photo_dir_var = tk.StringVar(value=str(photo_watcher.photo_dir))
    world_display_var = tk.StringVar(
        value=f"{world_tracker.current_world.world_name} ({world_tracker.current_world.world_id})"
    )

    save_timer_id: List[Optional[str]] = [None]

    def _flush_save_config() -> None:
        save_timer_id[0] = None
        try:
            calibration.min_focal_mm = float(min_focal_var.get())
            calibration.max_focal_mm = float(max_focal_var.get())
            calibration.min_aperture_f = float(min_ap_var.get())
            calibration.max_aperture_f = float(max_ap_var.get())
            cfg_data.min_focal_mm = calibration.min_focal_mm
            cfg_data.max_focal_mm = calibration.max_focal_mm
            cfg_data.min_aperture_f = calibration.min_aperture_f
            cfg_data.max_aperture_f = calibration.max_aperture_f
        except tk.TclError:
            pass

        cfg_data.camera_type = cam_type_var.get()
        cfg_data.zoom_radial = round(float(osc_ctrl.state.zoom_radial), 4)
        cfg_data.aperture_radial = round(float(osc_ctrl.state.aperture_radial), 4)
        cfg_data.exposure_radial = round(float(osc_ctrl.state.exposure_radial), 4)
        cfg_data.focus_mode = osc_ctrl.state.focus_mode.value
        cfg_data.vl2_resolution = osc_ctrl.state.vl2_resolution.value
        cfg_data.focus_radial = round(float(osc_ctrl.state.focus_radial), 4)
        cfg_data.focus_x = round(float(osc_ctrl.state.focus_x), 4)
        cfg_data.focus_y = round(float(osc_ctrl.state.focus_y), 4)
        cfg_data.focus_box_active = bool(osc_ctrl.state.focus_box_active)
        cfg_data.sensitivity = round(float(osc_ctrl.current_sensitivity), 3)
        cfg_data.pos_x = round(float(osc_ctrl.state.pos_x), 4)
        cfg_data.pos_y = round(float(osc_ctrl.state.pos_y), 4)
        cfg_data.pos_z = round(float(osc_ctrl.state.pos_z), 4)
        cfg_data.pitch_deg = round(float(osc_ctrl.state.pitch_deg), 2)
        cfg_data.yaw_deg = round(float(osc_ctrl.state.yaw_deg), 2)
        cfg_data.roll_deg = round(float(osc_ctrl.state.roll_deg), 2)
        cfg_data.spout_sender_name = spout_name_var.get()
        cfg_data.dual_view_0_and_90 = bool(dual_view_var.get())
        cfg_data.show_histogram = bool(hist_var.get())
        cfg_data.show_crosshair = bool(cross_var.get())
        cfg_data.show_safe_area = bool(safe_var.get())
        cfg_data.show_hud_info = bool(hud_var.get())
        cfg_data.guide_type = guide_var.get()
        cfg_data.photo_dir = photo_dir_var.get()
        try:
            geom = root.geometry()
            if geom:
                cfg_data.window_geometry = geom
        except tk.TclError:
            pass
        cfg_manager.save(cfg_data)

    def _sync_and_save_config(*_: Any) -> None:
        try:
            calibration.min_focal_mm = float(min_focal_var.get())
            calibration.max_focal_mm = float(max_focal_var.get())
            calibration.min_aperture_f = float(min_ap_var.get())
            calibration.max_aperture_f = float(max_ap_var.get())
        except tk.TclError:
            pass
        if save_timer_id[0] is not None:
            try:
                root.after_cancel(save_timer_id[0])
            except Exception:
                pass
        save_timer_id[0] = root.after(300, _flush_save_config)

    # ---- Dock 1：鏡頭參數設定 ----
    dock_lens = ttk.LabelFrame(dock_inner, text="鏡頭參數設定")
    dock_panels.append(dock_lens)

    range_frame = ttk.Frame(dock_lens)
    range_frame.grid(row=0, column=0, columnspan=3, sticky="ew", padx=2, pady=2)
    ttk.Label(range_frame, text="焦距(mm):").pack(side=tk.LEFT, padx=2)
    ttk.Entry(range_frame, textvariable=min_focal_var, width=5).pack(side=tk.LEFT)
    ttk.Label(range_frame, text="~").pack(side=tk.LEFT)
    ttk.Entry(range_frame, textvariable=max_focal_var, width=5).pack(side=tk.LEFT, padx=(0, 6))

    ttk.Label(range_frame, text="光圈(f/):").pack(side=tk.LEFT, padx=2)
    ttk.Entry(range_frame, textvariable=min_ap_var, width=4).pack(side=tk.LEFT)
    ttk.Label(range_frame, text="~").pack(side=tk.LEFT)
    ttk.Entry(range_frame, textvariable=max_ap_var, width=4).pack(side=tk.LEFT)

    cam_res_frame = ttk.Frame(dock_lens)
    cam_res_frame.grid(row=1, column=0, columnspan=3, sticky="ew", padx=2, pady=2)
    ttk.Label(cam_res_frame, text="模組(IFD0):").pack(side=tk.LEFT, padx=2)
    cam_combo = ttk.Combobox(
        cam_res_frame,
        textvariable=cam_type_var,
        values=[c.value for c in ClientCameraType],
        state="readonly",
        width=11,
    )
    cam_combo.pack(side=tk.LEFT, padx=(0, 6))

    ttk.Label(cam_res_frame, text="VL2解析度:").pack(side=tk.LEFT, padx=2)
    vl2_res_combo = ttk.Combobox(
        cam_res_frame,
        textvariable=vl2_res_var,
        values=[r.value for r in VL2Resolution],
        state="readonly",
        width=18,
    )
    vl2_res_combo.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=2)

    def _on_cam_type_change(*_: Any) -> None:
        osc_ctrl.camera_type = ClientCameraType(cam_type_var.get())
        osc_ctrl.send_all(immediate=True)
        _sync_and_save_config()
        status_var.set(f"已切換相機模組 (照片 IFD0 Model): {osc_ctrl.camera_type.value}")

    def _on_vl2_res_change(*_: Any) -> None:
        resolved = osc_ctrl.set_vl2_resolution(vl2_res_var.get(), send_now=True)
        _sync_and_save_config()
        status_var.set(
            f"已透過 OSC 設定 VirtualLens2 解析度: {resolved.value} (/avatar/parameters/VirtualLens2_Resolution={osc_ctrl.VL2_RESOLUTION_VALUES[resolved]}，請同步確認 VRChat 原生相機 Resolution)"
        )

    cam_combo.bind("<<ComboboxSelected>>", _on_cam_type_change)
    vl2_res_combo.bind("<<ComboboxSelected>>", _on_vl2_res_change)

    def _on_zoom_slider(val: str) -> None:
        osc_ctrl.state.zoom_radial = clamp01(float(val))
        focal_label_var.set(f"{osc_ctrl.current_focal_length_mm:.1f} mm")
        osc_ctrl.send_camera_properties(immediate=True)
        _sync_and_save_config()

    def _on_ap_slider(val: str) -> None:
        # 滑條越靠前 (0.0) 光圈 f 值越少 (min_aperture_f)，越靠後 (1.0) 光圈 f 值越大 (max_aperture_f)
        f_num = osc_ctrl.set_aperture_slider_pos(float(val), send_now=True)
        ap_label_var.set(f"f/{f_num:.2f}")
        _sync_and_save_config()

    def _on_exp_slider(val: str) -> None:
        osc_ctrl.state.exposure_radial = clamp01(float(val))
        exp_label_var.set(f"{osc_ctrl.current_exposure_ev:+.2f} EV")
        osc_ctrl.send_camera_properties(immediate=True)
        _sync_and_save_config()

    ttk.Label(dock_lens, text="焦距 [滾輪]:").grid(row=2, column=0, sticky="w", padx=4, pady=2)
    ttk.Scale(dock_lens, from_=0.0, to=1.0, variable=zoom_radial_var, command=_on_zoom_slider).grid(
        row=2, column=1, sticky="ew", padx=4, pady=2
    )
    ttk.Label(dock_lens, textvariable=focal_label_var, width=10, anchor="e").grid(row=2, column=2, sticky="e", padx=4)

    ttk.Label(dock_lens, text="光圈 (f/):").grid(row=3, column=0, sticky="w", padx=4, pady=2)
    ttk.Scale(dock_lens, from_=0.0, to=1.0, variable=ap_slider_var, command=_on_ap_slider).grid(
        row=3, column=1, sticky="ew", padx=4, pady=2
    )
    ttk.Label(dock_lens, textvariable=ap_label_var, width=10, anchor="e").grid(row=3, column=2, sticky="e", padx=4)

    ttk.Label(dock_lens, text="曝光 Exposure:").grid(row=4, column=0, sticky="w", padx=4, pady=2)
    ttk.Scale(dock_lens, from_=0.0, to=1.0, variable=exp_radial_var, command=_on_exp_slider).grid(
        row=4, column=1, sticky="ew", padx=4, pady=2
    )
    ttk.Label(dock_lens, textvariable=exp_label_var, width=10, anchor="e").grid(row=4, column=2, sticky="e", padx=4)

    ttk.Label(dock_lens, text="Focus Mode:").grid(row=5, column=0, sticky="w", padx=4, pady=2)
    focus_mode_combo = ttk.Combobox(
        dock_lens,
        textvariable=focus_mode_var,
        values=[m.value for m in FocusMode],
        state="readonly",
        width=14,
    )
    focus_mode_combo.grid(row=5, column=1, columnspan=2, sticky="ew", padx=4, pady=2)

    def _on_focus_slider(val: str) -> None:
        if osc_ctrl.state.focus_mode != FocusMode.MANUAL_FOCUS:
            return
        osc_ctrl.set_focus_radial(float(val), send_now=True)
        focus_label_var.set(f"{osc_ctrl.state.focus_radial * 100:.0f}%")
        _sync_and_save_config()

    ttk.Label(dock_lens, text="Focus 對焦條:").grid(row=6, column=0, sticky="w", padx=4, pady=2)
    focus_scale = ttk.Scale(dock_lens, from_=0.0, to=1.0, variable=focus_radial_var, command=_on_focus_slider)
    focus_scale.grid(row=6, column=1, sticky="ew", padx=4, pady=2)
    ttk.Label(dock_lens, textvariable=focus_label_var, width=10, anchor="e").grid(row=6, column=2, sticky="e", padx=4)

    def _update_focus_slider_state(*_: Any) -> None:
        mode = FocusMode(focus_mode_var.get())
        osc_ctrl.set_focus_mode(mode, send_now=True)
        if mode == FocusMode.MANUAL_FOCUS:
            focus_scale.configure(state="normal")
            focus_label_var.set(f"{osc_ctrl.state.focus_radial * 100:.0f}%")
        else:
            focus_scale.configure(state="disabled")
            focus_label_var.set("AF 自動")
        _sync_and_save_config()

    focus_mode_combo.bind("<<ComboboxSelected>>", _update_focus_slider_state)
    if osc_ctrl.state.focus_mode == FocusMode.MANUAL_FOCUS:
        focus_scale.configure(state="normal")
    else:
        focus_scale.configure(state="disabled")

    def _on_sens_slider(val: str) -> None:
        new_sens = osc_ctrl.set_sensitivity(float(val))
        sens_label_var.set(f"{new_sens:.2f}x")
        _sync_and_save_config()

    ttk.Label(dock_lens, text="靈敏度:").grid(row=7, column=0, sticky="w", padx=4, pady=2)
    ttk.Scale(
        dock_lens,
        from_=osc_ctrl.hotkey_config.min_sensitivity,
        to=osc_ctrl.hotkey_config.max_sensitivity,
        variable=sens_var,
        command=_on_sens_slider,
    ).grid(row=7, column=1, sticky="ew", padx=4, pady=2)
    ttk.Label(dock_lens, textvariable=sens_label_var, width=10, anchor="e").grid(row=7, column=2, sticky="e", padx=4)

    pose_label_var = tk.StringVar(
        value=(
            f"座標: ({osc_ctrl.state.pos_x:+.2f}, {osc_ctrl.state.pos_y:+.2f}, {osc_ctrl.state.pos_z:+.2f})m | "
            f"角度: ({osc_ctrl.state.pitch_deg:+.0f}°, {osc_ctrl.state.yaw_deg:+.0f}°, {osc_ctrl.state.roll_deg:+.0f}°)"
        )
    )

    def _on_reset_camera_pose() -> None:
        px, py, pz, pitch, yaw, roll = osc_ctrl.reset_camera_pose(send_now=True)
        pose_label_var.set(
            f"座標: ({px:+.2f}, {py:+.2f}, {pz:+.2f})m | 角度: ({pitch:+.0f}°, {yaw:+.0f}°, {roll:+.0f}°)"
        )
        _sync_and_save_config()
        status_var.set(
            f"已重置相機位置與角度: 座標 ({px:+.2f}, {py:+.2f}, {pz:+.2f})m | 角度 ({pitch:+.1f}°, {yaw:+.1f}°, {roll:+.1f}°)"
        )

    pose_row = ttk.Frame(dock_lens)
    pose_row.grid(row=8, column=0, columnspan=3, sticky="ew", padx=4, pady=(4, 2))
    pose_row.columnconfigure(0, weight=1)
    ttk.Label(pose_row, textvariable=pose_label_var, width=28, anchor="w").grid(
        row=0, column=0, sticky="ew", padx=(0, 4)
    )
    ttk.Button(pose_row, text="重置相機位置 (Home)", command=_on_reset_camera_pose, width=16).grid(
        row=0, column=1, sticky="e", padx=2
    )

    dock_lens.columnconfigure(1, weight=1)
    dock_lens.columnconfigure(2, minsize=78)

    # ---- Dock 2：監看設定 ----
    dock_spout = ttk.LabelFrame(dock_inner, text="監看設定")
    dock_panels.append(dock_spout)

    ttk.Label(dock_spout, text="Spout2:").grid(row=0, column=0, sticky="w", padx=4, pady=2)
    spout_combo = ttk.Combobox(
        dock_spout,
        textvariable=spout_name_var,
        values=["VRCSender1", "VRCSender2", "Auto", "VRChat", "VL2_Spout"],
        width=12,
    )
    spout_combo.grid(row=0, column=1, sticky="ew", padx=2, pady=2)

    pending_spout_sender: List[Optional[str]] = [None]
    detected_senders_cache: List[str] = []

    def _refresh_and_connect_spout() -> None:
        live_list = list(detected_senders_cache)
        defaults = ["VRCSender1", "VRCSender2", "Auto"]
        merged = list(dict.fromkeys(live_list + defaults))
        spout_combo["values"] = merged
        if live_list and spout_name_var.get() not in live_list:
            spout_name_var.set(live_list[0])
        pending_spout_sender[0] = spout_name_var.get().strip()
        _sync_and_save_config()
        status_var.set(
            f"Spout2 已請求重連: {spout_name_var.get()} | 偵測來源: {live_list if live_list else '背景掃描中 (請確認已開啟 Spout Stream)'}"
        )

    ttk.Button(dock_spout, text="掃描/重連", command=_refresh_and_connect_spout, width=8).grid(row=0, column=2, padx=2, pady=2)

    ttk.Label(dock_spout, text="參考線:").grid(row=1, column=0, sticky="w", padx=4, pady=2)
    guide_combo = ttk.Combobox(
        dock_spout,
        textvariable=guide_var,
        values=[g.value for g in GuideLineType],
        state="readonly",
        width=18,
    )
    guide_combo.grid(row=1, column=1, columnspan=2, sticky="ew", padx=2, pady=2)
    guide_combo.bind("<<ComboboxSelected>>", _sync_and_save_config)

    chk_frame = ttk.Frame(dock_spout)
    chk_frame.grid(row=2, column=0, columnspan=3, sticky="ew", padx=2, pady=2)
    ttk.Checkbutton(chk_frame, text="0°/90°雙畫面", variable=dual_view_var, command=_sync_and_save_config).grid(row=0, column=0, sticky="w", padx=2)
    ttk.Checkbutton(chk_frame, text="RGB直方圖", variable=hist_var, command=_sync_and_save_config).grid(row=0, column=1, sticky="w", padx=2)
    ttk.Checkbutton(chk_frame, text="十字準星", variable=cross_var, command=_sync_and_save_config).grid(row=0, column=2, sticky="w", padx=2)
    ttk.Checkbutton(chk_frame, text="90%安全框", variable=safe_var, command=_sync_and_save_config).grid(row=1, column=0, sticky="w", padx=2)
    ttk.Checkbutton(chk_frame, text="底部OSD列", variable=hud_var, command=_sync_and_save_config).grid(row=1, column=1, sticky="w", padx=2)
    ttk.Button(
        chk_frame,
        text="清除對焦框",
        command=lambda: (osc_ctrl.clear_focus_point(send_now=True), _sync_and_save_config()),
        width=10,
    ).grid(row=1, column=2, sticky="e", padx=2)

    ttk.Button(
        dock_spout,
        text="OSC 開啟 VRChat Spout 串流 (/usercamera/Streaming)",
        style="Accent.TButton",
        command=lambda: osc_ctrl.enable_vrchat_spout_stream(True),
    ).grid(row=3, column=0, columnspan=3, sticky="ew", padx=2, pady=2)
    dock_spout.columnconfigure(1, weight=1)

    # ---- Dock 3：VRchat聯動相關 ----
    dock_meta = ttk.LabelFrame(dock_inner, text="VRchat聯動相關")
    dock_panels.append(dock_meta)

    ttk.Label(dock_meta, text="當前世界:").grid(row=0, column=0, sticky="w", padx=4, pady=2)
    ttk.Label(dock_meta, textvariable=world_display_var, width=22).grid(row=0, column=1, columnspan=2, sticky="w", padx=2, pady=2)

    ttk.Label(dock_meta, text="照片目錄:").grid(row=1, column=0, sticky="w", padx=4, pady=2)
    ttk.Entry(dock_meta, textvariable=photo_dir_var, width=16).grid(row=1, column=1, sticky="ew", padx=2, pady=2)

    def _choose_photo_dir() -> None:
        chosen = filedialog.askdirectory(initialdir=photo_dir_var.get())
        if chosen:
            photo_dir_var.set(chosen)
            photo_watcher.photo_dir = Path(chosen)
            photo_watcher.initialize_baseline()
            _sync_and_save_config()

    ttk.Button(dock_meta, text="瀏覽", command=_choose_photo_dir, width=6).grid(row=1, column=2, padx=2, pady=2)

    def _open_vrchat_api_dialog() -> None:
        dlg = tk.Toplevel(root)
        dlg.title("VRChat API 設定 (GET /api/1/auth/user)")
        dlg.geometry("460x280")
        dlg.configure(bg=startup_palette.bg_dock)
        dlg.transient(root)
        try:
            apply_win32_titlebar_dark_mode(dlg.winfo_id(), startup_palette.is_dark)
        except Exception:
            pass

        u_var = tk.StringVar(value=cfg_data.vrchat_username)
        p_var = tk.StringVar(value=cfg_data.vrchat_password)
        c_var = tk.StringVar(value=cfg_data.vrchat_auth_cookie)
        tf_var = tk.StringVar(value=cfg_data.vrchat_twofactor_cookie)

        ttk.Label(dlg, text="VRChat 帳號 (Username/Email):").grid(row=0, column=0, sticky="w", padx=8, pady=6)
        ttk.Entry(dlg, textvariable=u_var, width=28).grid(row=0, column=1, padx=8, pady=6)

        ttk.Label(dlg, text="VRChat 密碼 (Password):").grid(row=1, column=0, sticky="w", padx=8, pady=6)
        ttk.Entry(dlg, textvariable=p_var, show="*", width=28).grid(row=1, column=1, padx=8, pady=6)

        ttk.Label(dlg, text="或直接填入 auth Cookie:").grid(row=2, column=0, sticky="w", padx=8, pady=6)
        ttk.Entry(dlg, textvariable=c_var, width=28).grid(row=2, column=1, padx=8, pady=6)

        ttk.Label(dlg, text="twoFactorAuth Cookie (自動保存):").grid(row=3, column=0, sticky="w", padx=8, pady=6)
        ttk.Entry(dlg, textvariable=tf_var, width=28).grid(row=3, column=1, padx=8, pady=6)

        def _login_and_sync() -> None:
            cfg_data.vrchat_username = u_var.get().strip()
            cfg_data.vrchat_password = p_var.get()
            cfg_data.vrchat_auth_cookie = c_var.get().strip()
            cfg_data.vrchat_twofactor_cookie = tf_var.get().strip()
            cfg_manager.save(cfg_data)

            user_res = api_client.get_current_user(force_basic_auth=bool(cfg_data.vrchat_username and cfg_data.vrchat_password and not cfg_data.vrchat_auth_cookie))
            if user_res and api_client.requires_2fa_methods:
                method = "emailotp" if "emailOtp" in api_client.requires_2fa_methods else "totp"
                code = simpledialog.askstring("VRChat 2FA 驗證", f"請輸入 VRChat 2FA 驗證碼 ({method}):", parent=dlg)
                if code:
                    api_client.verify_2fa(code, method=method)

            w_info = world_tracker.refresh_from_latest_log(allow_api=True, force_api=True)
            c_var.set(cfg_data.vrchat_auth_cookie)
            tf_var.set(cfg_data.vrchat_twofactor_cookie)
            world_display_var.set(f"{w_info.world_name} ({w_info.world_id})")
            if api_client.last_error:
                messagebox.showwarning("VRChat API 狀態", f"{api_client.last_error}\n目前世界: {w_info.world_name} ({w_info.world_id})", parent=dlg)
            else:
                status_var.set(f"VRChat API 同步成功: {w_info.world_name} ({w_info.world_id})")
                dlg.destroy()

        ttk.Button(dlg, text="儲存至 config.json 並立即透過 API 同步世界", command=_login_and_sync).grid(
            row=4, column=0, columnspan=2, sticky="ew", padx=12, pady=14
        )

    def _sync_world_now() -> None:
        w_info = world_tracker.refresh_from_latest_log(allow_api=True, force_api=True)
        world_display_var.set(f"{w_info.world_name} ({w_info.world_id})")
        status_var.set(
            f"世界資訊已更新 [{w_info.source}]: {w_info.world_name} ({w_info.world_id})"
            + (f" | API提示: {api_client.last_error}" if api_client.last_error else "")
        )

    def _manual_tag_latest() -> None:
        res = photo_watcher.tag_latest_photo_manually()
        if res is None:
            status_var.set(f"找不到照片檔案於: {photo_watcher.photo_dir}")

    btn_row = ttk.Frame(dock_meta)
    btn_row.grid(row=2, column=0, columnspan=3, sticky="ew", padx=2, pady=2)
    ttk.Button(btn_row, text="VRChat API 登入設定", command=_open_vrchat_api_dialog).pack(side=tk.LEFT, fill=tk.X, expand=True, padx=2)
    ttk.Button(btn_row, text="立即同步世界", command=_sync_world_now).pack(side=tk.LEFT, fill=tk.X, expand=True, padx=2)

    btn_row2 = ttk.Frame(dock_meta)
    btn_row2.grid(row=3, column=0, columnspan=3, sticky="ew", padx=2, pady=2)
    ttk.Button(btn_row2, text="OSC 拍照 (/usercamera/Capture)", command=osc_ctrl.trigger_vrchat_capture).pack(
        side=tk.LEFT, fill=tk.X, expand=True, padx=2
    )
    ttk.Button(btn_row2, text="補寫最新照片 IFD0", command=_manual_tag_latest).pack(
        side=tk.LEFT, fill=tk.X, expand=True, padx=2
    )
    dock_meta.columnconfigure(1, weight=1)

    for v in (min_focal_var, max_focal_var, min_ap_var, max_ap_var, spout_name_var, photo_dir_var):
        v.trace_add("write", _sync_and_save_config)

    status_bar = ttk.Label(root, textvariable=status_var, style="StatusBar.TLabel", relief=tk.FLAT, anchor="w")
    status_bar.pack(fill=tk.X, side=tk.BOTTOM)

    # 僅在剛開啟應用程式時套用一次深色模式 / 淺色模式配色
    apply_obs_ttk_theme(
        root,
        ttk_style,
        startup_palette,
        dock_canvas=dock_canvas,
        video_label=video_label,
        status_bar=status_bar,
    )

    # ---- 滑鼠左鍵點擊對焦 + 右鍵 FPS 視角 + 滑鼠滾輪焦距 + WASD/RF/QE 鍵盤事件綁定 ----
    pressed_keys: Set[str] = set()
    rmb_State: Dict[str, Any] = {
        "active": False,
        "last_x": 0,
        "last_y": 0,
        "center_screen_x": 0,
        "center_screen_y": 0,
    }

    def _is_typing_in_entry() -> bool:
        focused = root.focus_get()
        return isinstance(focused, (tk.Entry, ttk.Entry, ttk.Combobox))

    def _on_key_press(event: tk.Event) -> None:  # type: ignore[type-arg]
        if _is_typing_in_entry():
            return
        ks = (event.keysym or "").lower()
        if ks == "home":
            _on_reset_camera_pose()
            return
        if ks:
            pressed_keys.add(ks)

    def _on_key_release(event: tk.Event) -> None:  # type: ignore[type-arg]
        ks = (event.keysym or "").lower()
        pressed_keys.discard(ks)

    def _on_lmb_click_focus(event: tk.Event) -> None:  # type: ignore[type-arg]
        """
        滑鼠左鍵點擊上方監看畫面：
        僅當處於手動指定對焦模式 (`Point AF` 或 `Manual Focus`) 時觸發設定對焦點並在監看畫面留下對焦方框。
        """
        video_label.focus_set()
        if osc_ctrl.state.focus_mode not in (FocusMode.POINT_AF, FocusMode.MANUAL_FOCUS):
            status_var.set(
                f"當前為自動偵測模式 ({osc_ctrl.state.focus_mode.value})，請切換至 Point AF 或 Manual Focus 以使用滑鼠點擊對焦"
            )
            return

        uv = LAST_VIEWPORT_RECTS.map_click_to_uv(event.x, event.y)
        if uv is None:
            return
        res = osc_ctrl.set_focus_point_uv(uv[0], uv[1], send_now=True)
        if res is not None:
            fx, fy = res
            _sync_and_save_config()
            status_var.set(
                f"已設定對焦點 ({osc_ctrl.state.focus_mode.value}): ps_fx={fx:+.2f}, ps_fy={fy:+.2f}"
            )

    def _is_ctrl_pressed(event: tk.Event) -> bool:  # type: ignore[type-arg]
        if (int(getattr(event, "state", 0)) & 0x0004) != 0:
            return True
        if any(k in pressed_keys for k in ("control_l", "control_r", "control")):
            return True
        if sys.platform == "win32":
            try:
                # VK_CONTROL = 0x11
                if bool(ctypes.windll.user32.GetAsyncKeyState(0x11) & 0x8000):
                    return True
            except Exception:
                pass
        return False

    def _extract_wheel_steps(event: tk.Event) -> float:  # type: ignore[type-arg]
        if getattr(event, "num", None) == 4:
            return 1.0
        if getattr(event, "num", None) == 5:
            return -1.0
        delta = getattr(event, "delta", 0)
        if delta != 0:
            return float(delta) / 120.0 if abs(delta) >= 120 else (1.0 if delta > 0 else -1.0)
        return 0.0

    def _on_global_mouse_wheel(event: tk.Event) -> Optional[str]:  # type: ignore[type-arg]
        steps = _extract_wheel_steps(event)
        if abs(steps) <= 1e-6:
            return None

        # 在視窗任意位置按下 Ctrl + 滾輪：增加 / 減少靈敏度
        if _is_ctrl_pressed(event):
            new_sens = osc_ctrl.apply_ctrl_wheel_sensitivity(steps)
            sens_var.set(new_sens)
            sens_label_var.set(f"{new_sens:.2f}x")
            _sync_and_save_config()
            status_var.set(f"靈敏度已調整: {new_sens:.2f}x (Ctrl + 滾輪)")
            return "break"

        # 未按 Ctrl 時，若滑鼠位於上方監看畫面則調整焦距
        if getattr(event, "widget", None) is video_label:
            new_focal = osc_ctrl.apply_mouse_wheel_zoom(steps, send_now=True)
            zoom_radial_var.set(round(osc_ctrl.state.zoom_radial, 4))
            focal_label_var.set(f"{new_focal:.1f} mm")
            _sync_and_save_config()
            return "break"
        return None

    def _on_rmb_press(event: tk.Event) -> None:  # type: ignore[type-arg]
        video_label.focus_set()
        rmb_State["active"] = True
        rmb_State["last_x"] = event.x_root
        rmb_State["last_y"] = event.y_root
        rmb_State["center_screen_x"] = video_label.winfo_rootx() + video_label.winfo_width() // 2
        rmb_State["center_screen_y"] = video_label.winfo_rooty() + video_label.winfo_height() // 2
        try:
            video_label.configure(cursor="none")
        except tk.TclError:
            pass

    def _on_rmb_motion(event: tk.Event) -> None:  # type: ignore[type-arg]
        if not rmb_State["active"]:
            return
        dx = event.x_root - rmb_State["last_x"]
        dy = event.y_root - rmb_State["last_y"]
        if dx == 0 and dy == 0:
            return

        osc_ctrl.apply_mouse_look(dx, dy, send_now=True)

        if sys.platform == "win32":
            cx = rmb_State["center_screen_x"]
            cy = rmb_State["center_screen_y"]
            try:
                ctypes.windll.user32.SetCursorPos(int(cx), int(cy))
                rmb_State["last_x"] = cx
                rmb_State["last_y"] = cy
                return
            except Exception:
                pass

        rmb_State["last_x"] = event.x_root
        rmb_State["last_y"] = event.y_root

    def _on_rmb_release(_event: tk.Event) -> None:  # type: ignore[type-arg]
        rmb_State["active"] = False
        try:
            video_label.configure(cursor="crosshair")
        except tk.TclError:
            pass

    root.bind_all("<KeyPress>", _on_key_press)
    root.bind_all("<KeyRelease>", _on_key_release)
    root.bind_all("<FocusOut>", lambda _e: pressed_keys.clear())

    video_label.bind("<ButtonPress-1>", _on_lmb_click_focus)
    video_label.bind("<ButtonPress-3>", _on_rmb_press)
    video_label.bind("<B3-Motion>", _on_rmb_motion)
    video_label.bind("<ButtonRelease-3>", _on_rmb_release)

    root.bind_all("<MouseWheel>", _on_global_mouse_wheel)
    root.bind_all("<Control-MouseWheel>", _on_global_mouse_wheel)
    root.bind_all("<Button-4>", _on_global_mouse_wheel)
    root.bind_all("<Button-5>", _on_global_mouse_wheel)
    root.bind_all("<Control-Button-4>", _on_global_mouse_wheel)
    root.bind_all("<Control-Button-5>", _on_global_mouse_wheel)

    last_tick = [time.perf_counter()]
    last_root_geom = [(0, 0, 0, 0)]
    last_window_move_ts = [0.0]
    window_drag_active = [False]

    def _on_root_configure(event: tk.Event) -> None:  # type: ignore[type-arg]
        if event.widget is root:
            geom_now = (event.x, event.y, event.width, event.height)
            if geom_now != last_root_geom[0]:
                last_root_geom[0] = geom_now
                last_window_move_ts[0] = time.perf_counter()
                window_drag_active[0] = True

    root.bind("<Configure>", _on_root_configure)

    def _is_user_dragging_window(now_ts: float) -> bool:
        """
        判斷使用者是否正在按住滑鼠左鍵拖曳視窗標題列或調整視窗大小：
        在 Windows 上一旦觸發視窗位移 (`window_drag_active`)，只要滑鼠左鍵 (`VK_LBUTTON=0x01`) 仍按住，
        就維持完全讓出 UI 主執行緒，即使拖到一半滑鼠暫停也不會搶佔執行緒重繪，直到放開滑鼠左鍵為止。
        """
        if not window_drag_active[0]:
            return False
        if sys.platform == "win32":
            try:
                # VK_LBUTTON = 0x01
                if bool(ctypes.windll.user32.GetAsyncKeyState(0x01) & 0x8000):
                    return True
            except Exception:
                pass
        if (now_ts - last_window_move_ts[0]) < 0.09:
            return True
        window_drag_active[0] = False
        return False

    def _set_str_if_changed(var: tk.StringVar, new_val: str) -> None:
        if var.get() != new_val:
            var.set(new_val)

    # ---- 專屬背景擷取與雙視角合成執行緒 (Background Spout2 + OpenCV Worker Thread) ----
    # 將 Spout2 OpenGL 接收、0°/90° 縮放旋轉與 OSD 合成完全移出 Tkinter UI 執行緒：
    # 1) 即使切換到 VRChat 遊戲內操作 (本視窗退至背景)，背景執行緒依然獨立以 60 FPS 持續拉取 Spout2 畫面，絕不凍結；
    # 2) UI 主執行緒不再執行任何 OpenGL / OpenCV / NumPy 運算，移動視窗時 0 阻塞、絲滑無卡頓。
    worker_running = [True]
    latest_pil_slot: List[Optional[Tuple[int, Image.Image]]] = [None]
    displayed_frame_seq = [0]
    cached_photo_img: List[Optional[Tuple[int, int, Any]]] = [None]

    def _video_worker_loop() -> None:
        seq = 0
        while worker_running[0]:
            t0 = time.perf_counter()
            try:
                req_sender = pending_spout_sender[0]
                if req_sender is not None:
                    pending_spout_sender[0] = None
                    spout_receiver.set_sender_name(req_sender)

                focal_mm = osc_ctrl.current_focal_length_mm
                aperture_f = osc_ctrl.current_aperture_f
                exposure_ev = osc_ctrl.current_exposure_ev
                pose = (
                    osc_ctrl.state.pos_x,
                    osc_ctrl.state.pos_y,
                    osc_ctrl.state.pos_z,
                    osc_ctrl.state.pitch_deg,
                    osc_ctrl.state.yaw_deg,
                    osc_ctrl.state.roll_deg,
                )
                raw_frame = spout_receiver.receive_frame(focal_mm, aperture_f, pose, exposure_ev=exposure_ev)
                if seq % 45 == 0 and spout_receiver._spout is not None and not spout_receiver.is_receiving_live:
                    try:
                        detected_senders_cache[:] = spout_receiver.list_available_senders()
                    except Exception:
                        pass

                spout_state_str = (
                    f"LIVE:{spout_receiver.connected_sender}"
                    if spout_receiver.is_receiving_live
                    else "Preview"
                )
                vw = max(200, viewport_size[0])
                vh = max(120, viewport_size[1])

                composed = render_camera_overlays(
                    raw_frame,
                    overlay_settings,
                    focal_mm=focal_mm,
                    aperture_f=aperture_f,
                    exposure_ev=exposure_ev,
                    focus_mode_str=osc_ctrl.state.focus_mode.value,
                    focus_point_xy=(osc_ctrl.state.focus_x, osc_ctrl.state.focus_y),
                    focus_box_active=osc_ctrl.state.focus_box_active,
                    world_name=world_tracker.current_world.world_name,
                    world_id=world_tracker.current_world.world_id,
                    camera_pose=pose,
                    spout_status=spout_state_str,
                    target_width=vw,
                    target_height=vh,
                    palette=startup_palette,
                )
                seq += 1
                latest_pil_slot[0] = (seq, Image.fromarray(composed))
            except Exception:
                pass

            elapsed = time.perf_counter() - t0
            sleep_sec = max(0.002, 0.016 - elapsed)
            time.sleep(sleep_sec)

    video_worker_thread = threading.Thread(target=_video_worker_loop, daemon=True)
    video_worker_thread.start()

    def _update_frame() -> None:
        t_frame_start = time.perf_counter()
        dt = min(0.1, max(0.001, t_frame_start - last_tick[0]))
        last_tick[0] = t_frame_start

        if pressed_keys and not _is_typing_in_entry():
            osc_ctrl.apply_keyboard_controls(pressed_keys, dt, send_now=True)

        # 若正在按住滑鼠左鍵拖曳視窗，UI 執行緒立即返回 (耗時 0.0ms)，確保視窗移動完全不卡頓
        if _is_user_dragging_window(t_frame_start):
            root.after(20, _update_frame)
            return

        overlay_settings.dual_view_0_and_90 = dual_view_var.get()
        overlay_settings.show_histogram = hist_var.get()
        overlay_settings.show_crosshair = cross_var.get()
        overlay_settings.show_safe_area = safe_var.get()
        overlay_settings.show_hud_info = hud_var.get()
        overlay_settings.guide_type = GuideLineType(guide_var.get())

        focal_mm = osc_ctrl.current_focal_length_mm
        aperture_f = osc_ctrl.current_aperture_f
        exposure_ev = osc_ctrl.current_exposure_ev
        _set_str_if_changed(focal_label_var, f"{focal_mm:.1f} mm")
        _set_str_if_changed(ap_label_var, f"f/{aperture_f:.2f}")
        _set_str_if_changed(exp_label_var, f"{exposure_ev:+.2f} EV")
        _set_str_if_changed(
            world_display_var,
            f"{world_tracker.current_world.world_name} ({world_tracker.current_world.world_id})",
        )

        pose = (
            osc_ctrl.state.pos_x,
            osc_ctrl.state.pos_y,
            osc_ctrl.state.pos_z,
            osc_ctrl.state.pitch_deg,
            osc_ctrl.state.yaw_deg,
            osc_ctrl.state.roll_deg,
        )
        _set_str_if_changed(
            pose_label_var,
            f"座標: ({pose[0]:+.2f}, {pose[1]:+.2f}, {pose[2]:+.2f})m | "
            f"角度: ({pose[3]:+.0f}°, {pose[4]:+.0f}°, {pose[5]:+.0f}°)",
        )

        slot = latest_pil_slot[0]
        if slot is not None:
            seq, pil_img = slot
            if seq != displayed_frame_seq[0]:
                displayed_frame_seq[0] = seq
                pw, ph = pil_img.size
                cur_cache = cached_photo_img[0]
                if cur_cache is not None and cur_cache[0] == pw and cur_cache[1] == ph:
                    # 原地更新同尺寸 PhotoImage 緩衝區，不重複建立物件與不觸發 video_label.configure 重新排版
                    cur_cache[2].paste(pil_img)
                else:
                    new_photo = ImageTk.PhotoImage(pil_img)
                    cached_photo_img[0] = (pw, ph, new_photo)
                    video_label.configure(image=new_photo)
                    video_label.image = new_photo  # type: ignore[attr-defined]

        elapsed_ms = int((time.perf_counter() - t_frame_start) * 1000.0)
        next_delay_ms = max(4, 16 - elapsed_ms)
        root.after(next_delay_ms, _update_frame)

    def _on_close() -> None:
        worker_running[0] = False
        _flush_save_config()
        photo_watcher.stop()
        osc_ctrl.stop()
        if video_worker_thread.is_alive():
            video_worker_thread.join(timeout=0.5)
        spout_receiver.close()
        root.destroy()

    def _pin_docks_to_bottom_initial() -> None:
        try:
            root.update_idletasks()
            total_h = main_pane.winfo_height()
            req_dock_h = max(238, dock_inner.winfo_reqheight() + 8)
            if total_h > req_dock_h + 100:
                main_pane.sashpos(0, total_h - req_dock_h)
            _sync_dock_canvas_window()
        except Exception:
            pass

    root.protocol("WM_DELETE_WINDOW", _on_close)
    root.after(50, _pin_docks_to_bottom_initial)
    _update_frame()
    root.mainloop()


if __name__ == "__main__":
    if "--headless-self-test" in sys.argv:
        cal = LensCalibrationConfig(min_focal_mm=12.0, max_focal_mm=300.0, min_aperture_f=1.2, max_aperture_f=22.0)
        fnt = get_utf8_font(13)
        pal = resolve_obs_palette(ThemeMode.AUTO)
        print(
            f"[SelfTest] Theme={pal.name} (Dark={pal.is_dark}), "
            f"UTF8Font={type(fnt).__name__}, "
            f"LogFocal(0.4441)={cal.radial_to_focal_mm(0.4441):.1f}mm, "
            f"LogAperture(slider=0.4909->f/{cal.slider_to_aperture_f(0.4909):.2f}), "
            f"Exposure(0.0={cal.radial_to_exposure_ev(0.0):+.1f}EV, 0.5={cal.radial_to_exposure_ev(0.5):+.1f}EV, 1.0={cal.radial_to_exposure_ev(1.0):+.1f}EV)"
        )
    else:
        launch_desktop_gui()