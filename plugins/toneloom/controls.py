from __future__ import annotations

import colorsys
import math
import tkinter as tk
from tkinter import ttk
from typing import Any, Callable

from plugins.toneloom.manifest import direction_vector

TONE_LOOM_WHEEL_VALUE = 0.95
TONE_LOOM_WHEEL_MAX_SATURATION = 0.50
TONE_LOOM_WHEEL_DEADZONE = 0.18
TONE_LOOM_WHEEL_MID_RADIUS = 0.58
TONE_LOOM_WHEEL_MID_SATURATION = 0.14

_DEFAULT_BACKLIGHT_RGB = (217.0 / 255.0, 204.0 / 255.0, 178.0 / 255.0)
_BACKLIGHT_BASE_HUE, _BACKLIGHT_BASE_SATURATION, _BACKLIGHT_BASE_VALUE = colorsys.rgb_to_hsv(
    *_DEFAULT_BACKLIGHT_RGB
)


def clamp_unit(value: float) -> float:
    return max(0.0, min(1.0, float(value)))


def wrap_unit(value: float) -> float:
    wrapped = float(value) % 1.0
    return 0.0 if abs(wrapped - 1.0) < 1e-12 else wrapped


def _hex(rgb: tuple[float, float, float]) -> str:
    red, green, blue = (round(clamp_unit(channel) * 255) for channel in rgb)
    return f"#{red:02x}{green:02x}{blue:02x}"


def tone_loom_wheel_saturation(radius: float) -> float:
    """ToneLoom's non-linear normalized color-wheel saturation curve."""
    radius = clamp_unit(radius)
    if radius <= TONE_LOOM_WHEEL_DEADZONE:
        return 0.0
    mid_normalized = TONE_LOOM_WHEEL_MID_SATURATION / TONE_LOOM_WHEEL_MAX_SATURATION
    if radius <= TONE_LOOM_WHEEL_MID_RADIUS:
        numerator = (radius - TONE_LOOM_WHEEL_DEADZONE) * (
            TONE_LOOM_WHEEL_MID_RADIUS + TONE_LOOM_WHEEL_DEADZONE
        )
        denominator = (TONE_LOOM_WHEEL_MID_RADIUS - TONE_LOOM_WHEEL_DEADZONE) * (
            radius + TONE_LOOM_WHEEL_DEADZONE
        )
        return clamp_unit(numerator / denominator) * mid_normalized
    outer_t = (
        (radius - TONE_LOOM_WHEEL_MID_RADIUS)
        * (1.0 + TONE_LOOM_WHEEL_MID_RADIUS)
        / ((1.0 - TONE_LOOM_WHEEL_MID_RADIUS) * (radius + TONE_LOOM_WHEEL_MID_RADIUS))
    )
    return mid_normalized + (1.0 - mid_normalized) * clamp_unit(outer_t)


def tone_loom_wheel_rgb(x: float, y: float) -> tuple[float, float, float]:
    """Exact RGB approximation used by ToneLoom's 2-axis color blend tree."""
    radius = min(1.0, math.hypot(float(x), float(y)))
    saturation = tone_loom_wheel_saturation(radius) * TONE_LOOM_WHEEL_MAX_SATURATION
    if saturation <= 1e-5:
        return (
            TONE_LOOM_WHEEL_VALUE,
            TONE_LOOM_WHEEL_VALUE,
            TONE_LOOM_WHEEL_VALUE,
        )
    hue = (math.atan2(float(x), float(y)) / math.tau) % 1.0
    return colorsys.hsv_to_rgb(
        hue,
        saturation,
        TONE_LOOM_WHEEL_VALUE,
    )


def palette_to_xy(hue: float, strength: float) -> tuple[float, float]:
    """Convert palette hue [0,1] and ToneLoom saturation strength to X/Y."""
    hue = clamp_unit(hue)
    strength = clamp_unit(strength)
    if strength <= 1e-9:
        return 0.0, 0.0
    low = TONE_LOOM_WHEEL_DEADZONE
    high = 1.0
    for _ in range(32):
        middle = (low + high) / 2.0
        if tone_loom_wheel_saturation(middle) < strength:
            low = middle
        else:
            high = middle
    radius = (low + high) / 2.0
    angle = hue * math.tau
    return radius * math.sin(angle), radius * math.cos(angle)


