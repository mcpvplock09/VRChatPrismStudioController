from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from core.preview.types import GuideLineType


class PreviewDockMixin:
    def _build_preview_dock(self) -> None:
        frame = self._labelframe(self.dock_inner, "preview.dock")
        self._append_dock(frame)
        frame.columnconfigure(1, weight=1)
        self._label(frame, "preview.spout_source").grid(
            row=0, column=0, sticky="w", padx=4, pady=2
        )
        self.spout_sender_var = tk.StringVar(value=self.config.preview.spout_sender_name)
        self.spout_sender_combo = ttk.Combobox(
            frame,
            textvariable=self.spout_sender_var,
            values=["VRCSender1", "VRCSender2", "Auto", "VRChat", "VL2_Spout"],
        )
        self.spout_sender_combo.grid(
            row=0, column=1, sticky="ew", padx=2, pady=2
        )
        self._button(frame, "preview.scan_reconnect", self._refresh_spout).grid(
            row=0, column=2, padx=2, pady=2
        )
        self._label(frame, "preview.guide_label").grid(
            row=1, column=0, sticky="w", padx=4, pady=2
        )
        initial_guide = next(
            (
                value
                for value in GuideLineType
                if value.value == self.config.preview.guide_type
            ),
            GuideLineType.RULE_OF_THIRDS,
        )
        self.guide_var = tk.StringVar(value=self.tr(initial_guide.translation_key))
        self.guide_combo = ttk.Combobox(
            frame,
            textvariable=self.guide_var,
            values=[self.tr(value.translation_key) for value in GuideLineType],
            state="readonly",
        )
        self.guide_combo.grid(
            row=1, column=1, columnspan=2, sticky="ew", padx=2, pady=2
        )
        self.guide_combo.bind("<<ComboboxSelected>>", lambda _event: self._schedule_save())

        self.dual_view_var = tk.BooleanVar(value=self.config.preview.dual_view)
        self.histogram_var = tk.BooleanVar(value=self.config.preview.show_histogram)
        self.crosshair_var = tk.BooleanVar(value=self.config.preview.show_crosshair)
        self.safe_area_var = tk.BooleanVar(value=self.config.preview.show_safe_area)
        self.osd_var = tk.BooleanVar(value=self.config.preview.show_hud_info)
        checks = ttk.Frame(frame)
        checks.grid(row=2, column=0, columnspan=3, sticky="ew", padx=2, pady=2)
        self._checkbutton(
            checks, "preview.dual_view", self.dual_view_var, self._schedule_save
        ).grid(row=0, column=0, sticky="w")
        self._checkbutton(
            checks, "preview.histogram", self.histogram_var, self._schedule_save
        ).grid(row=0, column=1, sticky="w")
        self._checkbutton(
            checks, "preview.crosshair", self.crosshair_var, self._schedule_save
        ).grid(row=0, column=2, sticky="w")
        self._checkbutton(
            checks, "preview.safe_area", self.safe_area_var, self._schedule_save
        ).grid(row=1, column=0, sticky="w")
        self._checkbutton(
            checks, "preview.osd", self.osd_var, self._schedule_save
        ).grid(row=1, column=1, sticky="w")
        self._button(checks, "preview.clear_focus", self._clear_focus).grid(
            row=1, column=2, sticky="e"
        )
        self._button(
            frame,
            "preview.enable_stream",
            lambda: self.camera.enable_vrchat_spout_stream(True),
            style="Accent.TButton",
        ).grid(row=3, column=0, columnspan=3, sticky="ew", padx=2, pady=(4, 2))
        ttk.Label(
            frame,
            textvariable=self.preview_status_var,
            style="Secondary.TLabel",
        ).grid(row=4, column=0, columnspan=3, sticky="w", padx=4, pady=2)
