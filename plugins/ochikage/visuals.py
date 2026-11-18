from __future__ import annotations

import colorsys
import math
import tkinter as tk
from tkinter import ttk
from typing import Any, Callable


def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, float(value)))


def hsv_to_rgb(
    hue: float,
    saturation: float,
    value: float,
) -> tuple[float, float, float]:
    return colorsys.hsv_to_rgb(
        float(hue) % 1.0,
        clamp(saturation, 0.0, 1.0),
        clamp(value, 0.0, 1.0),
    )


def rgb_to_hsv(
    red: float,
    green: float,
    blue: float,
) -> tuple[float, float, float]:
    return colorsys.rgb_to_hsv(
        clamp(red, 0.0, 1.0),
        clamp(green, 0.0, 1.0),
        clamp(blue, 0.0, 1.0),
    )


def rgb_to_hex(red: float, green: float, blue: float) -> str:
    channels = (
        int(round(clamp(red, 0.0, 1.0) * 255.0)),
        int(round(clamp(green, 0.0, 1.0) * 255.0)),
        int(round(clamp(blue, 0.0, 1.0) * 255.0)),
    )
    return "#{:02x}{:02x}{:02x}".format(*channels)


class DirectionDome(tk.Canvas):
    def __init__(
        self,
        parent: tk.Misc,
        *,
        on_change: Callable[[float, float], None],
        translate: Callable[..., str],
        height: int = 188,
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
        self._azimuth = 0.0
        self._elevation = 0.0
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

    def set_direction(self, azimuth: float, elevation: float) -> None:
        azimuth = clamp(azimuth, -180.0, 180.0)
        elevation = clamp(elevation, -90.0, 90.0)
        if (
            abs(self._azimuth - azimuth) <= 1e-6
            and abs(self._elevation - elevation) <= 1e-6
        ):
            return
        self._azimuth = azimuth
        self._elevation = elevation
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

    def _apply_pointer(self, event: tk.Event) -> None:
        if not self._enabled:
            return
        width = max(1.0, float(self.winfo_width()))
        height = max(1.0, float(self.winfo_height()))
        self._azimuth = clamp(event.x / width * 360.0 - 180.0, -180.0, 180.0)
        horizon = height * 0.65
        radius = min(width * 0.42, max(24.0, horizon - 30.0))
        sine = clamp((horizon - float(event.y)) / radius, -1.0, 1.0)
        self._elevation = clamp(
            math.degrees(math.asin(sine)),
            -90.0,
            90.0,
        )
        self._update_marker()
        self._on_change(self._azimuth, self._elevation)

    def _redraw(self) -> None:
        self.delete("all")
        self._marker_line_id = None
        self._marker_halo_id = None
        self._marker_core_id = None
        width = max(2, self.winfo_width())
        height = max(2, self.winfo_height())
        palette = self._palette
        background = (
            palette.bg_input if palette is not None else self.cget("background")
        )
        border = palette.border if palette is not None else "#4b5160"
        text_color = (
            palette.fg_secondary if palette is not None else "#9da3b4"
        )
        dome_fill = (
            palette.bg_dock_header if palette is not None else "#232731"
        )
        accent = palette.accent_light if palette is not None else "#ffd36b"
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
        if not self._enabled:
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
                text=self._tr("bridge.required"),
                fill=text_color,
            )
        else:
            self._draw_marker()

    def _draw_marker(self) -> None:
        self._marker_line_id = None
        self._marker_halo_id = None
        self._marker_core_id = None
        self._update_marker()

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
            * math.cos(math.radians(self._elevation))
            * math.sin(math.radians(self._azimuth))
        )
        marker_y = horizon - radius * math.sin(
            math.radians(self._elevation)
        )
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