def xy_to_palette(
    x: float,
    y: float,
) -> tuple[float | None, float]:
    """Invert native ColorX/Y to palette hue and strength."""
    x = max(-1.0, min(1.0, float(x)))
    y = max(-1.0, min(1.0, float(y)))
    radius = math.hypot(x, y)
    if radius > 1.0:
        x /= radius
        y /= radius
        radius = 1.0
    strength = tone_loom_wheel_saturation(radius)
    if radius <= TONE_LOOM_WHEEL_DEADZONE or strength <= 1e-7:
        return None, 0.0
    hue = (math.atan2(x, y) / math.tau) % 1.0
    return hue, strength


def backlight_hue_rgb(value: float) -> tuple[float, float, float]:
    shifted = (_BACKLIGHT_BASE_HUE + wrap_unit(value)) % 1.0
    return colorsys.hsv_to_rgb(
        shifted,
        _BACKLIGHT_BASE_SATURATION,
        _BACKLIGHT_BASE_VALUE,
    )


class ToneLoomColorPalette(tk.Canvas):
    """Hue x saturation palette mapped losslessly onto native ColorX/Y."""

    def __init__(
        self,
        parent: tk.Misc,
        *,
        on_change: Callable[[float, float], None],
        height: int = 150,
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
        self._hue = 0.0
        self._strength = 0.0
        self._palette: Any = None
        self._dragging = False
        self.bind("<Configure>", lambda _event: self._redraw())
        self.bind("<ButtonPress-1>", self._press)
        self.bind("<B1-Motion>", self._drag)
        self.bind("<ButtonRelease-1>", self._release)
        self.bind("<Left>", lambda _event: self._nudge(-0.01, 0.0))
        self.bind("<Right>", lambda _event: self._nudge(0.01, 0.0))
        self.bind("<Up>", lambda _event: self._nudge(0.0, 0.01))
        self.bind("<Down>", lambda _event: self._nudge(0.0, -0.01))

    @property
    def color(self) -> tuple[float, float]:
        return self._hue, self._strength

    def set_color(self, hue: float, strength: float) -> None:
        hue = clamp_unit(hue)
        strength = clamp_unit(strength)
        if abs(hue - self._hue) <= 1e-8 and abs(strength - self._strength) <= 1e-8:
            return
        self._hue, self._strength = hue, strength
        self._draw_marker()

    def set_from_xy(self, x: float, y: float) -> None:
        hue, strength = xy_to_palette(x, y)
        self.set_color(self._hue if hue is None else hue, strength)

    def apply_palette(self, palette: Any) -> None:
        self._palette = palette
        self.configure(
            bg=palette.bg_input,
            highlightbackground=palette.border,
            highlightcolor=palette.accent_light,
        )
        self._redraw()

    def _redraw(self) -> None:
        self.delete("all")
        width = max(2, self.winfo_width())
        height = max(2, self.winfo_height())
        columns = max(24, min(64, width // 7))
        rows = max(10, min(36, height // 5))
        cell_width = width / columns
        cell_height = height / rows
        for row in range(rows):
            strength = 1.0 - row / max(1, rows - 1)
            for column in range(columns):
                hue = column / max(1, columns - 1)
                color = hsv_palette_rgb(hue, strength)
                x0 = column * cell_width
                y0 = row * cell_height
                self.create_rectangle(
                    x0,
                    y0,
                    x0 + cell_width + 1,
                    y0 + cell_height + 1,
                    fill=_hex(color),
                    outline=_hex(color),
                )
        border = self._palette.border if self._palette else "#43413d"
        self.create_rectangle(
            0,
            0,
            width - 1,
            height - 1,
            outline=border,
        )
        self._draw_marker()

    def _draw_marker(self) -> None:
        self.delete("marker")
        width = max(2, self.winfo_width())
        height = max(2, self.winfo_height())
        x = self._hue * width
        y = (1.0 - self._strength) * height
        accent = self._palette.accent_light if self._palette else "#d4b88c"
        self.create_oval(
            x - 7,
            y - 7,
            x + 7,
            y + 7,
            outline="#111111",
            width=4,
            tags=("marker",),
        )
        self.create_oval(
            x - 7,
            y - 7,
            x + 7,
            y + 7,
            outline=accent,
            width=2,
            tags=("marker",),
        )

    def _apply_pointer(self, event: tk.Event) -> None:
        width = max(1, self.winfo_width())
        height = max(1, self.winfo_height())
        self._hue = clamp_unit(event.x / width)
        self._strength = 1.0 - clamp_unit(event.y / height)
        self._draw_marker()
        self._on_change(self._hue, self._strength)

    def _press(self, event: tk.Event) -> str:
        self.focus_set()
        self._dragging = True
        self._apply_pointer(event)
        return "break"

    def _drag(self, event: tk.Event) -> str:
        if self._dragging:
            self._apply_pointer(event)
        return "break"

    def _release(self, _event: tk.Event) -> str:
        self._dragging = False
        return "break"

    def _nudge(self, hue_delta: float, strength_delta: float) -> str:
        self._hue = clamp_unit(self._hue + hue_delta)
        self._strength = clamp_unit(self._strength + strength_delta)
        self._draw_marker()
        self._on_change(self._hue, self._strength)
        return "break"


def hsv_palette_rgb(hue: float, strength: float) -> tuple[float, float, float]:
    return colorsys.hsv_to_rgb(
        wrap_unit(hue),
        clamp_unit(strength) * TONE_LOOM_WHEEL_MAX_SATURATION,
        TONE_LOOM_WHEEL_VALUE,
    )


class ToneLoomHuePalette(tk.Canvas):
    """Horizontal palette for ToneLoom's one-axis Backlight hue rotation."""

    def __init__(
        self,
        parent: tk.Misc,
        *,
        on_change: Callable[[float], None],
        height: int = 60,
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
        self._value = 0.0
        self._palette: Any = None
        self._dragging = False
        self.bind("<Configure>", lambda _event: self._redraw())
        self.bind("<ButtonPress-1>", self._press)
        self.bind("<B1-Motion>", self._drag)
        self.bind("<ButtonRelease-1>", self._release)
        self.bind("<Left>", lambda _event: self._nudge(-0.01))
        self.bind("<Right>", lambda _event: self._nudge(0.01))

    @property
    def value(self) -> float:
        return self._value

    def set_value(self, value: float) -> None:
        value = wrap_unit(value)
        if abs(value - self._value) <= 1e-8:
            return
        self._value = value
        self._draw_marker()

    def apply_palette(self, palette: Any) -> None:
        self._palette = palette
        self.configure(
            bg=palette.bg_input,
            highlightbackground=palette.border,
            highlightcolor=palette.accent_light,
        )
        self._redraw()

    def _redraw(self) -> None:
        self.delete("all")
        width = max(2, self.winfo_width())
        height = max(2, self.winfo_height())
        segments = max(48, min(144, width // 5))
        segment_width = width / segments
        for index in range(segments):
            color = _hex(backlight_hue_rgb(index / segments))
            x0 = index * segment_width
            self.create_rectangle(
                x0,
                0,
                x0 + segment_width + 1,
                height,
                fill=color,
                outline=color,
            )
        border = self._palette.border if self._palette else "#43413d"
        self.create_rectangle(
            0,
            0,
            width - 1,
            height - 1,
            outline=border,
        )
        self._draw_marker()

    def _draw_marker(self) -> None:
        self.delete("marker")
        width = max(2, self.winfo_width())
        height = max(2, self.winfo_height())
        x = max(6.0, min(width - 6.0, self._value * width))
        accent = self._palette.accent_light if self._palette else "#d4b88c"
        self.create_line(
            x,
            1,
            x,
            height - 1,
            fill="#111111",
            width=6,
            tags=("marker",),
        )
        self.create_line(
            x,
            1,
            x,
            height - 1,
            fill=accent,
            width=2,
            tags=("marker",),
        )

    def _apply_pointer(self, event: tk.Event) -> None:
        width = max(1, self.winfo_width())
        self._value = clamp_unit(event.x / width)
        self._draw_marker()
        self._on_change(self._value)

    def _press(self, event: tk.Event) -> str:
        self.focus_set()
        self._dragging = True
        self._apply_pointer(event)
        return "break"

    def _drag(self, event: tk.Event) -> str:
        if self._dragging:
            self._apply_pointer(event)
        return "break"

    def _release(self, _event: tk.Event) -> str:
        self._dragging = False
        return "break"

    def _nudge(self, delta: float) -> str:
        self._value = wrap_unit(self._value + delta)
        self._draw_marker()
        self._on_change(self._value)
        return "break"


class LightDirectionSphere(tk.Canvas):
    """Draggable overview for ToneLoom's cyclic vertical/horizontal radials."""

    def __init__(
        self,
        parent: tk.Misc,
        *,
        on_change: Callable[[float, float], None],
        size: int = 226,
    ) -> None:
        style = ttk.Style(parent)
        background = style.lookup("TFrame", "background")
        super().__init__(
            parent,
            width=size,
            height=size,
            highlightthickness=1,
            borderwidth=0,
            bg=background or self.cget("background"),
            takefocus=True,
        )
        self._on_change = on_change
        self._vertical = 0.0
        self._horizontal = 0.5
        self._vertical_enabled = True
        self._horizontal_enabled = True
        self._palette: Any = None
        self._last_drag: tuple[int, int] | None = None
        self.bind("<Configure>", lambda _event: self._redraw())
        self.bind("<ButtonPress-1>", self._press)
        self.bind("<B1-Motion>", self._drag)
        self.bind("<ButtonRelease-1>", self._release)
        self.bind("<Left>", lambda _event: self._nudge(0.0, -0.01))
        self.bind("<Right>", lambda _event: self._nudge(0.0, 0.01))
        self.bind("<Up>", lambda _event: self._nudge(-0.01, 0.0))
        self.bind("<Down>", lambda _event: self._nudge(0.01, 0.0))

    def set_direction(
        self,
        vertical: float,
        horizontal: float,
        *,
        vertical_enabled: bool = True,
        horizontal_enabled: bool = True,
    ) -> None:
        self._vertical = wrap_unit(vertical)
        self._horizontal = wrap_unit(horizontal)
        self._vertical_enabled = vertical_enabled
        self._horizontal_enabled = horizontal_enabled
        self._redraw()

    def apply_palette(self, palette: Any) -> None:
        self._palette = palette
        self.configure(
            bg=palette.bg_input,
            highlightbackground=palette.border,
            highlightcolor=palette.accent_light,
        )
        self._redraw()

    def _geometry(self) -> tuple[float, float, float]:
        width, height = max(2, self.winfo_width()), max(2, self.winfo_height())
        return width / 2.0, height / 2.0, max(20.0, min(width, height) * 0.36)

    def _project(
        self,
        vertical: float,
        horizontal: float,
    ) -> tuple[float, float, float]:
        cx, cy, radius = self._geometry()
        x, y, z = direction_vector(vertical, horizontal)
        perspective = 1.0 + 0.14 * z
        return (
            cx + x * radius * perspective,
            cy - y * radius * perspective,
            z,
        )

    def _redraw(self) -> None:
        self.delete("all")
        cx, cy, radius = self._geometry()
        palette = self._palette
        border = palette.border if palette else "#43413d"
        accent = palette.accent_light if palette else "#d4b88c"
        muted = palette.fg_secondary if palette else "#a6a198"
        self.create_oval(
            cx - radius,
            cy - radius,
            cx + radius,
            cy + radius,
            outline=border,
            width=2,
        )
        for horizontal in (0.25, 0.5, 0.75):
            points: list[float] = []
            for index in range(49):
                x, y, _z = self._project(index / 48.0, horizontal)
                points.extend((x, y))
            self.create_line(*points, fill=border, smooth=True)
        marker_x, marker_y, depth = self._project(
            self._vertical,
            self._horizontal,
        )
        self.create_line(cx, cy, marker_x, marker_y, fill=accent, width=2)
        fill = accent if depth >= -0.05 else (palette.bg_input if palette else "#222220")
        self.create_oval(
            marker_x - 8,
            marker_y - 8,
            marker_x + 8,
            marker_y + 8,
            fill=fill,
            outline=accent,
            width=3 if depth < -0.05 else 2,
        )
        self.create_oval(
            cx - 4,
            cy - 4,
            cx + 4,
            cy + 4,
            fill=muted,
            outline="",
        )

    def _press(self, event: tk.Event) -> str:
        self.focus_set()
        self._last_drag = (event.x, event.y)
        return "break"

    def _drag(self, event: tk.Event) -> str:
        if self._last_drag is None:
            return "break"
        previous_x, previous_y = self._last_drag
        self._last_drag = (event.x, event.y)
        _cx, _cy, radius = self._geometry()
        delta_h = (event.x - previous_x) / (math.tau * radius)
        delta_v = (event.y - previous_y) / (math.tau * radius)
        if self._horizontal_enabled:
            self._horizontal = wrap_unit(self._horizontal + delta_h)
        if self._vertical_enabled:
            self._vertical = wrap_unit(self._vertical + delta_v)
        self._redraw()
        self._on_change(self._vertical, self._horizontal)
        return "break"

    def _release(self, _event: tk.Event) -> str:
        self._last_drag = None
        return "break"

    def _nudge(self, delta_v: float, delta_h: float) -> str:
        if self._vertical_enabled:
            self._vertical = wrap_unit(self._vertical + delta_v)
        if self._horizontal_enabled:
            self._horizontal = wrap_unit(self._horizontal + delta_h)
        self._redraw()
        self._on_change(self._vertical, self._horizontal)
        return "break"
