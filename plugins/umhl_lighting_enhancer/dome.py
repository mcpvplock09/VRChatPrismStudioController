from __future__ import annotations

import math
import tkinter as tk
from tkinter import ttk
from typing import Any, Callable


class SunDirectionDome(tk.Canvas):
    """Dome preview that maps drag positions to sun elevation and azimuth."""

    def __init__(
        self,
        parent: tk.Misc,
        *,
        on_change: Callable[[float, float], None],
        translate: Callable[..., str],
        height: int = 260,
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
        self._elevation = -36.0
        self._azimuth = 0.0
        self._enabled = True
        self._palette: Any = None
        self._dragging = False
        self.bind("<Configure>", lambda _event: self._redraw())
        self.bind("<ButtonPress-1>", self._on_press)
        self.bind("<B1-Motion>", self._on_drag)
        self.bind("<ButtonRelease-1>", self._on_release)

    def set_direction(
        self,
        elevation: float,
        azimuth: float,
    ) -> None:
        self._elevation = max(-90.0, min(90.0, float(elevation)))
        self._azimuth = max(-180.0, min(180.0, float(azimuth)))
        self._redraw()

    def set_enabled(self, enabled: bool) -> None:
        self._enabled = bool(enabled)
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
        elevation, azimuth = self.pointer_to_direction(
            event.x,
            event.y,
            self.winfo_width(),
            self.winfo_height(),
        )
        self.set_direction(elevation, azimuth)
        self._on_change(self._elevation, self._azimuth)

    @staticmethod
    def pointer_to_direction(
        x: float,
        y: float,
        width: float,
        height: float,
    ) -> tuple[float, float]:
        width = max(1.0, float(width))
        height = max(1.0, float(height))
        extent = max(1.0, float(width))
        fraction = float(x) / extent
        fraction = (
            max(0.0, min(1.0, fraction))
            if 0.0 <= x <= extent
            else fraction % 1.0
        )
        azimuth = fraction * 360.0 - 180.0
        horizon_y = height * 0.64
        radius = min(
            width * 0.42,
            max(24.0, horizon_y - 22.0 - 10.0),
        )
        elevation = math.degrees(
            math.asin(
                max(
                    -1.0,
                    min(1.0, (horizon_y - float(y)) / radius),
                )
            )
        )
        return (
            max(-90.0, min(90.0, elevation)),
            max(-180.0, min(180.0, azimuth)),
        )

    @staticmethod
    def elevation_to_y(
        elevation: float,
        width: float,
        height: float,
    ) -> float:
        safe_width = max(1.0, float(width))
        safe_height = max(1.0, float(height))
        horizon_y = safe_height * 0.64
        radius = min(
            safe_width * 0.42,
            max(24.0, horizon_y - 22.0 - 10.0),
        )
        return horizon_y - radius * math.sin(
            math.radians(float(elevation))
        )

    def _redraw(self) -> None:
        self.delete("all")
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
        sun_color = "#ffd36b"
        sun_outline = "#ffb300"

        center_x = width / 2.0
        horizon_y = height * 0.64
        top_margin = 22.0
        radius = min(
            width * 0.42,
            max(24.0, horizon_y - top_margin - 10.0),
        )
        self.create_arc(
            center_x - radius,
            horizon_y - radius,
            center_x + radius,
            horizon_y + radius,
            start=0,
            extent=180,
            style=tk.PIESLICE,
            fill=dome_fill,
            outline=border,
        )
        for fraction in (0.34, 0.67):
            inner = radius * fraction
            self.create_arc(
                center_x - inner,
                horizon_y - inner,
                center_x + inner,
                horizon_y + inner,
                start=0,
                extent=180,
                style=tk.ARC,
                outline=border,
            )
        self.create_line(
            center_x,
            horizon_y,
            center_x,
            horizon_y - radius,
            fill=border,
        )
        diagonal = radius * math.cos(math.radians(45))
        for direction in (-1.0, 1.0):
            self.create_line(
                center_x,
                horizon_y,
                center_x + direction * diagonal,
                horizon_y - diagonal,
                fill=border,
            )
        self.create_line(
            center_x - radius,
            horizon_y,
            center_x + radius,
            horizon_y,
            fill=text_color,
        )
        if height >= 100 and width >= 260:
            self.create_text(
                center_x,
                max(10.0, horizon_y - radius - 12.0),
                text=self._tr(
                    "plugins.umhl_lighting_enhancer.dome.zenith"
                ),
                fill=text_color,
            )
            self.create_text(
                center_x,
                horizon_y + 14.0,
                text=self._tr(
                    "plugins.umhl_lighting_enhancer.dome.horizon"
                ),
                fill=text_color,
            )
            self.create_text(
                center_x - radius - 6.0,
                horizon_y + 14.0,
                text="-180°",
                fill=text_color,
                anchor="e",
            )
            self.create_text(
                center_x + radius + 6.0,
                horizon_y + 14.0,
                text="+180°",
                fill=text_color,
                anchor="w",
            )
            self.create_text(
                center_x,
                height - 12.0,
                text=self._tr(
                    "plugins.umhl_lighting_enhancer.dome.below"
                ),
                fill=text_color,
            )

        elevation_rad = math.radians(self._elevation)
        azimuth_rad = math.radians(self._azimuth)
        sun_x = center_x + (
            radius * math.cos(elevation_rad) * math.sin(azimuth_rad)
        )
        sun_y = self.elevation_to_y(self._elevation, width, height)
        sun_radius = max(6.0, min(13.0, height * 0.09))
        margin = sun_radius + 4.0
        sun_x = max(margin, min(width - margin, sun_x))
        sun_y = max(margin, min(height - margin, sun_y))
        self.create_line(
            center_x,
            horizon_y,
            sun_x,
            sun_y,
            fill=sun_color,
            dash=(4, 4),
        )
        self.create_oval(
            sun_x - sun_radius,
            sun_y - sun_radius,
            sun_x + sun_radius,
            sun_y + sun_radius,
            fill=sun_color,
            outline=sun_outline,
            width=2,
        )
        self.create_oval(
            sun_x - sun_radius - 6.0,
            sun_y - sun_radius - 6.0,
            sun_x + sun_radius + 6.0,
            sun_y + sun_radius + 6.0,
            outline=sun_color,
        )

        if not self._enabled:
            compact_overlay = height < 160 or width < 260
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
                12.0 if compact_overlay else max(24.0, height * 0.22),
                text=self._tr(
                    "plugins.umhl_lighting_enhancer.dome.disabled"
                ),
                fill=palette.fg_primary if palette is not None else "#ebedf2",
                font=("Segoe UI", 8 if compact_overlay else 10),
            )
