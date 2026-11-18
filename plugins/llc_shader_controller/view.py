from __future__ import annotations

from datetime import datetime
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk
from typing import Any, Callable, Mapping

from core.plugins.api import PluginHost
from plugins.llc_shader_controller.dome import LLCDirectionDome
from plugins.llc_shader_controller.manifest import (
    CONTROLS,
    CONTROLS_BY_KEY,
    HORIZONTAL_MAX_DEGREES,
    HORIZONTAL_MIN_DEGREES,
    TEMPERATURE_MAX_KELVIN,
    TEMPERATURE_MIN_KELVIN,
    VERTICAL_MAX_DEGREES,
    VERTICAL_MIN_DEGREES,
    display_to_value,
    temperature_name,
    value_to_display,
    value_to_kelvin,
)
from plugins.llc_shader_controller.mapping import (
    normalize_parameter_address,
    parameter_name,
)
from ui.widgets import (
    AdaptivePreviewWorkspace,
    CyclicPositionScale,
    PositionScale,
    VerticalScrolledFrame,
)


class LLCControlView:
    def __init__(
        self,
        parent: tk.Misc,
        plugin: Any,
        host: PluginHost,
    ) -> None:
        self.plugin = plugin
        self.host = host
        self.tr = host.translate
        self.widget = ttk.Frame(parent)
        self.widget.columnconfigure(0, weight=1)
        self.widget.rowconfigure(2, weight=1)
        self._texts: list[tuple[ttk.Widget, str]] = []
        self._bool_vars: dict[str, tk.BooleanVar] = {}
        self._bool_widgets: dict[str, ttk.Checkbutton] = {}
        self._switch_text_vars: dict[str, tk.StringVar] = {}
        self._float_vars: dict[str, tk.DoubleVar] = {}
        self._float_widgets: dict[str, PositionScale] = {}
        self._float_value_vars: dict[str, tk.StringVar] = {}
        self._float_labels: dict[str, ttk.Label] = {}
        self._mapped_keys: set[str] = set(self.plugin.mapped_keys())
        self._mapping: dict[str, str] = self.plugin.mapping_snapshot()
        self._available_addresses: tuple[str, ...] = tuple(
            sorted(
                self.plugin.available_addresses(),
                key=str.casefold,
            )
        )
        self._syncing = False
        self._status_var = tk.StringVar()
        self._direction_readout_var = tk.StringVar()
        self._temperature_readout_var = tk.StringVar()
        self._preset_search_var = tk.StringVar()
        self._preset_status_var = tk.StringVar()
        self._dome: LLCDirectionDome | None = None
        self._palette: Any = None

        self._build_header()
        self._build_notebook()
        self.sync_all(
            self.plugin.current_values(),
            self.plugin.known_keys(),
            self._mapping,
        )
        self.refresh_presets()

    def update_parameter(
        self,
        key: str,
        value: bool | float,
        known_keys: set[str],
    ) -> None:
        del known_keys
        self._syncing = True
        try:
            if key in self._bool_vars:
                self._bool_vars[key].set(bool(value))
                self._update_switch_text(key)
            elif key in self._float_vars:
                control = CONTROLS_BY_KEY[key]
                display = value_to_display(control, float(value))
                self._float_vars[key].set(display)
                self._set_float_label(key, display)
            self._sync_visuals()
        finally:
            self._syncing = False

    def sync_all(
        self,
        values: Mapping[str, bool | float],
        known_keys: set[str],
        mapping: Mapping[str, str],
    ) -> None:
        self._mapping = dict(mapping)
        self._mapped_keys = set(self.plugin.mapped_keys())
        self._syncing = True
        try:
            for control in CONTROLS:
                if control.key not in values:
                    continue
                value = values[control.key]
                if control.kind == "bool":
                    variable = self._bool_vars.get(control.key)
                    if variable is not None:
                        variable.set(bool(value))
                    self._update_switch_text(control.key)
                else:
                    variable = self._float_vars.get(control.key)
                    if variable is not None:
                        display = value_to_display(
                            control,
                            float(value),
                        )
                        variable.set(display)
                        self._set_float_label(control.key, display)
            self._sync_visuals()
            self._refresh_mapping_state(len(known_keys))
        finally:
            self._syncing = False

    def on_mapping_changed(
        self,
        mapping: Mapping[str, str],
        available_addresses: tuple[str, ...],
    ) -> None:
        self._mapping = dict(mapping)
        self._available_addresses = tuple(available_addresses)
        self._mapped_keys = set(self.plugin.mapped_keys())
        self.sync_all(
            self.plugin.current_values(),
            self.plugin.known_keys(),
            self._mapping,
        )

    def refresh_texts(self) -> None:
        for widget, key in list(self._texts):
            if widget.winfo_exists():
                widget.configure(text=self.tr(key))
        self.notebook.tab(
            0,
            text=self.tr("plugins.llc_shader_controller.tab.light"),
        )
        self.notebook.tab(
            1,
            text=self.tr("plugins.llc_shader_controller.tab.backlight"),
        )
        self.notebook.tab(
            2,
            text=self.tr("plugins.llc_shader_controller.tab.presets"),
        )
        for key in self._switch_text_vars:
            self._update_switch_text(key)
        for control in CONTROLS:
            if control.kind != "float":
                continue
            variable = self._float_vars.get(control.key)
            if variable is not None:
                self._set_float_label(control.key, float(variable.get()))
        self.presets_tree.heading(
            "name",
            text=self.tr(
                "plugins.llc_shader_controller.presets.name"
            ),
        )
        self.presets_tree.heading(
            "summary",
            text=self.tr(
                "plugins.llc_shader_controller.presets.summary"
            ),
        )
        self.presets_tree.heading(
            "last_used",
            text=self.tr(
                "plugins.llc_shader_controller.presets.last_used"
            ),
        )
        self._sync_visuals()
        self._refresh_mapping_state(len(self.plugin.known_keys()))
        self.refresh_presets()
        self._preset_status_var.set(
            self.tr(
                "plugins.llc_shader_controller.presets.hint"
            )
        )

    def apply_theme(self, palette: Any) -> None:
        self._palette = palette
        self.light_scroll.apply_palette(palette)
        self.backlight_scroll.apply_palette(palette)
        if self._dome is not None:
            self._dome.apply_palette(palette)
        self._refresh_temperature_badge()

    def _build_header(self) -> None:
        header = ttk.Frame(self.widget)
        header.grid(row=0, column=0, sticky="ew", padx=4, pady=(4, 2))
        header.columnconfigure(1, weight=1)
        self._remember(
            ttk.Label(
                header,
                text=self.tr("plugins.llc_shader_controller.title"),
                style="BentoTitle.TLabel",
            ),
            "plugins.llc_shader_controller.title",
        ).grid(row=0, column=0, sticky="w")
        self.mapping_button = self._remember(
            ttk.Button(
                header,
                text=self.tr(
                    "plugins.llc_shader_controller.mapping.open"
                ),
                command=self._open_mapping_dialog,
            ),
            "plugins.llc_shader_controller.mapping.open",
        )
        self.mapping_button.grid(row=0, column=2, sticky="e")
        ttk.Label(
            header,
            textvariable=self._status_var,
            style="Secondary.TLabel",
        ).grid(row=1, column=0, columnspan=3, sticky="w", pady=(2, 0))

    def _build_notebook(self) -> None:
        self.control_workspace = AdaptivePreviewWorkspace(self.widget)
        self.control_workspace.grid(
            row=2,
            column=0,
            sticky="nsew",
            padx=4,
            pady=(1, 4),
        )
        self.direction_preview = ttk.Frame(self.control_workspace)
        self.direction_preview.columnconfigure(0, weight=1)
        self.direction_preview.rowconfigure(1, weight=1)
        self._remember(
            ttk.Label(
                self.direction_preview,
                text=self.tr(
                    "plugins.llc_shader_controller.group.direction"
                ),
                style="BentoTitle.TLabel",
            ),
            "plugins.llc_shader_controller.group.direction",
        ).grid(row=0, column=0, sticky="w", padx=3, pady=(2, 1))
        self._dome = LLCDirectionDome(
            self.direction_preview,
            on_change=self._on_dome_change,
            translate=self.tr,
            height=150,
        )
        self._dome.grid(
            row=1,
            column=0,
            sticky="nsew",
            padx=3,
            pady=1,
        )
        self._remember_label(
            ttk.Label(
                self.direction_preview,
                textvariable=self._direction_readout_var,
                style="Secondary.TLabel",
                wraplength=190,
                justify="left",
            ),
            "plugins.llc_shader_controller.direction.readout",
        ).grid(row=2, column=0, sticky="w", padx=5, pady=(0, 3))
        self.notebook = ttk.Notebook(self.control_workspace)
        self.control_workspace.set_panes(
            self.direction_preview,
            self.notebook,
        )
        self.light_page = ttk.Frame(self.notebook)
        self.backlight_page = ttk.Frame(self.notebook)
        self.presets_page = ttk.Frame(self.notebook)
        self.notebook.add(
            self.light_page,
            text=self.tr("plugins.llc_shader_controller.tab.light"),
        )
        self.notebook.add(
            self.backlight_page,
            text=self.tr("plugins.llc_shader_controller.tab.backlight"),
        )
        self.notebook.add(
            self.presets_page,
            text=self.tr("plugins.llc_shader_controller.tab.presets"),
        )
        self._build_light_page()
        self._build_backlight_page()
        self._build_presets_page()
        initial_page = self.host.get_plugin_page(
            self.plugin.manifest.plugin_id,
            "light",
        )
        index = {"light": 0, "backlight": 1, "presets": 2}.get(
            initial_page,
            0,
        )
        self.notebook.select(index)
        self.control_workspace.set_preview_visible(index in (0, 1))
        self.notebook.bind("<<NotebookTabChanged>>", self._on_tab_changed)

    def _build_light_page(self) -> None:
        self.light_scroll = VerticalScrolledFrame(self.light_page)
        self.light_scroll.pack(fill=tk.BOTH, expand=True)
        page = self.light_scroll.body
        page.columnconfigure(0, weight=1)
        master = ttk.Frame(page)
        master.grid(row=0, column=0, sticky="ew", padx=3, pady=(3, 1))
        master.columnconfigure(1, weight=1)
        switch = ttk.Checkbutton(
            master,
            variable=self._bool_var("enabled"),
            command=lambda: self._on_bool("enabled"),
        )
        switch.grid(row=0, column=0, sticky="w")
        self._bool_widgets["enabled"] = switch
        text_var = tk.StringVar()
        self._switch_text_vars["enabled"] = text_var
        self._remember_label(
            ttk.Label(
                master,
                text=self.tr(
                    "plugins.llc_shader_controller.control.enabled"
                ),
            ),
            "plugins.llc_shader_controller.control.enabled",
        ).grid(row=0, column=1, sticky="w", padx=(2, 3))
        self._remember_label(
            ttk.Label(
                master,
                textvariable=text_var,
                style="Secondary.TLabel",
            ),
            "plugins.llc_shader_controller.switch.on",
        ).grid(row=0, column=2, sticky="w", padx=(0, 4))
        defaults_button = self._remember(
            ttk.Button(
                master,
                text=self.tr(
                    "plugins.llc_shader_controller.action.defaults"
                ),
                command=self._apply_defaults,
            ),
            "plugins.llc_shader_controller.action.defaults",
        )
        defaults_button.grid(row=0, column=3, padx=(5, 0))

        tone = ttk.LabelFrame(
            page,
            text=self.tr(
                "plugins.llc_shader_controller.group.tone"
            ),
        )
        tone.grid(row=1, column=0, sticky="ew", padx=3, pady=2)
        tone.columnconfigure(0, weight=1)
        self._texts.append(
            (
                tone,
                "plugins.llc_shader_controller.group.tone",
            )
        )
        tone_keys = (
            "brightness_min",
            "brightness_max",
            "color_temperature",
            "saturation",
        )
        for row, key in enumerate(tone_keys):
            self._build_float_row(tone, key).grid(
                row=row,
                column=0,
                sticky="ew",
                padx=2,
                pady=1,
            )
        temperature_presets = ttk.Frame(tone)
        temperature_presets.grid(
            row=len(tone_keys),
            column=0,
            sticky="ew",
            padx=3,
            pady=(1, 3),
        )
        for index, kelvin in enumerate((3200.0, 5600.0, 7000.0, 9000.0)):
            button = ttk.Button(
                temperature_presets,
                text=self.tr(
                    "plugins.llc_shader_controller.temperature.preset."
                    f"{int(kelvin)}"
                ),
                command=lambda value=kelvin: self._set_temperature(value),
            )
            button.grid(row=0, column=index, padx=1, sticky="ew")
            temperature_presets.columnconfigure(index, weight=1)

        direction = ttk.LabelFrame(
            page,
            text=self.tr(
                "plugins.llc_shader_controller.group.direction"
            ),
        )
        direction.grid(row=2, column=0, sticky="nsew", padx=3, pady=2)
        direction.columnconfigure(0, weight=1)
        self._texts.append(
            (
                direction,
                "plugins.llc_shader_controller.group.direction",
            )
        )
        self._build_float_row(
            direction,
            "direction_horizontal",
            from_=HORIZONTAL_MIN_DEGREES,
            to=HORIZONTAL_MAX_DEGREES,
        ).grid(row=0, column=0, sticky="ew", padx=2, pady=1)
        self._build_float_row(
            direction,
            "direction_vertical",
            from_=VERTICAL_MIN_DEGREES,
            to=VERTICAL_MAX_DEGREES,
        ).grid(row=1, column=0, sticky="ew", padx=2, pady=1)
        preset_row = ttk.Frame(direction)
        preset_row.grid(row=2, column=0, sticky="ew", padx=3, pady=(1, 3))
        direction_presets = (
            ("front", 0.0, 0.0),
            ("left", -45.0, 20.0),
            ("back", 180.0, 0.0),
            ("top", 0.0, 75.0),
        )
        for index, (name, horizontal, vertical) in enumerate(
            direction_presets
        ):
            button = ttk.Button(
                preset_row,
                text=self.tr(
                    "plugins.llc_shader_controller.direction.preset."
                    f"{name}"
                ),
                command=lambda h=horizontal, v=vertical: (
                    self._set_direction(h, v)
                ),
            )
            button.grid(row=0, column=index, sticky="ew", padx=1)
            preset_row.columnconfigure(index, weight=1)
        self._remember_label(
            ttk.Label(
                page,
                text=self.tr(
                    "plugins.llc_shader_controller.direction.compat"
                ),
                wraplength=300,
                justify="left",
            ),
            "plugins.llc_shader_controller.direction.compat",
        ).grid(row=3, column=0, sticky="w", padx=7, pady=(1, 5))
        page.rowconfigure(2, weight=1)

    def _build_backlight_page(self) -> None:
        self.backlight_scroll = VerticalScrolledFrame(
            self.backlight_page
        )
        self.backlight_scroll.pack(fill=tk.BOTH, expand=True)
        page = self.backlight_scroll.body
        page.columnconfigure(0, weight=1)
        enable_row = ttk.Frame(page)
        enable_row.grid(row=0, column=0, sticky="ew", padx=3, pady=3)
        enable_row.columnconfigure(1, weight=1)
        switch = ttk.Checkbutton(
            enable_row,
            variable=self._bool_var("backlight_enabled"),
            command=lambda: self._on_bool("backlight_enabled"),
        )
        switch.grid(row=0, column=0, sticky="w")
        self._bool_widgets["backlight_enabled"] = switch
        text_var = tk.StringVar()
        self._switch_text_vars["backlight_enabled"] = text_var
        self._remember_label(
            ttk.Label(
                enable_row,
                text=self.tr(
                    "plugins.llc_shader_controller.control.backlight_enabled"
                ),
            ),
            "plugins.llc_shader_controller.control.backlight_enabled",
        ).grid(row=0, column=1, sticky="w", padx=(2, 3))
        self._remember_label(
            ttk.Label(
                enable_row,
                textvariable=text_var,
                style="Secondary.TLabel",
            ),
            "plugins.llc_shader_controller.switch.on",
        ).grid(row=0, column=2, sticky="w")

        color = ttk.LabelFrame(
            page,
            text=self.tr(
                "plugins.llc_shader_controller.group.backlight_color"
            ),
        )
        color.grid(row=1, column=0, sticky="ew", padx=3, pady=2)
        color.columnconfigure(1, weight=1)
        self._texts.append(
            (
                color,
                "plugins.llc_shader_controller.group.backlight_color",
            )
        )
        self.backlight_swatch = tk.Canvas(
            color,
            width=44,
            height=20,
            highlightthickness=1,
            borderwidth=0,
            bg="#ffd2b4",
        )
        self.backlight_swatch.grid(
            row=0,
            column=0,
            rowspan=2,
            padx=(5, 4),
            pady=4,
        )
        self._remember_label(
            ttk.Label(
                color,
                textvariable=self._temperature_readout_var,
                wraplength=210,
                justify="left",
            ),
            "plugins.llc_shader_controller.backlight.color_hint",
        ).grid(row=0, column=1, sticky="w", pady=(4, 0))
        self._remember_label(
            ttk.Label(
                color,
                text=self.tr(
                    "plugins.llc_shader_controller.backlight.color_note"
                ),
                style="Secondary.TLabel",
                wraplength=210,
                justify="left",
            ),
            "plugins.llc_shader_controller.backlight.color_note",
        ).grid(row=1, column=1, sticky="w", pady=(0, 4))
        self._build_float_row(
            color,
            "backlight_strength",
        ).grid(row=2, column=0, columnspan=2, sticky="ew", padx=2, pady=1)

        shape = ttk.LabelFrame(
            page,
            text=self.tr(
                "plugins.llc_shader_controller.group.backlight_shape"
            ),
        )
        shape.grid(row=2, column=0, sticky="ew", padx=3, pady=2)
        shape.columnconfigure(0, weight=1)
        self._texts.append(
            (
                shape,
                "plugins.llc_shader_controller.group.backlight_shape",
            )
        )
        for row, key in enumerate(
            (
                "backlight_range",
                "backlight_blur",
            )
        ):
            self._build_float_row(shape, key).grid(
                row=row,
                column=0,
                sticky="ew",
                padx=2,
                pady=1,
            )

        direction = ttk.LabelFrame(
            page,
            text=self.tr(
                "plugins.llc_shader_controller.group.backlight_direction"
            ),
        )
        direction.grid(row=3, column=0, sticky="ew", padx=3, pady=2)
        direction.columnconfigure(0, weight=1)
        self._texts.append(
            (
                direction,
                "plugins.llc_shader_controller.group.backlight_direction",
            )
        )
        for row, key in enumerate(
            (
                "backlight_light_influence",
                "backlight_view_influence",
            )
        ):
            self._build_float_row(direction, key).grid(
                row=row,
                column=0,
                sticky="ew",
                padx=2,
                pady=1,
            )
        self._remember_label(
            ttk.Label(
                page,
                text=self.tr(
                    "plugins.llc_shader_controller.backlight.direction_hint"
                ),
                wraplength=300,
                justify="left",
            ),
            "plugins.llc_shader_controller.backlight.direction_hint",
        ).grid(row=4, column=0, sticky="w", padx=7, pady=(1, 5))

    def _build_presets_page(self) -> None:
        page = self.presets_page
        page.columnconfigure(0, weight=1)
        page.rowconfigure(2, weight=1)
        toolbar = ttk.Frame(page)
        toolbar.grid(row=0, column=0, sticky="ew", padx=3, pady=3)
        toolbar.columnconfigure(0, weight=1)
        search = ttk.Entry(
            toolbar,
            textvariable=self._preset_search_var,
        )
        search.grid(row=0, column=0, sticky="ew", padx=(0, 3))
        self._preset_search_var.trace_add(
            "write",
            lambda *_args: self.refresh_presets(),
        )
        save_button = self._remember(
            ttk.Button(
                toolbar,
                text=self.tr(
                    "plugins.llc_shader_controller.presets.save"
                ),
                command=self._save_preset,
                style="Accent.TButton",
            ),
            "plugins.llc_shader_controller.presets.save",
        )
        save_button.grid(row=0, column=1)
        columns = ("name", "summary", "last_used")
        self.presets_tree = ttk.Treeview(
            page,
            columns=columns,
            show="headings",
            selectmode="browse",
        )
        self.presets_tree.heading("name", text="")
        self.presets_tree.heading("summary", text="")
        self.presets_tree.heading("last_used", text="")
        self.presets_tree.column("name", width=85, stretch=True)
        self.presets_tree.column("summary", width=105, stretch=True)
        self.presets_tree.column(
            "last_used",
            width=70,
            stretch=False,
        )
        scrollbar = ttk.Scrollbar(
            page,
            orient=tk.VERTICAL,
            command=self.presets_tree.yview,
        )
        self.presets_tree.configure(yscrollcommand=scrollbar.set)
        self.presets_tree.grid(
            row=2,
            column=0,
            sticky="nsew",
            padx=(3, 0),
            pady=2,
        )
        scrollbar.grid(row=2, column=1, sticky="ns", padx=(0, 3), pady=2)
        self.presets_tree.bind(
            "<<TreeviewSelect>>",
            lambda _event: self._refresh_preset_actions(),
        )
        actions = ttk.Frame(page)
        actions.grid(row=3, column=0, columnspan=2, sticky="ew", padx=3)
        self.apply_preset_button = self._remember(
            ttk.Button(
                actions,
                text=self.tr(
                    "plugins.llc_shader_controller.presets.apply"
                ),
                command=self._apply_selected_preset,
            ),
            "plugins.llc_shader_controller.presets.apply",
        )
        self.apply_preset_button.pack(side=tk.LEFT, padx=(0, 2))
        self.duplicate_preset_button = self._remember(
            ttk.Button(
                actions,
                text=self.tr(
                    "plugins.llc_shader_controller.presets.duplicate"
                ),
                command=self._duplicate_selected_preset,
            ),
            "plugins.llc_shader_controller.presets.duplicate",
        )
        self.duplicate_preset_button.pack(side=tk.LEFT, padx=2)
        self.delete_preset_button = self._remember(
            ttk.Button(
                actions,
                text=self.tr(
                    "plugins.llc_shader_controller.presets.delete"
                ),
                command=self._delete_selected_preset,
            ),
            "plugins.llc_shader_controller.presets.delete",
        )
        self.delete_preset_button.pack(side=tk.LEFT, padx=2)
        ttk.Label(
            page,
            textvariable=self._preset_status_var,
            style="Secondary.TLabel",
            wraplength=300,
            justify="left",
        ).grid(
            row=4,
            column=0,
            columnspan=2,
            sticky="w",
            padx=6,
            pady=(2, 4),
        )

    def _build_float_row(
        self,
        parent: ttk.Frame,
        key: str,
        *,
        from_: float | None = None,
        to: float | None = None,
    ) -> ttk.Frame:
        control = CONTROLS_BY_KEY[key]
        row = ttk.Frame(parent)
        row.columnconfigure(1, weight=1)
        label = ttk.Label(
            row,
            text=self.tr(control.label_key),
            wraplength=130,
            justify="left",
        )
        label.grid(row=0, column=0, sticky="w", padx=(3, 2))
        self._float_labels[key] = label
        value_var = tk.StringVar()
        self._float_value_vars[key] = value_var
        start = self._float_range_start(key, from_)
        end = self._float_range_end(key, to)
        variable = tk.DoubleVar(value=start)
        self._float_vars[key] = variable
        scale_class = (
            CyclicPositionScale
            if key == "direction_horizontal"
            else PositionScale
        )
        scale = scale_class(
            row,
            from_=start,
            to=end,
            variable=variable,
            command=lambda value, control_key=key: self._on_float(
                control_key,
                float(value),
            ),
        )
        scale.grid(row=0, column=1, sticky="ew", padx=2)
        self._float_widgets[key] = scale
        ttk.Label(
            row,
            textvariable=value_var,
            width=11,
            anchor="e",
            style="Secondary.TLabel",
        ).grid(row=0, column=2, sticky="e", padx=(2, 3))
        return row

    def _float_range_start(
        self,
        key: str,
        explicit: float | None,
    ) -> float:
        if explicit is not None:
            return explicit
        if key == "color_temperature":
            return TEMPERATURE_MIN_KELVIN
        return 0.0

    def _float_range_end(
        self,
        key: str,
        explicit: float | None,
    ) -> float:
        if explicit is not None:
            return explicit
        if key == "color_temperature":
            return TEMPERATURE_MAX_KELVIN
        return 1.0

    def _bool_var(self, key: str) -> tk.BooleanVar:
        variable = self._bool_vars.get(key)
        if variable is None:
            variable = tk.BooleanVar(value=False)
            self._bool_vars[key] = variable
        return variable

    def _on_bool(self, key: str) -> None:
        if self._syncing:
            return
        variable = self._bool_vars[key]
        self.plugin.set_bool(key, bool(variable.get()))
        self._update_switch_text(key)

    def _on_float(self, key: str, display_value: float) -> None:
        if self._syncing:
            return
        control = CONTROLS_BY_KEY[key]
        self.plugin.set_float(
            key,
            display_to_value(control, display_value),
        )
        self._set_float_label(key, display_value)
        if key in {
            "direction_horizontal",
            "direction_vertical",
        }:
            self._sync_visuals()
        if key == "color_temperature":
            self._refresh_temperature_badge()

    def _on_dome_change(
        self,
        horizontal: float,
        vertical: float,
    ) -> None:
        if self._syncing:
            return
        self._set_direction(horizontal, vertical)

    def _set_direction(self, horizontal: float, vertical: float) -> None:
        horizontal_control = CONTROLS_BY_KEY["direction_horizontal"]
        vertical_control = CONTROLS_BY_KEY["direction_vertical"]
        horizontal_var = self._float_vars["direction_horizontal"]
        vertical_var = self._float_vars["direction_vertical"]
        self._syncing = True
        try:
            horizontal_var.set(horizontal)
            vertical_var.set(vertical)
            self._set_float_label("direction_horizontal", horizontal)
            self._set_float_label("direction_vertical", vertical)
        finally:
            self._syncing = False
        self.plugin.set_direction(
            display_to_value(horizontal_control, horizontal),
            display_to_value(vertical_control, vertical),
        )
        self._sync_visuals()

    def _set_temperature(self, kelvin: float) -> None:
        temperature = max(
            TEMPERATURE_MIN_KELVIN,
            min(TEMPERATURE_MAX_KELVIN, float(kelvin)),
        )
        variable = self._float_vars["color_temperature"]
        self._syncing = True
        try:
            variable.set(temperature)
            self._set_float_label("color_temperature", temperature)
        finally:
            self._syncing = False
        self.plugin.set_float(
            "color_temperature",
            display_to_value(
                CONTROLS_BY_KEY["color_temperature"],
                temperature,
            ),
        )
        self._refresh_temperature_badge()

    def _set_float_label(self, key: str, value: float) -> None:
        control = CONTROLS_BY_KEY[key]
        if control.transform == "temperature":
            name = self.tr(
                "plugins.llc_shader_controller.temperature.name."
                f"{temperature_name(value)}"
            )
            text = self.tr(
                "plugins.llc_shader_controller.temperature.readout",
                kelvin=f"{value:.0f}",
                name=name,
            )
        elif control.transform == "horizontal":
            percent = ((value + 180.0) / 360.0) * 100.0
            text = self.tr(
                "plugins.llc_shader_controller.direction.horizontal_percent",
                percent=f"{percent:.0f}",
                value=f"{value:+.0f}",
            )
        elif control.transform == "vertical":
            text = self.tr(
                "plugins.llc_shader_controller.direction.vertical_value",
                value=f"{value:+.0f}",
            )
        else:
            text = f"{value * 100.0:.0f}%"
        self._float_value_vars[key].set(text)

    def _sync_visuals(self) -> None:
        horizontal = (
            float(self._float_vars["direction_horizontal"].get())
            if "direction_horizontal" in self._float_vars
            else 0.0
        )
        vertical = (
            float(self._float_vars["direction_vertical"].get())
            if "direction_vertical" in self._float_vars
            else 0.0
        )
        self._direction_readout_var.set(
            self.tr(
                "plugins.llc_shader_controller.direction.readout",
                horizontal=f"{horizontal:+.0f}",
                vertical=f"{vertical:+.0f}",
            )
        )
        if self._dome is not None:
            self._dome.set_direction(horizontal, vertical)
            self._dome.set_enabled(
                "direction_horizontal" in self._mapped_keys,
                "direction_vertical" in self._mapped_keys,
            )
        self._refresh_temperature_badge()

    def _refresh_temperature_badge(self) -> None:
        variable = self._float_vars.get("color_temperature")
        kelvin = (
            float(variable.get())
            if variable is not None
            else 6500.0
        )
        name = self.tr(
            "plugins.llc_shader_controller.temperature.name."
            f"{temperature_name(kelvin)}"
        )
        self._temperature_readout_var.set(
            self.tr(
                "plugins.llc_shader_controller.temperature.readout",
                kelvin=f"{kelvin:.0f}",
                name=name,
            )
        )
        if self._palette is None:
            return
        if kelvin < 5000.0:
            color = "#ffad72"
        elif kelvin > 7000.0:
            color = "#9dcfff"
        else:
            color = "#ffe7c8"
        self.backlight_swatch.configure(
            bg=color,
            highlightbackground=self._palette.border,
        )

    def _update_switch_text(self, key: str) -> None:
        variable = self._bool_vars.get(key)
        text_var = self._switch_text_vars.get(key)
        if variable is None or text_var is None:
            return
        text_var.set(
            self.tr(
                "plugins.llc_shader_controller.switch.on"
                if variable.get()
                else "plugins.llc_shader_controller.switch.off"
            )
        )

    def _apply_defaults(self) -> None:
        self.plugin.apply_defaults()

    def _refresh_mapping_state(self, known_count: int) -> None:
        mapped = len(self._mapped_keys)
        total = len(CONTROLS)
        if mapped:
            if self.plugin.has_saved_profile():
                self._status_var.set(
                    self.tr(
                        "plugins.llc_shader_controller.status.mapped",
                        mapped=mapped,
                        total=total,
                        known=known_count,
                    )
                )
            else:
                self._status_var.set(
                    self.tr(
                        "plugins.llc_shader_controller.status.default"
                    )
                )
        else:
            self._status_var.set(
                self.tr("plugins.llc_shader_controller.status.unmapped")
            )
        for key, widget in self._bool_widgets.items():
            widget.state(
                ["!disabled"]
                if key in self._mapped_keys
                else ["disabled"]
            )
        for key, widget in self._float_widgets.items():
            widget.state(
                ["!disabled"]
                if key in self._mapped_keys
                else ["disabled"]
            )

    def _open_mapping_dialog(self) -> "LLCMappingDialog":
        return LLCMappingDialog(
            self.widget,
            plugin=self.plugin,
            translate=self.tr,
            initial_mapping=self.plugin.mapping_snapshot(),
            addresses=self._available_addresses,
            on_saved=self.on_mapping_changed,
        )

    def _on_tab_changed(self, _event: tk.Event) -> None:
        page_ids = ("light", "backlight", "presets")
        try:
            index = self.notebook.index(self.notebook.select())
        except tk.TclError:
            return
        if 0 <= index < len(page_ids):
            self.control_workspace.set_preview_visible(index in (0, 1))
            self.host.set_plugin_page(
                self.plugin.manifest.plugin_id,
                page_ids[index],
            )

    def refresh_presets(self) -> None:
        tree = getattr(self, "presets_tree", None)
        if tree is None:
            return
        selected = self._selected_preset_id()
        query = self._preset_search_var.get().strip().casefold()
        for item in tree.get_children():
            tree.delete(item)
        for preset in self.plugin.presets.presets:
            if query and query not in preset.name.casefold():
                continue
            temperature = preset.values.get("color_temperature", 0.0)
            kelvin = value_to_kelvin(float(temperature))
            horizontal = value_to_display(
                CONTROLS_BY_KEY["direction_horizontal"],
                float(preset.values.get("direction_horizontal", 0.5)),
            )
            vertical = value_to_display(
                CONTROLS_BY_KEY["direction_vertical"],
                float(preset.values.get("direction_vertical", 0.5)),
            )
            tree.insert(
                "",
                tk.END,
                iid=preset.preset_id,
                values=(
                    preset.name,
                    f"{kelvin:.0f}K · {horizontal:+.0f}°/{vertical:+.0f}°",
                    self._format_last_used(preset.last_used_at),
                ),
            )
        if selected and tree.exists(selected):
            tree.selection_set(selected)
        self._refresh_preset_actions()

    def _save_preset(self) -> None:
        name = simpledialog.askstring(
            self.tr(
                "plugins.llc_shader_controller.presets.title"
            ),
            self.tr(
                "plugins.llc_shader_controller.presets.enter_name"
            ),
            parent=self.widget,
        )
        if not name:
            return
        try:
            preset = self.plugin.presets.add(
                name,
                self.plugin.current_values(),
            )
        except (OSError, ValueError) as exc:
            messagebox.showerror(
                self.tr(
                    "plugins.llc_shader_controller.presets.error"
                ),
                str(exc),
                parent=self.widget,
            )
            return
        self.refresh_presets()
        self._preset_status_var.set(
            self.tr(
                "plugins.llc_shader_controller.presets.saved",
                name=preset.name,
            )
        )

    def _apply_selected_preset(self) -> None:
        preset_id = self._selected_preset_id()
        if not preset_id:
            return
        try:
            preset = self.plugin.presets.get(preset_id)
        except KeyError:
            return
        self.plugin.apply_preset(preset)
        self._preset_status_var.set(
            self.tr(
                "plugins.llc_shader_controller.presets.applied",
                name=preset.name,
            )
        )

    def _duplicate_selected_preset(self) -> None:
        preset_id = self._selected_preset_id()
        if not preset_id:
            return
        try:
            preset = self.plugin.presets.duplicate(preset_id)
        except (KeyError, OSError, ValueError) as exc:
            messagebox.showerror(
                self.tr(
                    "plugins.llc_shader_controller.presets.error"
                ),
                str(exc),
                parent=self.widget,
            )
            return
        self.refresh_presets()
        self.presets_tree.selection_set(preset.preset_id)

    def _delete_selected_preset(self) -> None:
        preset_id = self._selected_preset_id()
        if not preset_id:
            return
        try:
            preset = self.plugin.presets.get(preset_id)
        except KeyError:
            return
        if not messagebox.askyesno(
            self.tr(
                "plugins.llc_shader_controller.presets.delete_confirm_title"
            ),
            self.tr(
                "plugins.llc_shader_controller.presets.delete_confirm",
                name=preset.name,
            ),
            parent=self.widget,
        ):
            return
        try:
            self.plugin.presets.delete(preset_id)
        except (KeyError, OSError):
            return
        self.refresh_presets()

    def _selected_preset_id(self) -> str:
        tree = getattr(self, "presets_tree", None)
        if tree is None:
            return ""
        selection = tree.selection()
        return str(selection[0]) if selection else ""

    def _refresh_preset_actions(self) -> None:
        state = "normal" if self._selected_preset_id() else "disabled"
        for button in (
            self.apply_preset_button,
            self.duplicate_preset_button,
            self.delete_preset_button,
        ):
            button.configure(state=state)

    def _format_last_used(self, value: str | None) -> str:
        if not value:
            return self.tr(
                "plugins.llc_shader_controller.presets.never"
            )
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
            return parsed.astimezone().strftime("%Y-%m-%d %H:%M")
        except ValueError:
            return value

    def _remember(self, widget: ttk.Widget, key: str) -> ttk.Widget:
        self._texts.append((widget, key))
        return widget

    def _remember_label(self, widget: ttk.Widget, key: str) -> ttk.Widget:
        self._texts.append((widget, key))
        return widget


