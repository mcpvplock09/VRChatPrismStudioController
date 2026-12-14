from __future__ import annotations

from datetime import datetime
import tkinter as tk
from tkinter import messagebox, simpledialog, ttk
from typing import Any, Mapping

from core.plugins.api import PluginHost
from plugins.llc_shader_controller.catalog import (
    CATALOG,
    CATALOG_BY_ID,
    COLOR_GROUP_BY_CONTROL_ID,
    COLOR_UI_GROUPS,
    COLOR_UI_GROUPS_BY_ID,
    LLCColorGroup,
    LLCParameterSpec,
    color_groups_for_ui_group,
    controls_for_group,
)
from plugins.llc_shader_controller.dome import LLCDirectionDome
from plugins.llc_shader_controller.manifest import (
    DIRECTION_AZIMUTH_KEY,
    DIRECTION_ELEVATION_KEY,
    DIRECTION_ENABLED_KEY,
    STANDARD_LIGHT_DIRECTION_KEY,
    TEMPERATURE_MAX_KELVIN,
    TEMPERATURE_MIN_KELVIN,
    display_to_value,
    temperature_name,
    value_to_display,
)
from plugins.llc_shader_controller.mapping import LLCConfigCapabilities
from ui.color_picker import HSVColorPicker, hsv_to_rgb, rgb_to_hsv
from ui.widgets import (
    AdaptivePreviewWorkspace,
    CyclicPositionScale,
    PositionScale,
    VerticalScrolledFrame,
)


GROUP_KEYS = {
    "lighting": "plugins.llc_shader_controller.group.lighting",
    "color": "plugins.llc_shader_controller.group.color",
    "direction": "plugins.llc_shader_controller.group.direction",
    "shader_advanced": (
        "plugins.llc_shader_controller.group.shader_advanced"
    ),
    "backlight": "plugins.llc_shader_controller.group.backlight",
    "poiyomi_backlight": (
        "plugins.llc_shader_controller.group.poiyomi_backlight"
    ),
    "backlight_advanced": (
        "plugins.llc_shader_controller.group.backlight_advanced"
    ),
}


def effective_control_ids(
    capabilities: LLCConfigCapabilities,
) -> set[str]:
    supported = set(capabilities.available_controls)
    advanced_direction = {
        DIRECTION_ENABLED_KEY,
        DIRECTION_AZIMUTH_KEY,
        DIRECTION_ELEVATION_KEY,
    }
    if capabilities.direction_mode == "standard":
        supported -= advanced_direction
    elif capabilities.direction_mode == "advanced":
        supported.discard(STANDARD_LIGHT_DIRECTION_KEY)
    elif capabilities.direction_mode in {"partial", "unavailable"}:
        supported -= advanced_direction
        supported.discard(STANDARD_LIGHT_DIRECTION_KEY)
    return supported


class LLCAccordionSection(ttk.Frame):
    """Collapsible section used by the lighting and shader pages."""

    def __init__(self, parent: tk.Misc, title: str) -> None:
        super().__init__(parent)
        self.columnconfigure(0, weight=1)
        self._expanded = True
        header = ttk.Frame(self)
        header.grid(row=0, column=0, sticky="ew")
        header.columnconfigure(1, weight=1)
        self.toggle_button = ttk.Button(
            header,
            text="▾",
            width=3,
            style="Toolbutton",
            command=self.toggle,
        )
        self.toggle_button.grid(row=0, column=0, sticky="w")
        self.title_label = ttk.Label(
            header,
            text=title,
            style="BentoTitle.TLabel",
        )
        self.title_label.grid(row=0, column=1, sticky="w", padx=(2, 0))
        self.title_label.bind("<Button-1>", lambda _event: self.toggle())
        self.content = ttk.Frame(self)
        self.content.grid(row=1, column=0, sticky="ew", padx=(5, 0))
        self.content.columnconfigure(0, weight=1)

    @property
    def expanded(self) -> bool:
        return self._expanded

    def toggle(self) -> None:
        self.set_expanded(not self._expanded)

    def set_expanded(self, expanded: bool) -> None:
        self._expanded = bool(expanded)
        self.toggle_button.configure(text="▾" if self._expanded else "▸")
        if self._expanded:
            self.content.grid()
        else:
            self.content.grid_remove()


