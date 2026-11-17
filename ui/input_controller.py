from __future__ import annotations

import ctypes
import sys
import tkinter as tk
from tkinter import ttk
from typing import Any

from core.camera.types import CameraSettings, FocusMode
from core.math_utils import clamp01


class CameraInputController:
    """Keyboard, mouse-look, and wheel input for the preview viewport.

    Input handlers only mutate camera state and accumulate deltas; the
    controller's rate-limited transmitter performs the actual OSC sends, so
    the Tk thread never blocks on the network.
    """

    def __init__(self, app: Any) -> None:
        self.app = app
        self.pressed_keys: set[str] = set()
        self.rmb_active = False
        self.rmb_last = (0, 0)
        self.rmb_center = (0, 0)

    def typing_in_entry(self) -> bool:
        focused = self.app.root.focus_get()
        return isinstance(focused, (tk.Entry, ttk.Entry, ttk.Combobox, ttk.Spinbox))

    def controls_enabled(self) -> bool:
        return bool(self.rmb_active and not self.app._typing_in_entry())

    def key_press(self, event: tk.Event) -> None:
        if self.app._typing_in_entry():
            return
        key = (event.keysym or "").lower()
        if key == "home":
            if self.rmb_active:
                self.app._reset_camera_pose()
            return
        if key:
            self.pressed_keys.add(key)

    def key_release(self, event: tk.Event) -> None:
        self.pressed_keys.discard((event.keysym or "").lower())

    def focus_out(self, event: tk.Event) -> None:
        if getattr(event, "widget", None) is self.app.video_label:
            self.end_camera_control()
        else:
            self.pressed_keys.clear()

    def left_click_focus(self, event: tk.Event) -> None:
        self.app.video_label.focus_set()
        rects = self.app._viewport_rects
        if rects.integral_mode:
            if rects.pip_contains(event.x, event.y):
                self.app._swap_integral_main_source()
                return
            if not rects.main_is_viewfinder:
                self.app.status_var.set(
                    self.app.tr("preview.integral.focus_requires_viewfinder")
                )
                return
            uv = rects.map_main_click_to_uv(event.x, event.y)
        else:
            uv = rects.map_click_to_uv(event.x, event.y)
        state = self.app.camera.snapshot()
        if state.focus_mode not in (FocusMode.POINT_AF, FocusMode.MANUAL_FOCUS):
            self.app.status_var.set(self.app.tr("camera.point_disabled"))
            return
        if uv is None:
            return
        result = self.app.camera.set_focus_point_uv(uv[0], uv[1], send_now=True)
        if result:
            self.app.status_var.set(
                self.app.tr(
                    "camera.focus_set",
                    mode=self.app.tr(state.focus_mode.translation_key),
                    x=result[0],
                    y=result[1],
                )
            )

    def right_press(self, event: tk.Event) -> None:
        self.app.video_label.focus_set()
        self.rmb_active = True
        self.rmb_last = (event.x_root, event.y_root)
        self.rmb_center = (
            self.app.video_label.winfo_rootx()
            + self.app.video_label.winfo_width() // 2,
            self.app.video_label.winfo_rooty()
            + self.app.video_label.winfo_height() // 2,
        )
        self.app.video_label.configure(cursor="none")

    def right_motion(self, event: tk.Event) -> None:
        if not self.rmb_active:
            return
        dx = event.x_root - self.rmb_last[0]
        dy = event.y_root - self.rmb_last[1]
        if not dx and not dy:
            return
        self.app.camera.apply_mouse_look(dx, dy, send_now=False)
        if sys.platform == "win32":
            try:
                ctypes.windll.user32.SetCursorPos(*self.rmb_center)
                self.rmb_last = self.rmb_center
                return
            except Exception:
                pass
        self.rmb_last = (event.x_root, event.y_root)

    def right_release(self, _event: tk.Event) -> None:
        self.end_camera_control()

    def end_camera_control(self) -> None:
        self.rmb_active = False
        self.pressed_keys.clear()
        try:
            self.app.video_label.configure(cursor="crosshair")
        except tk.TclError:
            pass

    def wheel_steps(self, event: tk.Event) -> float:
        if getattr(event, "num", None) == 4:
            return 1.0
        if getattr(event, "num", None) == 5:
            return -1.0
        delta = int(getattr(event, "delta", 0) or 0)
        return delta / 120.0 if delta else 0.0

    def ctrl_pressed(self, event: tk.Event | None = None) -> bool:
        event_state = int(getattr(event, "state", 0) or 0)
        if event_state & 0x0004:
            return True
        if any(key.startswith("control") for key in self.pressed_keys):
            return True
        if sys.platform == "win32":
            try:
                return bool(ctypes.windll.user32.GetAsyncKeyState(0x11) & 0x8000)
            except Exception:
                pass
        return False

    def preview_wheel(self, event: tk.Event) -> str:
        steps = self.wheel_steps(event)
        if steps and self.ctrl_pressed(event):
            self.app._adjust_sensitivity_from_wheel(steps)
        elif steps and self.rmb_active:
            new_focal = self.app.camera.apply_mouse_wheel_zoom(steps, False)
            self.app.zoom_var.set(self.app.camera.state.zoom_radial)
            self.app.focal_value_var.set(f"{new_focal:.1f} mm")
        return "break"

    def global_mouse_wheel(self, event: tk.Event) -> str | None:
        if not self.ctrl_pressed(event):
            return None
        steps = self.wheel_steps(event)
        if not steps:
            return None
        self.app._adjust_sensitivity_from_wheel(steps)
        return "break"

    def tick_keyboard(self, dt: float) -> None:
        if self.rmb_active and not self.app._typing_in_entry() and self.pressed_keys:
            self.app.camera.apply_keyboard_controls(
                self.pressed_keys,
                dt,
                send_now=False,
            )

    def on_zoom_slider(self, value: str) -> None:
        self.app.camera.apply_settings(
            CameraSettings(zoom_radial=clamp01(float(value))),
            send_now=False,
        )
        self.app.camera.queue_property_send()
        self.app._schedule_save()
