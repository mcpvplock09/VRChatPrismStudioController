from __future__ import annotations

import ctypes
from ctypes import wintypes
import os
import threading
import time
from typing import Any, List, Optional

import numpy as np

from core.capture.types import (
    DEFAULT_INTEGRAL_CROP,
    CapturedFrame,
    NormalizedCrop,
    WindowTarget,
)
from core.capture.win32 import capture_window_bgra

try:
    from wgc_python import WindowCapture as WgcWindowCapture

    HAS_WINDOWS_CAPTURE = True
except ImportError:
    WgcWindowCapture = None  # type: ignore[assignment, misc]
    HAS_WINDOWS_CAPTURE = False


_PROCESS_QUERY_LIMITED_INFORMATION = 0x1000


def _process_path(pid: int) -> str:
    if os.name != "nt":
        return ""
    kernel32 = ctypes.windll.kernel32
    kernel32.OpenProcess.argtypes = [
        wintypes.DWORD,
        wintypes.BOOL,
        wintypes.DWORD,
    ]
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.QueryFullProcessImageNameW.argtypes = [
        wintypes.HANDLE,
        wintypes.DWORD,
        wintypes.LPWSTR,
        ctypes.POINTER(wintypes.DWORD),
    ]
    kernel32.QueryFullProcessImageNameW.restype = wintypes.BOOL
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.CloseHandle.restype = wintypes.BOOL
    process = kernel32.OpenProcess(
        _PROCESS_QUERY_LIMITED_INFORMATION,
        False,
        int(pid),
    )
    if not process:
        return ""
    try:
        size = wintypes.DWORD(32768)
        buffer = ctypes.create_unicode_buffer(size.value)
        if kernel32.QueryFullProcessImageNameW(
            process,
            0,
            buffer,
            ctypes.byref(size),
        ):
            return buffer.value
    finally:
        kernel32.CloseHandle(process)
    return ""


def find_process_window(process_name: str = "VRChat.exe") -> Optional[WindowTarget]:
    if os.name != "nt":
        return None
    target = process_name.strip().lower()
    if not target:
        return None

    candidates: List[tuple[int, WindowTarget]] = []
    user32 = ctypes.windll.user32
    callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    user32.EnumWindows.argtypes = [callback_type, wintypes.LPARAM]
    user32.EnumWindows.restype = wintypes.BOOL
    user32.GetWindowThreadProcessId.argtypes = [
        wintypes.HWND,
        ctypes.POINTER(wintypes.DWORD),
    ]
    user32.GetWindowThreadProcessId.restype = wintypes.DWORD
    user32.GetWindowRect.argtypes = [
        wintypes.HWND,
        ctypes.POINTER(wintypes.RECT),
    ]
    user32.GetWindowRect.restype = wintypes.BOOL
    user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
    user32.GetWindowTextLengthW.restype = ctypes.c_int
    user32.GetWindowTextW.argtypes = [
        wintypes.HWND,
        wintypes.LPWSTR,
        ctypes.c_int,
    ]
    user32.GetWindowTextW.restype = ctypes.c_int
    user32.GetClassNameW.argtypes = [
        wintypes.HWND,
        wintypes.LPWSTR,
        ctypes.c_int,
    ]
    user32.GetClassNameW.restype = ctypes.c_int

    def callback(hwnd: int, _lparam: int) -> bool:
        if not user32.IsWindowVisible(hwnd):
            return True
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        path = _process_path(pid.value)
        if os.path.basename(path).lower() != target:
            return True
        rect = wintypes.RECT()
        if not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
            return True
        width = int(rect.right - rect.left)
        height = int(rect.bottom - rect.top)
        if width < 64 or height < 64:
            return True
        title_length = max(0, int(user32.GetWindowTextLengthW(hwnd)))
        title_buffer = ctypes.create_unicode_buffer(title_length + 1)
        user32.GetWindowTextW(hwnd, title_buffer, title_length + 1)
        class_buffer = ctypes.create_unicode_buffer(256)
        user32.GetClassNameW(hwnd, class_buffer, 256)
        target_window = WindowTarget(
            hwnd=int(hwnd),
            pid=int(pid.value),
            title=title_buffer.value,
            class_name=class_buffer.value,
            process_name=os.path.basename(path),
        )
        candidates.append((width * height, target_window))
        return True

    user32.EnumWindows(callback_type(callback), 0)
    if not candidates:
        return None
    return max(candidates, key=lambda item: item[0])[1]