class HSVField(tk.Canvas):
    def __init__(
        self,
        parent: tk.Misc,
        *,
        on_change: Callable[[float, float, float], None],
        height: int = 126,
    ) -> None:
        style = ttk.Style(parent)
        background = style.lookup("TFrame", "background")
        super().__init__(
            parent,
            height=height,
            highlightthickness=1,
            borderwidth=0,
            bg=background or self.cget("background"),
        )
        self._on_change = on_change
        self._hue = 0.0
        self._saturation = 1.0
        self._value = 1.0
        self._enabled = True
        self._palette: Any = None
        self._dragging = False
        self._ready = False
        self._marker_outer_id: int | None = None
        self._marker_inner_id: int | None = None
        self.bind("<Configure>", lambda _event: self._draw())
        self.bind("<ButtonPress-1>", self._on_press)
        self.bind("<B1-Motion>", self._on_drag)
        self.bind("<ButtonRelease-1>", self._on_release)

    def set_hsv(self, hue: float, saturation: float, value: float) -> None:
        hue = float(hue) % 1.0
        saturation = clamp(saturation, 0.0, 1.0)
        value = clamp(value, 0.0, 1.0)
        saturation_changed = abs(self._saturation - saturation) > 1e-6
        if (
            abs(self._hue - hue) <= 1e-6
            and not saturation_changed
            and abs(self._value - value) <= 1e-6
        ):
            return
        self._hue = hue
        self._saturation = saturation
        self._value = value
        if saturation_changed:
            self._draw()
            return
        self._draw_marker()

    def set_enabled(self, enabled: bool) -> None:
        enabled = bool(enabled)
        if self._enabled == enabled:
            return
        self._enabled = enabled
        self._draw()

    def apply_palette(self, palette: Any) -> None:
        self._palette = palette
        self.configure(
            bg=palette.bg_input,
            highlightbackground=palette.border,
        )
        self._draw()

    def _on_press(self, event: tk.Event) -> str:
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

    def _apply_pointer(self, event: tk.Event) -> None:
        if not self._enabled:
            return
        self._hue = clamp(
            float(event.x) / max(1, self.winfo_width()),
            0.0,
            1.0,
        )
        self._value = 1.0 - clamp(
            float(event.y) / max(1, self.winfo_height()),
            0.0,
            1.0,
        )
        self._draw_marker()
        self._on_change(self._hue, self._saturation, self._value)

    def _draw(self) -> None:
        self.delete("all")
        self._ready = False
        self._marker_outer_id = None
        self._marker_inner_id = None
        width = max(2, self.winfo_width())
        height = max(2, self.winfo_height())
        palette = self._palette
        border = palette.border if palette is not None else "#4b5160"
        columns = max(30, min(90, width // 5))
        rows = max(18, min(60, height // 4))
        cell_width = width / columns
        cell_height = height / rows
        for row in range(rows):
            value = 1.0 - row / max(1, rows - 1)
            for column in range(columns):
                hue = column / max(1, columns - 1)
                red, green, blue = hsv_to_rgb(
                    hue,
                    self._saturation,
                    value,
                )
                color = rgb_to_hex(red, green, blue)
                self.create_rectangle(
                    column * cell_width,
                    row * cell_height,
                    (column + 1) * cell_width + 1,
                    (row + 1) * cell_height + 1,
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
        self._ready = True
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

    def _draw_marker(self) -> None:
        if not self._ready:
            return
        width = max(2, self.winfo_width())
        height = max(2, self.winfo_height())
        x = self._hue * width
        y = (1.0 - self._value) * height
        if self._marker_outer_id is None:
            self._marker_outer_id = self.create_oval(
                x - 7,
                y - 7,
                x + 7,
                y + 7,
                outline="#111111",
                width=4,
            )
            self._marker_inner_id = self.create_oval(
                x - 6,
                y - 6,
                x + 6,
                y + 6,
                outline="#ffffff",
                width=2,
            )
            return
        self.coords(
            self._marker_outer_id,
            x - 7,
            y - 7,
            x + 7,
            y + 7,
        )
        self.coords(
            self._marker_inner_id,
            x - 6,
            y - 6,
            x + 6,
            y + 6,
        )