class LLCColorControl(ttk.Frame):
    """Composite HSV, HDR intensity, and optional alpha control."""

    def __init__(
        self,
        parent: tk.Misc,
        group: LLCColorGroup,
        *,
        translate: Any,
        on_change: Any,
    ) -> None:
        super().__init__(parent)
        self.group = group
        self.tr = translate
        self.on_change = on_change
        self._supported: set[str] = set()
        self._values: dict[str, bool | float] = {}
        self._syncing = False
        self._palette: Any = None
        self._slider_labels: list[tuple[ttk.Label, str]] = []
        self.columnconfigure(0, weight=1)
        self.title_label = ttk.Label(
            self,
            text=self.tr(group.label_key),
            style="BentoTitle.TLabel",
        )
        self.title_label.grid(
            row=0,
            column=0,
            sticky="w",
            padx=3,
            pady=(1, 2),
        )
        self.color_field = HSVColorPicker(
            self,
            on_change=self._on_hsv,
            height=112,
        )
        self.color_field.grid(
            row=1,
            column=0,
            sticky="ew",
            padx=4,
            pady=2,
        )
        self.readout_var = tk.StringVar()
        self.readout_label = ttk.Label(
            self,
            textvariable=self.readout_var,
            style="Secondary.TLabel",
        )
        self.readout_label.grid(
            row=2,
            column=0,
            sticky="w",
            padx=6,
            pady=(0, 2),
        )
        self.saturation_var = tk.DoubleVar(value=100.0)
        self.saturation_row, self.saturation_scale = self._build_slider(
            row=3,
            label_key="plugins.llc_shader_controller.color_picker.saturation",
            variable=self.saturation_var,
            from_=0.0,
            to=100.0,
            command=self._on_saturation,
            value_var=None,
        )
        self.intensity_spec = CATALOG_BY_ID[group.intensity_key]
        self.intensity_var = tk.DoubleVar(
            value=float(self.intensity_spec.default)
        )
        self.intensity_value_var = tk.StringVar()
        (
            self.intensity_row,
            self.intensity_scale,
        ) = self._build_slider(
            row=4,
            label_key="plugins.llc_shader_controller.color_picker.hdr_strength",
            variable=self.intensity_var,
            from_=self.intensity_spec.raw_min,
            to=self.intensity_spec.raw_max,
            command=self._on_intensity,
            value_var=self.intensity_value_var,
        )
        self.intensity_row.grid_remove()
        self.alpha_row: ttk.Frame | None = None
        self.alpha_scale: PositionScale | None = None
        self.alpha_var = tk.DoubleVar(value=1.0)
        self.alpha_value_var = tk.StringVar()
        if group.alpha_key:
            (
                self.alpha_row,
                self.alpha_scale,
            ) = self._build_slider(
                row=5,
                label_key="plugins.llc_shader_controller.color_picker.alpha",
                variable=self.alpha_var,
                from_=0.0,
                to=1.0,
                command=self._on_alpha,
                value_var=self.alpha_value_var,
            )
            self.alpha_row.grid_remove()
        self._refresh_readouts()

    def _build_slider(
        self,
        *,
        row: int,
        label_key: str,
        variable: tk.DoubleVar,
        from_: float,
        to: float,
        command: Any,
        value_var: tk.StringVar | None,
    ) -> tuple[ttk.Frame, PositionScale]:
        frame = ttk.Frame(self)
        frame.grid(
            row=row,
            column=0,
            sticky="ew",
            padx=3,
            pady=1,
        )
        frame.columnconfigure(1, weight=1)
        label = ttk.Label(
            frame,
            text=self.tr(label_key),
            wraplength=110,
            justify="left",
        )
        label.grid(row=0, column=0, sticky="w", padx=(2, 3))
        self._slider_labels.append((label, label_key))
        scale = PositionScale(
            frame,
            from_=from_,
            to=to,
            variable=variable,
            command=command,
        )
        scale.grid(row=0, column=1, sticky="ew", padx=2)
        if value_var is not None:
            ttk.Label(
                frame,
                textvariable=value_var,
                width=10,
                anchor="e",
                style="Secondary.TLabel",
            ).grid(row=0, column=2, sticky="e", padx=(2, 3))
        return frame, scale

    def refresh_texts(self) -> None:
        self.title_label.configure(text=self.tr(self.group.label_key))
        for label, key in self._slider_labels:
            if label.winfo_exists():
                label.configure(text=self.tr(key))

    def apply_palette(self, palette: Any) -> None:
        self._palette = palette
        self.color_field.apply_palette(palette)

    def sync(
        self,
        values: Mapping[str, bool | float],
        supported: set[str],
    ) -> None:
        self._supported = set(supported)
        self._syncing = True
        try:
            for key in self.group.controlled_keys:
                if key in values:
                    self._values[key] = values[key]
            red, green, blue = (
                float(self._values.get(key, 0.0))
                for key in self.group.rgb_keys
            )
            hue, saturation, value = rgb_to_hsv(red, green, blue)
            previous_hue, previous_saturation, _ = self.color_field.hsv
            if value <= 1e-6:
                hue = previous_hue
                saturation = previous_saturation
            self.color_field.set_hsv(hue, saturation, value)
            self.saturation_var.set(saturation * 100.0)
            intensity_visible = self.intensity_spec.control_id in supported
            self._set_row_visible(
                self.intensity_row,
                intensity_visible,
            )
            if intensity_visible:
                intensity = float(
                    self._values.get(
                        self.intensity_spec.control_id,
                        self.intensity_spec.default,
                    )
                )
                display = value_to_display(
                    self.intensity_spec,
                    intensity,
                )
                self.intensity_var.set(display)
                self.intensity_value_var.set(f"{display:.2f}")
            alpha_visible = bool(
                self.group.alpha_key
                and self.group.alpha_key in supported
            )
            if self.alpha_row is not None:
                self._set_row_visible(self.alpha_row, alpha_visible)
            if alpha_visible and self.group.alpha_key:
                alpha = float(
                    self._values.get(self.group.alpha_key, 1.0)
                )
                self.alpha_var.set(alpha)
                self.alpha_value_var.set(f"{alpha * 100.0:.0f}%")
            self._refresh_readouts()
        finally:
            self._syncing = False

    @staticmethod
    def _set_row_visible(row: ttk.Frame, visible: bool) -> None:
        if visible:
            row.grid()
        else:
            row.grid_remove()

    def _on_hsv(
        self,
        hue: float,
        saturation: float,
        value: float,
    ) -> None:
        if self._syncing:
            return
        self._syncing = True
        try:
            self.saturation_var.set(saturation * 100.0)
            self._apply_hsv(hue, saturation, value)
        finally:
            self._syncing = False
        self._refresh_readouts()
        self._emit_values()

    def _on_saturation(self, raw: str) -> None:
        if self._syncing:
            return
        hue, _saturation, value = self.color_field.hsv
        saturation = max(0.0, min(1.0, float(raw) / 100.0))
        self._syncing = True
        try:
            self.color_field.set_hsv(hue, saturation, value)
            self._apply_hsv(hue, saturation, value)
        finally:
            self._syncing = False
        self._refresh_readouts()
        self._emit_values()

    def _apply_hsv(
        self,
        hue: float,
        saturation: float,
        value: float,
    ) -> None:
        red, green, blue = hsv_to_rgb(hue, saturation, value)
        for key, channel in zip(
            self.group.rgb_keys,
            (red, green, blue),
        ):
            self._values[key] = channel

    def _on_intensity(self, raw: str) -> None:
        if self._syncing:
            return
        display = float(raw)
        normalized = display_to_value(self.intensity_spec, display)
        self._values[self.intensity_spec.control_id] = normalized
        self.intensity_value_var.set(f"{display:.2f}")
        self._emit_values()

    def _on_alpha(self, raw: str) -> None:
        if self._syncing or not self.group.alpha_key:
            return
        alpha = max(0.0, min(1.0, float(raw)))
        self._values[self.group.alpha_key] = alpha
        self.alpha_value_var.set(f"{alpha * 100.0:.0f}%")
        self._emit_values()

    def _refresh_readouts(self) -> None:
        hue, saturation, value = self.color_field.hsv
        self.readout_var.set(
            self.tr(
                "plugins.llc_shader_controller.color_picker.readout",
                hue=f"{hue * 360.0:.0f}",
                saturation=f"{saturation * 100.0:.0f}",
                value=f"{value * 100.0:.0f}",
            )
        )

    def _emit_values(self) -> None:
        values: dict[str, bool | float] = {}
        for key in self.group.rgb_keys:
            values[key] = float(self._values.get(key, 0.0))
        if (
            self.group.alpha_key
            and self.group.alpha_key in self._supported
        ):
            values[self.group.alpha_key] = float(
                self._values.get(self.group.alpha_key, 1.0)
            )
        if self.intensity_spec.control_id in self._supported:
            values[self.intensity_spec.control_id] = float(
                self._values.get(
                    self.intensity_spec.control_id,
                    self.intensity_spec.default,
                )
            )
        self.on_change(values)


