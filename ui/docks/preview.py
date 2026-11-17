from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from core.camera.types import ClientCameraType
from core.preview.types import GuideLineType


class PreviewDockMixin:
    def _build_preview_dock(
        self,
        parent: tk.Misc | None = None,
    ) -> ttk.LabelFrame:
        host = parent if parent is not None else self.dock_inner
        frame = self._labelframe(host, "preview.dock")
        if parent is None:
            frame.pack(fill=tk.BOTH, expand=True, padx=2, pady=2)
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
        self.guide_combo.bind(
            "<<ComboboxSelected>>",
            lambda _event: self._on_overlay_settings_changed(),
        )

        self.dual_view_var = tk.BooleanVar(value=self.config.preview.dual_view)
        self.histogram_var = tk.BooleanVar(value=self.config.preview.show_histogram)
        self.crosshair_var = tk.BooleanVar(value=self.config.preview.show_crosshair)
        self.safe_area_var = tk.BooleanVar(value=self.config.preview.show_safe_area)
        self.osd_var = tk.BooleanVar(value=self.config.preview.show_hud_info)
        checks = ttk.Frame(frame)
        checks.grid(row=2, column=0, columnspan=3, sticky="ew", padx=2, pady=2)
        self._checkbutton(
            checks,
            "preview.dual_view",
            self.dual_view_var,
            self._on_overlay_settings_changed,
        ).grid(row=0, column=0, sticky="w")
        self._checkbutton(
            checks,
            "preview.histogram",
            self.histogram_var,
            self._on_overlay_settings_changed,
        ).grid(row=0, column=1, sticky="w")
        self._checkbutton(
            checks,
            "preview.crosshair",
            self.crosshair_var,
            self._on_overlay_settings_changed,
        ).grid(row=0, column=2, sticky="w")
        self._checkbutton(
            checks,
            "preview.safe_area",
            self.safe_area_var,
            self._on_overlay_settings_changed,
        ).grid(row=1, column=0, sticky="w")
        self._checkbutton(
            checks,
            "preview.osd",
            self.osd_var,
            self._on_overlay_settings_changed,
        ).grid(row=1, column=1, sticky="w")
        self._button(checks, "preview.clear_focus", self._clear_focus).grid(
            row=1, column=2, sticky="e"
        )

        self.integral_frame = ttk.LabelFrame(
            frame,
            text=self.tr("preview.integral.frame"),
        )
        self._remember_text(self.integral_frame, "preview.integral.frame")
        self.integral_frame.grid(
            row=3,
            column=0,
            columnspan=3,
            sticky="ew",
            padx=2,
            pady=2,
        )
        self.integral_capture_var = tk.BooleanVar(
            value=self.config.preview.integral_capture_enabled
        )
        self.integral_pip_var = tk.BooleanVar(
            value=self.config.preview.integral_pip_visible
        )
        self._checkbutton(
            self.integral_frame,
            "preview.integral.enable",
            self.integral_capture_var,
            self._on_integral_capture_change,
        ).grid(row=0, column=0, columnspan=2, sticky="w", padx=3, pady=2)
        self._checkbutton(
            self.integral_frame,
            "preview.integral.pip",
            self.integral_pip_var,
            self._on_integral_pip_change,
        ).grid(row=0, column=2, sticky="w", padx=3, pady=2)
        self._label(self.integral_frame, "preview.integral.window").grid(
            row=1,
            column=0,
            sticky="w",
            padx=4,
            pady=2,
        )
        self.integral_process_var = tk.StringVar(
            value=self.config.preview.integral_window_process
        )
        process_entry = ttk.Entry(
            self.integral_frame,
            textvariable=self.integral_process_var,
            width=14,
        )
        process_entry.grid(row=1, column=1, sticky="ew", padx=2, pady=2)
        process_entry.bind("<Return>", self._on_integral_process_change)
        process_entry.bind("<FocusOut>", self._on_integral_process_change)
        self._button(
            self.integral_frame,
            "preview.integral.calibrate",
            self._open_integral_calibration,
        ).grid(row=1, column=2, sticky="e", padx=2, pady=2)
        self._button(
            self.integral_frame,
            "preview.integral.swap",
            self._swap_integral_main_source,
        ).grid(row=2, column=0, columnspan=3, sticky="ew", padx=2, pady=2)
        self.integral_viewfinder_status_var = tk.StringVar(
            value=self.tr("preview.integral.viewfinder_offline")
        )
        self.integral_result_status_var = tk.StringVar(
            value=self.tr("preview.integral.result_offline")
        )
        ttk.Label(
            self.integral_frame,
            textvariable=self.integral_viewfinder_status_var,
            style="Secondary.TLabel",
        ).grid(row=3, column=0, columnspan=3, sticky="w", padx=4, pady=1)
        ttk.Label(
            self.integral_frame,
            textvariable=self.integral_result_status_var,
            style="Secondary.TLabel",
        ).grid(row=4, column=0, columnspan=3, sticky="w", padx=4, pady=1)
        self.integral_frame.columnconfigure(1, weight=1)
        self._on_overlay_settings_changed()

        self._button(
            frame,
            "preview.enable_stream",
            self._enable_preview_stream,
            style="Accent.TButton",
        ).grid(row=4, column=0, columnspan=3, sticky="ew", padx=2, pady=(4, 2))
        ttk.Label(
            frame,
            textvariable=self.preview_status_var,
            style="Secondary.TLabel",
        ).grid(row=5, column=0, columnspan=3, sticky="w", padx=4, pady=2)
        self._refresh_integral_controls()
        return frame

    def _refresh_integral_controls(self) -> None:
        if self.camera.camera_type == ClientCameraType.INTEGRAL:
            self.integral_frame.grid()
        else:
            self.integral_frame.grid_remove()

    def _on_overlay_settings_changed(self) -> None:
        self._overlay_snapshot = self._read_overlay_settings()
        self._schedule_save()

    def _enable_preview_stream(self) -> None:
        if self.camera.camera_type == ClientCameraType.INTEGRAL:
            self.camera.configure_integral_stream(True)
        else:
            self.camera.enable_vrchat_spout_stream(True)

    def _on_integral_process_change(
        self,
        _event: tk.Event | None = None,
    ) -> None:
        value = self.integral_process_var.get().strip() or "VRChat.exe"
        self.integral_process_var.set(value)
        if value != self._integral_window_process:
            self._integral_window_process = value
            self._pending_integral_restart = True
            self._schedule_save()
