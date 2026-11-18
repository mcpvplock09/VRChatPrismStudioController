from __future__ import annotations

import math
import tkinter as tk
from tkinter import ttk
from typing import Any, Callable


class LLCDirectionDome(tk.Canvas):
    """Two-axis hemisphere preview for LLC light direction."""

    def __init__(
        self,
        parent: tk.Misc,
        *,
        on_change: Callable[[float, float], None],
        translate: Callable[..., str],
        height: int = 150,
    ) -> None:
        style = ttk.Style(parent)
        background = style.lookup("TFrame", "background")
        super().__init__(
            parent,
            height=height,
            highlightthickness=0,
            borderwidth=0,
            bg=background or self.cget("background"),
            takefocus=True,
        )
        self._on_change = on_change
        self._tr = translate
        self._horizontal = 0.0
        self._vertical = 0.0
        self._enabled = True
        self._vertical_enabled = True
        self._palette: Any = None
        self._dragging = False
        self.bind("<Configure>", lambda _event: self._redraw())
        self.bind("<ButtonPress-1>", self._on_press)
        self.bind("<B1-Motion>", self._on_drag)
        self.bind("<ButtonRelease-1>", self._on_release)
        self.bind("<Left>", lambda _event: self._nudge(-5.0, 0.0))
        self.bind("<Right>", lambda _event: self._nudge(5.0, 0.0))
        self.bind("<Up>", lambda _event: self._nudge(0.0, 5.0))
        self.bind("<Down>", lambda _event: self._nudge(0.0, -5.0))

    def set_direction(self, horizontal: float, vertical: float) -> None:
        self._horizontal = max(-180.0, min(180.0, float(horizontal)))
        self._vertical = max(-90.0, min(90.0, float(vertical)))
        self._redraw()

    def set_enabled(self, enabled: bool, vertical_enabled: bool) -> None:
        self._enabled = bool(enabled)
        self._vertical_enabled = bool(vertical_enabled)
        self._redraw()

    def apply_palette(self, palette: Any) -> None:
        self._palette = palette
        self.configure(
            bg=palette.bg_input,
            highlightbackground=palette.border,
            highlightcolor=palette.accent_light,
        )
        self._redraw()

    @staticmethod
    def pointer_to_direction(
        x: float,
        y: float,
        width: float,
        height: float,
        *,
        vertical_enabled: bool = True,
    ) -> tuple[float, float]:
        safe_width = max(1.0, float(width))
        safe_height = max(1.0, float(height))
        fraction = float(x) / safe_width
        fraction = (
            max(0.0, min(1.0, fraction))
            if 0.0 <= x <= safe_width
            else fraction % 1.0
        )
        horizontal = fraction * 360.0 - 180.0
        horizon_y = safe_height * 0.63
        radius = min(
            safe_width * 0.43,
            max(18.0, horizon_y - 14.0),
        )
        if vertical_enabled:
            vertical = math.degrees(
                math.asin(
                    max(
                        -1.0,
                        min(1.0, (horizon_y - float(y)) / radius),
                    )
                )
            )
        else:
            vertical = 0.0
        return (
            max(-180.0, min(180.0, horizontal)),
            max(-90.0, min(90.0, vertical)),
        )

    @staticmethod
    def vertical_to_y(
        vertical: float,
        width: float,
        height: float,
    ) -> float:
        safe_width = max(1.0, float(width))
        safe_height = max(1.0, float(height))
        horizon_y = safe_height * 0.63
        radius = min(
            safe_width * 0.43,
            max(18.0, horizon_y - 14.0),
        )
        return horizon_y - radius * math.sin(
            math.radians(float(vertical))
        )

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

    def _nudge(self, horizontal_delta: float, vertical_delta: float) -> str:
        if not self._enabled:
            return "break"
        self._horizontal = max(
            -180.0,
            min(180.0, self._horizontal + horizontal_delta),
        )
        if self._vertical_enabled:
            self._vertical = max(
                -90.0,
                min(90.0, self._vertical + vertical_delta),
            )
        self._on_change(self._horizontal, self._vertical)
        return "break"

    def _apply_pointer(self, event: tk.Event) -> None:
        previous_vertical = self._vertical
        horizontal, vertical = self.pointer_to_direction(
            event.x,
            event.y,
            self.winfo_width(),
            self.winfo_height(),
            vertical_enabled=self._vertical_enabled,
        )
        self._horizontal = horizontal
        self._vertical = (
            vertical if self._vertical_enabled else previous_vertical
        )
        self._redraw()
        self._on_change(self._horizontal, self._vertical)

    def _redraw(self) -> None:
        self.delete("all")
        width = max(2, self.winfo_width())
        height = max(2, self.winfo_height())
        palette = self._palette
        background = (
            palette.bg_input
            if palette is not None
            else self.cget("background")
        )
        border = palette.border if palette is not None else "#4b5160"
        secondary = (
            palette.fg_secondary if palette is not None else "#9da3b4"
        )
        primary = (
            palette.fg_primary if palette is not None else "#ebedf2"
        )
        accent = (
            palette.accent_light if palette is not None else "#7dd3fc"
        )
        center_x = width / 2.0
        horizon_y = height * 0.63
        radius = min(
            width * 0.43,
            max(18.0, horizon_y - 14.0),
        )
        self.create_arc(
            center_x - radius,
            horizon_y - radius,
            center_x + radius,
            horizon_y + radius,
            start=0,
            extent=180,
            style=tk.PIESLICE,
            fill=(
                palette.bg_dock_header
                if palette is not None
                else "#232731"
            ),
            outline=border,
        )
        for fraction in (0.33, 0.66):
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
            center_x - radius,
            horizon_y,
            center_x + radius,
            horizon_y,
            fill=secondary,
        )
        self.create_line(
            center_x,
            horizon_y,
            center_x,
            horizon_y - radius,
            fill=border,
        )
        diagonal = radius * math.cos(math.radians(45.0))
        for direction in (-1.0, 1.0):
            self.create_line(
                center_x,
                horizon_y,
                center_x + direction * diagonal,
                horizon_y - diagonal,
                fill=border,
            )
        if width >= 260:
            self.create_text(
                center_x,
                max(9.0, horizon_y - radius - 8.0),
                text=self._tr(
                    "plugins.llc_shader_controller.dome.top"
                ),
                fill=secondary,
            )
            self.create_text(
                8.0,
                horizon_y + 12.0,
                text="-180°",
                anchor="w",
                fill=secondary,
            )
            self.create_text(
                width - 8.0,
                horizon_y + 12.0,
                text="+180°",
                anchor="e",
                fill=secondary,
            )

        sun_x = center_x + (
            radius
            * math.cos(math.radians(self._vertical))
            * math.sin(math.radians(self._horizontal))
        )
        sun_y = self.vertical_to_y(self._vertical, width, height)
        marker_radius = max(6.0, min(12.0, height * 0.07))
        margin = marker_radius + 3.0
        sun_x = max(margin, min(width - margin, sun_x))
        sun_y = max(margin, min(height - margin, sun_y))
        self.create_line(
            center_x,
            horizon_y,
            sun_x,
            sun_y,
            fill=accent,
            dash=(3, 4),
        )
        self.create_oval(
            sun_x - marker_radius - 4.0,
            sun_y - marker_radius - 4.0,
            sun_x + marker_radius + 4.0,
            sun_y + marker_radius + 4.0,
            outline=accent,
        )
        self.create_oval(
            sun_x - marker_radius,
            sun_y - marker_radius,
            sun_x + marker_radius,
            sun_y + marker_radius,
            fill=accent,
            outline=primary,
            width=2,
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
                height / 2.0,
                text=self._tr(
                    "plugins.llc_shader_controller.dome.unmapped"
                ),
                fill=primary,
            )
        elif not self._vertical_enabled:
            self.create_text(
                center_x,
                height - 12.0,
                text=self._tr(
                    "plugins.llc_shader_controller.dome.vertical_unavailable"
                ),
                fill=secondary,
            )
