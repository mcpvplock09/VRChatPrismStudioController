#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
VRChatPrismStudioController (VRC PSC)
=====================================
獨立運行的桌面端 VRChat 攝影控制、Spout2 雙視角監看與 AI 美學自動取景中心，完整相容並可替代 VRCPrismStudio Unity 專案：
  - 啟動時單次偵測系統深色模式 / 淺色模式並套用配色。
  - 跨平台 UTF-8 / CJK 字形真實性驗證 (`font_supports_cjk` & `char_has_glyph`) 與分層隔離 OSD 渲染，徹底消除 `□` 正方框與文字重疊。
  - 滑鼠左鍵點擊對焦 (`Point AF` / `Manual Focus`) 與監看畫面對焦方框顯示。
  - 鏡頭光學對數(指數)曲線與對焦/曝光/靈敏度系統：
    * 焦距 (`12 ~ 300 mm`) 與光圈 (`f/1.2 ~ f/22`) 採用與遊戲內一致的對數(指數)插值曲線 (`log_lerp`)；UI 光圈滑條越靠前光圈值越少。
    * 曝光補償 (Exposure EV) 控制：範圍 `-3.0 EV` ~ `+3.0 EV` (`50%` 為 `0.0 EV`)，自動寫入照片 EXIF (`0x9204 ExposureBiasValue`)。
    * 對焦模式 (`Point AF`、`Face Detection`、`Selfie AF`、`Manual Focus`) 與 VirtualLens2 解析度 (`1080p` / `1440p` / `4K` / `8K`) 控制。
    * 運鏡靈敏度控制條 (`0.05x ~ 3.00x`) 與全視窗任意位置 `Ctrl + 滾輪` 快捷增減靈敏度。
  - AI 取景拍攝 (`AestheticPredictorEngine` + `AIAutoFramingController`)：
    * 舊版 `model/` 獨立評分權重已停用；內建掃描使用 Builtin CV，完整 SigLIP2／InsightFace／PickScore／HPS v2 由統一 `models/` sidecar 提供。
    * 玩家可設定 1~60 秒掃描時間；按下「AI取景拍攝」後每秒評估一個環繞候選點，搜尋最佳美學角度、構圖位置與焦距，鎖定最高分畫面後自動對焦並觸發快門拍照。
    * 可啟用逐秒評分時間線，記錄時間、分數、相機座標、Pitch/Yaw/Roll、焦距與光圈；低於可調分數門檻的樣本會被篩除。
  - AI Virtual Photographer sidecar：
    * 原始 Spout 幀會以時間戳、序號、相機快照與共享記憶體傳給本地 sidecar，WebSocket 不承載原始影像。
    * Manual / Assist / Auto 共用 CameraCommandArbiter；手動輸入可立即收回控制權，AI 動作受位移、旋轉與鏡頭變化上限保護。
    * SigLIP2、InsightFace、PickScore、HPS v2 與 TorchScript SAC Actor 皆為可選後端，缺少模型時回退 OpenCV deterministic visual servo。
  - 背景獨立擷取執行緒 (`_video_worker_loop`)、Windows 10/11 EcoQoS 背景防凍結機制、PyInstaller `--onefile` 同目錄 `config.json` 自動建立、VRChat API 世界同步與 IFD0 / EXIF / XMP 寫入。

依賴套件安裝：
  pip install numpy opencv-python Pillow SpoutGL
  (AI sidecar 使用 scripts/setup_ai_runtime.ps1 建立獨立 .venv-ai 並驗證 models/)
