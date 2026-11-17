from __future__ import annotations

import math
import logging
import threading
import time
from typing import Any, List, Optional, Tuple
import numpy as np

from core.spout2.gl_context import _Win32GLContext

logger = logging.getLogger(__name__)

try:
    import SpoutGL  # type: ignore
    HAS_SPOUTGL = True
except ImportError:
    SpoutGL = None  # type: ignore
    HAS_SPOUTGL = False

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
        self._last_logged_senders: Tuple[str, ...] = ()
        self._grid_cache: Optional[Tuple[int, int, np.ndarray, np.ndarray]] = None
        self._receive_lock = threading.RLock()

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
        with self._receive_lock:
            return self._receive_frame_locked(
                focal_mm=focal_mm,
                aperture_f=aperture_f,
                camera_pose=camera_pose,
                exposure_ev=exposure_ev,
            )

    def _receive_frame_locked(
        self,
        *,
        focal_mm: float,
        aperture_f: float,
        camera_pose: Tuple[float, float, float, float, float, float],
        exposure_ev: float,
    ) -> np.ndarray:
        if self._spout is not None:
            try:
                self._gl_ctx.ensure_current(self._hwnd)

                now = time.perf_counter()
                if not self.is_receiving_live and (now - self._last_sender_scan_ts) >= 1.5:
                    self._last_sender_scan_ts = now
                    available = self.list_available_senders()
                    senders = tuple(available)
                    if senders != self._last_logged_senders:
                        self._last_logged_senders = senders
                        logger.info("Spout2 senders: %s", list(senders))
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
                    self._rgba_buf = np.zeros((self.height, self.width, 4), dtype=np.uint8)

                gl_rgba = getattr(SpoutGL.enums, "GL_RGBA", 0x1908)
                ok = self._spout.receiveImage(
                    memoryview(self._rgba_buf),
                    gl_rgba,
                    False,
                    0,
                )
                if ok:
                    if self._spout.isUpdated():
                        new_w = int(self._spout.getSenderWidth())
                        new_h = int(self._spout.getSenderHeight())
                        if (
                            new_w > 0
                            and new_h > 0
                            and (
                                new_w != self.width
                                or new_h != self.height
                            )
                        ):
                            self.width, self.height = new_w, new_h
                            self._rgba_buf = np.zeros(
                                (self.height, self.width, 4),
                                dtype=np.uint8,
                            )
                            self._spout.receiveImage(
                                memoryview(self._rgba_buf),
                                gl_rgba,
                                False,
                                0,
                            )

                    if bool(np.any(self._rgba_buf[::16, ::16, :3])):
                        rgb_view = self._rgba_buf[:, :, :3]
                        self._last_valid_frame = rgb_view
                        if not self.is_receiving_live:
                            logger.info(
                                "Spout2 live: %s (%dx%d)",
                                self.connected_sender or self.sender_name,
                                self.width,
                                self.height,
                            )
                        self.is_receiving_live = True
                        return rgb_view

                if self._last_valid_frame is not None and self.is_receiving_live:
                    return self._last_valid_frame
            except Exception:
                logger.debug("Spout2 receive failed", exc_info=True)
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
