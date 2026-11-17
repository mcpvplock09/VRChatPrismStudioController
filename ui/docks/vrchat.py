from __future__ import annotations

import tkinter as tk
from tkinter import ttk


class VrchatDockMixin:
    def _build_vrchat_dock(
        self,
        parent: tk.Misc | None = None,
    ) -> ttk.LabelFrame:
        host = parent if parent is not None else self.dock_inner
        frame = self._labelframe(host, "vrchat.dock")
        if parent is None:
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
        return frame