"""

from __future__ import annotations

import base64
import ctypes
import dataclasses
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
import hashlib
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
    import cv2
    HAS_CV2 = True
except ImportError:
    HAS_CV2 = False

try:
    import SpoutGL  # type: ignore
    HAS_SPOUTGL = True
except ImportError:
    HAS_SPOUTGL = False

try:
    import onnxruntime as ort  # type: ignore
    HAS_ORT = True
except ImportError:
    HAS_ORT = False

try:
    from ai_service.camera_control import CameraCommandArbiter
    from ai_service.client import AIServiceClient
    from ai_service.process_manager import AIServiceProcessManager
    from ai_service.protocol import CameraAction, CameraRestorePoint, CameraSnapshot

    HAS_AI_VIRTUAL_PHOTOGRAPHER = True
    AI_VIRTUAL_PHOTOGRAPHER_IMPORT_ERROR = ""
except Exception as ai_import_exc:
    CameraCommandArbiter = None  # type: ignore[assignment]
    AIServiceClient = None  # type: ignore[assignment]
    AIServiceProcessManager = None  # type: ignore[assignment]
    CameraAction = None  # type: ignore[assignment]
    CameraRestorePoint = None  # type: ignore[assignment]
    CameraSnapshot = None  # type: ignore[assignment]
    HAS_AI_VIRTUAL_PHOTOGRAPHER = False
    AI_VIRTUAL_PHOTOGRAPHER_IMPORT_ERROR = f"{type(ai_import_exc).__name__}: {ai_import_exc}"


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


# ============================================================================
# 0.5 深色模式 / 淺色模式配色系統與系統自動偵測
# ============================================================================

class ThemeMode(str, Enum):
    """應用程式主題配色模式 (啟動時自動偵測作業系統深色模式/淺色模式)。"""
    AUTO = "自動偵測"
    OBS_YAMI_DARK = "深色模式"
    OBS_LIGHT = "淺色模式"


@dataclass(frozen=True)
class OBSThemePalette:
    """深色模式與淺色模式標準配色結構。"""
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
    """自動偵測作業系統目前是否處於深色模式 (Dark Mode)。"""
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
        res = dwmapi.DwmSetWindowAttribute(ctypes.c_void_p(hwnd), 20, ctypes.byref(val), ctypes.sizeof(val))
        if res != 0:
            dwmapi.DwmSetWindowAttribute(ctypes.c_void_p(hwnd), 19, ctypes.byref(val), ctypes.sizeof(val))
    except Exception:
        pass


def disable_windows_background_throttling() -> bool:
    """解除 Windows 10/11 對背景執行緒與 OpenGL / Spout2 的節流策略 (EcoQoS / Power Throttling / Timer Coalescing)。"""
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
        kernel32.SetPriorityClass(current_proc, 0x00008000)

        class PROCESS_POWER_THROTTLING_STATE(ctypes.Structure):
            _fields_ = [
                ("Version", ctypes.c_uint32),
                ("ControlMask", ctypes.c_uint32),
                ("StateMask", ctypes.c_uint32),
            ]

        ppt = PROCESS_POWER_THROTTLING_STATE()
        ppt.Version = 1
        ppt.ControlMask = 0x1 | 0x4
        ppt.StateMask = 0x0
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
# 1. 數學與對數(指數)插值換算模組 (Focal Length / Aperture / Exposure EV / 3D Math)
# ============================================================================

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
    VRCLENS = "VRCLens"
    VIRTUALLENS2 = "VirtualLens2"
    INTEGRAL = "Integral"
    FLEXFISHEYE = "FlexFishEye"
    VRCHAT_NATIVE = "VRChatNative"


class FocusMode(str, Enum):
    POINT_AF = "Point AF"
    FACE_DETECTION = "Face Detection"
    SELFIE_AF = "Selfie AF"
    MANUAL_FOCUS = "Manual Focus"


class VL2Resolution(str, Enum):
    FHD_1080P = "FHD (1080p, 1920x1080)"
    QHD_1440P = "QHD (1440p, 2560x1440)"
    UHD_4K_2160P = "4K (2160p, 3840x2160)"
    UHD_8K_4320P = "8K (4320p, 7680x4320)"


class TransmitMode(str, Enum):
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
    zoom_radial: float = 0.38
    aperture_radial: float = 0.62
    focus_mode: FocusMode = FocusMode.POINT_AF
    vl2_resolution: VL2Resolution = VL2Resolution.FHD_1080P
    focus_radial: float = 0.25
    exposure_radial: float = 0.50
    focus_x: float = 0.0
    focus_y: float = 0.0
    focus_box_active: bool = False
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

    def snapshot_state(self) -> PrismCameraState:
        """Return a detached camera-state snapshot safe for worker threads."""
        with self._lock:
            return dataclasses.replace(self.state)

    def snapshot_calibration(self) -> LensCalibrationConfig:
        with self._lock:
            return dataclasses.replace(self.calibration)

    def build_ai_camera_snapshot(self) -> Optional[CameraSnapshot]:
        if CameraSnapshot is None:
            return None
        state = self.snapshot_state()
        return CameraSnapshot(
            x=float(state.pos_x),
            y=float(state.pos_y),
            z=float(state.pos_z),
            pitch_deg=float(state.pitch_deg),
            yaw_deg=float(state.yaw_deg),
            roll_deg=float(state.roll_deg),
            zoom_radial=float(state.zoom_radial),
            aperture_radial=float(state.aperture_radial),
            exposure_radial=float(state.exposure_radial),
            focus_mode=state.focus_mode.value,
            focus_radial=float(state.focus_radial),
            focus_x=float(state.focus_x),
            focus_y=float(state.focus_y),
            focus_box_active=bool(state.focus_box_active),
            camera_type=self.camera_type.value,
        )

    def set_normalized_properties(
        self,
        zoom_radial: Optional[float] = None,
        aperture_radial: Optional[float] = None,
        exposure_radial: Optional[float] = None,
        send_now: bool = True,
    ) -> None:
        """Update normalized lens values through one public, lock-safe entry point."""
        with self._lock:
            if zoom_radial is not None:
                self.state.zoom_radial = clamp01(zoom_radial)
            if aperture_radial is not None:
                self.state.aperture_radial = clamp01(aperture_radial)
            if exposure_radial is not None:
                self.state.exposure_radial = clamp01(exposure_radial)
        if send_now:
            self.send_camera_properties(immediate=True)

    def apply_camera_snapshot(
        self,
        snapshot: CameraSnapshot,
        send_now: bool = True,
    ) -> None:
        """Atomically restore a complete saved camera/optical checkpoint."""
        with self._lock:
            self.state.pos_x = float(snapshot.x)
            self.state.pos_y = float(snapshot.y)
            self.state.pos_z = float(snapshot.z)
            self.state.pitch_deg = clamp(float(snapshot.pitch_deg), -89.9, 89.9)
            self.state.yaw_deg = wrap_angle_180(float(snapshot.yaw_deg))
            self.state.roll_deg = wrap_angle_180(float(snapshot.roll_deg))
            self.state.zoom_radial = clamp01(snapshot.zoom_radial)
            self.state.aperture_radial = clamp01(snapshot.aperture_radial)
            self.state.exposure_radial = clamp01(snapshot.exposure_radial)
            self.state.focus_radial = clamp01(snapshot.focus_radial)
            self.state.focus_x = clamp(snapshot.focus_x, -1.0, 1.0)
            self.state.focus_y = clamp(snapshot.focus_y, -1.0, 1.0)
            self.state.focus_box_active = bool(snapshot.focus_box_active)
            try:
                self.state.focus_mode = FocusMode(snapshot.focus_mode)
            except ValueError:
                pass
            try:
                self.camera_type = ClientCameraType(snapshot.camera_type)
            except ValueError:
                pass
            fwd, up = euler_unity_to_vectors(
                self.state.pitch_deg,
                self.state.yaw_deg,
                self.state.roll_deg,
                forward_distance=self.state.point_forward_distance,
            )
            self._recv_forward_vec = [float(fwd[0]), float(fwd[1]), float(fwd[2])]
            self._recv_up_vec = [float(up[0]), float(up[1]), float(up[2])]
        if send_now:
            self.send_all(immediate=True)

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
        with self._lock:
            return clamp01(1.0 - self.state.aperture_radial)

    def set_aperture_slider_pos(self, slider_pos: float, send_now: bool = True) -> float:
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
        resolved = FocusMode(mode) if not isinstance(mode, FocusMode) else mode
        with self._lock:
            self.state.focus_mode = resolved
            if resolved in (FocusMode.FACE_DETECTION, FocusMode.SELFIE_AF):
                self.state.focus_box_active = False
        if send_now:
            self.send_camera_properties(immediate=True)
        return resolved

    def set_vl2_resolution(self, resolution: VL2Resolution | str | int, send_now: bool = True) -> VL2Resolution:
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
        with self._lock:
            cfg = self.hotkey_config
            cfg.sensitivity = round(clamp(float(sensitivity), cfg.min_sensitivity, cfg.max_sensitivity), 3)
            return cfg.sensitivity

    def apply_ctrl_wheel_sensitivity(self, wheel_steps: float) -> float:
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
    NONE = "無參考線 (Off)"
    RULE_OF_THIRDS = "三分法九宮格 (Rule of Thirds)"
    GOLDEN_RATIO = "黃金分割線 (Phi 1:0.618:1)"
    DIAGONALS = "對角線構圖 (Diagonals)"
    CROSSHAIR = "中心十字準星 (Crosshair)"
    ALL = "全部顯示 (All Guides)"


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


LAST_VIEWPORT_RECTS = ViewportSubRects()


class _Win32GLContext:
    """在 Windows 環境下建立位於螢幕 (0, 0) 的 1x1 極透明穿透 ToolWindow 與 OpenGL Context 供 `SpoutGL` 使用。"""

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
            pfd.dwFlags = 0x00000004 | 0x00000020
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
    """高效能零拷貝 Spout2 畫面捕獲器。"""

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
        self._receive_lock = threading.RLock()
        self._source_update_ts = 0.0
        self._frame_generation = 0
        self._last_sender_frame: Optional[int] = None
        self._last_frame_fingerprint: Optional[bytes] = None

        self._init_spout()

    def bind_window_handle(self, hwnd: int) -> None:
        self._hwnd = hwnd
        self._gl_ctx.ensure_current(hwnd)

    def latest_frame_age_sec(self) -> float:
        with self._receive_lock:
            if self._source_update_ts <= 0.0:
                return float("inf")
            return max(0.0, time.monotonic() - self._source_update_ts)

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
        with self._receive_lock:
            self.sender_name = sender_name.strip()
            self.connected_sender = ""
            self._rgba_buf = None
            self.is_receiving_live = False
            self._last_sender_scan_ts = 0.0
            self._last_frame_fingerprint = None
            self._init_spout()

    def receive_frame(
        self,
        focal_mm: float = 50.0,
        aperture_f: float = 2.8,
        camera_pose: Tuple[float, float, float, float, float, float] = (0.0, 1.5, 2.0, 0.0, 180.0, 0.0),
        exposure_ev: float = 0.0,
        copy_frame: bool = False,
    ) -> np.ndarray:
        with self._receive_lock:
            return self._receive_frame_locked(
                focal_mm=focal_mm,
                aperture_f=aperture_f,
                camera_pose=camera_pose,
                exposure_ev=exposure_ev,
                copy_frame=copy_frame,
            )

    def _receive_frame_locked(
        self,
        focal_mm: float = 50.0,
        aperture_f: float = 2.8,
        camera_pose: Tuple[float, float, float, float, float, float] = (0.0, 1.5, 2.0, 0.0, 180.0, 0.0),
        exposure_ev: float = 0.0,
        copy_frame: bool = False,
    ) -> np.ndarray:
        if self._spout is not None:
            try:
                self._gl_ctx.ensure_current(self._hwnd)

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
                    source_updated = bool(self._spout.isUpdated())
                    sender_frame: Optional[int] = None
                    try:
                        get_sender_frame = getattr(self._spout, "getSenderFrame", None)
                        if callable(get_sender_frame):
                            sender_frame = int(get_sender_frame())
                    except Exception:
                        sender_frame = None
                    if source_updated:
                        new_w = int(self._spout.getSenderWidth())
                        new_h = int(self._spout.getSenderHeight())
                        if new_w > 0 and new_h > 0 and (new_w != self.width or new_h != self.height):
                            self.width, self.height = new_w, new_h
                            self._rgba_buf = np.empty((self.height, self.width, 4), dtype=np.uint8)
                            self._spout.receiveImage(memoryview(self._rgba_buf), gl_rgba, False, 0)

                    if bool(np.any(self._rgba_buf[::16, ::16, :3])):
                        frame_number_changed = (
                            sender_frame is not None
                            and sender_frame != self._last_sender_frame
                        )
                        frame_fingerprint = hashlib.blake2s(
                            self._rgba_buf[::32, ::32, :3].tobytes(),
                            digest_size=8,
                        ).digest()
                        frame_content_changed = (
                            frame_fingerprint != self._last_frame_fingerprint
                        )
                        if (
                            source_updated
                            or frame_number_changed
                            or frame_content_changed
                            or self._source_update_ts <= 0.0
                        ):
                            self._source_update_ts = time.monotonic()
                            self._frame_generation += 1
                        if sender_frame is not None:
                            self._last_sender_frame = sender_frame
                        self._last_frame_fingerprint = frame_fingerprint
                        rgb_source = self._rgba_buf[:, :, :3]
                        rgb_view = (
                            np.array(rgb_source, dtype=np.uint8, copy=True, order="C")
                            if copy_frame
                            else rgb_source
                        )
                        self._last_valid_frame = rgb_view
                        self.is_receiving_live = True
                        return rgb_view

                if self._last_valid_frame is not None and self.is_receiving_live:
                    if copy_frame:
                        return np.array(self._last_valid_frame, dtype=np.uint8, copy=True, order="C")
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
    if HAS_CV2:
        return cv2.resize(img_rgb, (new_w, new_h), interpolation=cv2.INTER_LINEAR)
    return np.array(
        Image.fromarray(img_rgb).resize((new_w, new_h), Image.Resampling.BILINEAR),
        dtype=np.uint8,
        copy=True,
    )


def _fast_rotate_90_ccw(img_rgb: np.ndarray) -> np.ndarray:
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
) -> np.ndarray:
    key = (target_width, start_x0, start_x90, bg_rgb)
    cached = _HEADER_STRIP_CACHE.get(key)
    if cached is not None:
        return cached
    if len(_HEADER_STRIP_CACHE) > 16:
        _HEADER_STRIP_CACHE.clear()
    strip = np.empty((22, target_width, 3), dtype=np.uint8)
    strip[:, :] = bg_rgb

    span_0 = max(20, start_x90 - start_x0 - 6)
    span_90 = max(20, target_width - start_x90 - 4)
    label_0 = "0° 橫向視角 (Landscape)" if span_0 >= 165 else ("0° 橫向視角" if span_0 >= 85 else "0°")
    label_90 = "90° 直向視角 (Portrait)" if span_90 >= 160 else ("90° 直向視角" if span_90 >= 85 else "90°")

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
        hdr_strip = _get_cached_header_strip(target_width, start_x0, start_x90, pal.preview_canvas_rgb)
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
) -> np.ndarray:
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
                pose_text = f"  |  座標: ({px:.1f}, {py:.1f}, {pz:.1f})m  角度: ({pitch:.0f}°, {yaw:.0f}°, {roll:.0f}°)"

            line1 = (
                f"[{spout_status}]  焦距: {focal_mm:.1f}mm   光圈: f/{aperture_f:.2f}   "
                f"曝光: {exposure_ev:+.1f}EV   對焦: {focus_mode_str}  |  世界: {world_name} ({world_id}){pose_text}"
            )
            if ai_status_text:
                line2 = ai_status_text
            else:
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
# 4. 設定檔自動記錄與載入管理器 (支援 PyInstaller --onefile 同目錄自動建立 config.json 與 models 資料夾)
# ============================================================================

def get_app_base_dir() -> Path:
    """
    取得應用程式真實所在目錄 (完整支援 PyInstaller `--onefile` / `--onedir` 打包與直接執行腳本)：
      - 當透過 PyInstaller `--onefile` 打包執行時 (`getattr(sys, 'frozen', False)` 為 `True` 或存在 `sys._MEIPASS`)，
        使用 `Path(sys.executable).resolve().parent` 取得 `.exe` 執行檔所在的真實資料夾。
      - 當直接以 Python 腳本執行時，回傳 `vrc_psc.py` 所在的資料夾 `Path(__file__).resolve().parent`。
    """
    if getattr(sys, "frozen", False) or hasattr(sys, "_MEIPASS"):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def get_default_config_path() -> Path:
    """動態取得與 `.exe` 執行檔 (或 `.py` 腳本) 同目錄下的 `config.json` 絕對路徑。"""
    return get_app_base_dir() / "config.json"


def get_default_model_dir() -> Path:
    """Return the unified model root; legacy flat model files are no longer loaded."""
    mdir = get_app_base_dir() / "models"
    try:
        mdir.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass
    return mdir


DEFAULT_CONFIG_PATH = get_default_config_path()

AI_BUILTIN_MODEL_KEY = "__builtin__"
AI_BUILTIN_MODEL_LABEL = "內建多維美學 (Builtin CV)"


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

    ai_scan_duration_sec: float = 8.0
    ai_selected_model: str = ""
    ai_record_timeline: bool = True
    ai_score_threshold: float = 6.0
    ai_timeline_max_entries: int = 200
    ai_orbit_radius_m: float = 2.0
    model_dir: str = ""

    vrchat_api_enabled: bool = True
    vrchat_username: str = ""
    vrchat_password: str = ""
    vrchat_auth_cookie: str = ""
    vrchat_twofactor_cookie: str = ""
    vrchat_user_agent: str = "VRCPrismStudioController/1.9 (https://github.com/github-harunadev/VRCPrismStudio)"
    vrchat_api_poll_interval_sec: float = 15.0
    last_known_world_id: str = "wrld_unknown"
    last_known_world_name: str = "Unknown World"
    world_name_cache: Dict[str, str] = field(default_factory=dict)

    photo_dir: str = field(default_factory=lambda: str(Path.home() / "Pictures" / "VRChat"))
    vrchat_log_dir: str = ""
    window_geometry: str = "1120x820"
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
                try:
                    fallback_path = Path.cwd().resolve() / "config.json"
                    fallback_path.write_text(payload_text, encoding="utf-8")
                    self.config_path = fallback_path
                except OSError:
                    pass


# ============================================================================
# 4.5 AI 美學評分引擎、統一 models sidecar 與自動環繞取景拍攝控制器
# ============================================================================

@dataclass
class AestheticEvaluationResult:
    """單幀畫面的美學評分與視覺顯著性主體分析結果 (分數範圍 1.0 ~ 10.0)。"""
    total_score: float
    neural_score: Optional[float]
    composition_thirds_score: float
    sharpness_dof_score: float
    exposure_color_score: float
    subject_uv: Tuple[float, float]
    model_name: str


@dataclass
class AICandidateShot:
    """AI 環繞取景過程中的單一候選鏡頭參數與評分記錄。"""
    step_index: int
    pos_x: float
    pos_y: float
    pos_z: float
    pitch_deg: float
    yaw_deg: float
    roll_deg: float
    zoom_radial: float
    focal_mm: float
    aperture_radial: float
    aperture_f: float
    evaluation: AestheticEvaluationResult
    exposure_radial: float = 0.5
    focus_mode: str = FocusMode.POINT_AF.value
    focus_radial: float = 0.25
    focus_x: float = 0.0
    focus_y: float = 0.0
    focus_box_active: bool = False
    elapsed_sec: float = 0.0


class AestheticPredictorEngine:
    """
    內建 CV 評分與構圖引擎。舊版獨立美學檔已停用：
      - 舊版 flat model/ 權重不再搜尋：
        1. `.onnx` 模型 (如 `nima.onnx`, `nima_mobilenetv2.onnx`, `aesthetic_predictor.onnx`, `clip_aesthetic.onnx`)：
           優先使用 `onnxruntime` (支援 DirectML / CUDA / CPU)，若未安裝 `onnxruntime` 則自動使用 OpenCV `cv2.dnn.readNetFromONNX`。
           自動識別 10 維 AVA 分佈輸出 (`sum(i * p_i)`, i=1..10) 或單一純量美學分數輸出。
        2. `.pt` / `.pth` / `.ts` TorchScript 或 PyTorch 權重檔 (若系統已安裝 `torch`)。
      - 結合構圖美學特徵 (三分法顯著性主體落點、主體清晰度與景深分離度、動態範圍曝光平衡、色彩和諧度)，
        同時計算出畫面中主體的正規化座標 `subject_uv = (u, v)` 供自動對焦使用。
    """

    SUPPORTED_EXTENSIONS = (".onnx", ".pt", ".pth", ".ts")

    def __init__(self, model_dir: Optional[str | Path] = None) -> None:
        self.model_dir = Path(model_dir).resolve() if model_dir else get_default_model_dir()
        try:
            self.model_dir.mkdir(parents=True, exist_ok=True)
        except OSError:
            pass

        self.loaded_model_path: Optional[Path] = None
        self.selected_model_key: str = AI_BUILTIN_MODEL_KEY
        self.last_load_error: str = ""
        self.backend_type: str = "builtin_cv"
        self._ort_session: Any = None
        self._ort_input_name: str = ""
        self._ort_input_size: Tuple[int, int] = (224, 224)
        self._cv_net: Any = None
        self._torch_model: Any = None
        self._lock = threading.Lock()

        self.reload_model()

    @property
    def model_display_name(self) -> str:
        if self.loaded_model_path is not None:
            return f"{self.backend_type.upper()}:{self.loaded_model_path.name}"
        return "Builtin-CV (legacy model scanning disabled)"

    def discover_model_files(self) -> List[Path]:
        # The old standalone Aesthetic Predictor V2.5 head and flat model/ files
        # are intentionally deprecated. Unified models are loaded by ai_service.
        return []

    def model_choices(self) -> List[str]:
        """回傳 UI 可選模型鍵；legacy 權重停用後固定為 Builtin CV。"""
        return [AI_BUILTIN_MODEL_KEY] + [p.name for p in self.discover_model_files()]

    def _clear_loaded_model_locked(self) -> None:
        self._ort_session = None
        self._cv_net = None
        self._torch_model = None
        self.loaded_model_path = None
        self.backend_type = "builtin_cv"

    def _load_candidate_locked(self, cand: Path) -> Tuple[bool, str]:
        """載入單一候選模型；呼叫端必須持有 `_lock`。"""
        ext = cand.suffix.lower()
        errors: List[str] = []

        if ext == ".onnx":
            if HAS_ORT:
                try:
                    providers = ["CPUExecutionProvider"]
                    avail = ort.get_available_providers()
                    for pref in ("DmlExecutionProvider", "CUDAExecutionProvider"):
                        if pref in avail:
                            providers.insert(0, pref)
                    sess = ort.InferenceSession(str(cand), providers=providers)
                    inp = sess.get_inputs()[0]
                    self._ort_input_name = inp.name
                    shape = inp.shape
                    if len(shape) == 4 and isinstance(shape[2], int) and isinstance(shape[3], int):
                        self._ort_input_size = (int(shape[3]), int(shape[2]))
                    else:
                        self._ort_input_size = (224, 224)
                    self._ort_session = sess
                    self.loaded_model_path = cand
                    self.backend_type = "onnxruntime"
                    return True, ""
                except Exception as exc:
                    errors.append(f"ONNX Runtime: {exc}")

            if HAS_CV2 and hasattr(cv2, "dnn"):
                try:
                    net = cv2.dnn.readNetFromONNX(str(cand))
                    self._cv_net = net
                    self._ort_input_size = (224, 224)
                    self.loaded_model_path = cand
                    self.backend_type = "opencv_dnn"
                    return True, ""
                except Exception as exc:
                    errors.append(f"OpenCV DNN: {exc}")
            else:
                errors.append("找不到 onnxruntime 或 OpenCV DNN 後端")

        elif ext in (".pt", ".pth", ".ts"):
            try:
                import torch  # type: ignore
            except ImportError:
                return False, "未安裝 PyTorch，無法載入 TorchScript 權重"
            except Exception as exc:
                return False, f"PyTorch 初始化失敗: {exc}"

            try:
                jit_m = torch.jit.load(str(cand), map_location="cpu")
                jit_m.eval()
                self._torch_model = jit_m
                self.loaded_model_path = cand
                self.backend_type = "torchscript"
                return True, ""
            except Exception as exc:
                errors.append(f"TorchScript: {exc}")

        return False, " | ".join(errors) if errors else "不支援的模型格式"

    def reload_model(self) -> bool:
        """重新掃描 `model/` 並自動載入第一個可用模型；全部失敗時回退內建評估器。"""
        with self._lock:
            self._clear_loaded_model_locked()
            self.selected_model_key = AI_BUILTIN_MODEL_KEY
            errors: List[str] = []
            for cand in self.discover_model_files():
                ok, err = self._load_candidate_locked(cand)
                if ok:
                    self.selected_model_key = cand.name
                    self.last_load_error = ""
                    return True
                if err:
                    errors.append(f"{cand.name}: {err}")
            self.last_load_error = " | ".join(errors)
            return False

    def select_model(self, model_key: str) -> bool:
        """明確選擇內建評估器或 `model/` 中的指定模型，並保留失敗原因供 UI 顯示。"""
        key = model_key.strip()
        with self._lock:
            self._clear_loaded_model_locked()
            self.last_load_error = ""
            if key in ("", AI_BUILTIN_MODEL_KEY, AI_BUILTIN_MODEL_LABEL):
                self.selected_model_key = AI_BUILTIN_MODEL_KEY
                return True

            candidate = next(
                (p for p in self.discover_model_files() if p.name == key or str(p) == key),
                None,
            )
            if candidate is None:
                self.selected_model_key = AI_BUILTIN_MODEL_KEY
                self.last_load_error = f"找不到模型檔: {key}"
                return False

            ok, err = self._load_candidate_locked(candidate)
            if ok:
                self.selected_model_key = candidate.name
                return True

            self._clear_loaded_model_locked()
            self.selected_model_key = AI_BUILTIN_MODEL_KEY
            self.last_load_error = err or f"無法載入模型: {candidate.name}"
            return False

    @staticmethod
    def _parse_neural_output_to_score(raw_out: np.ndarray) -> float:
        """
        將 NIMA 或 Aesthetic-Predictor 的輸出張量轉換為 `1.0 ~ 10.0` 美學分數：
          - 若輸出元素數為 10 (NIMA AVA 1~10 分機率或 Logits)：計算期望值 `sum(i * p_i, i=1..10)`
          - 若輸出為純量 (Aesthetic-Predictor 直接預測分數)：直接限制於 `[1.0, 10.0]`
        """
        arr = np.asarray(raw_out, dtype=np.float64).ravel()
        if arr.size == 0:
            return 5.0
        if arr.size == 10:
            # 判斷是否已經是總和為 1 的機率分佈，否則套用 Softmax
            if np.any(arr < 0.0) or not (0.95 <= float(np.sum(arr)) <= 1.05):
                shifted = arr - np.max(arr)
                exp_v = np.exp(shifted)
                probs = exp_v / max(1e-9, float(np.sum(exp_v)))
            else:
                probs = arr / max(1e-9, float(np.sum(arr)))
            weights = np.arange(1.0, 11.0, dtype=np.float64)
            score = float(np.sum(probs * weights))
            return clamp(score, 1.0, 10.0)
        if arr.size == 1:
            val = float(arr[0])
            # 若模型輸出為 0.0~1.0 歸一化值，映射至 1.0~10.0
            if 0.0 <= val <= 1.0:
                return clamp(1.0 + val * 9.0, 1.0, 10.0)
            return clamp(val, 1.0, 10.0)
        # 多維度特徵輸出時取加權期望
        probs = np.exp(arr - np.max(arr))
        probs /= max(1e-9, float(np.sum(probs)))
        grid = np.linspace(1.0, 10.0, arr.size, dtype=np.float64)
        return clamp(float(np.sum(probs * grid)), 1.0, 10.0)

    def _infer_neural_model(self, frame_rgb: np.ndarray) -> Optional[float]:
        """若 `model/` 資料夾已載入神經網路模型，執行前向推論回傳 `1.0 ~ 10.0` 分數。"""
        with self._lock:
            if self.backend_type == "builtin_cv":
                return None
            tw, th = self._ort_input_size
            resized = _fast_resize_rgb(frame_rgb, tw, th).astype(np.float32) / 255.0
            # ImageNet / CLIP 標準化
            mean = np.array([0.485, 0.456, 0.406], dtype=np.float32)
            std = np.array([0.229, 0.224, 0.225], dtype=np.float32)
            norm = (resized - mean) / std
            chw = np.transpose(norm, (2, 0, 1))[None, :, :, :]  # (1, 3, H, W)

            try:
                if self.backend_type == "onnxruntime" and self._ort_session is not None:
                    outputs = self._ort_session.run(None, {self._ort_input_name: chw})
                    return self._parse_neural_output_to_score(outputs[0])
                if self.backend_type == "opencv_dnn" and self._cv_net is not None:
                    self._cv_net.setInput(chw)
                    out = self._cv_net.forward()
                    return self._parse_neural_output_to_score(out)
                if self.backend_type == "torchscript" and self._torch_model is not None:
                    import torch  # type: ignore
                    with torch.no_grad():
                        t_in = torch.from_numpy(chw)
                        out = self._torch_model(t_in).cpu().numpy()
                        return self._parse_neural_output_to_score(out)
            except Exception:
                return None
        return None

    def evaluate_frame(self, frame_rgb: np.ndarray) -> AestheticEvaluationResult:
        """
        評估單幀畫面的美學品質與主體位置：
          1. 計算視覺顯著性圖 (Visual Saliency Map) 與主體重心 `subject_uv = (u, v)`
          2. 評估三分法構圖得分 (`composition_thirds_score`)、主體清晰度與景深分離度 (`sharpness_dof_score`)、曝光與色彩平衡 (`exposure_color_score`)
          3. 若 `model/` 中載入了 NIMA / Aesthetic-Predictor 模型，將神經網路美學得分 (權重 75%) 與構圖評估 (權重 25%) 融合。
        """
        small = _fast_resize_rgb(frame_rgb, 160, 90).astype(np.float32)
        h, w, _ = small.shape

        r = small[:, :, 0]
        g = small[:, :, 1]
        b = small[:, :, 2]
        luma = 0.299 * r + 0.587 * g + 0.114 * b

        # 1. 計算邊緣梯度與局部對比度顯著性 (Saliency Map)
        gx = np.abs(np.diff(luma, axis=1, prepend=luma[:, :1]))
        gy = np.abs(np.diff(luma, axis=0, prepend=luma[:1, :]))
        grad_mag = np.sqrt(gx * gx + gy * gy)

        max_ch = np.maximum(np.maximum(r, g), b)
        min_ch = np.minimum(np.minimum(r, g), b)
        sat = (max_ch - min_ch) / np.maximum(1.0, max_ch)

        # 中央與三分點先驗權重 (避免背景邊緣雜訊搶走主體中心)
        yy = np.linspace(0.0, 1.0, h, dtype=np.float32)[:, None]
        xx = np.linspace(0.0, 1.0, w, dtype=np.float32)[None, :]
        center_prior = np.exp(-((xx - 0.5) ** 2 + (yy - 0.5) ** 2) / 0.28)
        saliency = (grad_mag * 0.7 + sat * 45.0 * 0.3) * (0.35 + 0.65 * center_prior)

        total_sal = float(np.sum(saliency))
        if total_sal > 1e-5:
            u_sal = float(np.sum(xx * saliency) / total_sal)
            v_sal = float(np.sum(yy * saliency) / total_sal)
        else:
            u_sal, v_sal = 0.5, 0.5
        u_sal = clamp(u_sal, 0.12, 0.88)
        v_sal = clamp(v_sal, 0.12, 0.88)

        # 2. 三分法與黃金構圖得分 (檢查顯著性峰值與 4 個三分交點的距離，以及三分線上能量集中度)
        thirds_pts = ((1.0 / 3.0, 1.0 / 3.0), (2.0 / 3.0, 1.0 / 3.0), (1.0 / 3.0, 2.0 / 3.0), (2.0 / 3.0, 2.0 / 3.0))
        min_dist_thirds = min(math.hypot(u_sal - tx, v_sal - ty) for tx, ty in thirds_pts)
        # 距離三分點越近 (理想 <= 0.18) 得分越高
        thirds_align = math.exp(-(min_dist_thirds ** 2) / 0.045)

        # 檢查主體區域能量佔比 (Subject Prominence)
        rx0 = max(0, int((u_sal - 0.18) * w))
        rx1 = min(w, int((u_sal + 0.18) * w))
        ry0 = max(0, int((v_sal - 0.22) * h))
        ry1 = min(h, int((v_sal + 0.22) * h))
        subj_sal_mean = float(np.mean(saliency[ry0:ry1, rx0:rx1])) if (rx1 > rx0 and ry1 > ry0) else 1.0
        global_sal_mean = max(1e-4, float(np.mean(saliency)))
        prominence = clamp((subj_sal_mean / global_sal_mean - 0.8) / 1.4, 0.0, 1.0)
        comp_score = clamp(1.0 + 9.0 * (0.55 * thirds_align + 0.45 * prominence), 1.0, 10.0)

        # 3. 主體清晰度與景深分離度得分 (Subject Sharpness vs Border Bokeh Separation)
        subj_grad = float(np.mean(grad_mag[ry0:ry1, rx0:rx1])) if (rx1 > rx0 and ry1 > ry0) else float(np.mean(grad_mag))
        border_mask = np.ones((h, w), dtype=bool)
        border_mask[int(h * 0.15):int(h * 0.85), int(w * 0.15):int(w * 0.85)] = False
        border_grad = max(0.5, float(np.mean(grad_mag[border_mask])))
        dof_ratio = clamp((subj_grad / border_grad - 0.7) / 1.8, 0.0, 1.0)
        sharp_norm = clamp(subj_grad / 18.0, 0.0, 1.0)
        sharp_dof_score = clamp(1.0 + 9.0 * (0.55 * sharp_norm + 0.45 * dof_ratio), 1.0, 10.0)

        # 4. 曝光平衡、動態範圍與色彩豐富度得分
        mean_luma = float(np.mean(luma))
        std_luma = float(np.std(luma))
        over_exposed = float(np.mean(luma > 248.0))
        under_exposed = float(np.mean(luma < 7.0))
        # 理想平均亮度約在 105 ~ 140 之間
        luma_balance = math.exp(-((mean_luma - 122.0) ** 2) / (2.0 * (48.0 ** 2)))
        contrast_norm = clamp(std_luma / 58.0, 0.0, 1.0)
        sat_mean = float(np.mean(sat))
        color_harmony = math.exp(-((sat_mean - 0.42) ** 2) / (2.0 * (0.25 ** 2)))
        clip_penalty = clamp(1.0 - 2.5 * (over_exposed + under_exposed), 0.1, 1.0)
        exp_color_score = clamp(
            1.0 + 9.0 * clip_penalty * (0.45 * luma_balance + 0.30 * contrast_norm + 0.25 * color_harmony),
            1.0,
            10.0,
        )

        cv_total = clamp(
            0.40 * comp_score + 0.32 * sharp_dof_score + 0.28 * exp_color_score,
            1.0,
            10.0,
        )

        neural_val = self._infer_neural_model(frame_rgb)
        if neural_val is not None:
            final_score = clamp(0.75 * neural_val + 0.25 * cv_total, 1.0, 10.0)
        else:
            final_score = cv_total

        return AestheticEvaluationResult(
            total_score=round(final_score, 3),
            neural_score=round(neural_val, 3) if neural_val is not None else None,
            composition_thirds_score=round(comp_score, 3),
            sharpness_dof_score=round(sharp_dof_score, 3),
            exposure_color_score=round(exp_color_score, 3),
            subject_uv=(round(u_sal, 4), round(v_sal, 4)),
            model_name=self.model_display_name,
        )


class AIAutoFramingController:
    """
    「AI取景拍攝」自動環繞取景與快門觸發控制器：
      - 當玩家按下「AI取景拍攝」時，以當前鏡頭前方的目標主體為中心，
        在玩家指定的 `duration_sec` 內自動在主體周圍旋轉移動鏡頭、
        測試不同視角 (橫向環繞角、俯仰角、三分法構圖偏移) 與人像/特寫焦距及光圈。
      - 即時讀取 Spout2 畫面並透過 `AestheticPredictorEngine` (支援 `model/` 資料夾下的 NIMA / Aesthetic-Predictor) 計算美學分數。
      - 可依固定取樣間隔把達標分數、時間、相機座標、角度與鏡頭參數送至右側時間線。
      - 掃描完成後自動將鏡頭移動至美學分數最高的位置、角度與焦距，自動設定主體對焦點，並觸發 VRChat 快門拍照 (`/usercamera/Capture`)。
    """

    def __init__(
        self,
        osc_controller: VRCPrismOSCController,
        spout_receiver: Spout2FrameReceiver,
        aesthetic_engine: Optional[AestheticPredictorEngine] = None,
        duration_sec: float = 8.0,
        orbit_radius_m: float = 2.0,
    ) -> None:
        self.osc_controller = osc_controller
        self.spout_receiver = spout_receiver
        self.aesthetic_engine = aesthetic_engine or AestheticPredictorEngine()
        self.duration_sec = clamp(float(duration_sec), 1.0, 60.0)
        self.sampling_interval_sec = 1.0
        self.record_each_second = True
        self.score_threshold = 6.0
        self.orbit_radius_m = max(0.5, float(orbit_radius_m))
        self.is_scanning = False
        self.status_overlay_text: str = ""
        self.last_best_shot: Optional[AICandidateShot] = None
        self.timeline_records: List[AICandidateShot] = []
        self.sampled_count = 0
        self.recorded_count = 0
        self.filtered_count = 0
        self._lock = threading.Lock()
        self._timeline_lock = threading.Lock()
        self._cancel_event = threading.Event()
        self._frame_lock = threading.Lock()
        self._latest_frame: Optional[np.ndarray] = None
        self._latest_frame_ts = 0.0

    def request_cancel(self) -> None:
        self._cancel_event.set()
        self.status_overlay_text = "AI 取景掃描已取消；相機控制已交還手動模式"

    @property
    def cancel_requested(self) -> bool:
        return self._cancel_event.is_set()

    def submit_frame(self, frame_rgb: np.ndarray) -> bool:
        """Publish a display-independent frame snapshot for the background scan."""
        if not self.is_scanning:
            return False
        now = time.monotonic()
        with self._frame_lock:
            if now - self._latest_frame_ts < 0.10:
                return False
        small = frame_rgb
        if small.shape[1] > 960:
            target_h = max(1, int(round(small.shape[0] * 960.0 / small.shape[1])))
            small = _fast_resize_rgb(small[:, :, :3], 960, target_h)
        snapshot = np.array(small[:, :, :3], dtype=np.uint8, copy=True, order="C")
        with self._frame_lock:
            self._latest_frame = snapshot
            self._latest_frame_ts = now
        return True

    def _latest_frame_after(
        self,
        since_ts: float,
        timeout_sec: float,
    ) -> Optional[np.ndarray]:
        deadline = time.monotonic() + max(0.05, float(timeout_sec))
        while time.monotonic() < deadline:
            with self._frame_lock:
                if self._latest_frame is not None and self._latest_frame_ts >= since_ts:
                    return np.array(self._latest_frame, dtype=np.uint8, copy=True, order="C")
            time.sleep(0.02)
        return None

    def _timeline_accepts(self, shot: AICandidateShot) -> bool:
        return bool(self.record_each_second and shot.evaluation.total_score >= self.score_threshold)

    def _record_timeline_shot(self, shot: AICandidateShot) -> bool:
        if not self._timeline_accepts(shot):
            return False
        with self._timeline_lock:
            self.timeline_records.append(shot)
        return True

    def clear_timeline_records(self) -> None:
        with self._timeline_lock:
            self.timeline_records.clear()

    def build_candidate_trajectory(
        self,
        base_state: PrismCameraState,
        calibration: LensCalibrationConfig,
        num_steps: int = 10,
    ) -> List[Tuple[float, float, float, float, float, float, float, float]]:
        """
        以當前相機正前方 `orbit_radius_m` 處的主體中心為支點，
        生成環繞主體的候選 `(pos_x, pos_y, pos_z, pitch_deg, yaw_deg, roll_deg, zoom_radial, aperture_radial)` 列表。
        """
        n = max(1, int(num_steps))
        px0, py0, pz0 = base_state.pos_x, base_state.pos_y, base_state.pos_z
        pitch0, yaw0 = base_state.pitch_deg, base_state.yaw_deg
        base_focal = calibration.radial_to_focal_mm(base_state.zoom_radial)

        # 1. 計算當前鏡頭正前方距離 R 的主體錨點座標 P_subject
        _, _, (fx, fy, fz) = euler_unity_basis_vectors(pitch0, yaw0, 0.0)
        r0 = self.orbit_radius_m
        subj_x = px0 + fx * r0
        subj_y = py0 + fy * r0
        subj_z = pz0 + fz * r0

        # 2. 設計環繞角度、高度俯仰與焦距組合 (包含當前基準、三分法左右側角、微仰角人像、微俯角特寫與不同焦段)
        # 候選焦距：圍繞當前焦距與經典人像焦段 (35mm, 50mm, 85mm, 105mm)
        candidate_focals = [
            base_focal,
            clamp(base_focal * 0.80, calibration.min_focal_mm, calibration.max_focal_mm),
            clamp(50.0, calibration.min_focal_mm, calibration.max_focal_mm),
            clamp(85.0, calibration.min_focal_mm, calibration.max_focal_mm),
            clamp(base_focal * 1.25, calibration.min_focal_mm, calibration.max_focal_mm),
            clamp(35.0, calibration.min_focal_mm, calibration.max_focal_mm),
            clamp(105.0, calibration.min_focal_mm, calibration.max_focal_mm),
        ]
        # 候選光圈 f 值 (大光圈景深至適中銳利光圈)
        candidate_apertures = [2.0, 2.8, 1.8, 4.0, 2.2]

        trajectory: List[Tuple[float, float, float, float, float, float, float, float]] = []
        for i in range(n):
            if i == 0:
                # 第 0 步：保留原始位置但將 Roll 校正水平
                trajectory.append(
                    (px0, py0, pz0, pitch0, yaw0, 0.0, base_state.zoom_radial, base_state.aperture_radial)
                )
                continue

            phase = (i / float(max(1, n - 1))) * 2.0 * math.pi
            # 橫向環繞角度 (-18° ~ +18°)
            delta_orbit_yaw = 18.0 * math.sin(phase)
            # 垂直俯仰角度 (-5° ~ +6°)
            delta_orbit_pitch = 5.5 * math.cos(phase * 0.5)

            cand_focal = candidate_focals[i % len(candidate_focals)]
            cand_ap_f = clamp(
                candidate_apertures[i % len(candidate_apertures)],
                calibration.min_aperture_f,
                calibration.max_aperture_f,
            )
            cand_zoom_rad = calibration.focal_mm_to_radial(cand_focal)
            cand_ap_rad = calibration.aperture_f_to_radial(cand_ap_f)

            # 根據焦距變化微調環繞半徑 (Dolly-Zoom 補償，使主體在畫面中保持合適大小)
            focal_ratio = clamp(cand_focal / max(12.0, base_focal), 0.65, 1.45)
            orbit_r = r0 * (focal_ratio ** 0.35)

            orbit_yaw = wrap_angle_180(yaw0 + delta_orbit_yaw)
            orbit_pitch = clamp(pitch0 + delta_orbit_pitch, -75.0, 75.0)

            # 由該方向反向推算相機在球面上的 3D 位置，使鏡頭對準 P_subject 並帶有些許三分法構圖視角偏移
            _, _, (dir_x, dir_y, dir_z) = euler_unity_basis_vectors(orbit_pitch, orbit_yaw, 0.0)
            cam_x = subj_x - dir_x * orbit_r
            cam_y = subj_y - dir_y * orbit_r
            cam_z = subj_z - dir_z * orbit_r

            # 加入微幅三分法取景視角偏移 (±3.5°)，讓主體自然落在三分交點附近
            framing_yaw_offset = 3.5 * math.cos(phase)
            framing_pitch_offset = -1.8 * math.sin(phase)
            look_yaw = wrap_angle_180(orbit_yaw + framing_yaw_offset)
            look_pitch = clamp(orbit_pitch + framing_pitch_offset, -85.0, 85.0)

            trajectory.append(
                (cam_x, cam_y, cam_z, look_pitch, look_yaw, 0.0, cand_zoom_rad, cand_ap_rad)
            )

        return trajectory

    def execute_auto_framing_capture(
        self,
        num_steps: Optional[int] = None,
        step_dwell_sec: Optional[float] = None,
        shutter_settle_sec: float = 0.15,
        on_progress: Optional[Callable[[int, int, AICandidateShot, AICandidateShot], None]] = None,
        on_timeline_record: Optional[Callable[[AICandidateShot], None]] = None,
        on_completed: Optional[Callable[[AICandidateShot], None]] = None,
    ) -> Optional[AICandidateShot]:
        """
        同步執行一輪玩家指定秒數的 AI 環繞取景評分與快門觸發 (可於背景執行緒呼叫或直接於測試中呼叫)：
          1. 依序移動鏡頭至每個環繞候選點並發送 OSC
          2. 每秒擷取畫面並以 `AestheticPredictorEngine` 評分，依門檻選擇是否加入時間線
          3. 找出最高分候選點，將相機定位至該最佳位置/角度/焦距/光圈，設定對焦點並觸發快門拍照。
        """
        with self._lock:
            if self.is_scanning:
                return None
            self.is_scanning = True
            self._cancel_event.clear()

        try:
            base_state = self.osc_controller.snapshot_state()
            cal = self.osc_controller.snapshot_calibration()
            steps = (
                max(1, int(num_steps))
                if num_steps is not None
                else max(1, int(round(self.duration_sec / self.sampling_interval_sec)))
            )
            dwell = (
                float(step_dwell_sec)
                if step_dwell_sec is not None
                else (self.duration_sec / float(steps))
            )
            dwell = max(0.0, min(float(self.sampling_interval_sec), dwell))
            self.clear_timeline_records()
            self.sampled_count = 0
            self.recorded_count = 0
            self.filtered_count = 0
            scan_started_at = time.perf_counter()

            candidates = self.build_candidate_trajectory(base_state, cal, num_steps=steps)
            best_shot: Optional[AICandidateShot] = None
            cancelled = False

            for idx, (cx, cy, cz, cpitch, cyaw, croll, czoom, cap_rad) in enumerate(candidates, 1):
                if self._cancel_event.is_set():
                    cancelled = True
                    break
                self.osc_controller.set_pose(
                    pos_x=cx,
                    pos_y=cy,
                    pos_z=cz,
                    pitch_deg=cpitch,
                    yaw_deg=cyaw,
                    roll_deg=croll,
                    send_now=False,
                )
                self.osc_controller.set_normalized_properties(
                    zoom_radial=czoom,
                    aperture_radial=cap_rad,
                    send_now=False,
                )
                self.osc_controller.send_all(immediate=True)
                command_sent_at = time.monotonic()

                if dwell > 0.0:
                    target_time = command_sent_at + dwell
                    remaining = target_time - time.monotonic()
                    if remaining > 0.0:
                        time.sleep(remaining)

                focal_mm = self.osc_controller.current_focal_length_mm
                aperture_f = self.osc_controller.current_aperture_f
                exposure_ev = self.osc_controller.current_exposure_ev
                scan_state = self.osc_controller.snapshot_state()
                pose_tuple = (cx, cy, cz, cpitch, cyaw, croll)

                frame_rgb = self._latest_frame_after(
                    since_ts=command_sent_at + max(0.0, dwell - 0.05),
                    timeout_sec=max(0.5, min(2.0, dwell + 0.5)),
                )
                if frame_rgb is None:
                    frame_rgb = self.spout_receiver.receive_frame(
                        focal_mm=focal_mm,
                        aperture_f=aperture_f,
                        camera_pose=pose_tuple,
                        exposure_ev=exposure_ev,
                        copy_frame=True,
                    )
                eval_res = self.aesthetic_engine.evaluate_frame(frame_rgb)
                elapsed_sec = time.perf_counter() - scan_started_at

                shot = AICandidateShot(
                    step_index=idx,
                    pos_x=cx,
                    pos_y=cy,
                    pos_z=cz,
                    pitch_deg=cpitch,
                    yaw_deg=cyaw,
                    roll_deg=croll,
                    zoom_radial=czoom,
                    focal_mm=focal_mm,
                    aperture_radial=cap_rad,
                    aperture_f=aperture_f,
                    evaluation=eval_res,
                    exposure_radial=float(scan_state.exposure_radial),
                    focus_mode=scan_state.focus_mode.value,
                    focus_radial=float(scan_state.focus_radial),
                    focus_x=float(scan_state.focus_x),
                    focus_y=float(scan_state.focus_y),
                    focus_box_active=bool(scan_state.focus_box_active),
                    elapsed_sec=elapsed_sec,
                )

                if best_shot is None or shot.evaluation.total_score > best_shot.evaluation.total_score:
                    best_shot = shot

                self.sampled_count += 1
                if self._record_timeline_shot(shot):
                    self.recorded_count += 1
                    if on_timeline_record is not None:
                        on_timeline_record(shot)
                elif self.record_each_second:
                    self.filtered_count += 1

                self.status_overlay_text = (
                    f"[AI取景掃描 {idx}/{steps} | {elapsed_sec:.1f}s] 當前美學: {shot.evaluation.total_score:.2f}/10  |  "
                    f"最佳: {best_shot.evaluation.total_score:.2f}/10 ({best_shot.focal_mm:.0f}mm f/{best_shot.aperture_f:.1f})  |  "
                    f"記錄: {self.recorded_count} / 篩除: {self.filtered_count} | 模型: {eval_res.model_name}"
                )
                if on_progress is not None:
                    on_progress(idx, steps, shot, best_shot)

            if best_shot is not None and not cancelled and not self._cancel_event.is_set():
                # 鎖定最佳美學角度、焦距、光圈與主體對焦點
                self.osc_controller.set_pose(
                    pos_x=best_shot.pos_x,
                    pos_y=best_shot.pos_y,
                    pos_z=best_shot.pos_z,
                    pitch_deg=best_shot.pitch_deg,
                    yaw_deg=best_shot.yaw_deg,
                    roll_deg=best_shot.roll_deg,
                    send_now=False,
                )
                self.osc_controller.set_normalized_properties(
                    zoom_radial=best_shot.zoom_radial,
                    aperture_radial=best_shot.aperture_radial,
                    send_now=False,
                )
                u_best, v_best = best_shot.evaluation.subject_uv
                self.osc_controller.set_focus_point_uv(u_best, v_best, send_now=False)
                self.osc_controller.send_all(immediate=True)

                if shutter_settle_sec > 0.0:
                    time.sleep(shutter_settle_sec)

                if self._cancel_event.is_set():
                    cancelled = True
                    return None

                # 觸發 VRChat 原生快門拍照
                self.osc_controller.trigger_vrchat_capture()
                self.last_best_shot = best_shot
                self.status_overlay_text = (
                    f"[AI取景完成並已觸發快門] 最高美學分數: {best_shot.evaluation.total_score:.2f}/10 "
                    f"(三分構圖:{best_shot.evaluation.composition_thirds_score:.1f} 景深清晰:{best_shot.evaluation.sharpness_dof_score:.1f}) | "
                    f"採用: {best_shot.focal_mm:.1f}mm f/{best_shot.aperture_f:.2f} | "
                    f"時間線: {self.recorded_count} 筆 (篩除 {self.filtered_count} 筆)"
                )
                if on_completed is not None:
                    on_completed(best_shot)

            return None if cancelled else best_shot
        finally:
            with self._lock:
                self.is_scanning = False


# ============================================================================
# 5. VRChat API 客戶端 (`GET /auth/user` & `GET /worlds/{id}`) 與本地 Log 雙重世界追蹤器
# ============================================================================

@dataclass
class VRChatWorldInfo:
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
            "User-Agent": cfg.vrchat_user_agent or "VRCPrismStudioController/1.9",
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
        if allow_api:
            api_res = self.refresh_from_api(force=force_api)
            if api_res is not None and api_res.world_id != "wrld_unknown":
                return api_res

        if self.log_dir.exists():
            log_files = sorted(
                self.log_dir.glob("output_log_*.txt"),
                key=lambda p: p.stat().st_mtime,
                reverse=True,
            )
            for lf in log_files[:3]:
                try:
                    with lf.open("rb") as f:
                        f.seek(0, os.SEEK_END)
                        size = f.tell()
                        read_len = min(size, 768 * 1024)
                        f.seek(size - read_len, os.SEEK_SET)
                        tail_text = f.read().decode("utf-8", errors="replace")
                    info = self.parse_log_text(tail_text)
                    if info.world_id != "wrld_unknown" or info.world_name != "Unknown World":
                        if info.world_id.startswith("wrld_") and info.world_name == "Unknown World" and allow_api:
                            fetched_name = self.api_client.fetch_world_name(info.world_id)
                            if fetched_name:
                                self.current_world.world_name = fetched_name
                                self._persist_world_to_config()
                        return self.current_world
                except OSError:
                    continue

        return self.current_world


# ============================================================================
# 6. 相機規格 IFD0 / Exif SubIFD / XMP 照片 Metadata 寫入與資料夾監聽器
# ============================================================================

@dataclass
class PhotoCaptureMetadata:
    world_id: str
    world_name: str
    focal_length_mm: float
    aperture_f: float
    exposure_ev: float = 0.0
    focus_mode: str = FocusMode.POINT_AF.value
    camera_model: str = ClientCameraType.VRCLENS.value
    camera_make: str = "VRChat"
    captured_at: str = field(default_factory=lambda: datetime.now().strftime("%Y:%m:%d %H:%M:%S"))
    zoom_radial: float = 0.0
    aperture_radial: float = 0.0
    exposure_radial: float = 0.5
    focus_radial: float = 0.0
    camera_position: Tuple[float, float, float] = (0.0, 0.0, 0.0)
    camera_rotation: Tuple[float, float, float] = (0.0, 0.0, 0.0)

    def to_json(self) -> str:
        payload = {
            "application": "VRChatPrismStudioController (VRC PSC)",
            "camera_make": self.camera_make,
            "camera_model": self.camera_model,
            "world_id": self.world_id,
            "world_name": self.world_name,
            "focal_length_mm": round(float(self.focal_length_mm), 2),
            "aperture_f": round(float(self.aperture_f), 2),
            "exposure_ev": round(float(self.exposure_ev), 2),
            "focus_mode": self.focus_mode,
            "captured_at": self.captured_at,
            "osc_raw": {
                "zoom_radial": round(float(self.zoom_radial), 4),
                "aperture_radial": round(float(self.aperture_radial), 4),
                "exposure_radial": round(float(self.exposure_radial), 4),
                "focus_radial": round(float(self.focus_radial), 4),
                "position": [round(float(x), 3) for x in self.camera_position],
                "rotation_euler": [round(float(x), 2) for x in self.camera_rotation],
            },
        }
        return json.dumps(payload, ensure_ascii=False)


class PhotoMetadataWriter:
    """將相機基礎資訊寫入照片的 IFD0 (`0th IFD`)、Exif SubIFD (`0x8769`) 與 Adobe XMP (`XML:com.adobe.xmp`)。"""

    TAG_IMAGE_DESCRIPTION = 0x010E
    TAG_MAKE = 0x010F
    TAG_MODEL = 0x0110
    TAG_SOFTWARE = 0x0131
    TAG_DATETIME = 0x0132
    TAG_ARTIST = 0x013B
    TAG_COPYRIGHT = 0x8298
    TAG_EXIF_IFD_POINTER = 0x8769

    TAG_XP_TITLE = 0x9C9B
    TAG_XP_COMMENT = 0x9C9C
    TAG_XP_AUTHOR = 0x9C9D
    TAG_XP_KEYWORDS = 0x9C9E
    TAG_XP_SUBJECT = 0x9C9F

    TAG_FNUMBER = 0x829D
    TAG_EXPOSURE_PROGRAM = 0x8822
    TAG_ISO_SPEED = 0x8827
    TAG_EXIF_VERSION = 0x9000
    TAG_DATETIME_ORIGINAL = 0x9003
    TAG_DATETIME_DIGITIZED = 0x9004
    TAG_EXPOSURE_BIAS_VALUE = 0x9204
    TAG_MAX_APERTURE_VALUE = 0x9205
    TAG_METERING_MODE = 0x9207
    TAG_FOCAL_LENGTH = 0x920A
    TAG_USER_COMMENT = 0x9286
    TAG_FOCAL_LENGTH_35MM = 0xA405
    TAG_LENS_MAKE = 0xA433
    TAG_LENS_MODEL = 0xA434

    @staticmethod
    def _encode_xp_utf16(text: str) -> bytes:
        return (text + "\x00").encode("utf-16le")

    @staticmethod
    def _pack_ifd_block(entries: List[Tuple[int, int, int, bytes]], data_start_offset: int) -> Tuple[bytes, bytes]:
        entries_sorted = sorted(entries, key=lambda x: x[0])
        header = [struct.pack("<H", len(entries_sorted))]
        data_blobs: List[bytes] = []
        current_offset = data_start_offset

        for tag, ftype, count, raw_val in entries_sorted:
            if len(raw_val) <= 4:
                padded_val = raw_val.ljust(4, b"\x00")
                header.append(struct.pack("<HHII", tag, ftype, count, struct.unpack("<I", padded_val)[0]))
            else:
                header.append(struct.pack("<HHII", tag, ftype, count, current_offset))
                if len(raw_val) % 2 == 1:
                    raw_val = raw_val + b"\x00"
                data_blobs.append(raw_val)
                current_offset += len(raw_val)

        header.append(struct.pack("<I", 0))
        return b"".join(header), b"".join(data_blobs)

    @classmethod
    def build_exif_bytes(cls, meta: PhotoCaptureMetadata) -> bytes:
        def _ascii_entry(tag: int, s: str) -> Tuple[int, int, int, bytes]:
            b = s.encode("utf-8") + b"\x00"
            return (tag, 2, len(b), b)

        def _byte_vec_entry(tag: int, b: bytes) -> Tuple[int, int, int, bytes]:
            return (tag, 1, len(b), b)

        def _short_entry(tag: int, val: int) -> Tuple[int, int, int, bytes]:
            return (tag, 3, 1, struct.pack("<H", max(0, min(65535, int(val)))))

        def _rational_entry(tag: int, num: int, den: int) -> Tuple[int, int, int, bytes]:
            return (tag, 5, 1, struct.pack("<II", max(0, int(num)), max(1, int(den))))

        def _srational_entry(tag: int, num: int, den: int) -> Tuple[int, int, int, bytes]:
            return (tag, 10, 1, struct.pack("<ii", int(num), max(1, int(den))))

        focal_num = max(1, int(round(meta.focal_length_mm * 100)))
        ap_num = max(1, int(round(meta.aperture_f * 100)))
        ev_num = int(round(meta.exposure_ev * 100))
        apex_av = 2.0 * math.log2(max(1.0, float(meta.aperture_f)))
        apex_num = max(0, int(round(apex_av * 100)))

        desc_str = (
            f"World: {meta.world_name} ({meta.world_id}) | "
            f"Camera: {meta.camera_model} | "
            f"{meta.focal_length_mm:.1f}mm f/{meta.aperture_f:.2f} {meta.exposure_ev:+.1f}EV ({meta.focus_mode})"
        )
        lens_model_str = f"{meta.camera_model} {meta.focal_length_mm:.1f}mm f/{meta.aperture_f:.2f}"
        comment_payload = b"UNICODE\x00" + meta.to_json().encode("utf-16le")

        sub_entries: List[Tuple[int, int, int, bytes]] = [
            _rational_entry(cls.TAG_FNUMBER, ap_num, 100),
            _short_entry(cls.TAG_EXPOSURE_PROGRAM, 3),
            _short_entry(cls.TAG_ISO_SPEED, 100),
            (cls.TAG_EXIF_VERSION, 7, 4, b"0232"),
            _ascii_entry(cls.TAG_DATETIME_ORIGINAL, meta.captured_at),
            _ascii_entry(cls.TAG_DATETIME_DIGITIZED, meta.captured_at),
            _srational_entry(cls.TAG_EXPOSURE_BIAS_VALUE, ev_num, 100),
            _rational_entry(cls.TAG_MAX_APERTURE_VALUE, apex_num, 100),
            _short_entry(cls.TAG_METERING_MODE, 5),
            _rational_entry(cls.TAG_FOCAL_LENGTH, focal_num, 100),
            (cls.TAG_USER_COMMENT, 7, len(comment_payload), comment_payload),
            _short_entry(cls.TAG_FOCAL_LENGTH_35MM, int(round(meta.focal_length_mm))),
            _ascii_entry(cls.TAG_LENS_MAKE, meta.camera_make),
            _ascii_entry(cls.TAG_LENS_MODEL, lens_model_str),
        ]

        ifd0_base_entries: List[Tuple[int, int, int, bytes]] = [
            _ascii_entry(cls.TAG_IMAGE_DESCRIPTION, desc_str),
            _ascii_entry(cls.TAG_MAKE, meta.camera_make),
            _ascii_entry(cls.TAG_MODEL, meta.camera_model),
            _ascii_entry(cls.TAG_SOFTWARE, "VRChatPrismStudioController (VRC PSC)"),
            _ascii_entry(cls.TAG_DATETIME, meta.captured_at),
            _ascii_entry(cls.TAG_ARTIST, meta.world_name),
            _ascii_entry(cls.TAG_COPYRIGHT, f"{meta.world_name} ({meta.world_id})"),
            _rational_entry(cls.TAG_FNUMBER, ap_num, 100),
            _srational_entry(cls.TAG_EXPOSURE_BIAS_VALUE, ev_num, 100),
            _rational_entry(cls.TAG_FOCAL_LENGTH, focal_num, 100),
            _byte_vec_entry(cls.TAG_XP_TITLE, cls._encode_xp_utf16(f"{meta.world_name} ({meta.world_id})")),
            _byte_vec_entry(cls.TAG_XP_COMMENT, cls._encode_xp_utf16(meta.to_json())),
            _byte_vec_entry(cls.TAG_XP_AUTHOR, cls._encode_xp_utf16(meta.camera_model)),
            _byte_vec_entry(
                cls.TAG_XP_KEYWORDS,
                cls._encode_xp_utf16(f"VRChat;{meta.camera_model};{meta.world_name};{meta.world_id};{meta.focus_mode}"),
            ),
            _byte_vec_entry(cls.TAG_XP_SUBJECT, cls._encode_xp_utf16(desc_str)),
        ]

        num_ifd0 = len(ifd0_base_entries) + 1
        ifd0_header_len = 2 + num_ifd0 * 12 + 4
        ifd0_data_start = 8 + ifd0_header_len

        _, dummy_ifd0_data = cls._pack_ifd_block(
            ifd0_base_entries + [(cls.TAG_EXIF_IFD_POINTER, 4, 1, struct.pack("<I", 0))],
            ifd0_data_start,
        )
        sub_ifd_offset = ifd0_data_start + len(dummy_ifd0_data)

        ifd0_full_entries = ifd0_base_entries + [
            (cls.TAG_EXIF_IFD_POINTER, 4, 1, struct.pack("<I", sub_ifd_offset))
        ]
        ifd0_hdr, ifd0_data = cls._pack_ifd_block(ifd0_full_entries, ifd0_data_start)

        sub_header_len = 2 + len(sub_entries) * 12 + 4
        sub_data_start = sub_ifd_offset + sub_header_len
        sub_hdr, sub_data = cls._pack_ifd_block(sub_entries, sub_data_start)

        tiff_header = b"II" + struct.pack("<HI", 42, 8)
        return b"Exif\x00\x00" + tiff_header + ifd0_hdr + ifd0_data + sub_hdr + sub_data

    @staticmethod
    def build_xmp_xml(meta: PhotoCaptureMetadata) -> str:
        make_esc = html.escape(meta.camera_make)
        model_esc = html.escape(meta.camera_model)
        w_name_esc = html.escape(meta.world_name)
        w_id_esc = html.escape(meta.world_id)
        focal_num = max(1, int(round(meta.focal_length_mm * 100)))
        ap_num = max(1, int(round(meta.aperture_f * 100)))
        ev_num = int(round(meta.exposure_ev * 100))
        iso_dt = meta.captured_at.replace(":", "-", 2).replace(" ", "T")
        desc_esc = html.escape(
            f"World: {meta.world_name} ({meta.world_id}) | Camera: {meta.camera_model} | "
            f"{meta.focal_length_mm:.1f}mm f/{meta.aperture_f:.2f} {meta.exposure_ev:+.1f}EV ({meta.focus_mode})"
        )
        return (
            '<?xpacket begin="\ufeff" id="W5M0MpCehiHzreSzNTczkc9d"?>'
            '<x:xmpmeta xmlns:x="adobe:ns:meta/">'
            '<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">'
            '<rdf:Description rdf:about="" '
            'xmlns:tiff="http://ns.adobe.com/tiff/1.0/" '
            'xmlns:exif="http://ns.adobe.com/exif/1.0/" '
            'xmlns:aux="http://ns.adobe.com/exif/1.0/aux/" '
            'xmlns:xmp="http://ns.adobe.com/xap/1.0/" '
            'xmlns:dc="http://purl.org/dc/elements/1.1/" '
            'xmlns:vrc="https://vrchat.com/ns/1.0/">'
            f"<tiff:Make>{make_esc}</tiff:Make>"
            f"<tiff:Model>{model_esc}</tiff:Model>"
            "<tiff:Software>VRChatPrismStudioController (VRC PSC)</tiff:Software>"
            f"<exif:FocalLength>{focal_num}/100</exif:FocalLength>"
            f"<exif:FocalLengthIn35mmFilm>{int(round(meta.focal_length_mm))}</exif:FocalLengthIn35mmFilm>"
            f"<exif:FNumber>{ap_num}/100</exif:FNumber>"
            f"<exif:ExposureBiasValue>{ev_num}/100</exif:ExposureBiasValue>"
            f"<exif:DateTimeOriginal>{iso_dt}</exif:DateTimeOriginal>"
            f"<aux:Lens>{model_esc} {meta.focal_length_mm:.1f}mm f/{meta.aperture_f:.2f}</aux:Lens>"
            f"<vrc:WorldID>{w_id_esc}</vrc:WorldID>"
            f"<vrc:WorldName>{w_name_esc}</vrc:WorldName>"
            f"<vrc:FocusMode>{html.escape(meta.focus_mode)}</vrc:FocusMode>"
            f"<dc:title><rdf:Alt><rdf:li xml:lang=\"x-default\">{w_name_esc} ({w_id_esc})</rdf:li></rdf:Alt></dc:title>"
            f"<dc:description><rdf:Alt><rdf:li xml:lang=\"x-default\">{desc_esc}</rdf:li></rdf:Alt></dc:description>"
            "</rdf:Description></rdf:RDF></x:xmpmeta>"
            '<?xpacket end="w"?>'
        )

    @classmethod
    def write_metadata(cls, image_path: str | Path, meta: PhotoCaptureMetadata) -> None:
        path = Path(image_path)
        exif_payload = cls.build_exif_bytes(meta)
        raw_tiff = exif_payload[6:]
        xmp_xml = cls.build_xmp_xml(meta)

        with Image.open(path) as img:
            fmt = (img.format or path.suffix.lstrip(".")).upper()
            if fmt == "PNG" or path.suffix.lower() == ".png":
                pnginfo = PngImagePlugin.PngInfo()
                for k, v in img.info.items():
                    if isinstance(k, str) and isinstance(v, str) and not k.startswith("VRC:") and k != "XML:com.adobe.xmp":
                        pnginfo.add_text(k, v)

                pnginfo.add_itxt("XML:com.adobe.xmp", xmp_xml, lang="", tkey="XML:com.adobe.xmp")
                pnginfo.add_itxt("VRC:CameraMake", meta.camera_make)
                pnginfo.add_itxt("VRC:CameraModel", meta.camera_model)
                pnginfo.add_itxt("VRC:WorldID", meta.world_id)
                pnginfo.add_itxt("VRC:WorldName", meta.world_name)
                pnginfo.add_itxt("VRC:FocalLengthMM", f"{meta.focal_length_mm:.2f}")
                pnginfo.add_itxt("VRC:ApertureF", f"{meta.aperture_f:.2f}")
                pnginfo.add_itxt("VRC:ExposureEV", f"{meta.exposure_ev:+.2f}")
                pnginfo.add_itxt("VRC:FocusMode", meta.focus_mode)
                pnginfo.add_itxt("VRC:PrismStudioJSON", meta.to_json())
                pnginfo.add_itxt(
                    "Description",
                    f"World: {meta.world_name} ({meta.world_id}) | Camera: {meta.camera_model} | "
                    f"FocalLength: {meta.focal_length_mm:.1f}mm | Aperture: f/{meta.aperture_f:.2f} | "
                    f"Exposure: {meta.exposure_ev:+.1f}EV | Focus: {meta.focus_mode}",
                )
                img.save(path, format="PNG", pnginfo=pnginfo, exif=raw_tiff)
            else:
                rgb_img = img.convert("RGB")
                rgb_img.save(path, format="JPEG", exif=exif_payload, quality=96)

    @classmethod
    def read_metadata(cls, image_path: str | Path) -> Dict[str, Any]:
        path = Path(image_path)
        result: Dict[str, Any] = {}
        with Image.open(path) as img:
            info = dict(img.info or {})
            if "VRC:PrismStudioJSON" in info:
                try:
                    result.update(json.loads(info["VRC:PrismStudioJSON"]))
                except Exception:
                    pass
            if "XML:com.adobe.xmp" in info:
                result["xmp_present"] = True
                result["xmp_xml"] = info["XML:com.adobe.xmp"]

            exif_obj = img.getexif()
            if exif_obj:
                if cls.TAG_MAKE in exif_obj:
                    result["ifd0_make"] = str(exif_obj[cls.TAG_MAKE]).rstrip("\x00")
                if cls.TAG_MODEL in exif_obj:
                    result["ifd0_model"] = str(exif_obj[cls.TAG_MODEL]).rstrip("\x00")
                if cls.TAG_IMAGE_DESCRIPTION in exif_obj:
                    result["ifd0_description"] = str(exif_obj[cls.TAG_IMAGE_DESCRIPTION]).rstrip("\x00")
                if cls.TAG_FOCAL_LENGTH in exif_obj:
                    result["ifd0_focal_length_mm"] = float(exif_obj[cls.TAG_FOCAL_LENGTH])
                if cls.TAG_FNUMBER in exif_obj:
                    result["ifd0_aperture_f"] = float(exif_obj[cls.TAG_FNUMBER])
                if cls.TAG_EXPOSURE_BIAS_VALUE in exif_obj:
                    result["ifd0_exposure_bias_ev"] = float(exif_obj[cls.TAG_EXPOSURE_BIAS_VALUE])

                try:
                    sub_ifd = exif_obj.get_ifd(cls.TAG_EXIF_IFD_POINTER)
                    if sub_ifd:
                        if cls.TAG_FOCAL_LENGTH in sub_ifd:
                            result["subifd_focal_length_mm"] = float(sub_ifd[cls.TAG_FOCAL_LENGTH])
                        if cls.TAG_FNUMBER in sub_ifd:
                            result["subifd_aperture_f"] = float(sub_ifd[cls.TAG_FNUMBER])
                        if cls.TAG_EXPOSURE_BIAS_VALUE in sub_ifd:
                            result["subifd_exposure_bias_ev"] = float(sub_ifd[cls.TAG_EXPOSURE_BIAS_VALUE])
                        if cls.TAG_LENS_MODEL in sub_ifd:
                            result["subifd_lens_model"] = str(sub_ifd[cls.TAG_LENS_MODEL]).rstrip("\x00")
                        if cls.TAG_USER_COMMENT in sub_ifd:
                            raw_c = sub_ifd[cls.TAG_USER_COMMENT]
                            if isinstance(raw_c, bytes) and raw_c.startswith(b"UNICODE\x00"):
                                json_str = raw_c[8:].decode("utf-16le", errors="replace").rstrip("\x00")
                                result.update(json.loads(json_str))
                except Exception:
                    pass
        return result


class VRChatPhotoWatcher:
    """背景監聽 VRChat 照片輸出資料夾，偵測到新照片時自動寫入 IFD0 / Exif SubIFD / XMP 詳情。"""

    def __init__(
        self,
        photo_dir: Optional[str | Path] = None,
        osc_controller: Optional[VRCPrismOSCController] = None,
        world_tracker: Optional[VRChatLogWorldTracker] = None,
        poll_interval_sec: float = 1.0,
        on_photo_tagged: Optional[Callable[[Path, PhotoCaptureMetadata], None]] = None,
    ) -> None:
        self.photo_dir = Path(photo_dir) if photo_dir is not None else (Path.home() / "Pictures" / "VRChat")
        self.osc_controller = osc_controller
        self.world_tracker = world_tracker
        self.poll_interval_sec = poll_interval_sec
        self.on_photo_tagged = on_photo_tagged

        self._known_files: Set[Path] = set()
        self._retry_counts: Dict[Path, int] = {}
        self._running = False
        self._thread: Optional[threading.Thread] = None

    def _list_photo_files(self) -> Set[Path]:
        if not self.photo_dir.exists():
            return set()
        files: Set[Path] = set()
        for ext in ("*.png", "*.jpg", "*.jpeg"):
            files.update(self.photo_dir.rglob(ext))
        return files

    def initialize_baseline(self) -> None:
        self._known_files = self._list_photo_files()
        self._retry_counts.clear()

    def build_current_metadata(self, force_api: bool = False) -> PhotoCaptureMetadata:
        if self.world_tracker is not None:
            world_info = self.world_tracker.refresh_from_latest_log(allow_api=True, force_api=force_api)
        else:
            world_info = VRChatWorldInfo()

        if self.osc_controller is not None:
            focal_mm = self.osc_controller.current_focal_length_mm
            aperture_f = self.osc_controller.current_aperture_f
            exposure_ev = self.osc_controller.current_exposure_ev
            cam_model = self.osc_controller.camera_type.value
            s = self.osc_controller.state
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
# 7. 「上畫面、下控制中心」自縮放桌面介面與 AI 取景拍攝整合
# ============================================================================

def apply_obs_ttk_theme(
    root: Any,
    style: Any,
    palette: OBSThemePalette,
    dock_canvas: Any = None,
    video_label: Any = None,
    status_bar: Any = None,
) -> None:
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


def launch_desktop_gui(
    config_path: Optional[str | Path] = None,
    smoke_test: bool = False,
) -> None:
    """啟動 VRChatPrismStudioController (VRC PSC) 桌面應用程式。"""
    import tkinter as tk
    from tkinter import filedialog, font as tkfont, messagebox, simpledialog, ttk
    from PIL import ImageTk

    cfg_manager = AppConfigManager(config_path=config_path)
    cfg_data = cfg_manager.load()

    disable_windows_background_throttling()

    startup_palette: OBSThemePalette = resolve_obs_palette(ThemeMode.AUTO)

    root = tk.Tk()
    root.title(f"VRChatPrismStudioController (VRC PSC) - {startup_palette.name}")
    if smoke_test:
        root.withdraw()
    try:
        root.geometry(cfg_data.window_geometry or "1120x820")
    except tk.TclError:
        root.geometry("1120x820")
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
    ai_command_arbiter = CameraCommandArbiter(osc_ctrl) if CameraCommandArbiter is not None else None

    def _note_manual_camera_input() -> None:
        if ai_command_arbiter is not None:
            ai_command_arbiter.note_manual_input()

    api_client = VRChatAPIClient(config_manager=cfg_manager)
    world_tracker = VRChatLogWorldTracker(
        log_dir=cfg_data.vrchat_log_dir or None,
        config_manager=cfg_manager,
        api_client=api_client,
    )
    world_tracker.refresh_from_latest_log(allow_api=True, force_api=False)

    spout_receiver = Spout2FrameReceiver(sender_name=cfg_data.spout_sender_name, width=640, height=360)
    aesthetic_engine = AestheticPredictorEngine(model_dir=cfg_data.model_dir or None)
    ai_framer = AIAutoFramingController(
        osc_controller=osc_ctrl,
        spout_receiver=spout_receiver,
        aesthetic_engine=aesthetic_engine,
        duration_sec=cfg_data.ai_scan_duration_sec,
        orbit_radius_m=cfg_data.ai_orbit_radius_m,
    )
    ai_framer.record_each_second = bool(cfg_data.ai_record_timeline)
    ai_framer.score_threshold = clamp(float(cfg_data.ai_score_threshold), 1.0, 10.0)

    def _ai_model_display_name(model_key: str) -> str:
        if not model_key or model_key == AI_BUILTIN_MODEL_KEY:
            return AI_BUILTIN_MODEL_LABEL
        return model_key

    def _ai_model_key_from_display(display_name: str) -> str:
        return AI_BUILTIN_MODEL_KEY if display_name == AI_BUILTIN_MODEL_LABEL else display_name

    def _refresh_ai_model_choices() -> List[str]:
        return [
            _ai_model_display_name(key)
            for key in aesthetic_engine.model_choices()
        ]

    status_var = tk.StringVar(
        value=(
            f"外觀: {startup_palette.name} | 模型: {aesthetic_engine.model_display_name} | "
            f"當前世界: {world_tracker.current_world.world_name} ({world_tracker.current_world.world_id})"
            + (f" | 模型提示: {aesthetic_engine.last_load_error}" if aesthetic_engine.last_load_error else "")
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

    main_pane = ttk.PanedWindow(root, orient=tk.VERTICAL)
    main_pane.pack(fill=tk.BOTH, expand=True, padx=4, pady=(4, 0))

    preview_row = ttk.PanedWindow(main_pane, orient=tk.HORIZONTAL)
    top_preview_frame = ttk.Frame(preview_row, style="Preview.TFrame")
    timeline_panel = ttk.Frame(preview_row)
    bottom_dock_outer = ttk.Frame(main_pane, height=272)
    preview_row.add(top_preview_frame, weight=5)
    preview_row.add(timeline_panel, weight=2)
    main_pane.add(preview_row, weight=1)
    main_pane.add(bottom_dock_outer, weight=0)

    video_label = tk.Label(
        top_preview_frame,
        bg=startup_palette.bg_preview_well,
        takefocus=1,
        cursor="crosshair",
    )
    video_label.pack(fill=tk.BOTH, expand=True)

    root.update_idletasks()

    viewport_size = [860, 440]

    def _on_preview_resize(event: tk.Event) -> None:  # type: ignore[type-arg]
        if event.width > 60 and event.height > 60:
            viewport_size[0] = event.width
            viewport_size[1] = event.height

    video_label.bind("<Configure>", _on_preview_resize)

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

    try:
        initial_ai_duration = int(round(clamp(float(cfg_data.ai_scan_duration_sec), 1.0, 60.0)))
    except (TypeError, ValueError):
        initial_ai_duration = 8
    try:
        initial_ai_threshold = clamp(float(cfg_data.ai_score_threshold), 1.0, 10.0)
    except (TypeError, ValueError):
        initial_ai_threshold = 6.0
    try:
        ai_timeline_max_entries = max(20, int(cfg_data.ai_timeline_max_entries))
    except (TypeError, ValueError):
        ai_timeline_max_entries = 200

    ai_duration_var = tk.IntVar(value=initial_ai_duration)
    ai_model_var = tk.StringVar(value=_ai_model_display_name(aesthetic_engine.selected_model_key))
    ai_record_var = tk.BooleanVar(value=ai_framer.record_each_second)
    ai_threshold_var = tk.DoubleVar(value=initial_ai_threshold)
    ai_threshold_label_var = tk.StringVar(value=f"保留 ≥ {initial_ai_threshold:.1f}")
    ai_timeline_meta_var = tk.StringVar(value="尚未開始掃描")
    ai_timeline_records: List[CameraRestorePoint] = []
    ai_timeline_selected_id: List[Optional[str]] = [None]
    ai_timeline_server_frame_ids: List[int] = []
    ai_timeline_last_server_ts = [0.0]
    ai_button_text_var = tk.StringVar(value=f"AI取景拍攝 ({initial_ai_duration} 秒 + 快門)")
    ai_framer.duration_sec = float(initial_ai_duration)
    ai_virtual_mode_var = tk.StringVar(value="Manual")
    ai_virtual_status_var = tk.StringVar(
        value="AI Virtual Photographer 未連線；目前採用手動相機控制"
    )
    ai_virtual_feedback_var = tk.StringVar(value="尚無 AI 觀測或相機建議")
    ai_virtual_connect_button_var = tk.StringVar(value="啟動/連線 AI 服務")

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
            cfg_data.ai_scan_duration_sec = float(
                clamp(float(ai_duration_var.get()), 1.0, 60.0)
            )
            ai_framer.duration_sec = cfg_data.ai_scan_duration_sec
        except (tk.TclError, TypeError, ValueError):
            pass
        cfg_data.ai_selected_model = aesthetic_engine.selected_model_key
        cfg_data.ai_record_timeline = bool(ai_record_var.get())
        try:
            cfg_data.ai_score_threshold = clamp(float(ai_threshold_var.get()), 1.0, 10.0)
        except (tk.TclError, TypeError, ValueError):
            pass
        cfg_data.ai_timeline_max_entries = ai_timeline_max_entries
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

    # ---- 右側 AI 評分時間線：逐秒記錄、門檻篩選與相機姿態摘要 ----
    timeline_panel.columnconfigure(0, weight=1)
    timeline_panel.rowconfigure(0, weight=1)
    timeline_shell = ttk.LabelFrame(timeline_panel, text="AI 評分／鏡頭還原點")
    timeline_shell.grid(row=0, column=0, sticky="nsew", padx=(3, 2), pady=2)
    timeline_shell.columnconfigure(0, weight=1)
    timeline_shell.rowconfigure(4, weight=1)

    timeline_header = ttk.Frame(timeline_shell)
    timeline_header.grid(row=0, column=0, columnspan=2, sticky="ew", padx=5, pady=(4, 2))
    timeline_header.columnconfigure(0, weight=1)
    ttk.Label(timeline_header, text="點擊卡片還原完整鏡頭").grid(row=0, column=0, sticky="w")
    ttk.Button(
        timeline_header,
        text="清除",
        width=5,
        command=lambda: _clear_ai_timeline(),
    ).grid(row=0, column=1, sticky="e")

    ttk.Checkbutton(
        timeline_shell,
        text="記錄達標鏡頭與完整相機狀態",
        variable=ai_record_var,
        command=lambda: _on_ai_timeline_toggle(),
    ).grid(row=1, column=0, columnspan=2, sticky="w", padx=6, pady=2)

    timeline_filter = ttk.Frame(timeline_shell)
    timeline_filter.grid(row=2, column=0, columnspan=2, sticky="ew", padx=5, pady=1)
    timeline_filter.columnconfigure(1, weight=1)
    ttk.Label(timeline_filter, text="分數門檻").grid(row=0, column=0, sticky="w")
    timeline_threshold_scale = ttk.Scale(
        timeline_filter,
        from_=1.0,
        to=10.0,
        variable=ai_threshold_var,
        command=lambda _v: _on_ai_threshold_change(),
    )
    timeline_threshold_scale.grid(row=0, column=1, sticky="ew", padx=5)
    ttk.Label(timeline_filter, textvariable=ai_threshold_label_var, width=9, anchor="e").grid(
        row=0, column=2, sticky="e"
    )

    ttk.Label(
        timeline_shell,
        textvariable=ai_timeline_meta_var,
        style="Secondary.TLabel",
        anchor="w",
    ).grid(row=3, column=0, columnspan=2, sticky="ew", padx=6, pady=(1, 3))

    timeline_canvas = tk.Canvas(
        timeline_shell,
        bg=startup_palette.bg_window,
        highlightthickness=0,
        bd=0,
        width=300,
        height=300,
    )
    timeline_scroll = ttk.Scrollbar(timeline_shell, orient=tk.VERTICAL, command=timeline_canvas.yview)
    timeline_canvas.configure(yscrollcommand=timeline_scroll.set)
    timeline_canvas.grid(row=4, column=0, sticky="nsew", padx=(4, 0), pady=(0, 4))
    timeline_scroll.grid(row=4, column=1, sticky="ns", padx=(0, 4), pady=(0, 4))

    timeline_font = tkfont.nametofont("TkDefaultFont").copy()
    timeline_font.configure(size=9)
    timeline_font_bold = timeline_font.copy()
    timeline_font_bold.configure(weight="bold")
    timeline_font_score = timeline_font.copy()
    timeline_font_score.configure(size=15, weight="bold")
    timeline_font_small = timeline_font.copy()
    timeline_font_small.configure(size=8)

    def _draw_ai_timeline(*_: Any) -> None:
        timeline_canvas.delete("all")
        width = max(190, timeline_canvas.winfo_width())
        if not ai_timeline_records:
            timeline_canvas.create_text(
                width // 2,
                42,
                text="尚無還原點\nAI 取景或 AI server 達標後，點擊卡片即可還原鏡頭",
                fill=startup_palette.fg_secondary,
                justify=tk.CENTER,
                font=timeline_font,
            )
            timeline_canvas.configure(scrollregion=(0, 0, width, 110))
            return

        y = 8
        card_h = 98
        line_x = 18
        text_x = 36
        for idx, restore in enumerate(ai_timeline_records):
            score = restore.score
            camera = restore.camera
            if score >= 8.0:
                score_color = "#4cc76e"
            elif score >= 7.0:
                score_color = "#e2b84b"
            else:
                score_color = startup_palette.accent_light
            card_tag = f"restore_{idx}"
            selected = restore.restore_id == ai_timeline_selected_id[0]

            next_y = y + (card_h + 8 if idx < len(ai_timeline_records) - 1 else 0)
            timeline_canvas.create_line(
                line_x,
                y + 15,
                line_x,
                max(y + 15, next_y + 15),
                fill=startup_palette.border,
                width=2,
                tags=(card_tag,),
            )
            timeline_canvas.create_oval(
                line_x - 5,
                y + 10,
                line_x + 5,
                y + 20,
                fill=score_color,
                outline=score_color,
                tags=(card_tag,),
            )
            timeline_canvas.create_rectangle(
                text_x,
                y,
                width - 7,
                y + card_h,
                fill=startup_palette.bg_dock,
                outline=startup_palette.accent_light if selected else startup_palette.border,
                width=2 if selected else 1,
                tags=(card_tag,),
            )
            timeline_canvas.create_text(
                text_x + 9,
                y + 10,
                text=f"{restore.elapsed_sec:05.1f}s",
                fill=startup_palette.fg_secondary,
                anchor="nw",
                font=timeline_font_bold,
                tags=(card_tag,),
            )
            timeline_canvas.create_text(
                width - 15,
                y + 8,
                text=f"{score:.2f}",
                fill=score_color,
                anchor="ne",
                font=timeline_font_score,
                tags=(card_tag,),
            )
            timeline_canvas.create_text(
                text_x + 9,
                y + 31,
                text=(
                    f"P  {camera.x:+.2f}, {camera.y:+.2f}, {camera.z:+.2f} m\n"
                    f"R  P{camera.pitch_deg:+.1f}°  Y{camera.yaw_deg:+.1f}°  "
                    f"R{camera.roll_deg:+.1f}°\n"
                    f"L  zoom {camera.zoom_radial:.2f}  aperture {camera.aperture_radial:.2f}  "
                    f"EV {camera.exposure_radial:.2f}"
                ),
                fill=startup_palette.fg_primary,
                anchor="nw",
                justify=tk.LEFT,
                font=timeline_font,
                tags=(card_tag,),
            )
            source_label = "SCAN" if restore.source == "scan" else "SERVER"
            model_short = f"{source_label} | {restore.model_name}"
            if len(model_short) > 30:
                model_short = model_short[:27] + "..."
            timeline_canvas.create_text(
                text_x + 9,
                y + 83,
                text=model_short,
                fill=startup_palette.fg_secondary,
                anchor="nw",
                font=timeline_font_small,
                tags=(card_tag,),
            )
            y += card_h + 8

        timeline_canvas.configure(scrollregion=(0, 0, width, max(110, y + 4)))

    def _camera_snapshot_from_shot(shot: AICandidateShot) -> CameraSnapshot:
        return CameraSnapshot(
            x=shot.pos_x,
            y=shot.pos_y,
            z=shot.pos_z,
            pitch_deg=shot.pitch_deg,
            yaw_deg=shot.yaw_deg,
            roll_deg=shot.roll_deg,
            zoom_radial=shot.zoom_radial,
            aperture_radial=shot.aperture_radial,
            exposure_radial=shot.exposure_radial,
            focus_mode=shot.focus_mode,
            focus_radial=shot.focus_radial,
            focus_x=shot.focus_x,
            focus_y=shot.focus_y,
            focus_box_active=shot.focus_box_active,
            camera_type=osc_ctrl.camera_type.value,
        )

    def _append_restore_point(restore: CameraRestorePoint) -> None:
        ai_timeline_records.append(restore)
        if len(ai_timeline_records) > ai_timeline_max_entries:
            del ai_timeline_records[: len(ai_timeline_records) - ai_timeline_max_entries]
        ai_timeline_meta_var.set(
            f"{len(ai_timeline_records)} 個還原點 | 最新 "
            f"{restore.source} / {restore.score:.2f} | 點擊卡片還原"
        )
        _draw_ai_timeline()
        timeline_canvas.yview_moveto(1.0)

    def _append_ai_timeline_record(shot: AICandidateShot) -> None:
        _append_restore_point(
            CameraRestorePoint.create(
                source="scan",
                score=shot.evaluation.total_score,
                model_name=shot.evaluation.model_name,
                camera=_camera_snapshot_from_shot(shot),
                elapsed_sec=shot.elapsed_sec,
                caption=f"scan step {shot.step_index}",
            )
        )

    def _append_server_restore_point(payload: Dict[str, Any]) -> None:
        frame_id = int(payload.get("frame_id") or 0)
        score = clamp(float(payload.get("aesthetic_score") or 1.0), 1.0, 10.0)
        now = time.monotonic()
        if not ai_record_var.get():
            return
        if score < clamp(float(ai_threshold_var.get()), 1.0, 10.0):
            return
        if frame_id and frame_id in ai_timeline_server_frame_ids:
            return
        if now - ai_timeline_last_server_ts[0] < 1.0:
            return
        camera_data = payload.get("camera")
        if not isinstance(camera_data, dict):
            return
        camera = CameraSnapshot.from_dict(camera_data)
        restore = CameraRestorePoint.create(
            source="ai_server",
            score=score,
            model_name=str(payload.get("model_name") or "ai-server"),
            camera=camera,
            elapsed_sec=max(0.0, float(payload.get("latency_ms") or 0.0) / 1000.0),
            frame_id=frame_id,
            caption="AI server observation",
        )
        ai_timeline_server_frame_ids.append(frame_id)
        if len(ai_timeline_server_frame_ids) > ai_timeline_max_entries:
            del ai_timeline_server_frame_ids[: len(ai_timeline_server_frame_ids) - ai_timeline_max_entries]
        ai_timeline_last_server_ts[0] = now
        _append_restore_point(restore)

    def _restore_timeline_entry(index: int) -> None:
        if index < 0 or index >= len(ai_timeline_records):
            return
        restore = ai_timeline_records[index]
        ai_framer.request_cancel()
        if ai_command_arbiter is not None:
            ai_command_arbiter.set_mode("manual")
        ai_virtual_mode_var.set("Manual")
        client = ai_virtual_client_slot[0]
        if client is not None:
            client.set_mode("manual")
        camera = restore.camera
        osc_ctrl.apply_camera_snapshot(camera, send_now=True)
        ai_timeline_selected_id[0] = restore.restore_id
        cam_type_var.set(osc_ctrl.camera_type.value)
        zoom_radial_var.set(round(camera.zoom_radial, 4))
        ap_slider_var.set(round(1.0 - camera.aperture_radial, 4))
        exp_radial_var.set(round(camera.exposure_radial, 4))
        focus_mode_var.set(osc_ctrl.state.focus_mode.value)
        focus_radial_var.set(round(camera.focus_radial, 4))
        focus_scale.configure(
            state="normal" if camera.focus_mode == FocusMode.MANUAL_FOCUS.value else "disabled"
        )
        focal_label_var.set(f"{osc_ctrl.current_focal_length_mm:.1f} mm")
        ap_label_var.set(f"f/{osc_ctrl.current_aperture_f:.2f}")
        exp_label_var.set(f"{osc_ctrl.current_exposure_ev:+.2f} EV")
        focus_label_var.set(
            f"{camera.focus_radial * 100:.0f}%"
            if camera.focus_mode == FocusMode.MANUAL_FOCUS.value
            else "AF 自動"
        )
        pose_label_var.set(
            f"座標: ({camera.x:+.2f}, {camera.y:+.2f}, {camera.z:+.2f})m | "
            f"角度: ({camera.pitch_deg:+.0f}°, {camera.yaw_deg:+.0f}°, "
            f"{camera.roll_deg:+.0f}°)"
        )
        status_var.set(
            f"已從 {'AI 取景' if restore.source == 'scan' else 'AI server'} "
            f"時間線還原鏡頭：{restore.score:.2f}/10"
        )
        _sync_and_save_config()
        _draw_ai_timeline()

    def _on_timeline_click(event: tk.Event) -> None:  # type: ignore[type-arg]
        current = timeline_canvas.find_withtag("current")
        if not current:
            current = timeline_canvas.find_closest(event.x, event.y)
        if not current:
            return
        for tag in timeline_canvas.gettags(current[0]):
            if tag.startswith("restore_"):
                try:
                    _restore_timeline_entry(int(tag.split("_", 1)[1]))
                except (TypeError, ValueError):
                    pass
                return

    def _clear_ai_timeline() -> None:
        ai_timeline_records.clear()
        ai_timeline_server_frame_ids.clear()
        ai_timeline_selected_id[0] = None
        ai_timeline_last_server_ts[0] = 0.0
        ai_framer.clear_timeline_records()
        ai_timeline_meta_var.set("時間線已清除")
        _draw_ai_timeline()

    def _on_ai_timeline_toggle() -> None:
        ai_framer.record_each_second = bool(ai_record_var.get())
        ai_timeline_meta_var.set(
            "逐秒記錄已啟用"
            if ai_record_var.get()
            else "逐秒記錄已停用（仍會搜尋最佳快門角度）"
        )
        _sync_and_save_config()

    def _on_ai_threshold_change() -> None:
        threshold = clamp(float(ai_threshold_var.get()), 1.0, 10.0)
        ai_framer.score_threshold = threshold
        ai_threshold_label_var.set(f"保留 ≥ {threshold:.1f}")
        if not ai_framer.is_scanning:
            ai_timeline_meta_var.set(f"新取樣門檻 ≥ {threshold:.1f}")
        _sync_and_save_config()

    def _on_timeline_mousewheel(event: tk.Event) -> str:  # type: ignore[type-arg]
        delta = int(getattr(event, "delta", 0))
        if delta:
            timeline_canvas.yview_scroll(-1 if delta > 0 else 1, "units")
        return "break"

    timeline_canvas.bind("<Configure>", _draw_ai_timeline)
    timeline_canvas.bind("<MouseWheel>", _on_timeline_mousewheel)
    timeline_canvas.bind("<Button-1>", _on_timeline_click)
    timeline_canvas.configure(cursor="hand2")
    _draw_ai_timeline()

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
        _note_manual_camera_input()
        osc_ctrl.camera_type = ClientCameraType(cam_type_var.get())
        osc_ctrl.send_all(immediate=True)
        _sync_and_save_config()
        status_var.set(f"已切換相機模組 (照片 IFD0 Model): {osc_ctrl.camera_type.value}")

    def _on_vl2_res_change(*_: Any) -> None:
        _note_manual_camera_input()
        resolved = osc_ctrl.set_vl2_resolution(vl2_res_var.get(), send_now=True)
        _sync_and_save_config()
        status_var.set(
            f"已透過 OSC 設定 VirtualLens2 解析度: {resolved.value} (/avatar/parameters/VirtualLens2_Resolution={osc_ctrl.VL2_RESOLUTION_VALUES[resolved]})"
        )

    cam_combo.bind("<<ComboboxSelected>>", _on_cam_type_change)
    vl2_res_combo.bind("<<ComboboxSelected>>", _on_vl2_res_change)

    def _on_zoom_slider(val: str) -> None:
        _note_manual_camera_input()
        osc_ctrl.state.zoom_radial = clamp01(float(val))
        focal_label_var.set(f"{osc_ctrl.current_focal_length_mm:.1f} mm")
        osc_ctrl.send_camera_properties(immediate=True)
        _sync_and_save_config()

    def _on_ap_slider(val: str) -> None:
        _note_manual_camera_input()
        f_num = osc_ctrl.set_aperture_slider_pos(float(val), send_now=True)
        ap_label_var.set(f"f/{f_num:.2f}")
        _sync_and_save_config()

    def _on_exp_slider(val: str) -> None:
        _note_manual_camera_input()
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
        _note_manual_camera_input()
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
        _note_manual_camera_input()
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
        _note_manual_camera_input()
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
            f"Spout2 已請求重連: {spout_name_var.get()} | 偵測來源: {live_list if live_list else '背景掃描中'}"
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

    # ---- Dock 3：VRchat聯動相關 (含 AI取景拍攝 測試功能) ----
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

    ai_settings = ttk.Frame(dock_meta)
    ai_settings.grid(row=4, column=0, columnspan=3, sticky="ew", padx=2, pady=2)
    ai_settings.columnconfigure(1, weight=1)

    ttk.Label(ai_settings, text="AI 掃描秒數:").grid(row=0, column=0, sticky="w", padx=2, pady=1)
    ai_duration_spin = ttk.Spinbox(
        ai_settings,
        from_=1,
        to=60,
        increment=1,
        textvariable=ai_duration_var,
        width=5,
        command=lambda: _on_ai_duration_change(),
    )
    ai_duration_spin.grid(row=0, column=1, sticky="w", padx=2, pady=1)
    ai_duration_spin.bind("<Return>", lambda _e: _on_ai_duration_change())
    ai_duration_spin.bind("<FocusOut>", lambda _e: _on_ai_duration_change())
    ttk.Label(ai_settings, text="每秒取樣", style="Secondary.TLabel").grid(
        row=0, column=2, sticky="w", padx=2, pady=1
    )

    ttk.Label(ai_settings, text="評分模型:").grid(row=1, column=0, sticky="w", padx=2, pady=1)
    ai_model_combo = ttk.Combobox(
        ai_settings,
        textvariable=ai_model_var,
        values=_refresh_ai_model_choices(),
        state="readonly",
        width=26,
    )
    ai_model_combo.grid(row=1, column=1, sticky="ew", padx=2, pady=1)
    ttk.Button(
        ai_settings,
        text="重掃",
        width=5,
        command=lambda: _refresh_ai_model_list(),
    ).grid(row=1, column=2, sticky="e", padx=2, pady=1)

    def _update_ai_button_text() -> None:
        if not ai_framer.is_scanning:
            ai_button_text_var.set(f"AI取景拍攝 ({max(1, int(ai_framer.duration_sec))} 秒 + 快門)")

    def _on_ai_duration_change() -> None:
        try:
            seconds = int(round(clamp(float(ai_duration_var.get()), 1.0, 60.0)))
        except (tk.TclError, TypeError, ValueError):
            return
        ai_duration_var.set(seconds)
        ai_framer.duration_sec = float(seconds)
        _update_ai_button_text()
        _sync_and_save_config()

    def _on_ai_model_change(*_: Any) -> bool:
        display_name = ai_model_var.get()
        model_key = _ai_model_key_from_display(display_name)
        previous_model_key = aesthetic_engine.selected_model_key
        loaded = aesthetic_engine.select_model(model_key)
        if loaded:
            status_var.set(
                f"AI 評分模型已切換: {aesthetic_engine.model_display_name}"
            )
        else:
            ai_model_var.set(_ai_model_display_name(aesthetic_engine.selected_model_key))
            status_var.set(
                f"模型載入失敗，已回退內建評估器: {aesthetic_engine.last_load_error}"
            )
        _sync_and_save_config()
        if not aesthetic_engine.loaded_model_path and previous_model_key != AI_BUILTIN_MODEL_KEY:
            ai_timeline_meta_var.set("模型載入失敗；時間線將使用內建評分")
        return loaded

    def _refresh_ai_model_list() -> None:
        wanted_key = _ai_model_key_from_display(ai_model_var.get())
        choices = _refresh_ai_model_choices()
        ai_model_combo["values"] = choices
        if _ai_model_display_name(wanted_key) not in choices:
            wanted_key = AI_BUILTIN_MODEL_KEY
        ai_model_var.set(_ai_model_display_name(wanted_key))
        if _on_ai_model_change():
            status_var.set(
                "舊版 model/ 已停用；目前掃描使用內建 CV，完整模型由 models/ AI sidecar 管理"
            )

    def _set_ai_scan_controls_enabled(enabled: bool) -> None:
        state = "normal" if enabled else "disabled"
        try:
            ai_duration_spin.configure(state=state)
            ai_model_combo.configure(state="readonly" if enabled else "disabled")
        except tk.TclError:
            pass

    # ---- AI Virtual Photographer sidecar, control lease and safety loop ----
    ai_service_url = os.environ.get("VRC_PSC_AI_WS_URL", "ws://127.0.0.1:8765")
    try:
        ai_service_port = int(urllib.parse.urlparse(ai_service_url).port or 8765)
    except (TypeError, ValueError):
        ai_service_port = 8765
    ai_service_process = (
        AIServiceProcessManager(port=ai_service_port)
        if AIServiceProcessManager is not None
        else None
    )
    ai_virtual_client_slot: List[Optional[AIServiceClient]] = [None]
    ai_virtual_last_observation: List[Dict[str, Any]] = [{}]
    ai_virtual_apply_button: List[Any] = [None]

    def _set_ai_virtual_feedback(text: str) -> None:
        ai_virtual_feedback_var.set(text[:240])

    def _handle_arbiter_event(event: Any) -> None:
        def _apply_event() -> None:
            event_type = str(getattr(event, "event_type", ""))
            if event_type == "manual_preempt":
                ai_virtual_mode_var.set("Manual")
                client = ai_virtual_client_slot[0]
                if client is not None:
                    client.set_mode("manual")
                _set_ai_virtual_feedback("手動輸入已接管相機；AI 控制權已釋放")
            elif event_type == "emergency_stop":
                ai_virtual_mode_var.set("Manual")
                client = ai_virtual_client_slot[0]
                if client is not None:
                    client.set_mode("manual")
                _set_ai_virtual_feedback("AI 安全停止；相機控制已交還手動模式")
            elif event_type == "suggestion_ready":
                _set_ai_virtual_feedback(
                    f"AI 建議待確認：{getattr(event, 'message', '相機建議')}"
                )
            elif event_type == "recommendation_available":
                _set_ai_virtual_feedback(
                    f"Manual 建議預覽：{getattr(event, 'message', '相機建議')}"
                )
            elif event_type == "low_confidence_recommendation":
                _set_ai_virtual_feedback(
                    "低信心主體建議不會在 Auto 套用；請切換 Manual/Assist"
                )
            elif event_type == "command_applied":
                _set_ai_virtual_feedback(
                    f"AI 已套用相機動作：{getattr(event, 'message', '')}"
                )
            button = ai_virtual_apply_button[0]
            if button is not None:
                try:
                    pending = (
                        ai_command_arbiter is not None
                        and ai_command_arbiter.pending_action is not None
                    )
                    button.configure(state="normal" if pending else "disabled")
                except tk.TclError:
                    pass

        try:
            root.after(0, _apply_event)
        except Exception:
            pass

    if ai_command_arbiter is not None:
        ai_command_arbiter.on_event = _handle_arbiter_event

    def _process_ai_service_message(message: Dict[str, Any]) -> None:
        message_type = str(message.get("type") or "")
        payload = message.get("payload")
        payload = payload if isinstance(payload, dict) else {}
        if message_type == "hello_ack":
            capabilities = payload.get("capabilities") or {}
            backends = capabilities.get("backends") or {}
            ready = sum(
                1
                for status in backends.values()
                if isinstance(status, dict) and status.get("ready")
            )
            blockers = capabilities.get("blockers") or []
            blocker_text = f" | blockers: {', '.join(str(v) for v in blockers[:3])}" if blockers else ""
            ai_virtual_status_var.set(
                f"AI 服務已連線 | protocol {payload.get('protocol_version', '?')} | "
                f"ready backend: {ready}{blocker_text}"
            )
        elif message_type == "observation":
            ai_virtual_last_observation[0] = payload
            faces = payload.get("faces") or []
            score = float(payload.get("aesthetic_score") or 1.0)
            latency = float(payload.get("latency_ms") or 0.0)
            tags = ", ".join(str(v) for v in (payload.get("scene_tags") or [])[:3])
            ai_virtual_status_var.set(
                f"AI 觀測 | faces={len(faces)} | score={score:.2f}/10 | "
                f"latency={latency:.0f}ms" + (f" | {tags}" if tags else "")
            )
            _append_server_restore_point(payload)
            blockers = payload.get("suggestion_blockers") or []
            if blockers:
                _set_ai_virtual_feedback(
                    "建議狀態：" + ", ".join(str(value) for value in blockers[:4])
                )
            if payload.get("warnings"):
                _set_ai_virtual_feedback(str((payload.get("warnings") or [""])[0]))
        elif message_type == "camera_recommendation":
            if CameraAction is None or ai_command_arbiter is None:
                return
            action = CameraAction.from_dict(payload.get("action"))
            if action is None:
                return
            mode = ai_command_arbiter.mode
            if mode == "assist":
                ai_command_arbiter.propose(action)
            else:
                ai_command_arbiter.present_recommendation(action)
            safety = "可 Auto" if action.auto_safe else "僅 Manual/Assist"
            _set_ai_virtual_feedback(
                f"AI 建議 ({safety}, confidence={action.confidence:.2f})：{action.reason}"
            )
        elif message_type == "camera_action":
            if CameraAction is None or ai_command_arbiter is None:
                return
            action = CameraAction.from_dict(payload.get("action"))
            if action is not None:
                ai_command_arbiter.propose(action)
        elif message_type == "deep_score_result":
            if not payload.get("ok"):
                ai_virtual_status_var.set(
                    f"Deep Score 失敗：{str(payload.get('error') or 'unknown error')[:180]}"
                )
            else:
                evaluation = payload.get("evaluation") or {}
                uncertainty = evaluation.get("uncertainty")
                uncertainty_text = (
                    ""
                    if uncertainty is None
                    else f" | sigma={float(uncertainty):.4f}"
                )
                ai_virtual_status_var.set(
                    f"Deep Score | {evaluation.get('provider', 'hps')} | "
                    f"raw={float(evaluation.get('raw_score')):.4f}"
                    f"{uncertainty_text} | {float(evaluation.get('latency_ms') or 0.0):.0f}ms"
                )
        elif message_type == "error":
            error_text = str(payload.get("error") or "unknown AI service error")
            ai_virtual_status_var.set(f"AI 服務錯誤：{error_text[:180]}")
        elif message_type == "event":
            event_name = str(payload.get("event") or "")
            if event_name == "mode_changed":
                ai_virtual_feedback_var.set(f"AI service mode: {payload.get('mode', 'manual')}")

    def _on_ai_service_message(message: Dict[str, Any]) -> None:
        try:
            root.after(0, lambda msg=message: _process_ai_service_message(msg))
        except Exception:
            pass

    def _on_ai_service_status(message: str, connected: bool) -> None:
        def _apply_status() -> None:
            ai_virtual_status_var.set(
                ("AI 服務已連線 | " if connected else "AI 服務離線 | ") + message
            )
            if connected:
                client = ai_virtual_client_slot[0]
                if client is not None:
                    client.set_mode(ai_virtual_mode_var.get().lower())
            else:
                if ai_command_arbiter is not None and ai_command_arbiter.mode != "manual":
                    ai_command_arbiter.set_mode("manual")
                    ai_virtual_mode_var.set("Manual")

        try:
            root.after(0, _apply_status)
        except Exception:
            pass

    def _get_ai_virtual_client() -> Optional[AIServiceClient]:
        if not HAS_AI_VIRTUAL_PHOTOGRAPHER or AIServiceClient is None:
            return None
        client = ai_virtual_client_slot[0]
        if client is None:
            client = AIServiceClient(
                url=ai_service_url,
                on_message=_on_ai_service_message,
                on_status=_on_ai_service_status,
            )
            ai_virtual_client_slot[0] = client
        return client

    def _toggle_ai_virtual_service() -> None:
        if not HAS_AI_VIRTUAL_PHOTOGRAPHER:
            ai_virtual_status_var.set(
                f"AI 模組不可用：{AI_VIRTUAL_PHOTOGRAPHER_IMPORT_ERROR}"
            )
            return
        client = _get_ai_virtual_client()
        if client is None:
            return
        if client.is_running:
            client.stop()
            if ai_service_process is not None:
                ai_service_process.stop()
            if ai_command_arbiter is not None:
                ai_command_arbiter.set_mode("manual")
            ai_virtual_mode_var.set("Manual")
            ai_virtual_connect_button_var.set("啟動/連線 AI 服務")
            ai_virtual_status_var.set("AI 服務已停止；手動相機控制保持可用")
            return
        manager_error = ""
        if ai_service_process is not None and not ai_service_process.is_running:
            ai_service_process.start()
            manager_error = ai_service_process.last_error
        client.start()
        ai_virtual_connect_button_var.set("停止 AI 服務")
        ai_virtual_status_var.set(
            "正在連線 AI 服務..."
            + (f" | sidecar start: {manager_error}" if manager_error else "")
        )

    def _on_ai_virtual_mode_change(*_: Any) -> None:
        if ai_command_arbiter is None:
            return
        selected = ai_virtual_mode_var.get().strip().lower()
        client = ai_virtual_client_slot[0]
        if selected != "manual" and (client is None or not client.is_connected):
            ai_virtual_mode_var.set("Manual")
            ai_command_arbiter.set_mode("manual")
            ai_virtual_status_var.set("請先啟動並連線 AI 服務，才能進入 Assist 或 Auto")
            return
        try:
            ai_command_arbiter.set_mode(selected)
        except ValueError:
            ai_virtual_mode_var.set("Manual")
            return
        if client is not None:
            client.set_mode(selected)
        mode_text = {
            "manual": "Manual：只顯示建議，不控制相機",
            "assist": "Assist：建議需按下套用才會控制相機",
            "auto": "Auto：安全建議會自動控制相機，手動輸入可立即接管",
        }.get(selected, selected)
        ai_virtual_status_var.set(mode_text)

    def _apply_ai_virtual_suggestion() -> None:
        if ai_command_arbiter is None or not ai_command_arbiter.confirm_pending():
            _set_ai_virtual_feedback("目前沒有可套用的 AI 相機建議")

    def _emergency_stop_ai_virtual() -> None:
        if ai_command_arbiter is not None:
            ai_command_arbiter.emergency_stop()
        ai_virtual_mode_var.set("Manual")
        client = ai_virtual_client_slot[0]
        if client is not None:
            client.set_mode("manual")

    def _rate_ai_virtual_last(rating: str) -> None:
        observation = ai_virtual_last_observation[0]
        frame_id = int(observation.get("frame_id") or 0)
        client = ai_virtual_client_slot[0]
        if frame_id <= 0 or client is None or not client.is_connected:
            _set_ai_virtual_feedback("尚無可標註的 AI 觀測幀")
            return
        client.send_event("preference", frame_id=frame_id, rating=rating)
        _set_ai_virtual_feedback(
            f"已記錄偏好標註：{'喜歡' if rating == 'positive' else '不喜歡'} "
            f"(frame {frame_id})"
        )

    def _request_ai_deep_score() -> None:
        client = ai_virtual_client_slot[0]
        if client is None or not client.is_connected:
            _set_ai_virtual_feedback("請先連線 AI 服務")
            return
        if client.request_deep_score():
            ai_virtual_status_var.set("Deep Score 已排程；HPS v3 NF4 載入可能需要數十秒")
        else:
            _set_ai_virtual_feedback("Deep Score 無法排程")

    def _start_ai_auto_framing() -> None:
        if ai_framer.is_scanning:
            status_var.set("AI取景拍攝正在進行中，請稍候...")
            return

        _note_manual_camera_input()
        _on_ai_duration_change()
        ai_framer.record_each_second = bool(ai_record_var.get())
        ai_framer.score_threshold = clamp(float(ai_threshold_var.get()), 1.0, 10.0)
        ai_timeline_records.clear()
        ai_framer.clear_timeline_records()
        ai_timeline_meta_var.set(
            f"掃描中 | 門檻 ≥ {ai_framer.score_threshold:.1f}"
            if ai_framer.record_each_second
            else "掃描中 | 逐秒記錄已停用"
        )
        _draw_ai_timeline()
        ai_button_text_var.set(
            f"AI取景掃描中 ({int(ai_framer.duration_sec)} 秒 | 每秒評分)..."
        )
        _set_ai_scan_controls_enabled(False)

        def _bg_ai_run() -> None:
            best_shot: Optional[AICandidateShot] = None
            error_text = ""

            def _on_prog(
                step_idx: int,
                total_steps: int,
                cur_shot: AICandidateShot,
                current_best: AICandidateShot,
            ) -> None:
                root.after(
                    0,
                    lambda idx=step_idx, total=total_steps, score=cur_shot.evaluation.total_score,
                    elapsed=cur_shot.elapsed_sec: (
                        zoom_radial_var.set(round(osc_ctrl.state.zoom_radial, 4)),
                        ap_slider_var.set(round(osc_ctrl.current_aperture_slider_pos, 4)),
                        status_var.set(ai_framer.status_overlay_text),
                        ai_timeline_meta_var.set(
                            f"掃描 {idx}/{total} | {elapsed:.1f}s / {score:.2f} | "
                            f"記錄 {ai_framer.recorded_count} / 篩除 {ai_framer.filtered_count}"
                        ),
                    ),
                )

            def _on_timeline_record(shot: AICandidateShot) -> None:
                root.after(0, lambda s=shot: _append_ai_timeline_record(s))

            try:
                best_shot = ai_framer.execute_auto_framing_capture(
                    on_progress=_on_prog,
                    on_timeline_record=_on_timeline_record,
                )
            except Exception as exc:
                error_text = f"{type(exc).__name__}: {exc}"
            finally:
                root.after(0, lambda result=best_shot, err=error_text: _ui_finish_ai_scan(result, err))

        def _ui_finish_ai_scan(best_shot: Optional[AICandidateShot], error_text: str) -> None:
            _set_ai_scan_controls_enabled(True)
            _update_ai_button_text()
            zoom_radial_var.set(round(osc_ctrl.state.zoom_radial, 4))
            ap_slider_var.set(round(osc_ctrl.current_aperture_slider_pos, 4))
            focal_label_var.set(f"{osc_ctrl.current_focal_length_mm:.1f} mm")
            ap_label_var.set(f"f/{osc_ctrl.current_aperture_f:.2f}")
            if best_shot is None:
                ai_framer.status_overlay_text = ""
                if ai_framer.cancel_requested:
                    status_var.set("AI 取景掃描已取消；未觸發快門")
                    ai_timeline_meta_var.set("掃描已取消")
                else:
                    status_var.set(f"AI取景未完成: {error_text or '沒有取得有效畫面'}")
                    ai_timeline_meta_var.set("掃描未完成")
            else:
                status_var.set(ai_framer.status_overlay_text)
                ai_timeline_meta_var.set(
                    f"{ai_framer.recorded_count} 筆達標 | 篩除 {ai_framer.filtered_count} 筆 | "
                    f"最佳 {best_shot.evaluation.total_score:.2f}"
                )
            _sync_and_save_config()
            root.after(4000, lambda: setattr(ai_framer, "status_overlay_text", ""))

        threading.Thread(target=_bg_ai_run, daemon=True).start()

    ai_model_combo.bind("<<ComboboxSelected>>", _on_ai_model_change)

    ai_btn = ttk.Button(
        dock_meta,
        textvariable=ai_button_text_var,
        style="Accent.TButton",
        command=_start_ai_auto_framing,
    )
    ai_btn.grid(row=5, column=0, columnspan=3, sticky="ew", padx=4, pady=(4, 2))

    ai_virtual_shell = ttk.LabelFrame(dock_meta, text="AI Virtual Photographer")
    ai_virtual_shell.grid(row=6, column=0, columnspan=3, sticky="ew", padx=2, pady=(4, 2))
    ai_virtual_shell.columnconfigure(0, weight=1)

    ttk.Label(
        ai_virtual_shell,
        textvariable=ai_virtual_status_var,
        wraplength=560,
        style="Secondary.TLabel",
        anchor="w",
    ).grid(row=0, column=0, columnspan=3, sticky="ew", padx=4, pady=(3, 2))
    ttk.Label(
        ai_virtual_shell,
        textvariable=ai_virtual_feedback_var,
        wraplength=560,
        style="Secondary.TLabel",
        anchor="w",
    ).grid(row=1, column=0, columnspan=3, sticky="ew", padx=4, pady=(0, 3))

    ai_virtual_mode_combo = ttk.Combobox(
        ai_virtual_shell,
        textvariable=ai_virtual_mode_var,
        values=["Manual", "Assist", "Auto"],
        state="readonly",
        width=10,
    )
    ai_virtual_mode_combo.grid(row=2, column=0, sticky="w", padx=4, pady=2)
    ai_virtual_mode_combo.bind("<<ComboboxSelected>>", _on_ai_virtual_mode_change)

    ttk.Button(
        ai_virtual_shell,
        textvariable=ai_virtual_connect_button_var,
        command=_toggle_ai_virtual_service,
        width=19,
    ).grid(row=2, column=1, sticky="ew", padx=2, pady=2)

    ai_virtual_apply_button[0] = ttk.Button(
        ai_virtual_shell,
        text="套用 AI 建議",
        command=_apply_ai_virtual_suggestion,
        state="disabled",
        width=13,
    )
    ai_virtual_apply_button[0].grid(row=2, column=2, sticky="e", padx=4, pady=2)

    ttk.Button(
        ai_virtual_shell,
        text="喜歡此幀",
        command=lambda: _rate_ai_virtual_last("positive"),
    ).grid(row=3, column=0, sticky="ew", padx=4, pady=2)
    ttk.Button(
        ai_virtual_shell,
        text="不喜歡",
        command=lambda: _rate_ai_virtual_last("negative"),
    ).grid(row=3, column=1, sticky="ew", padx=2, pady=2)
    ttk.Button(
        ai_virtual_shell,
        text="Deep Score",
        command=_request_ai_deep_score,
    ).grid(row=3, column=2, sticky="ew", padx=(2, 4), pady=2)

    ttk.Button(
        ai_virtual_shell,
        text="停止並交還手動控制",
        command=_emergency_stop_ai_virtual,
    ).grid(row=4, column=0, columnspan=3, sticky="ew", padx=4, pady=(2, 4))

    if not HAS_AI_VIRTUAL_PHOTOGRAPHER:
        ai_virtual_mode_combo.configure(state="disabled")
        ai_virtual_apply_button[0].configure(state="disabled")
        ai_virtual_status_var.set(
            f"AI 模組不可用：{AI_VIRTUAL_PHOTOGRAPHER_IMPORT_ERROR}"
        )

    dock_meta.columnconfigure(1, weight=1)

    for v in (
        min_focal_var,
        max_focal_var,
        min_ap_var,
        max_ap_var,
        spout_name_var,
        photo_dir_var,
        ai_duration_var,
    ):
        v.trace_add("write", _sync_and_save_config)

    status_bar = ttk.Label(root, textvariable=status_var, style="StatusBar.TLabel", relief=tk.FLAT, anchor="w")
    status_bar.pack(fill=tk.X, side=tk.BOTTOM)

    apply_obs_ttk_theme(
        root,
        ttk_style,
        startup_palette,
        dock_canvas=dock_canvas,
        video_label=video_label,
        status_bar=status_bar,
    )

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
        _note_manual_camera_input()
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
        _note_manual_camera_input()

        if _is_ctrl_pressed(event):
            new_sens = osc_ctrl.apply_ctrl_wheel_sensitivity(steps)
            sens_var.set(new_sens)
            sens_label_var.set(f"{new_sens:.2f}x")
            _sync_and_save_config()
            status_var.set(f"靈敏度已調整: {new_sens:.2f}x (Ctrl + 滾輪)")
            return "break"

        if getattr(event, "widget", None) is video_label:
            new_focal = osc_ctrl.apply_mouse_wheel_zoom(steps, send_now=True)
            zoom_radial_var.set(round(osc_ctrl.state.zoom_radial, 4))
            focal_label_var.set(f"{new_focal:.1f} mm")
            _sync_and_save_config()
            return "break"
        return None

    def _on_rmb_press(event: tk.Event) -> None:  # type: ignore[type-arg]
        _note_manual_camera_input()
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
        if not window_drag_active[0]:
            return False
        if sys.platform == "win32":
            try:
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
                if ai_framer.is_scanning:
                    try:
                        ai_framer.submit_frame(raw_frame)
                    except Exception:
                        pass
                ai_virtual_client = ai_virtual_client_slot[0]
                if (
                    ai_virtual_client is not None
                    and ai_virtual_client.is_connected
                    and spout_receiver.is_receiving_live
                    and spout_receiver.latest_frame_age_sec() <= 0.50
                ):
                    camera_snapshot = osc_ctrl.build_ai_camera_snapshot()
                    if camera_snapshot is not None:
                        ai_virtual_client.publish_frame(
                            raw_frame,
                            camera_snapshot,
                            sender=spout_receiver.connected_sender or spout_receiver.sender_name,
                        )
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
                    ai_status_text=ai_framer.status_overlay_text,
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

        if pressed_keys and not _is_typing_in_entry() and not ai_framer.is_scanning:
            _note_manual_camera_input()
            osc_ctrl.apply_keyboard_controls(pressed_keys, dt, send_now=True)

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
        ai_framer.request_cancel()
        _flush_save_config()
        photo_watcher.stop()
        osc_ctrl.stop()
        if video_worker_thread.is_alive():
            video_worker_thread.join(timeout=0.5)
        client = ai_virtual_client_slot[0]
        if client is not None:
            try:
                client.close()
            except Exception:
                pass
        if ai_service_process is not None:
            ai_service_process.stop()
        spout_receiver.close()
        root.destroy()

    def _pin_docks_to_bottom_initial() -> None:
        try:
            root.update_idletasks()
            preview_width = preview_row.winfo_width()
            if preview_width > 720:
                preview_row.sashpos(0, max(480, preview_width - 330))
            total_h = main_pane.winfo_height()
            req_dock_h = max(258, dock_inner.winfo_reqheight() + 8)
            if total_h > req_dock_h + 100:
                main_pane.sashpos(0, total_h - req_dock_h)
            _sync_dock_canvas_window()
        except Exception:
            pass

    root.protocol("WM_DELETE_WINDOW", _on_close)
    root.after(50, _pin_docks_to_bottom_initial)
    if smoke_test:
        smoke_ai_enabled = os.environ.get("VRC_PSC_SMOKE_AI", "").strip().lower() in {
            "1",
            "true",
            "yes",
            "on",
        }
        smoke_timeline_enabled = os.environ.get("VRC_PSC_SMOKE_TIMELINE", "").strip().lower() in {
            "1",
            "true",
            "yes",
            "on",
        }
        if smoke_timeline_enabled:
            def _smoke_timeline_restore() -> None:
                camera = osc_ctrl.build_ai_camera_snapshot()
                if camera is None:
                    return
                _append_restore_point(
                    CameraRestorePoint.create(
                        source="scan",
                        score=8.0,
                        model_name="smoke-test",
                        camera=camera,
                    )
                )
                _restore_timeline_entry(0)

            root.after(100, _smoke_timeline_restore)
        if smoke_ai_enabled:
            root.after(100, _toggle_ai_virtual_service)
            root.after(3000, _on_close)
        else:
            root.after(1200, _on_close)
    _update_frame()
    root.mainloop()


if __name__ == "__main__":
    if "--headless-self-test" in sys.argv:
        cal = LensCalibrationConfig(min_focal_mm=12.0, max_focal_mm=300.0, min_aperture_f=1.2, max_aperture_f=22.0)
        fnt = get_utf8_font(13)
        pal = resolve_obs_palette(ThemeMode.AUTO)
        eng = AestheticPredictorEngine()
        print(
            f"[SelfTest] Theme={pal.name} (Dark={pal.is_dark}), "
            f"UTF8Font={type(fnt).__name__}, "
            f"LogFocal(0.4441)={cal.radial_to_focal_mm(0.4441):.1f}mm, "
            f"LogAperture(slider=0.4909->f/{cal.slider_to_aperture_f(0.4909):.2f}), "
            f"Exposure(0.0={cal.radial_to_exposure_ev(0.0):+.1f}EV, 0.5={cal.radial_to_exposure_ev(0.5):+.1f}EV, 1.0={cal.radial_to_exposure_ev(1.0):+.1f}EV), "
            f"AIModel={eng.model_display_name}"
        )
    elif "--gui-smoke-test" in sys.argv:
        import tempfile

        with tempfile.TemporaryDirectory(prefix="vrc-psc-smoke-") as temp_dir:
            launch_desktop_gui(
                config_path=Path(temp_dir) / "config.json",
                smoke_test=True,
            )
    else:
        launch_desktop_gui()
