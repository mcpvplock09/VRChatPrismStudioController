from __future__ import annotations

import tkinter as tk
from tkinter import ttk
from typing import Callable

from PIL import Image, ImageTk

from core.capture.types import DEFAULT_INTEGRAL_CROP, NormalizedCrop
from core.i18n import Translator
from core.math_utils import clamp01


class IntegralCropDialog:
    def __init__(
        self,
        parent: tk.Misc,
        image: Image.Image,
        crop: NormalizedCrop,
        translator: Translator,
        on_save: Callable[[NormalizedCrop], None],
    ) -> None:
        self.translator = translator
        self.on_save = on_save
        self.image = image.convert("RGB")
        self.crop = crop
        self._drag_start: tuple[float, float] | None = None
        self._drag_current: tuple[float, float] | None = None

        self.dialog = tk.Toplevel(parent)
        self.dialog.title(self.tr("preview.integral.calibration_title"))
        self.dialog.transient(parent)
        self.dialog.resizable(False, False)
        self.dialog.protocol("WM_DELETE_WINDOW", self.dialog.destroy)

        max_w, max_h = 900, 560
        scale = min(
            max_w / max(1, self.image.width),
            max_h / max(1, self.image.height),
            1.0,
        )
        self.scale = scale
        display_size = (
            max(1, int(round(self.image.width * scale))),
            max(1, int(round(self.image.height * scale))),
        )
        preview = self.image.resize(display_size, Image.Resampling.LANCZOS)
        self.photo = ImageTk.PhotoImage(preview)
        self.canvas = tk.Canvas(
            self.dialog,
            width=display_size[0],
            height=display_size[1],
            highlightthickness=1,
            highlightbackground="#363a47",
            cursor="crosshair",
        )
        self.canvas.grid(row=0, column=0, columnspan=4, padx=10, pady=(10, 4))
        self.canvas.create_image(0, 0, image=self.photo, anchor="nw")
        ttk.Label(
            self.dialog,
            text=self.tr("preview.integral.calibration_hint"),
            wraplength=max(320, display_size[0]),
            justify=tk.LEFT,
        ).grid(row=1, column=0, columnspan=4, sticky="w", padx=10, pady=4)
        self.crop_var = tk.StringVar()
        ttk.Label(
            self.dialog,
            textvariable=self.crop_var,
        ).grid(row=2, column=0, columnspan=4, sticky="w", padx=10, pady=2)

        ttk.Button(
            self.dialog,
            text=self.tr("preview.integral.calibration_reset"),
            command=self._reset,
        ).grid(row=3, column=0, sticky="w", padx=10, pady=(6, 10))
        ttk.Button(
            self.dialog,
            text=self.tr("preview.integral.calibration_cancel"),
            command=self.dialog.destroy,
        ).grid(row=3, column=2, sticky="e", padx=4, pady=(6, 10))
        ttk.Button(
            self.dialog,
            text=self.tr("preview.integral.calibration_save"),
            command=self._save,
            style="Accent.TButton",
        ).grid(row=3, column=3, sticky="e", padx=(4, 10), pady=(6, 10))
        self.dialog.columnconfigure(1, weight=1)

        self.canvas.bind("<ButtonPress-1>", self._on_press)
        self.canvas.bind("<B1-Motion>", self._on_drag)
        self.canvas.bind("<ButtonRelease-1>", self._on_release)
        self._draw_crop(self.crop)
        self.dialog.grab_set()
        self.dialog.focus_set()

    def tr(self, key: str, **values: object) -> str:
        return self.translator.translate(key, **values)

    def _canvas_rect(self, crop: NormalizedCrop) -> tuple[float, float, float, float]:
        width = self.canvas.winfo_reqwidth()
        height = self.canvas.winfo_reqheight()
        return (
            crop.left * width,
            crop.top * height,
            crop.right * width,
            crop.bottom * height,
        )

    def _draw_crop(self, crop: NormalizedCrop) -> None:
        self.canvas.delete("crop")
        x0, y0, x1, y1 = self._canvas_rect(crop)
        self.canvas.create_rectangle(
            x0,
            y0,
            x1,
            y1,
            outline="#47f278",
            width=3,
            tags="crop",
        )
        self.crop_var.set(
            f"L {crop.left:.3f}  T {crop.top:.3f}  "
            f"R {crop.right:.3f}  B {crop.bottom:.3f}"
        )

    def _point(self, event: tk.Event) -> tuple[float, float]:
        width = max(1, self.canvas.winfo_reqwidth())
        height = max(1, self.canvas.winfo_reqheight())
        return (
            clamp01(float(event.x) / width),
            clamp01(float(event.y) / height),
        )

    def _on_press(self, event: tk.Event) -> None:
        point = self._point(event)
        self._drag_start = point
        self._drag_current = point

    def _on_drag(self, event: tk.Event) -> None:
        if self._drag_start is None:
            return
        self._drag_current = self._point(event)
        self._draw_from_drag()

    def _on_release(self, event: tk.Event) -> None:
        if self._drag_start is None:
            return
        self._drag_current = self._point(event)
        self.crop = self._crop_from_drag()
        self._draw_crop(self.crop)
        self._drag_start = None
        self._drag_current = None

    def _draw_from_drag(self) -> None:
        if self._drag_start is None or self._drag_current is None:
            return
        crop = self._crop_from_drag()
        if crop.right - crop.left < 0.02 or crop.bottom - crop.top < 0.02:
            return
        self._draw_crop(crop)

    def _crop_from_drag(self) -> NormalizedCrop:
        assert self._drag_start is not None
        assert self._drag_current is not None
        left = min(self._drag_start[0], self._drag_current[0])
        top = min(self._drag_start[1], self._drag_current[1])
        right = max(self._drag_start[0], self._drag_current[0])
        bottom = max(self._drag_start[1], self._drag_current[1])
        return NormalizedCrop.from_values((left, top, right, bottom))

    def _reset(self) -> None:
        self.crop = NormalizedCrop.from_values(
            DEFAULT_INTEGRAL_CROP
        )
        self._draw_crop(self.crop)

    def _save(self) -> None:
        self.on_save(self.crop)
        self.dialog.destroy()
