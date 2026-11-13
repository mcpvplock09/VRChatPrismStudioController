from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from core.camera.types import ClientCameraType, FocusMode, VL2Resolution


class CameraDockMixin:
    def _build_camera_dock(self) -> None:
        frame = self._labelframe(self.dock_inner, "dock.camera")
        self._append_dock(frame)
        frame.columnconfigure(1, weight=1)
        frame.columnconfigure(2, minsize=82)

        range_frame = ttk.Frame(frame)
        range_frame.grid(row=0, column=0, columnspan=3, sticky="ew", padx=3, pady=3)
        self._label(range_frame, "dock.focal_range").pack(side=tk.LEFT)
        self.min_focal_var = tk.DoubleVar(value=self.calibration.min_focal_mm)
        self.max_focal_var = tk.DoubleVar(value=self.calibration.max_focal_mm)
        self.min_aperture_var = tk.DoubleVar(value=self.calibration.min_aperture_f)
        self.max_aperture_var = tk.DoubleVar(value=self.calibration.max_aperture_f)
        ttk.Entry(range_frame, textvariable=self.min_focal_var, width=5).pack(
            side=tk.LEFT, padx=(4, 2)
        )
        ttk.Label(range_frame, text="–").pack(side=tk.LEFT)
        ttk.Entry(range_frame, textvariable=self.max_focal_var, width=5).pack(
            side=tk.LEFT, padx=(2, 8)
        )
        self._label(range_frame, "dock.aperture_range").pack(side=tk.LEFT)
        ttk.Entry(range_frame, textvariable=self.min_aperture_var, width=4).pack(
            side=tk.LEFT, padx=(4, 2)
        )
        ttk.Label(range_frame, text="–").pack(side=tk.LEFT)
        ttk.Entry(range_frame, textvariable=self.max_aperture_var, width=4).pack(
            side=tk.LEFT, padx=2
        )
        for variable in (
            self.min_focal_var,
            self.max_focal_var,
            self.min_aperture_var,
            self.max_aperture_var,
        ):
            variable.trace_add("write", lambda *_args: self._schedule_save())

        module_row = ttk.Frame(frame)
        module_row.grid(row=1, column=0, columnspan=3, sticky="ew", padx=3, pady=2)
        self._label(module_row, "dock.module").pack(side=tk.LEFT)
        self.camera_profile_var = tk.StringVar(
            value=self.camera.camera_type.display_name
        )
        self.camera_profile_combo = ttk.Combobox(
            module_row,
            textvariable=self.camera_profile_var,
            values=[
                value.display_name for value in ClientCameraType
            ],
            state="readonly",
            width=15,
        )
        self.camera_profile_combo.pack(side=tk.LEFT, padx=(4, 8))
        self.camera_profile_combo.bind(
            "<<ComboboxSelected>>", self._on_camera_profile_change
        )
        self._label(module_row, "dock.vl2_resolution").pack(side=tk.LEFT)
        self.vl2_resolution_var = tk.StringVar(
            value=self.camera.state.vl2_resolution.display_name
        )
        self.vl2_resolution_combo = ttk.Combobox(
            module_row,
            textvariable=self.vl2_resolution_var,
            values=[value.display_name for value in VL2Resolution],
            state="readonly",
            width=18,
        )
        self.vl2_resolution_combo.pack(side=tk.LEFT, padx=4)
        self.vl2_resolution_combo.bind(
            "<<ComboboxSelected>>", self._on_vl2_resolution_change
        )

        self._label(frame, "dock.focal_wheel").grid(
            row=2, column=0, sticky="w", padx=4, pady=2
        )
        self.zoom_var = tk.DoubleVar(value=self.camera.state.zoom_radial)
        ttk.Scale(
            frame,
            from_=0.0,
            to=1.0,
            variable=self.zoom_var,
            command=self._on_zoom_slider,
        ).grid(row=2, column=1, sticky="ew", padx=4, pady=2)
        self.focal_value_var = tk.StringVar(
            value=f"{self.camera.current_focal_length_mm:.1f} mm"
        )
        ttk.Label(frame, textvariable=self.focal_value_var, width=11, anchor="e").grid(
            row=2, column=2, sticky="e", padx=4
        )

        self._label(frame, "dock.aperture").grid(
            row=3, column=0, sticky="w", padx=4, pady=2
        )
        self.aperture_var = tk.DoubleVar(value=self.camera.current_aperture_slider_pos)
        ttk.Scale(
            frame,
            from_=0.0,
            to=1.0,
            variable=self.aperture_var,
            command=self._on_aperture_slider,
        ).grid(row=3, column=1, sticky="ew", padx=4, pady=2)
        self.aperture_value_var = tk.StringVar(
            value=f"f/{self.camera.current_aperture_f:.2f}"
        )
        ttk.Label(frame, textvariable=self.aperture_value_var, width=11, anchor="e").grid(
            row=3, column=2, sticky="e", padx=4
        )

        self._label(frame, "dock.exposure").grid(
            row=4, column=0, sticky="w", padx=4, pady=2
        )
        self.exposure_var = tk.DoubleVar(value=self.camera.state.exposure_radial)
        ttk.Scale(
            frame,
            from_=0.0,
            to=1.0,
            variable=self.exposure_var,
            command=self._on_exposure_slider,
        ).grid(row=4, column=1, sticky="ew", padx=4, pady=2)
        self.exposure_value_var = tk.StringVar(
            value=f"{self.camera.current_exposure_ev:+.2f} EV"
        )
        ttk.Label(frame, textvariable=self.exposure_value_var, width=11, anchor="e").grid(
            row=4, column=2, sticky="e", padx=4
        )

        self._label(frame, "dock.focus_mode").grid(
            row=5, column=0, sticky="w", padx=4, pady=2
        )
        self.focus_mode_var = tk.StringVar(
            value=self.tr(self.camera.state.focus_mode.translation_key)
        )
        self.focus_mode_combo = ttk.Combobox(
            frame,
            textvariable=self.focus_mode_var,
            values=[self.tr(value.translation_key) for value in FocusMode],
            state="readonly",
            width=16,
        )
        self.focus_mode_combo.grid(
            row=5, column=1, columnspan=2, sticky="ew", padx=4, pady=2
        )
        self.focus_mode_combo.bind("<<ComboboxSelected>>", self._on_focus_mode_change)

        self._label(frame, "dock.focus_slider").grid(
            row=6, column=0, sticky="w", padx=4, pady=2
        )
        self.focus_var = tk.DoubleVar(value=self.camera.state.focus_radial)
        self.focus_scale = ttk.Scale(
            frame,
            from_=0.0,
            to=1.0,
            variable=self.focus_var,
            command=self._on_focus_slider,
        )
        self.focus_scale.grid(row=6, column=1, sticky="ew", padx=4, pady=2)
        self.focus_value_var = tk.StringVar(value=self.tr("camera.af_auto"))
        ttk.Label(frame, textvariable=self.focus_value_var, width=11, anchor="e").grid(
            row=6, column=2, sticky="e", padx=4
        )
        self._refresh_focus_widgets()

        self._label(frame, "dock.sensitivity").grid(
            row=7, column=0, sticky="w", padx=4, pady=2
        )
        self.sensitivity_var = tk.DoubleVar(value=self.camera.current_sensitivity)
        ttk.Scale(
            frame,
            from_=self.camera.hotkey_config.min_sensitivity,
            to=self.camera.hotkey_config.max_sensitivity,
            variable=self.sensitivity_var,
            command=self._on_sensitivity_slider,
        ).grid(row=7, column=1, sticky="ew", padx=4, pady=2)
        self.sensitivity_value_var = tk.StringVar(
            value=f"{self.camera.current_sensitivity:.2f}x"
        )
        ttk.Label(
            frame, textvariable=self.sensitivity_value_var, width=11, anchor="e"
        ).grid(row=7, column=2, sticky="e", padx=4)

        pose_row = ttk.Frame(frame)
        pose_row.grid(row=8, column=0, columnspan=3, sticky="ew", padx=4, pady=(4, 2))
        pose_row.columnconfigure(0, weight=1)
        self.pose_var = tk.StringVar(value=self._format_pose())
        ttk.Label(pose_row, textvariable=self.pose_var, anchor="w").grid(
            row=0, column=0, sticky="ew", padx=(0, 4)
        )
        self._button(pose_row, "dock.reset_pose", self._reset_camera_pose).grid(
            row=0, column=1, sticky="e"
        )
