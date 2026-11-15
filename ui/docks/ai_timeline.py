from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from ui.widgets import PositionScale


class AiTimelineDockMixin:
    def _build_timeline(self, parent: ttk.Frame) -> None:
        parent.columnconfigure(0, weight=1)
        parent.rowconfigure(0, weight=1)
        shell = self._labelframe(parent, "ai.timeline")
        shell.grid(row=0, column=0, sticky="nsew", padx=(3, 2), pady=2)
        shell.columnconfigure(0, weight=1)
        shell.rowconfigure(2, weight=1)

        header = ttk.Frame(shell)
        header.grid(row=0, column=0, sticky="ew", padx=5, pady=(4, 2))
        header.columnconfigure(0, weight=1)
        self._label(header, "ai.sampling").grid(row=0, column=0, sticky="w")
        self._button(header, "ai.clear", self._clear_timeline, width=7).grid(
            row=0, column=1, sticky="e"
        )

        controls = ttk.Frame(shell)
        controls.grid(row=1, column=0, sticky="ew", padx=5, pady=2)
        controls.columnconfigure(1, weight=1)
        self.ai_record_var = tk.BooleanVar(value=self.config.ai.record_timeline)
        record = self._checkbutton(
            controls,
            "ai.record_each",
            self.ai_record_var,
            self._on_timeline_settings,
        )
        record.grid(row=0, column=0, columnspan=2, sticky="w")
        self._label(controls, "ai.threshold_label").grid(
            row=1, column=0, sticky="w", pady=(5, 0)
        )
        self.ai_threshold_var = tk.DoubleVar(value=self.config.ai.score_threshold)
        PositionScale(
            controls,
            from_=1.0,
            to=10.0,
            variable=self.ai_threshold_var,
            command=lambda _value: self._on_timeline_settings(),
        ).grid(row=1, column=1, sticky="ew", padx=4, pady=(5, 0))
        self.ai_threshold_label = tk.StringVar(
            value=self.tr("ai.threshold", score=self.ai_threshold_var.get())
        )
        ttk.Label(controls, textvariable=self.ai_threshold_label).grid(
            row=2, column=0, columnspan=2, sticky="w"
        )
        self.ai_timeline_meta_var = tk.StringVar(value=self.tr("ai.not_started"))
        ttk.Label(
            controls,
            textvariable=self.ai_timeline_meta_var,
            style="Secondary.TLabel",
        ).grid(row=3, column=0, columnspan=2, sticky="w", pady=(4, 0))

        self.timeline_canvas = tk.Canvas(shell, highlightthickness=0, height=160)
        timeline_scroll = ttk.Scrollbar(
            shell, orient=tk.VERTICAL, command=self.timeline_canvas.yview
        )
        self.timeline_canvas.configure(yscrollcommand=timeline_scroll.set)
        self.timeline_canvas.grid(row=2, column=0, sticky="nsew", padx=(5, 0), pady=4)
        timeline_scroll.grid(row=2, column=1, sticky="ns", padx=(0, 3), pady=4)
        self.timeline_canvas.bind("<Configure>", lambda _event: self._draw_timeline())
        self._draw_timeline()