class LLCMappingDialog:
    def __init__(
        self,
        parent: tk.Misc,
        *,
        plugin: Any,
        translate: Callable[..., str],
        initial_mapping: Mapping[str, str],
        addresses: tuple[str, ...],
        on_saved: Callable[[Mapping[str, str], tuple[str, ...]], None],
    ) -> None:
        self.plugin = plugin
        self.tr = translate
        self.addresses = set(addresses)
        self.on_saved = on_saved
        self.dialog = tk.Toplevel(parent)
        self.dialog.title(
            self.tr(
                "plugins.llc_shader_controller.mapping.title"
            )
        )
        self.dialog.transient(parent.winfo_toplevel())
        self.dialog.geometry("560x620")
        self.dialog.minsize(430, 440)
        self.dialog.columnconfigure(0, weight=1)
        self.dialog.rowconfigure(2, weight=1)
        self.vars: dict[str, tk.StringVar] = {}
        self.combos: dict[str, ttk.Combobox] = {}
        self._build(initial_mapping)
        self.dialog.grab_set()
        self.dialog.focus_set()

    def _build(self, initial_mapping: Mapping[str, str]) -> None:
        ttk.Label(
            self.dialog,
            text=self.tr(
                "plugins.llc_shader_controller.mapping.title"
            ),
            style="BentoTitle.TLabel",
        ).grid(
            row=0,
            column=0,
            columnspan=2,
            sticky="w",
            padx=10,
            pady=(10, 2),
        )
        ttk.Label(
            self.dialog,
            text=self.tr(
                "plugins.llc_shader_controller.mapping.hint"
            ),
            wraplength=520,
            justify="left",
        ).grid(
            row=1,
            column=0,
            columnspan=2,
            sticky="ew",
            padx=10,
            pady=(0, 5),
        )
        scroll = VerticalScrolledFrame(self.dialog)
        scroll.grid(
            row=2,
            column=0,
            columnspan=2,
            sticky="nsew",
            padx=10,
            pady=2,
        )
        body = scroll.body
        body.columnconfigure(1, weight=1)
        names = self._address_names()
        for row, control in enumerate(CONTROLS):
            ttk.Label(
                body,
                text=self.tr(control.label_key),
                wraplength=160,
                justify="left",
            ).grid(
                row=row,
                column=0,
                sticky="w",
                padx=(2, 5),
                pady=2,
            )
            variable = tk.StringVar(
                value=parameter_name(
                    initial_mapping.get(control.key, "")
                )
            )
            self.vars[control.key] = variable
            combo = ttk.Combobox(
                body,
                textvariable=variable,
                values=names,
                width=30,
            )
            combo.grid(
                row=row,
                column=1,
                sticky="ew",
                padx=2,
                pady=2,
            )
            self.combos[control.key] = combo
        footer = ttk.Frame(self.dialog)
        footer.grid(
            row=3,
            column=0,
            columnspan=2,
            sticky="ew",
            padx=10,
            pady=(5, 10),
        )
        footer.columnconfigure(4, weight=1)
        ttk.Button(
            footer,
            text=self.tr(
                "plugins.llc_shader_controller.mapping.import"
            ),
            command=self._import_config,
        ).grid(row=0, column=0, padx=(0, 3))
        ttk.Button(
            footer,
            text=self.tr(
                "plugins.llc_shader_controller.mapping.detect"
            ),
            command=self._detect,
        ).grid(row=0, column=1, padx=3)
        ttk.Button(
            footer,
            text=self.tr(
                "plugins.llc_shader_controller.mapping.cancel"
            ),
            command=self.dialog.destroy,
        ).grid(row=0, column=5, padx=3)
        ttk.Button(
            footer,
            text=self.tr(
                "plugins.llc_shader_controller.mapping.save"
            ),
            command=self._save,
            style="Accent.TButton",
        ).grid(row=0, column=6)

    def _address_names(self) -> tuple[str, ...]:
        names = {
            parameter_name(address)
            for address in self.addresses
            if address
        }
        names.update(
            variable.get().strip()
            for variable in getattr(self, "vars", {}).values()
            if variable.get().strip()
        )
        return tuple(sorted(names, key=str.casefold))

    def _current_mapping(self) -> dict[str, str]:
        mapping: dict[str, str] = {}
        for control in CONTROLS:
            value = self.vars[control.key].get().strip()
            mapping[control.key] = (
                normalize_parameter_address(value) if value else ""
            )
        return mapping

    def _import_config(self) -> None:
        selected = filedialog.askopenfilename(
            parent=self.dialog,
            title=self.tr(
                "plugins.llc_shader_controller.mapping.import"
            ),
            filetypes=(("JSON", "*.json"), ("All files", "*.*")),
        )
        if not selected:
            return
        try:
            addresses = self.plugin.import_osc_config(Path(selected))
        except (OSError, ValueError, TypeError) as exc:
            messagebox.showerror(
                self.tr(
                    "plugins.llc_shader_controller.mapping.import_error"
                ),
                str(exc),
                parent=self.dialog,
            )
            return
        self.addresses.update(addresses)
        names = self._address_names()
        for combo in self.combos.values():
            combo.configure(values=names)
        self._detect()

    def _detect(self) -> None:
        try:
            current = self._current_mapping()
        except ValueError:
            current = {}
        detected = self.plugin.detect_mapping(current)
        for control in CONTROLS:
            self.vars[control.key].set(
                parameter_name(detected[control.key])
            )

    def _save(self) -> None:
        try:
            mapping = self._current_mapping()
            self.plugin.set_mapping(mapping)
        except (OSError, ValueError) as exc:
            messagebox.showerror(
                self.tr(
                    "plugins.llc_shader_controller.mapping.invalid"
                ),
                str(exc),
                parent=self.dialog,
            )
            return
        addresses = tuple(
            sorted(self.plugin.available_addresses(), key=str.casefold)
        )
        self.on_saved(mapping, addresses)
        self.dialog.destroy()
