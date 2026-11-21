from __future__ import annotations

import math
import tkinter as tk
from tkinter import ttk
from typing import Any, Callable


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, float(value)))


class ShadowFieldDome(tk.Canvas):
    def __init__(
        self,
        parent: tk.Misc,
        *,
        on_change: Callable[[float, float], None],
        translate: Callable[..., str],
        height: int = 170,
    ) -> None:
        style = ttk.Style(parent)
        background = style.lookup("TFrame", "background")
        super().__init__(
            parent,
            height=height,
            highlightthickness=0,
            borderwidth=0,
            bg=background or self.cget("background"),
        )
        self._on_change = on_change
        self._tr = translate
        self._yaw = 0.0
        self._pitch = 0.0
        self._enabled = True
        self._palette: Any = None
        self._dragging = False
        self._marker_line_id: int | None = None
        self._marker_halo_id: int | None = None
        self._marker_core_id: int | None = None
        self.bind("<Configure>", lambda _event: self._redraw())
        self.bind("<ButtonPress-1>", self._on_press)
        self.bind("<B1-Motion>", self._on_drag)
        self.bind("<ButtonRelease-1>", self._on_release)

    def set_direction(self, yaw: float, pitch: float) -> None:
        yaw = _clamp(yaw, -180.0, 180.0)
        pitch = _clamp(pitch, -89.0, 89.0)
        if abs(self._yaw - yaw) <= 1e-6 and abs(self._pitch - pitch) <= 1e-6:
            return
        self._yaw = yaw
        self._pitch = pitch
        self._update_marker()

    def set_enabled(self, enabled: bool) -> None:
        enabled = bool(enabled)
        if self._enabled == enabled:
            return
        self._enabled = enabled
        self._redraw()

    def apply_palette(self, palette: Any) -> None:
        self._palette = palette
        self.configure(bg=palette.bg_input)
        self._redraw()

    def _on_press(self, event: tk.Event) -> str:
        if not self._enabled:
            return "break"
        self._dragging = True
        self._apply_pointer(event)
        return "break"

    def _on_drag(self, event: tk.Event) -> str:
        if self._dragging and self._enabled:
            self._apply_pointer(event)
        return "break"

    def _on_release(self, _event: tk.Event) -> str:
        self._dragging = False
        return "break"

    def _apply_pointer(self, event: tk.Event) -> None:
        width = max(1.0, float(self.winfo_width()))
        height = max(1.0, float(self.winfo_height()))
        self._yaw = _clamp(event.x / width * 360.0 - 180.0, -180.0, 180.0)
        horizon = height * 0.65
        radius = min(width * 0.42, max(24.0, horizon - 30.0))
        sine = _clamp((horizon - float(event.y)) / radius, -1.0, 1.0)
        self._pitch = _clamp(math.degrees(math.asin(sine)), -89.0, 89.0)
        self._update_marker()
        self._on_change(self._yaw, self._pitch)

    def _redraw(self) -> None:
        self.delete("all")
        self._marker_line_id = None
        self._marker_halo_id = None
        self._marker_core_id = None
        width = max(2, self.winfo_width())
        height = max(2, self.winfo_height())
        palette = self._palette
        background = (
            palette.bg_input
            if palette is not None
            else self.cget("background")
        )
        border = palette.border if palette is not None else "#4b5160"
        text_color = (
            palette.fg_secondary if palette is not None else "#9da3b4"
        )
        dome_fill = (
            palette.bg_dock_header if palette is not None else "#232731"
        )
        self.configure(bg=background)
        center_x = width / 2.0
        horizon = height * 0.65
        radius = min(width * 0.42, max(24.0, horizon - 30.0))
        self.create_arc(
            center_x - radius,
            horizon - radius,
            center_x + radius,
            horizon + radius,
            start=0,
            extent=180,
            style=tk.PIESLICE,
            fill=dome_fill,
            outline=border,
        )
        for fraction in (0.35, 0.68):
            inner = radius * fraction
            self.create_arc(
                center_x - inner,
                horizon - inner,
                center_x + inner,
                horizon + inner,
                start=0,
                extent=180,
                style=tk.ARC,
                outline=border,
            )
        self.create_line(
            center_x - radius,
            horizon,
            center_x + radius,
            horizon,
            fill=border,
        )
        self.create_line(
            center_x,
            horizon,
            center_x,
            horizon - radius,
            fill=border,
        )
        self.create_text(
            8,
            8,
            text=self._tr("dome.zenith"),
            fill=text_color,
            anchor="nw",
        )
        self.create_text(
            center_x,
            horizon + 12,
            text=self._tr("dome.horizon"),
            fill=text_color,
            anchor="n",
        )
        if self._enabled:
            self._update_marker()
            return
        self.create_rectangle(
            0,
            0,
            width,
            height,
            fill=background,
            stipple="gray50",
            outline="",
        )
        self.create_text(
            center_x,
            height / 2,
            text=self._tr("status.dome_unavailable"),
            fill=text_color,
        )

    def _update_marker(self) -> None:
        if not self._enabled:
            return
        width = max(2, self.winfo_width())
        height = max(2, self.winfo_height())
        palette = self._palette
        accent = palette.accent_light if palette is not None else "#ffd36b"
        center_x = width / 2.0
        horizon = height * 0.65
        radius = min(width * 0.42, max(24.0, horizon - 30.0))
        marker_x = center_x + (
            radius
            * math.cos(math.radians(self._pitch))
            * math.sin(math.radians(self._yaw))
        )
        marker_y = horizon - radius * math.sin(math.radians(self._pitch))
        if self._marker_line_id is None:
            self._marker_line_id = self.create_line(
                center_x,
                horizon,
                marker_x,
                marker_y,
                fill=accent,
                dash=(4, 3),
            )
            self._marker_halo_id = self.create_oval(
                marker_x - 8,
                marker_y - 8,
                marker_x + 8,
                marker_y + 8,
                fill=accent,
                outline="#111111",
                width=2,
            )
            self._marker_core_id = self.create_oval(
                marker_x - 5,
                marker_y - 5,
                marker_x + 5,
                marker_y + 5,
                fill=accent,
                outline="#ffffff",
                width=1,
            )
            return
        self.coords(
            self._marker_line_id,
            center_x,
            horizon,
            marker_x,
            marker_y,
        )
        self.coords(
            self._marker_halo_id,
            marker_x - 8,
            marker_y - 8,
            marker_x + 8,
            marker_y + 8,
        )
        self.coords(
            self._marker_core_id,
            marker_x - 5,
            marker_y - 5,
            marker_x + 5,
            marker_y + 5,
        )
