from __future__ import annotations

import tkinter as tk
from tkinter import ttk
from typing import Any, Callable

from plugins.umhl_lighting_enhancer.manifest import (
    hue_degrees_to_value,
    strength_percent_to_value,
)


WIDE_MIN_WIDTH = 640
WIDE_MIN_HEIGHT = 340

PRESET_HUES: tuple[tuple[str, float, str], ...] = (
    ("red", 0.0, "#ff3b30"),
    ("orange", 30.0, "#ff8a1f"),
    ("gold", 55.0, "#ffd23f"),
    ("green", 120.0, "#34d058"),
    ("cyan", 180.0, "#22d3d3"),
    ("blue", 220.0, "#3b82f6"),
    ("violet", 275.0, "#8b5cf6"),
    ("magenta", 320.0, "#f050c8"),
)


def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, float(value)))


def hsv_to_rgb(
    hue: float,
    saturation: float,
    value: float,
) -> tuple[float, float, float]:
    """Match the Modified Sunshine Flare HSVToRGB shader helper."""
    hue = float(hue) % 1.0
    saturation = clamp(saturation, 0.0, 1.0)
    value = clamp(value, 0.0, 1.0)
    k = (1.0, 2.0 / 3.0, 1.0 / 3.0)
    p = [
        abs(((hue + offset) % 1.0) * 6.0 - 3.0)
        for offset in k
    ]
    red, green, blue = (
        value * (1.0 + (clamp(component - 1.0, 0.0, 1.0) - 1.0) * saturation)
        for component in p
    )
    return red, green, blue


def rgb_to_hex(rgb: tuple[float, float, float]) -> str:
    red, green, blue = (
        int(round(clamp(component, 0.0, 1.0) * 255.0))
        for component in rgb
    )
    return f"#{red:02x}{green:02x}{blue:02x}"


def color_for(hue_degrees: float, strength_percent: float) -> str:
    hue = hue_degrees_to_value(hue_degrees)
    strength = strength_percent_to_value(strength_percent)
    return rgb_to_hex(hsv_to_rgb(hue, strength, strength))


def sun_layout_mode(width: int, height: int) -> str:
    if width >= WIDE_MIN_WIDTH and height >= WIDE_MIN_HEIGHT:
        return "wide"
    if width >= 260:
        return "horizontal"
    return "stacked"


