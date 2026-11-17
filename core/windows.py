from __future__ import annotations

import ctypes
import os
import sys


def apply_win32_titlebar_dark_mode(hwnd: int, is_dark: bool) -> None:
    if sys.platform != "win32":
        return
    try:
        value = ctypes.c_int(1 if is_dark else 0)
        dwmapi = ctypes.windll.dwmapi
        dwmapi.DwmSetWindowAttribute.argtypes = [
            ctypes.c_void_p,
            ctypes.c_uint32,
            ctypes.c_void_p,
            ctypes.c_uint32,
        ]
        dwmapi.DwmSetWindowAttribute.restype = ctypes.c_long
        dwmapi.DwmSetWindowAttribute(
            ctypes.c_void_p(int(hwnd)),
            20,
            ctypes.byref(value),
            ctypes.sizeof(value),
        )
    except Exception:
        try:
            value = ctypes.c_int(1 if is_dark else 0)
            ctypes.windll.dwmapi.DwmSetWindowAttribute(
                ctypes.c_void_p(int(hwnd)),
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
        kernel32.GetCurrentProcess.argtypes = []
        kernel32.GetCurrentProcess.restype = ctypes.c_void_p
        kernel32.SetPriorityClass.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
        kernel32.SetPriorityClass.restype = ctypes.c_int
        kernel32.SetProcessInformation.argtypes = [
            ctypes.c_void_p,
            ctypes.c_uint32,
            ctypes.c_void_p,
            ctypes.c_uint32,
        ]
        kernel32.SetProcessInformation.restype = ctypes.c_int
        try:
            winmm = ctypes.windll.winmm
            winmm.timeBeginPeriod.argtypes = [ctypes.c_uint32]
            winmm.timeBeginPeriod.restype = ctypes.c_uint32
            winmm.timeBeginPeriod(1)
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
