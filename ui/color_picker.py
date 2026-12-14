from __future__ import annotations

import colorsys
import tkinter as tk
from tkinter import ttk
from typing import Any, Callable


def clamp(value: float, low: float = 0.0, high: float = 1.0) -> float:
    return max(low, min(high, float(value)))


def hsv_to_rgb(
    hue: float,
    saturation: float,
    value: float,
) -> tuple[float, float, float]:
    return colorsys.hsv_to_rgb(
        float(hue) % 1.0,
        clamp(saturation),
        clamp(value),
    )


def rgb_to_hsv(
    red: float,
    green: float,
    blue: float,
) -> tuple[float, float, float]:
    return colorsys.rgb_to_hsv(
        clamp(red),
        clamp(green),
        clamp(blue),
    )


def rgb_to_hex(red: float, green: float, blue: float) -> str:
    channels = (
        int(round(clamp(red) * 255.0)),
        int(round(clamp(green) * 255.0)),
        int(round(clamp(blue) * 255.0)),
    )
    return "#{:02x}{:02x}{:02x}".format(*channels)


class HSVColorPicker(tk.Canvas):
    """Hue/value field with an independently controlled saturation."""

    def __init__(
        self,
        parent: tk.Misc,
        *,
        on_change: Callable[[float, float, float], None],
        height: int = 118,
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

    @property
    def hsv(self) -> tuple[float, float, float]:
        return self._hue, self._saturation, self._value

    def set_hsv(
        self,
        hue: float,
        saturation: float,
        value: float,
    ) -> None:
        hue = float(hue) % 1.0
        saturation = clamp(saturation)
        value = clamp(value)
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
        else:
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
            highlightcolor=palette.accent_light,
        )
        self._draw()

    def _on_press(self, event: tk.Event) -> str:
        self.focus_set()
        if self._enabled:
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
        if not self._enabled:
            return
        width = max(1, self.winfo_width())
        height = max(1, self.winfo_height())
        self._hue = clamp(float(event.x) / width)
        self._value = 1.0 - clamp(float(event.y) / height)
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
        columns = max(28, min(72, width // 5))
        rows = max(14, min(42, height // 5))
        cell_width = width / columns
        cell_height = height / rows
        for row in range(rows):
            value = 1.0 - row / max(1, rows - 1)
            for column in range(columns):
                hue = column / max(1, columns - 1)
                color = rgb_to_hex(
                    *hsv_to_rgb(hue, self._saturation, value)
                )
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
        self._ready = True
        self._draw_marker()
        if not self._enabled:
            background = (
                palette.bg_dock
                if palette is not None
                else "#272a33"
            )
            self.create_rectangle(
                0,
                0,
                width,
                height,
                fill=background,
                stipple="gray50",
                outline="",
            )

    def _draw_marker(self) -> None:
        if not self._ready:
            return
        if self._marker_outer_id is not None:
            self.delete(self._marker_outer_id)
        if self._marker_inner_id is not None:
            self.delete(self._marker_inner_id)
        width = max(2, self.winfo_width())
        height = max(2, self.winfo_height())
        radius = 6.0
        x = max(
            radius,
            min(
                width - radius,
                self._hue * width,
            ),
        )
        y = max(
            radius,
            min(
                height - radius,
                (1.0 - self._value) * height,
            ),
        )
        self._marker_outer_id = self.create_oval(
            x - radius - 1,
            y - radius - 1,
            x + radius + 1,
            y + radius + 1,
            outline="#111111",
            width=4,
        )
        self._marker_inner_id = self.create_oval(
            x - radius,
            y - radius,
            x + radius,
            y + radius,
            outline="#ffffff",
            width=2,
        )