class SunColorField(tk.Canvas):
    """HSV field matching UMHL's _SunColor vector and HSVToRGB shader."""

    def __init__(
        self,
        parent: tk.Misc,
        *,
        on_change: Callable[[float, float], None],
        translate: Callable[..., str],
        height: int = 90,
    ) -> None:
        style = ttk.Style(parent)
        background = style.lookup("TFrame", "background")
        super().__init__(
            parent,
            height=height,
            highlightthickness=1,
            borderwidth=0,
            bg=background or self.cget("background"),
            takefocus=True,
        )
        self._on_change = on_change
        self._tr = translate
        self._hue = 0.0
        self._strength = 100.0
        self._enabled = True
        self._palette: Any = None
        self._dragging = False
        self._field_ready = False
        self.bind("<Configure>", lambda _event: self._draw_field())
        self.bind("<ButtonPress-1>", self._on_press)
        self.bind("<B1-Motion>", self._on_drag)
        self.bind("<ButtonRelease-1>", self._on_release)
        self.bind("<Left>", lambda _event: self._nudge(-1.0, 0.0))
        self.bind("<Right>", lambda _event: self._nudge(1.0, 0.0))
        self.bind("<Up>", lambda _event: self._nudge(0.0, 1.0))
        self.bind("<Down>", lambda _event: self._nudge(0.0, -1.0))

    def set_color(self, hue_degrees: float, strength_percent: float) -> None:
        self._hue = clamp(hue_degrees, 0.0, 360.0)
        self._strength = clamp(strength_percent, 0.0, 100.0)
        if self._field_ready:
            self._draw_marker()
        else:
            self._draw_field()

    def set_enabled(self, enabled: bool) -> None:
        self._enabled = bool(enabled)
        self._draw_field()

    def apply_palette(self, palette: Any) -> None:
        self._palette = palette
        self.configure(
            bg=palette.bg_input,
            highlightbackground=palette.border,
            highlightcolor=palette.accent_light,
            highlightthickness=1,
        )
        self._draw_field()

    def _on_press(self, event: tk.Event) -> str:
        self.focus_set()
        self._dragging = True
        self._apply_pointer(event)
        return "break"

    def _on_drag(self, event: tk.Event) -> str:
        if self._dragging:
            self._apply_pointer(event)
        return "break"

    def _on_release(self, _event: tk.Event) -> str:
        self._dragging = False
        return "break"

    def _nudge(self, hue_delta: float, strength_delta: float) -> str:
        hue = (self._hue + hue_delta) % 360.0
        strength = clamp(
            self._strength + strength_delta,
            0.0,
            100.0,
        )
        self.set_color(hue, strength)
        self._on_change(self._hue, self._strength)
        return "break"

    def _apply_pointer(self, event: tk.Event) -> None:
        width = max(1, self.winfo_width())
        height = max(1, self.winfo_height())
        self._hue = clamp((event.x / width) * 360.0, 0.0, 360.0)
        self._strength = clamp(
            (1.0 - event.y / height) * 100.0,
            0.0,
            100.0,
        )
        self._draw_marker()
        self._on_change(self._hue, self._strength)

    def _draw_field(self) -> None:
        self.delete("all")
        self._field_ready = False
        width = max(2, self.winfo_width())
        height = max(2, self.winfo_height())
        palette = self._palette
        border = palette.border if palette is not None else "#4b5160"
        columns = max(24, min(48, int(width / 6)))
        rows = max(8, min(32, int(height / 5)))
        cell_width = width / columns
        cell_height = height / rows
        for row in range(rows):
            strength = 1.0 - row / (rows - 1)
            for column in range(columns):
                hue = column / (columns - 1)
                color = rgb_to_hex(hsv_to_rgb(hue, strength, strength))
                x0 = column * cell_width
                y0 = row * cell_height
                self.create_rectangle(
                    x0,
                    y0,
                    x0 + cell_width + 1,
                    y0 + cell_height + 1,
                    fill=color,
                    outline=color,
                )
        self.create_rectangle(
            0,
            0,
            width - 1,
            height - 1,
            outline=border,
        )
        self._field_ready = True
        self._draw_marker()
        if not self._enabled:
            self.create_rectangle(
                0,
                0,
                width,
                height,
                fill=palette.bg_dock if palette is not None else "#272a33",
                stipple="gray50",
                outline="",
            )
            self.create_text(
                width / 2.0,
                height / 2.0,
                text=self._tr(
                    "plugins.umhl_lighting_enhancer.color.disabled"
                ),
                fill=palette.fg_primary if palette is not None else "#ebedf2",
                font=("Segoe UI", 9 if width < 220 else 10),
            )

    def _draw_marker(self) -> None:
        if not self._field_ready:
            return
        self.delete("marker")
        width = max(2, self.winfo_width())
        height = max(2, self.winfo_height())
        marker_radius = max(6.0, min(12.0, height * 0.07))
        margin = marker_radius + 2.0
        x = max(
            margin,
            min(width - margin, (self._hue / 360.0) * width),
        )
        y = max(
            margin,
            min(
                height - margin,
                (1.0 - self._strength / 100.0) * height,
            ),
        )
        self.create_line(
            x,
            0,
            x,
            height,
            fill="#ffffff",
            dash=(2, 3),
            tags="marker",
        )
        self.create_line(
            0,
            y,
            width,
            y,
            fill="#ffffff",
            dash=(2, 3),
            tags="marker",
        )
        self.create_oval(
            x - marker_radius - 1,
            y - marker_radius - 1,
            x + marker_radius + 1,
            y + marker_radius + 1,
            outline="#111111",
            width=4,
            tags="marker",
        )
        self.create_oval(
            x - marker_radius,
            y - marker_radius,
            x + marker_radius,
            y + marker_radius,
            outline="#ffffff",
            width=2,
            tags="marker",
        )
