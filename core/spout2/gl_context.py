from __future__ import annotations

import ctypes
import sys
from typing import Optional

class _Win32GLContext:
    """在 Windows 環境下建立位於螢幕 (0, 0) 的 1x1 極透明穿透 ToolWindow 與 OpenGL Context 供 `SpoutGL` 使用。"""

    _PROTOTYPES_CONFIGURED = False

    @classmethod
    def _configure_prototypes(cls) -> None:
        if cls._PROTOTYPES_CONFIGURED:
            return
        cls._PROTOTYPES_CONFIGURED = True
        user32 = ctypes.windll.user32
        gdi32 = ctypes.windll.gdi32
        kernel32 = ctypes.windll.kernel32
        opengl32 = ctypes.windll.opengl32

        kernel32.GetModuleHandleW.argtypes = [ctypes.c_wchar_p]
        kernel32.GetModuleHandleW.restype = ctypes.c_void_p
        user32.CreateWindowExW.argtypes = [
            ctypes.c_uint32,
            ctypes.c_wchar_p,
            ctypes.c_wchar_p,
            ctypes.c_uint32,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_void_p,
            ctypes.c_void_p,
            ctypes.c_void_p,
            ctypes.c_void_p,
        ]
        user32.CreateWindowExW.restype = ctypes.c_void_p
        user32.GetDC.argtypes = [ctypes.c_void_p]
        user32.GetDC.restype = ctypes.c_void_p
        user32.ReleaseDC.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        user32.ReleaseDC.restype = ctypes.c_int
        user32.DestroyWindow.argtypes = [ctypes.c_void_p]
        user32.DestroyWindow.restype = ctypes.c_int
        user32.GetDesktopWindow.argtypes = []
        user32.GetDesktopWindow.restype = ctypes.c_void_p
        user32.SetLayeredWindowAttributes.argtypes = [
            ctypes.c_void_p,
            ctypes.c_uint32,
            ctypes.c_uint8,
            ctypes.c_uint32,
        ]
        user32.SetLayeredWindowAttributes.restype = ctypes.c_int
        gdi32.ChoosePixelFormat.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        gdi32.ChoosePixelFormat.restype = ctypes.c_int
        gdi32.SetPixelFormat.argtypes = [
            ctypes.c_void_p,
            ctypes.c_int,
            ctypes.c_void_p,
        ]
        gdi32.SetPixelFormat.restype = ctypes.c_int
        opengl32.wglGetCurrentContext.argtypes = []
        opengl32.wglGetCurrentContext.restype = ctypes.c_void_p
        opengl32.wglCreateContext.argtypes = [ctypes.c_void_p]
        opengl32.wglCreateContext.restype = ctypes.c_void_p
        opengl32.wglMakeCurrent.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        opengl32.wglMakeCurrent.restype = ctypes.c_int
        opengl32.wglDeleteContext.argtypes = [ctypes.c_void_p]
        opengl32.wglDeleteContext.restype = ctypes.c_int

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
            self._configure_prototypes()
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