def crop_bgra_to_rgb(
    frame_buffer: np.ndarray,
    crop: NormalizedCrop,
) -> np.ndarray:
    height, width = frame_buffer.shape[:2]
    x0, y0, x1, y1 = crop.pixel_rect(width, height)
    bgra = frame_buffer[y0:y1, x0:x1, :4]
    return np.ascontiguousarray(bgra[:, :, 2::-1])


class VRChatWindowFrameSource:
    """WGC-first VRChat window source with a non-blocking Win32 fallback."""

    def __init__(
        self,
        process_name: str = "VRChat.exe",
        crop: NormalizedCrop | Any = DEFAULT_INTEGRAL_CROP,
        fps: int = 30,
    ) -> None:
        self.process_name = process_name.strip() or "VRChat.exe"
        self.crop = NormalizedCrop.from_values(crop)
        self.minimum_update_interval = max(15, int(1000 / max(1, fps)))
        self._capture_thread: Optional[threading.Thread] = None
        self._capture_stop = threading.Event()
        self._wgc_capture: Any = None
        self._window: Optional[WindowTarget] = None
        self._lock = threading.RLock()
        self._latest_crop: Optional[CapturedFrame] = None
        self._latest_full: Optional[CapturedFrame] = None
        self._sequence = 0
        self._full_requested = False
        self._full_ready = threading.Event()
        self._last_start_attempt = 0.0
        self._next_wgc_retry = 0.0
        self.backend_name = ""
        self.last_error = ""

    @property
    def available(self) -> bool:
        return HAS_WINDOWS_CAPTURE or os.name == "nt"

    @property
    def window(self) -> Optional[WindowTarget]:
        with self._lock:
            return self._window

    @property
    def is_running(self) -> bool:
        return bool(
            self._capture_thread is not None
            and self._capture_thread.is_alive()
        )

    def set_process_name(self, process_name: str) -> None:
        value = process_name.strip() or "VRChat.exe"
        if value != self.process_name:
            self.process_name = value
            self.close()

    def set_crop(self, crop: NormalizedCrop | Any) -> None:
        with self._lock:
            self.crop = NormalizedCrop.from_values(crop)

    def ensure_started(self) -> bool:
        if self.is_running:
            return True
        now = time.perf_counter()
        if now - self._last_start_attempt < 1.0:
            return False
        self._last_start_attempt = now
        self.close()
        window = find_process_window(self.process_name)
        if window is None:
            self.last_error = f"{self.process_name} window not found"
            return False

        if (
            HAS_WINDOWS_CAPTURE
            and WgcWindowCapture is not None
            and window.title
            and time.perf_counter() >= self._next_wgc_retry
        ):
            try:
                capture = WgcWindowCapture(
                    window.title,
                    window.class_name,
                    client_area_only=True,
                    capture_cursor=False,
                )
                self._start_thread(
                    target=self._wgc_loop,
                    args=(capture, window),
                    name="vrcpsc-wgc-capture",
                    backend="Windows Graphics Capture",
                )
                with self._lock:
                    self._wgc_capture = capture
                return True
            except Exception as exc:
                self.last_error = str(exc)
                self._next_wgc_retry = time.perf_counter() + 30.0

        if os.name == "nt":
            self._start_thread(
                target=self._gdi_loop,
                args=(window,),
                name="vrcpsc-gdi-capture",
                backend="Win32 PrintWindow",
            )
            return True
        return False

    def _start_thread(
        self,
        *,
        target: Any,
        args: tuple[Any, ...],
        name: str,
        backend: str,
    ) -> None:
        self._capture_stop.clear()
        thread = threading.Thread(
            target=target,
            args=args,
            name=name,
            daemon=True,
        )
        with self._lock:
            self._window = args[-1]
            self._capture_thread = thread
            self.backend_name = backend
            self.last_error = ""
        thread.start()

    def _wgc_loop(self, capture: Any, window: WindowTarget) -> None:
        interval = self.minimum_update_interval / 1000.0
        try:
            while not self._capture_stop.wait(interval):
                try:
                    bgra = capture.capture_one(timeout=max(0.05, interval * 2))
                except Exception as exc:
                    with self._lock:
                        self.last_error = str(exc)
                    self._next_wgc_retry = time.perf_counter() + 30.0
                    return
                if bgra is None:
                    continue
                if bgra.ndim != 3 or bgra.shape[2] < 3:
                    with self._lock:
                        self.last_error = "WGC returned an invalid frame"
                    return
                height, width = bgra.shape[:2]
                self._store_frame(
                    bgra,
                    int(width),
                    int(height),
                    time.perf_counter(),
                )
                with self._lock:
                    self._window = window
                    self.last_error = ""
        finally:
            try:
                capture.close()
            except Exception:
                pass

    def _gdi_loop(self, initial_window: WindowTarget) -> None:
        hwnd = initial_window.hwnd
        current_window = initial_window
        last_retry = 0.0
        interval = self.minimum_update_interval / 1000.0
        while not self._capture_stop.wait(interval):
            result = capture_window_bgra(hwnd)
            if result is None:
                now = time.perf_counter()
                if now - last_retry >= 1.0:
                    last_retry = now
                    refreshed = find_process_window(self.process_name)
                    if refreshed is None:
                        with self._lock:
                            self.last_error = (
                                f"{self.process_name} window not found"
                            )
                        continue
                    hwnd = refreshed.hwnd
                    current_window = refreshed
                    with self._lock:
                        self._window = refreshed
                continue
            bgra, width, height = result
            self._store_frame(
                bgra,
                width,
                height,
                time.perf_counter(),
            )
            with self._lock:
                self._window = current_window
                self.last_error = ""

    def _store_frame(
        self,
        bgra: np.ndarray,
        width: int,
        height: int,
        captured_at: float,
    ) -> None:
        cropped = crop_bgra_to_rgb(bgra, self.crop)
        with self._lock:
            self._sequence += 1
            sequence = self._sequence
            source_size = (int(width), int(height))
            self._latest_crop = CapturedFrame(
                sequence=sequence,
                rgb=cropped,
                captured_at=captured_at,
                source_size=source_size,
            )
            if self._full_requested:
                full_rgb = np.ascontiguousarray(bgra[:, :, 2::-1])
                self._latest_full = CapturedFrame(
                    sequence=sequence,
                    rgb=full_rgb,
                    captured_at=captured_at,
                    source_size=source_size,
                )
                self._full_requested = False
                self._full_ready.set()

    def latest_crop(self) -> Optional[CapturedFrame]:
        self.ensure_started()
        with self._lock:
            frame = self._latest_crop
            if frame is None:
                return None
            # The producer replaces this snapshot atomically and never mutates
            # the returned array, so sharing it with the reader is safe.
            return frame

    def latest_full(self, timeout: float = 1.5) -> Optional[np.ndarray]:
        if not self.ensure_started():
            return None
        self._full_ready.clear()
        with self._lock:
            self._full_requested = True
            last = self._latest_full
            if last is not None and time.perf_counter() - last.captured_at < 0.1:
                self._full_requested = False
                self._full_ready.set()
        if not self._full_ready.wait(max(0.05, float(timeout))):
            return None
        with self._lock:
            frame = self._latest_full
            return None if frame is None else frame.rgb.copy()

    def close(self) -> None:
        self._capture_stop.set()
        thread = self._capture_thread
        self._capture_thread = None
        capture = self._wgc_capture
        self._wgc_capture = None
        if capture is not None:
            try:
                capture.close()
            except Exception:
                pass
        if thread is not None and thread.is_alive():
            thread.join(timeout=0.7)
        with self._lock:
            self._window = None
            self._latest_crop = None
            self._latest_full = None
            self._full_requested = False
            self._full_ready.clear()
            self.backend_name = ""