class LLCControlView:
    def __init__(
        self,
        parent: tk.Misc,
        plugin: Any,
        host: PluginHost,
    ) -> None:
        self.plugin = plugin
        self.host = host
        plugin_prefix = (
            f"plugins.{plugin.manifest.plugin_id}."
        )

        def translate(key: str, **values: Any) -> str:
            if key.startswith(plugin_prefix):
                key = key[len(plugin_prefix):]
            return host.translate(key, **values)

        self.tr = translate
        self.widget = ttk.Frame(parent)
        self.widget.columnconfigure(0, weight=1)
        self.widget.rowconfigure(1, weight=1)
        self._texts: list[tuple[ttk.Widget, str]] = []
        self._bool_vars: dict[str, tk.BooleanVar] = {}
        self._bool_widgets: dict[str, ttk.Checkbutton] = {}
        self._switch_text_vars: dict[str, tk.StringVar] = {}
        self._float_vars: dict[str, tk.DoubleVar] = {}
        self._float_widgets: dict[str, PositionScale] = {}
        self._float_value_vars: dict[str, tk.StringVar] = {}
        self._control_rows: dict[str, ttk.Frame] = {}
        self._groups: dict[str, LLCAccordionSection] = {}
        self._group_controls: dict[str, tuple[LLCParameterSpec, ...]] = {}
        self._group_entries: dict[
            str,
            list[tuple[str, str]],
        ] = {}
        self._color_cards: dict[str, LLCColorControl] = {}
        self._syncing = False
        self._capabilities: LLCConfigCapabilities = plugin.capabilities
        self._mapped_keys: set[str] = set(
            self._capabilities.available_controls
        )
        self._available_addresses: tuple[str, ...] = ()
        self._status_var = tk.StringVar()
        self._note_var = tk.StringVar()
        self._direction_readout_var = tk.StringVar()
        self._temperature_readout_var = tk.StringVar()
        self._preset_search_var = tk.StringVar()
        self._preset_status_var = tk.StringVar()
        self._dome: LLCDirectionDome | None = None
        self._palette: Any = None

        self._build_header()
        self._build_workspace()
        self.sync_all(
            self.plugin.current_values(),
            self.plugin.known_keys(),
            self._capabilities,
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
                spec = CATALOG_BY_ID[key]
                display = value_to_display(spec, float(value))
                self._float_vars[key].set(display)
                self._set_float_label(key, display)
            self._sync_color_cards(
                effective_control_ids(self._capabilities)
            )
            self._sync_visuals()
        finally:
            self._syncing = False

    def sync_all(
        self,
        values: Mapping[str, bool | float],
        known_keys: set[str],
        capabilities: LLCConfigCapabilities,
    ) -> None:
        self._capabilities = capabilities
        self._mapped_keys = set(capabilities.available_controls)
        self._syncing = True
        try:
            for spec in CATALOG:
                if spec.control_id not in values:
                    continue
                value = values[spec.control_id]
                if spec.kind == "bool":
                    variable = self._bool_vars.get(spec.control_id)
                    if variable is not None:
                        variable.set(bool(value))
                    self._update_switch_text(spec.control_id)
                else:
                    variable = self._float_vars.get(spec.control_id)
                    if variable is not None:
                        display = value_to_display(spec, float(value))
                        variable.set(display)
                        self._set_float_label(spec.control_id, display)
            self._sync_visuals()
            self._apply_capabilities(capabilities, len(known_keys))
        finally:
            self._syncing = False

    def on_capabilities_changed(
        self,
        capabilities: LLCConfigCapabilities,
        available_addresses: tuple[str, ...],
    ) -> None:
        self._available_addresses = tuple(available_addresses)
        self.sync_all(
            self.plugin.current_values(),
            self.plugin.known_keys(),
            capabilities,
        )

    def refresh_texts(self) -> None:
        for widget, key in list(self._texts):
            if widget.winfo_exists():
                widget.configure(text=self.tr(key))
        for card in self._color_cards.values():
            card.refresh_texts()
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
        for spec in CATALOG:
            if spec.kind != "float":
                continue
            variable = self._float_vars.get(spec.control_id)
            if variable is not None:
                self._set_float_label(
                    spec.control_id,
                    float(variable.get()),
                )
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
        self._apply_capabilities(
            self._capabilities,
            len(self.plugin.known_keys()),
        )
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
        for card in self._color_cards.values():
            card.apply_palette(palette)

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
        self.redetect_button = self._remember(
            ttk.Button(
                header,
                text=self.tr(
                    "plugins.llc_shader_controller.mapping.detect"
                ),
                command=self._redetect,
            ),
            "plugins.llc_shader_controller.mapping.detect",
        )
        self.redetect_button.grid(row=0, column=2, padx=(3, 0))
        self.capability_button = self._remember(
            ttk.Button(
                header,
                text=self.tr(
                    "plugins.llc_shader_controller.capabilities.open"
                ),
                command=self._open_capabilities_dialog,
            ),
            "plugins.llc_shader_controller.capabilities.open",
        )
        self.capability_button.grid(row=0, column=3, padx=(3, 0))
        ttk.Label(
            header,
            textvariable=self._status_var,
            style="Secondary.TLabel",
        ).grid(row=1, column=0, columnspan=4, sticky="w", pady=(2, 0))
        ttk.Label(
            header,
            textvariable=self._note_var,
            style="Secondary.TLabel",
            wraplength=360,
            justify="left",
        ).grid(row=2, column=0, columnspan=4, sticky="w")
        self._remember(
            ttk.Label(
                header,
                text=self.tr(
                    "plugins.llc_shader_controller.upload_warning"
                ),
                style="Secondary.TLabel",
                wraplength=360,
                justify="left",
            ),
            "plugins.llc_shader_controller.upload_warning",
        ).grid(
            row=3,
            column=0,
            columnspan=4,
            sticky="w",
            pady=(2, 0),
        )

    def _build_workspace(self) -> None:
        self.control_workspace = AdaptivePreviewWorkspace(self.widget)
        self.control_workspace.grid(
            row=1,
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
        ttk.Label(
            self.direction_preview,
            textvariable=self._direction_readout_var,
            style="Secondary.TLabel",
            wraplength=190,
            justify="left",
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
        body = self.light_scroll.body
        body.columnconfigure(0, weight=1)
        row = 0
        for group in (
            "lighting",
            "color",
            "direction",
            "shader_advanced",
        ):
            frame = self._build_group(body, group, row)
            if frame is not None:
                row += 1

    def _build_backlight_page(self) -> None:
        self.backlight_scroll = VerticalScrolledFrame(
            self.backlight_page
        )
        self.backlight_scroll.pack(fill=tk.BOTH, expand=True)
        body = self.backlight_scroll.body
        body.columnconfigure(0, weight=1)
        row = 0
        for group in (
            "backlight",
            "poiyomi_backlight",
            "backlight_advanced",
        ):
            frame = self._build_group(body, group, row)
            if frame is not None:
                row += 1

    def _build_group(
        self,
        parent: ttk.Frame,
        group_id: str,
        row: int,
    ) -> LLCAccordionSection | None:
        specs = controls_for_group(group_id)
        if not specs:
            return None
        group = LLCAccordionSection(
            parent,
            self.tr(GROUP_KEYS[group_id]),
        )
        group.grid(
            row=row,
            column=0,
            sticky="ew",
            padx=3,
            pady=2,
        )
        self._texts.append((group.title_label, GROUP_KEYS[group_id]))
        self._groups[group_id] = group
        self._group_controls[group_id] = specs
        color_groups = {
            color_group.group_id: color_group
            for color_group in color_groups_for_ui_group(group_id)
        }
        built_color_groups: set[str] = set()
        entries: list[tuple[str, str]] = []
        current_row = 0
        for spec in specs:
            color_group_id = spec.color_group
            if (
                color_group_id
                and color_group_id in color_groups
                and color_group_id not in built_color_groups
            ):
                color_group = color_groups[color_group_id]
                color_control = LLCColorControl(
                    group.content,
                    color_group,
                    translate=self.tr,
                    on_change=(
                        lambda values, gid=color_group_id: (
                            self._on_color_values(gid, values)
                        )
                    ),
                )
                color_control.grid(
                    row=current_row,
                    column=0,
                    sticky="ew",
                    padx=2,
                    pady=2,
                )
                self._color_cards[color_group_id] = color_control
                entries.append(("color", color_group_id))
                built_color_groups.add(color_group_id)
                current_row += 1
            control = (
                self._build_bool_row(group.content, spec)
                if spec.kind == "bool"
                else self._build_float_row(group.content, spec)
            )
            control.grid(
                row=current_row,
                column=0,
                sticky="ew",
                padx=2,
                pady=1,
            )
            self._control_rows[spec.control_id] = control
            entries.append(("control", spec.control_id))
            current_row += 1
        self._group_entries[group_id] = entries
        return group

    def _build_bool_row(
        self,
        parent: ttk.Frame,
        spec: LLCParameterSpec,
    ) -> ttk.Frame:
        row = ttk.Frame(parent)
        row.columnconfigure(1, weight=1)
        ttk.Label(
            row,
            text=self._spec_label(spec),
            wraplength=170,
            justify="left",
        ).grid(row=0, column=0, sticky="w", padx=(3, 2))
        variable = tk.BooleanVar(value=bool(spec.default))
        self._bool_vars[spec.control_id] = variable
        text_var = tk.StringVar()
        self._switch_text_vars[spec.control_id] = text_var
        check = ttk.Checkbutton(
            row,
            variable=variable,
            textvariable=text_var,
            command=lambda key=spec.control_id, var=variable: (
                self._on_bool(key, bool(var.get()))
            ),
        )
        check.grid(row=0, column=1, sticky="w", padx=3)
        self._bool_widgets[spec.control_id] = check
        self._update_switch_text(spec.control_id)
        return row

    def _build_float_row(
        self,
        parent: ttk.Frame,
        spec: LLCParameterSpec,
    ) -> ttk.Frame:
        row = ttk.Frame(parent)
        row.columnconfigure(1, weight=1)
        label = ttk.Label(
            row,
            text=self._spec_label(spec),
            wraplength=145,
            justify="left",
        )
        label.grid(row=0, column=0, sticky="w", padx=(3, 2))
        start, end = self._display_range(spec)
        variable = tk.DoubleVar(
            value=value_to_display(spec, float(spec.default))
        )
        self._float_vars[spec.control_id] = variable
        value_var = tk.StringVar()
        self._float_value_vars[spec.control_id] = value_var
        scale_class = (
            CyclicPositionScale
            if spec.control_id
            in {
                DIRECTION_AZIMUTH_KEY,
                STANDARD_LIGHT_DIRECTION_KEY,
            }
            else PositionScale
        )
        scale = scale_class(
            row,
            from_=start,
            to=end,
            variable=variable,
            command=lambda value, key=spec.control_id: self._on_float(
                key,
                float(value),
            ),
        )
        scale.grid(row=0, column=1, sticky="ew", padx=2)
        self._float_widgets[spec.control_id] = scale
        ttk.Label(
            row,
            textvariable=value_var,
            width=12,
            anchor="e",
            style="Secondary.TLabel",
        ).grid(row=0, column=2, sticky="e", padx=(2, 3))
        self._set_float_label(
            spec.control_id,
            float(variable.get()),
        )
        return row

    def _build_presets_page(self) -> None:
        page = self.presets_page
        page.columnconfigure(0, weight=1)
        page.rowconfigure(2, weight=1)
        toolbar = ttk.Frame(page)
        toolbar.grid(row=0, column=0, sticky="ew", padx=3, pady=3)
        toolbar.columnconfigure(0, weight=1)
        ttk.Entry(
            toolbar,
            textvariable=self._preset_search_var,
        ).grid(row=0, column=0, sticky="ew", padx=(0, 3))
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
        self.presets_tree = ttk.Treeview(
            page,
            columns=("name", "summary", "last_used"),
            show="headings",
            selectmode="browse",
        )
        self.presets_tree.heading("name", text="")
        self.presets_tree.heading("summary", text="")
        self.presets_tree.heading("last_used", text="")
        self.presets_tree.column("name", width=85, stretch=True)
        self.presets_tree.column("summary", width=105, stretch=True)
        self.presets_tree.column("last_used", width=70, stretch=False)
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

    def _on_bool(self, key: str, value: bool) -> None:
        if self._syncing:
            return
        self.plugin.set_bool(key, value)
        self._update_switch_text(key)
        self._sync_visuals()

    def _on_float(self, key: str, display: float) -> None:
        if self._syncing:
            return
        spec = CATALOG_BY_ID[key]
        self.plugin.set_float(
            key,
            display_to_value(spec, display),
        )
        self._set_float_label(key, display)
        if key in {
            DIRECTION_AZIMUTH_KEY,
            DIRECTION_ELEVATION_KEY,
            STANDARD_LIGHT_DIRECTION_KEY,
        }:
            self._sync_visuals()

    def _on_color_values(
        self,
        group_id: str,
        values: Mapping[str, bool | float],
    ) -> None:
        del group_id
        self.plugin.set_group_values(values)
        self._syncing = True
        try:
            for key, value in values.items():
                spec = CATALOG_BY_ID.get(key)
                variable = self._float_vars.get(key)
                if spec is None or variable is None:
                    continue
                display = value_to_display(spec, float(value))
                variable.set(display)
                self._set_float_label(key, display)
        finally:
            self._syncing = False

    def _set_temperature(self, kelvin: float) -> None:
        key = "color_temperature"
        if key not in self._float_vars:
            return
        self._float_vars[key].set(kelvin)
        self._on_float(key, kelvin)

    def _set_direction(self, horizontal: float, vertical: float) -> None:
        self._on_dome_change(horizontal, vertical)

    def _on_dome_change(
        self,
        horizontal: float,
        vertical: float,
    ) -> None:
        if self._syncing:
            return
        horizontal_spec = CATALOG_BY_ID[DIRECTION_AZIMUTH_KEY]
        vertical_spec = CATALOG_BY_ID[DIRECTION_ELEVATION_KEY]
        horizontal_value = display_to_value(
            horizontal_spec,
            horizontal,
        )
        vertical_value = display_to_value(vertical_spec, vertical)
        if self._capabilities.direction_mode == "advanced":
            self._bool_vars[DIRECTION_ENABLED_KEY].set(True)
            self._update_switch_text(DIRECTION_ENABLED_KEY)
            self._float_vars[DIRECTION_AZIMUTH_KEY].set(horizontal)
            self._float_vars[DIRECTION_ELEVATION_KEY].set(vertical)
            self._set_float_label(DIRECTION_AZIMUTH_KEY, horizontal)
            self._set_float_label(DIRECTION_ELEVATION_KEY, vertical)
        elif self._capabilities.direction_mode == "standard":
            standard_spec = CATALOG_BY_ID[STANDARD_LIGHT_DIRECTION_KEY]
            standard_display = value_to_display(
                standard_spec,
                horizontal_value,
            )
            self._float_vars[STANDARD_LIGHT_DIRECTION_KEY].set(
                standard_display
            )
            self._set_float_label(
                STANDARD_LIGHT_DIRECTION_KEY,
                standard_display,
            )
        self.plugin.set_direction(horizontal_value, vertical_value)
        self._sync_visuals()

    def _sync_visuals(self) -> None:
        mode = self._capabilities.direction_mode
        horizontal = 0.0
        vertical = 0.0
        if mode == "advanced":
            variable = self._float_vars.get(DIRECTION_AZIMUTH_KEY)
            if variable is not None:
                horizontal = float(variable.get())
            variable = self._float_vars.get(DIRECTION_ELEVATION_KEY)
            if variable is not None:
                vertical = float(variable.get())
        elif mode == "standard":
            variable = self._float_vars.get(
                STANDARD_LIGHT_DIRECTION_KEY
            )
            if variable is not None:
                horizontal = (
                    display_to_value(
                        CATALOG_BY_ID[STANDARD_LIGHT_DIRECTION_KEY],
                        float(variable.get()),
                    )
                    * 360.0
                    - 180.0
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
                mode in {"advanced", "standard"},
                mode == "advanced",
            )
        temperature = self._float_vars.get("color_temperature")
        kelvin = (
            float(temperature.get())
            if temperature is not None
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

    def _set_float_label(self, key: str, display: float) -> None:
        spec = CATALOG_BY_ID[key]
        if spec.transform == "temperature":
            name = self.tr(
                "plugins.llc_shader_controller.temperature.name."
                f"{temperature_name(display)}"
            )
            text = self.tr(
                "plugins.llc_shader_controller.temperature.readout",
                kelvin=f"{display:.0f}",
                name=name,
            )
        elif spec.transform == "horizontal":
            percent = (
                display_to_value(spec, display) * 100.0
            )
            text = self.tr(
                "plugins.llc_shader_controller.direction.horizontal_percent",
                percent=f"{percent:.0f}",
                value=f"{display:+.0f}",
            )
        elif spec.transform == "vertical":
            text = self.tr(
                "plugins.llc_shader_controller.direction.vertical_value",
                value=f"{display:+.0f}",
            )
        elif spec.raw_min == 0.0 and spec.raw_max == 1.0:
            text = f"{display * 100.0:.0f}%"
        else:
            text = f"{display:.2f}"
        self._float_value_vars[key].set(text)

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

    def _apply_capabilities(
        self,
        capabilities: LLCConfigCapabilities,
        known_count: int,
    ) -> None:
        supported = effective_control_ids(capabilities)
        self._mapped_keys = set(supported)
        for group_id, group in self._groups.items():
            if self._layout_group_content(group_id, supported):
                group.grid()
            else:
                group.grid_remove()
        self._sync_color_cards(supported)
        transport_key = (
            "plugins.llc_shader_controller.status."
            f"{capabilities.transport}"
        )
        self._status_var.set(
            self.tr(
                transport_key,
                count=len(supported),
                known=known_count,
            )
        )
        note = capabilities.note
        if capabilities.transport in {"compressed", "unverified"}:
            note = self.tr(
                "plugins.llc_shader_controller.upload_warning"
            )
        elif capabilities.direction_mode == "partial":
            note = self.tr(
                "plugins.llc_shader_controller.direction.partial"
            )
        elif not note and capabilities.direction_mode == "standard":
            note = self.tr(
                "plugins.llc_shader_controller.direction.standard_hint"
            )
        self._note_var.set(note)

    def _layout_group_content(
        self,
        group_id: str,
        supported: set[str],
    ) -> bool:
        entries = self._group_entries.get(group_id, [])
        for kind, item_id in entries:
            if kind == "color":
                card = self._color_cards.get(item_id)
                if card is not None:
                    card.grid_remove()
            else:
                row = self._control_rows.get(item_id)
                if row is not None:
                    row.grid_remove()
        visible: list[ttk.Widget] = []
        for kind, item_id in entries:
            if kind == "color":
                color_group = COLOR_UI_GROUPS_BY_ID.get(item_id)
                card = self._color_cards.get(item_id)
                if (
                    color_group is not None
                    and card is not None
                    and color_group.has_complete_rgb(supported)
                ):
                    visible.append(card)
                continue
            if item_id not in supported:
                continue
            owner_id = COLOR_GROUP_BY_CONTROL_ID.get(item_id, "")
            owner = COLOR_UI_GROUPS_BY_ID.get(owner_id)
            if owner is not None and owner.has_complete_rgb(supported):
                continue
            row = self._control_rows.get(item_id)
            if row is not None:
                visible.append(row)
        if not visible:
            return False
        for row, widget in enumerate(visible):
            widget.grid(
                row=row,
                column=0,
                sticky="ew",
                padx=2,
                pady=1 if isinstance(widget, ttk.Frame) else 2,
            )
        return True

    def _sync_color_cards(self, supported: set[str]) -> None:
        values = self.plugin.current_values()
        for card in self._color_cards.values():
            card.sync(values, supported)

    def _display_range(
        self,
        spec: LLCParameterSpec,
    ) -> tuple[float, float]:
        if spec.transform == "temperature":
            return TEMPERATURE_MIN_KELVIN, TEMPERATURE_MAX_KELVIN
        return spec.raw_min, spec.raw_max

    def _spec_label(self, spec: LLCParameterSpec) -> str:
        translated = self.tr(spec.label_key)
        return spec.label if translated == spec.label_key else translated

    def _redetect(self) -> None:
        capabilities = self.plugin.redetect_current_avatar()
        self.on_capabilities_changed(
            capabilities,
            tuple(
                sorted(
                    self.plugin.available_addresses(),
                    key=str.casefold,
                )
            ),
        )

    def _open_capabilities_dialog(self) -> None:
        LLCCapabilitiesDialog(
            self.widget,
            plugin=self.plugin,
            translate=self.tr,
            on_redetect=self._redetect,
            on_saved=self.on_capabilities_changed,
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
            kelvin = value_to_display(
                CATALOG_BY_ID["color_temperature"],
                float(preset.values.get("color_temperature", 0.5)),
            )
            tree.insert(
                "",
                tk.END,
                iid=preset.preset_id,
                values=(
                    preset.name,
                    f"{kelvin:.0f}K",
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
        self.presets_tree.selection_set(preset.preset_id)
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
        skipped = self.plugin.apply_preset(preset)
        self._preset_status_var.set(
            self.tr(
                "plugins.llc_shader_controller.presets.applied",
                name=preset.name,
            )
            + (
                " "
                + self.tr(
                    "plugins.llc_shader_controller.presets.skipped",
                    count=skipped,
                )
                if skipped
                else ""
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


class LLCCapabilitiesDialog:
    def __init__(
        self,
        parent: tk.Misc,
        *,
        plugin: Any,
        translate: Any,
        on_redetect: Any,
        on_saved: Any,
    ) -> None:
        self.plugin = plugin
        self.tr = translate
        self.on_redetect = on_redetect
        self.on_saved = on_saved
        self.dialog = tk.Toplevel(parent)
        self.dialog.title(
            self.tr(
                "plugins.llc_shader_controller.capabilities.title"
            )
        )
        self.dialog.transient(parent.winfo_toplevel())
        self.dialog.geometry("650x640")
        self.dialog.minsize(480, 420)
        self.dialog.columnconfigure(0, weight=1)
        self.dialog.rowconfigure(2, weight=1)
        self.scroll = VerticalScrolledFrame(self.dialog)
        self.scroll.grid(
            row=2,
            column=0,
            sticky="nsew",
            padx=10,
            pady=5,
        )
        self.scroll.body.columnconfigure(1, weight=1)
        self.status_var = tk.StringVar()
        ttk.Label(
            self.dialog,
            text=self.tr(
                "plugins.llc_shader_controller.capabilities.title"
            ),
            style="BentoTitle.TLabel",
        ).grid(row=0, column=0, sticky="w", padx=10, pady=(10, 2))
        ttk.Label(
            self.dialog,
            textvariable=self.status_var,
            style="Secondary.TLabel",
            wraplength=610,
            justify="left",
        ).grid(row=1, column=0, sticky="w", padx=10)
        footer = ttk.Frame(self.dialog)
        footer.grid(row=3, column=0, sticky="ew", padx=10, pady=10)
        footer.columnconfigure(0, weight=1)
        ttk.Button(
            footer,
            text=self.tr(
                "plugins.llc_shader_controller.mapping.detect"
            ),
            command=self._redetect,
        ).grid(row=0, column=1, padx=(0, 4))
        ttk.Button(
            footer,
            text=self.tr(
                "plugins.llc_shader_controller.mapping.cancel"
            ),
            command=self.dialog.destroy,
        ).grid(row=0, column=2)
        self._render()
        self.dialog.grab_set()

    def _render(self) -> None:
        for child in self.scroll.body.winfo_children():
            child.destroy()
        capabilities = self.plugin.capabilities
        supported_controls = effective_control_ids(capabilities)
        self.status_var.set(
            self.tr(
                "plugins.llc_shader_controller.upload_warning"
            )
            + "\n"
            + self.tr(
                "plugins.llc_shader_controller.capabilities.summary",
                transport=self.tr(
                    "plugins.llc_shader_controller.capabilities.transport."
                    f"{capabilities.transport}"
                ),
                direction=self.tr(
                    "plugins.llc_shader_controller.capabilities.direction."
                    f"{capabilities.direction_mode}"
                ),
                count=len(supported_controls),
            )
            + "\n"
            + self.tr(
                "plugins.llc_shader_controller.capabilities.unlitwf"
            )
            + (f"\n{capabilities.note}" if capabilities.note else "")
        )
        headings = (
            self.tr(
                "plugins.llc_shader_controller.capabilities.control"
            ),
            self.tr(
                "plugins.llc_shader_controller.capabilities.mode"
            ),
            self.tr(
                "plugins.llc_shader_controller.capabilities.target"
            ),
        )
        for column, heading in enumerate(headings):
            ttk.Label(
                self.scroll.body,
                text=heading,
                style="BentoTitle.TLabel",
            ).grid(row=0, column=column, sticky="w", padx=3, pady=2)
        for row, spec in enumerate(CATALOG, start=1):
            direct = capabilities.direct_address(spec.control_id)
            index = capabilities.compressed_index(spec.control_id)
            supported = spec.control_id in supported_controls
            if direct:
                mode = "DIRECT"
            elif index is not None:
                mode = f"INDEX {index}"
            elif not spec.animation_default:
                mode = self.tr(
                    "plugins.llc_shader_controller."
                    "capabilities.animation_disabled"
                )
            else:
                mode = self.tr(
                    "plugins.llc_shader_controller."
                    "capabilities.not_generated"
                )
            target = direct or spec.address if supported else "—"
            ttk.Label(
                self.scroll.body,
                text=self._spec_label(spec),
                wraplength=180,
                justify="left",
            ).grid(row=row, column=0, sticky="w", padx=3, pady=1)
            ttk.Label(
                self.scroll.body,
                text=mode,
                style="Secondary.TLabel",
            ).grid(row=row, column=1, sticky="w", padx=3, pady=1)
            ttk.Label(
                self.scroll.body,
                text=target,
                style="Secondary.TLabel",
                wraplength=330,
                justify="left",
            ).grid(row=row, column=2, sticky="w", padx=3, pady=1)

    def _redetect(self) -> None:
        self.on_redetect()
        self.on_saved(
            self.plugin.capabilities,
            tuple(
                sorted(
                    self.plugin.available_addresses(),
                    key=str.casefold,
                )
            ),
        )
        self._render()

    def _spec_label(self, spec: LLCParameterSpec) -> str:
        translated = self.tr(spec.label_key)
        return spec.label if translated == spec.label_key else translated
