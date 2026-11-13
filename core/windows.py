from __future__ import annotations

import ctypes
import os
import sys


def apply_win32_titlebar_dark_mode(hwnd: int, is_dark: bool) -> None:
    if sys.platform != "win32":
        return
    try:
        value = ctypes.c_int(1 if is_dark else 0)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(
            int(hwnd),
            20,
            ctypes.byref(value),
            ctypes.sizeof(value),
        )
    except Exception:
        try:
            value = ctypes.c_int(1 if is_dark else 0)
            ctypes.windll.dwmapi.DwmSetWindowAttribute(
                int(hwnd),
                19,
                ctypes.byref(value),
                ctypes.sizeof(value),
            )
        except Exception:
            pass


def disable_windows_background_throttling() -> bool:
    os.environ.setdefault("__GL_Yield", "0")
    if sys.platform != "win32":
        return False
    try:
        kernel32 = ctypes.windll.kernel32
        try:
            ctypes.windll.winmm.timeBeginPeriod(1)
        except Exception:
            pass
        process = kernel32.GetCurrentProcess()
        kernel32.SetPriorityClass(process, 0x00008000)

        class ProcessPowerThrottlingState(ctypes.Structure):
            _fields_ = [
                ("Version", ctypes.c_uint32),
                ("ControlMask", ctypes.c_uint32),
                ("StateMask", ctypes.c_uint32),
            ]

        state = ProcessPowerThrottlingState()
        state.Version = 1
        state.ControlMask = 0x1 | 0x4
        state.StateMask = 0
        kernel32.SetProcessInformation(
            process,
            4,
            ctypes.byref(state),
            ctypes.sizeof(state),
        )
        return True
    except Exception:
        return False
