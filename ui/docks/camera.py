from __future__ import annotations

import tkinter as tk
from tkinter import ttk
from typing import Any, Dict, Optional

from core.camera.adapters.base import (
    CameraSettingSpec,
    CameraSettingsSchema,
    SettingKind,
)
from core.camera.controller import CameraController
from core.camera.types import ClientCameraType
from ui.widgets import PositionScale


class CameraAdapterSettingsBuilder:
    """Render adapter-declared controls without any brand-specific UI logic."""

    def __init__(
        self,
        app: Any,
        parent: ttk.LabelFrame,
    ) -> None:
        self.app = app
        self.camera: CameraController = app.camera
        self.parent = parent
        self._field_frames: Dict[str, ttk.Frame] = {}
        self._select_vars: Dict[str, tk.StringVar] = {}
        self._slider_vars: Dict[str, tk.DoubleVar] = {}
        self._value_vars: Dict[str, tk.StringVar] = {}
        self._checkbox_vars: Dict[str, tk.BooleanVar] = {}
        self._options: Dict[str, Dict[str, Any]] = {}
        self._input_widgets: Dict[str, ttk.Widget] = {}
        self._locked_keys: set[str] = set()
        self._visible_keys: set[str] = set()
        self.refresh()

    def refresh(self) -> None:
        for child in self.parent.winfo_children():
            child.destroy()
        self._field_frames.clear()
        self._select_vars.clear()
        self._slider_vars.clear()
        self._value_vars.clear()
        self._checkbox_vars.clear()
        self._options.clear()
        self._input_widgets.clear()
        self._visible_keys.clear()

        schema = self.camera.current_adapter_schema()
        self.parent.configure(text=self.app.tr(schema.title_key))
        self.parent.columnconfigure(1, weight=1)
        if not schema.fields:
            ttk.Label(
                self.parent,
                text=self.app.tr("camera.adapter.unsupported"),
                style="Secondary.TLabel",
                wraplength=280,
                justify=tk.LEFT,
            ).grid(row=0, column=0, columnspan=3, sticky="w", padx=5, pady=5)
            return

        for row, field in enumerate(schema.fields):
            frame = ttk.Frame(self.parent)
            self._field_frames[field.key] = frame
            frame.columnconfigure(1, weight=1)
            ttk.Label(frame, text=self.app.tr(field.label_key)).grid(
                row=0,
                column=0,
                sticky="w",
                padx=(4, 2),
                pady=1,
            )
            if field.kind == SettingKind.SELECT:
                self._build_select(frame, field)
            elif field.kind == SettingKind.SLIDER:
                self._build_slider(frame, field)
            elif field.kind == SettingKind.TOGGLE:
                self._build_toggle(frame, field)
            frame.grid(row=row, column=0, columnspan=3, sticky="ew")
        self._refresh_visibility()
        self.sync_from_controller()
        self._apply_lock_states()

    def set_locked_keys(self, keys: set[str]) -> None:
        self._locked_keys = set(keys)
        self._apply_lock_states()

    def _apply_lock_states(self) -> None:
        for key, widget in self._input_widgets.items():
            if not widget.winfo_exists():
                continue
            try:
                if key in self._locked_keys:
                    widget.configure(state="disabled")
                elif isinstance(widget, ttk.Combobox):
                    widget.configure(state="readonly")
                else:
                    widget.configure(state="normal")
            except (tk.TclError, TypeError):
                pass

    def _build_select(
        self,
        frame: ttk.Frame,
        field: CameraSettingSpec,
    ) -> None:
        labels = [self.app.tr(option.label_key) for option in field.options]
        mapping = {
            self.app.tr(option.label_key): option.value
            for option in field.options
        }
        self._options[field.key] = mapping
        variable = tk.StringVar()
        combo = ttk.Combobox(
            frame,
            textvariable=variable,
            values=labels,
            state="readonly",
            width=17,
        )
        self._input_widgets[field.key] = combo
        combo.grid(row=0, column=1, columnspan=2, sticky="ew", padx=2, pady=1)
        self._select_vars[field.key] = variable
        combo.bind(
            "<<ComboboxSelected>>",
            lambda _event, spec=field, var=variable: self._on_select(spec, var),
        )

    def _build_slider(
        self,
        frame: ttk.Frame,
        field: CameraSettingSpec,
    ) -> None:
        variable = tk.DoubleVar(value=float(field.default))
        scale = PositionScale(
            frame,
            from_=float(field.minimum if field.minimum is not None else 0.0),
            to=float(field.maximum if field.maximum is not None else 1.0),
            variable=variable,
            command=lambda value, spec=field: self._on_slider(spec, value),
        )
        scale.grid(row=0, column=1, sticky="ew", padx=2, pady=1)
        self._input_widgets[field.key] = scale
        value_var = tk.StringVar()
        ttk.Label(
            frame,
            textvariable=value_var,
            width=11,
            anchor="e",
        ).grid(row=0, column=2, sticky="e", padx=(2, 4))
        self._slider_vars[field.key] = variable
        self._value_vars[field.key] = value_var

    def _build_toggle(
        self,
        frame: ttk.Frame,
        field: CameraSettingSpec,
    ) -> None:
        variable = tk.BooleanVar(value=bool(field.default))
        check = ttk.Checkbutton(
            frame,
            variable=variable,
            command=lambda spec=field, var=variable: self._on_toggle(
                spec,
                var,
            ),
        )
        self._input_widgets[field.key] = check
        check.grid(row=0, column=1, sticky="w", padx=2, pady=1)
        self._checkbox_vars[field.key] = variable

    def _on_select(
        self,
        field: CameraSettingSpec,
        variable: tk.StringVar,
    ) -> None:
        if field.key in self._locked_keys:
            return
        value = self._options.get(field.key, {}).get(variable.get())
        if value is not None and self.camera.set_adapter_setting(
            field.key,
            value,
            send_now=False,
        ):
            self.camera.queue_property_send()
            self.app._schedule_save()
            self._refresh_visibility()
            self.sync_from_controller()

    def _on_slider(self, field: CameraSettingSpec, value: str) -> None:
        if field.key in self._locked_keys:
            return
        if self.camera.set_adapter_setting(
            field.key,
            float(value),
            send_now=False,
        ):
            self.camera.queue_property_send()
            self.app._schedule_save()
            self._refresh_visibility()
            self.sync_from_controller()

    def _on_toggle(
        self,
        field: CameraSettingSpec,
        variable: tk.BooleanVar,
    ) -> None:
        if field.key in self._locked_keys:
            return
        if self.camera.set_adapter_setting(
            field.key,
            bool(variable.get()),
            send_now=False,
        ):
            self.camera.queue_property_send()
            self.app._schedule_save()
            self._refresh_visibility()
            self.sync_from_controller()

    def _refresh_visibility(self) -> None:
        schema = self.camera.current_adapter_schema()
        visible_fields: list[CameraSettingSpec] = []
        for field in schema.fields:
            frame = self._field_frames.get(field.key)
            if frame is None:
                continue
            if self.camera.adapter_setting_is_visible(field):
                visible_fields.append(field)
        visible_keys = {field.key for field in visible_fields}
        if visible_keys == self._visible_keys:
            return
        for frame in self._field_frames.values():
            frame.grid_remove()
        for row, field in enumerate(visible_fields):
            frame = self._field_frames.get(field.key)
            if frame is not None:
                frame.grid(row=row, sticky="ew")
        self._visible_keys = visible_keys

    def sync_from_controller(self) -> None:
        schema = self.camera.current_adapter_schema()
        for field in schema.fields:
            value: Optional[Any]
            try:
                value = self.camera.get_adapter_setting(field.key)
            except Exception:
                value = None
            if field.kind == SettingKind.SELECT:
                variable = self._select_vars.get(field.key)
                mapping = self._options.get(field.key, {})
                if variable is None:
                    continue
                label = next(
                    (
                        option_label
                        for option_label, option_value in mapping.items()
                        if option_value == value
                        or str(option_value) == str(value)
                    ),
                    "",
                )
                if variable.get() != label:
                    variable.set(label)
            elif field.kind == SettingKind.SLIDER:
                variable = self._slider_vars.get(field.key)
                if variable is None or value is None:
                    continue
                numeric = float(value)
                if abs(float(variable.get()) - numeric) > 0.0005:
                    variable.set(numeric)
                text_var = self._value_vars.get(field.key)
                if text_var is not None:
                    text_var.set(
                        self.camera.format_adapter_setting(field.key, numeric)
                    )
            elif field.kind == SettingKind.TOGGLE:
                variable = self._checkbox_vars.get(field.key)
                if variable is not None and value is not None:
                    variable.set(bool(value))
        self._refresh_visibility()


