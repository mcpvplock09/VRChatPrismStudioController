from __future__ import annotations

import tkinter as tk
from tkinter import filedialog, ttk

from ai.aesthetic import AI_BUILTIN_MODEL_KEY


class VrchatDockMixin:
    def _build_vrchat_dock(self, parent: tk.Misc | None = None) -> None:
        host = parent if parent is not None else self.dock_inner
        frame = self._labelframe(host, "vrchat.dock")
        frame.pack(fill=tk.BOTH, expand=True, padx=2, pady=2)
        frame.columnconfigure(1, weight=1)
        self._label(frame, "vrchat.world").grid(
            row=0, column=0, sticky="w", padx=4, pady=2
        )
        ttk.Label(
            frame,
            textvariable=self.world_display_var,
            style="Secondary.TLabel",
        ).grid(row=0, column=1, columnspan=2, sticky="w", padx=2, pady=2)

        self._label(frame, "vrchat.photo_dir").grid(
            row=1, column=0, sticky="w", padx=4, pady=2
        )
        self.photo_dir_var = tk.StringVar(value=self.config.paths.photo_dir)
        ttk.Entry(frame, textvariable=self.photo_dir_var).grid(
            row=1, column=1, sticky="ew", padx=2, pady=2
        )
        self._button(frame, "vrchat.browse", self._choose_photo_dir, width=7).grid(
            row=1, column=2, sticky="e", padx=2, pady=2
        )
        self.photo_dir_var.trace_add("write", lambda *_args: self._schedule_save())

        self._label(frame, "metadata.photographer").grid(
            row=2, column=0, sticky="w", padx=4, pady=2
        )
        self.photographer_var = tk.StringVar(value=self.config.metadata.photographer)
        ttk.Entry(frame, textvariable=self.photographer_var).grid(
            row=2, column=1, columnspan=2, sticky="ew", padx=2, pady=2
        )
        self._label(frame, "metadata.copyright").grid(
            row=3, column=0, sticky="w", padx=4, pady=2
        )
        self.copyright_var = tk.StringVar(value=self.config.metadata.copyright)
        ttk.Entry(frame, textvariable=self.copyright_var).grid(
            row=3, column=1, columnspan=2, sticky="ew", padx=2, pady=2
        )
        self._label(frame, "metadata.keywords").grid(
            row=4, column=0, sticky="w", padx=4, pady=2
        )
        self.keywords_var = tk.StringVar(
            value=", ".join(self.config.metadata.keywords)
        )
        ttk.Entry(frame, textvariable=self.keywords_var).grid(
            row=4, column=1, columnspan=2, sticky="ew", padx=2, pady=2
        )
        for variable in (
            self.photographer_var,
            self.copyright_var,
            self.keywords_var,
        ):
            variable.trace_add("write", lambda *_args: self._on_metadata_change())

        actions = ttk.Frame(frame)
        actions.grid(row=5, column=0, columnspan=3, sticky="ew", padx=2, pady=2)
        self._button(actions, "vrchat.capture", self.camera.trigger_vrchat_capture).pack(
            side=tk.LEFT, fill=tk.X, expand=True, padx=2
        )
        self._button(actions, "vrchat.tag_latest", self._tag_latest_photo).pack(
            side=tk.LEFT, fill=tk.X, expand=True, padx=2
        )

        language_row = ttk.Frame(frame)
        language_row.grid(row=6, column=0, columnspan=3, sticky="ew", padx=4, pady=2)
        self._label(language_row, "vrchat.language").pack(side=tk.LEFT)
        self.language_var = tk.StringVar(
            value=self.translator.language_label(self.config.app.language)
        )
        self.language_combo = ttk.Combobox(
            language_row,
            textvariable=self.language_var,
            values=[
                self.translator.language_label(value)
                for value in ("auto", "en", "zh-TW", "zh-CN", "ja")
            ],
            state="readonly",
            width=20,
        )
        self.language_combo.pack(side=tk.LEFT, padx=4)
        self.language_combo.bind("<<ComboboxSelected>>", self._on_language_change)

        # Theme selection is kept compact under the language and metadata controls.
        theme_row = ttk.Frame(frame)
        theme_row.grid(row=7, column=0, columnspan=3, sticky="ew", padx=4, pady=2)
        self._label(theme_row, "theme.label").pack(side=tk.LEFT)
        self.theme_var = tk.StringVar(
            value=self.tr(f"theme.{self.config.app.theme}")
        )
        self.theme_combo = ttk.Combobox(
            theme_row,
            textvariable=self.theme_var,
            values=[self.tr(f"theme.{value}") for value in ("auto", "dark", "light")],
            state="readonly",
            width=16,
        )
        self.theme_combo.pack(side=tk.LEFT, padx=4)
        self.theme_combo.bind("<<ComboboxSelected>>", self._on_theme_change)
        self._button(theme_row, "app.about", self._show_about, width=9).pack(
            side=tk.RIGHT, padx=2
        )

        enable_row = ttk.Frame(frame)
        enable_row.grid(
            row=8,
            column=0,
            columnspan=3,
            sticky="ew",
            padx=4,
            pady=(5, 2),
        )
        self.ai_enabled_var = tk.BooleanVar(value=self.config.ai.enabled)
        self._checkbutton(
            enable_row,
            "ai.enabled",
            self.ai_enabled_var,
            self._on_ai_enabled_changed,
        ).pack(side=tk.LEFT)

        ai_frame = self._labelframe(frame, "ai.timeline")
        ai_frame.grid(row=9, column=0, columnspan=3, sticky="ew", padx=2, pady=(5, 2))
        self.ai_frame = ai_frame
        ai_frame.columnconfigure(1, weight=1)
        self._label(ai_frame, "ai.scan_seconds").grid(
            row=0, column=0, sticky="w", padx=2, pady=1
        )
        self.ai_duration_var = tk.IntVar(
            value=max(1, min(60, int(round(self.config.ai.scan_duration_sec))))
        )
        ttk.Spinbox(
            ai_frame,
            from_=1,
            to=60,
            textvariable=self.ai_duration_var,
            width=5,
            command=self._on_ai_settings_changed,
        ).grid(row=0, column=1, sticky="w", padx=2, pady=1)
        self._label(ai_frame, "ai.seconds_sampling").grid(
            row=0, column=2, sticky="w", padx=2, pady=1
        )
        self._label(ai_frame, "ai.model").grid(
            row=1, column=0, sticky="w", padx=2, pady=1
        )
        self.ai_model_var = tk.StringVar(value=self._model_display(self.config.ai.selected_model))
        self.ai_model_combo = ttk.Combobox(
            ai_frame,
            textvariable=self.ai_model_var,
            values=self._model_choices(),
            state="readonly",
        )
        self.ai_model_combo.grid(
            row=1, column=1, columnspan=2, sticky="ew", padx=2, pady=1
        )
        self.ai_model_combo.bind("<<ComboboxSelected>>", self._on_ai_model_changed)
        self._button(ai_frame, "ai.rescan", self._rescan_models, width=8).grid(
            row=2, column=2, sticky="e", padx=2, pady=1
        )
        self.ai_button_text_var = tk.StringVar(
            value=self.tr(
                "ai.start",
                seconds=max(1, int(round(self.config.ai.scan_duration_sec))),
            )
        )
        self.ai_button = ttk.Button(
            ai_frame,
            textvariable=self.ai_button_text_var,
            style="Accent.TButton",
            command=self._start_ai_framing,
            state="disabled",
        )
        self.ai_button.grid(row=3, column=0, columnspan=3, sticky="ew", padx=3, pady=(4, 2))
        for variable in (self.ai_duration_var, self.ai_threshold_var):
            variable.trace_add("write", lambda *_args: self._schedule_save())
        if not self.config.ai.enabled:
            ai_frame.grid_remove()