class CameraDockMixin:
    def _build_camera_dock(self, parent: tk.Misc | None = None) -> None:
        host = parent if parent is not None else self.dock_inner
        frame = self._labelframe(host, "dock.camera")
        frame.pack(fill=tk.BOTH, expand=True, padx=2, pady=2)
        frame.columnconfigure(0, weight=1)

        module_row = ttk.Frame(frame)
        module_row.grid(row=0, column=0, sticky="ew", padx=3, pady=(3, 2))
        self._label(module_row, "dock.module").pack(side=tk.LEFT)
        self.camera_profile_var = tk.StringVar(
            value=self.camera.camera_type.display_name
        )
        self.camera_profile_combo = ttk.Combobox(
            module_row,
            textvariable=self.camera_profile_var,
            values=[value.display_name for value in ClientCameraType],
            state="readonly",
            width=17,
        )
        self.camera_profile_combo.pack(side=tk.LEFT, padx=(4, 0))
        self.camera_profile_combo.bind(
            "<<ComboboxSelected>>",
            self._on_camera_profile_change,
        )

        common = ttk.LabelFrame(
            frame,
            text=self.tr("dock.common_lens"),
        )
        self._remember_text(common, "dock.common_lens")
        common.grid(row=1, column=0, sticky="ew", padx=3, pady=2)
        common.columnconfigure(1, weight=1)
        common.columnconfigure(2, minsize=82)

        range_frame = ttk.Frame(common)
        range_frame.grid(row=0, column=0, columnspan=3, sticky="ew", padx=3, pady=2)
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

        self._label(common, "dock.focal_wheel").grid(
            row=1, column=0, sticky="w", padx=4, pady=2
        )
        self.zoom_var = tk.DoubleVar(value=self.camera.state.zoom_radial)
        PositionScale(
            common,
            from_=0.0,
            to=1.0,
            variable=self.zoom_var,
            command=self._on_zoom_slider,
        ).grid(row=1, column=1, sticky="ew", padx=4, pady=2)
        self.focal_value_var = tk.StringVar(
            value=f"{self.camera.current_focal_length_mm:.1f} mm"
        )
        ttk.Label(
            common,
            textvariable=self.focal_value_var,
            width=11,
            anchor="e",
        ).grid(row=1, column=2, sticky="e", padx=4)

        self._label(common, "dock.aperture").grid(
            row=2, column=0, sticky="w", padx=4, pady=2
        )
        self.aperture_var = tk.DoubleVar(
            value=self.camera.current_aperture_slider_pos
        )
        PositionScale(
            common,
            from_=0.0,
            to=1.0,
            variable=self.aperture_var,
            command=self._on_aperture_slider,
        ).grid(row=2, column=1, sticky="ew", padx=4, pady=2)
        self.aperture_value_var = tk.StringVar(
            value=f"f/{self.camera.current_aperture_f:.2f}"
        )
        ttk.Label(
            common,
            textvariable=self.aperture_value_var,
            width=11,
            anchor="e",
        ).grid(row=2, column=2, sticky="e", padx=4)

        adapter_frame = ttk.LabelFrame(frame, text=self.tr("dock.adapter_section"))
        adapter_frame.grid(row=2, column=0, sticky="ew", padx=3, pady=2)
        self.adapter_settings_builder = CameraAdapterSettingsBuilder(
            self,
            adapter_frame,
        )

        tools = ttk.LabelFrame(frame, text=self.tr("dock.tools"))
        self._remember_text(tools, "dock.tools")
        tools.grid(row=3, column=0, sticky="ew", padx=3, pady=2)
        tools.columnconfigure(1, weight=1)
        tools.columnconfigure(2, minsize=82)
        self._label(tools, "dock.sensitivity").grid(
            row=0, column=0, sticky="w", padx=4, pady=2
        )
        self.sensitivity_var = tk.DoubleVar(value=self.camera.current_sensitivity)
        PositionScale(
            tools,
            from_=self.camera.hotkey_config.min_sensitivity,
            to=self.camera.hotkey_config.max_sensitivity,
            variable=self.sensitivity_var,
            command=self._on_sensitivity_slider,
        ).grid(row=0, column=1, sticky="ew", padx=4, pady=2)
        self.sensitivity_value_var = tk.StringVar(
            value=f"{self.camera.current_sensitivity:.2f}x"
        )
        ttk.Label(
            tools,
            textvariable=self.sensitivity_value_var,
            width=11,
            anchor="e",
        ).grid(row=0, column=2, sticky="e", padx=4)

        pose_row = ttk.Frame(tools)
        pose_row.grid(row=1, column=0, columnspan=3, sticky="ew", padx=4, pady=(4, 2))
        pose_row.columnconfigure(0, weight=1)
        self.pose_var = tk.StringVar(value=self._format_pose())
        ttk.Label(pose_row, textvariable=self.pose_var, anchor="w").grid(
            row=0, column=0, sticky="ew", padx=(0, 4)
        )
        self._button(pose_row, "dock.reset_pose", self._reset_camera_pose).grid(
            row=0, column=1, sticky="e"
        )
