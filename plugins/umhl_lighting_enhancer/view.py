from __future__ import annotations

from datetime import datetime
from pathlib import Path
import time
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk
from typing import Any, Mapping

from core.constants import FAVORITES_IMPORT_MAX_BYTES
from core.plugins.api import PluginHost
from core.plugins.storage import atomic_write_json, read_json_object
from plugins.umhl_lighting_enhancer.color import (
    PRESET_HUES,
    SunColorField,
    color_for,
)
from plugins.umhl_lighting_enhancer.dome import SunDirectionDome
from plugins.umhl_lighting_enhancer.manifest import (
    COLOR_HUE_KEY,
    COLOR_SATURATION_KEY,
    DEFAULT_AZIMUTH_DEGREES,
    DEFAULT_ELEVATION_DEGREES,
    DEFAULT_HUE_DEGREES,
    DEFAULT_STRENGTH_PERCENT,
    DIRECTION_AZIMUTH_KEY,
    DIRECTION_ELEVATION_KEY,
    PARAMETERS,
    PARAMETERS_BY_KEY,
    SECTIONS,
    UMHLParameter,
    hue_degrees_to_value,
    parameters_for_section,
    strength_percent_to_value,
    value_to_azimuth,
    value_to_elevation,
    value_to_hue_degrees,
    value_to_strength_percent,
)
from plugins.umhl_lighting_enhancer.store import Favorite
from ui.widgets import (
    AdaptivePreviewWorkspace,
    CyclicPositionScale,
    PositionScale,
    VerticalScrolledFrame,
)


class UMHLView:
    LIGHT_PAGE = "light"
    BACKLIGHT_PAGE = "backlight"
    PRESETS_PAGE = "presets"
    CONTROL_PAGE = "controls"
    FAVORITES_PAGE = "favorites"

    @classmethod
    def page_index(cls, page: str) -> int:
        return {
            cls.LIGHT_PAGE: 0,
            cls.CONTROL_PAGE: 0,
            cls.BACKLIGHT_PAGE: 1,
            cls.PRESETS_PAGE: 2,
            cls.FAVORITES_PAGE: 2,
        }.get(str(page), 0)

    @classmethod
    def page_id_at(cls, index: int) -> str:
        return (
            cls.LIGHT_PAGE
            if index == 0
            else cls.BACKLIGHT_PAGE
            if index == 1
            else cls.PRESETS_PAGE
        )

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
        self.widget.rowconfigure(1, weight=1)
        self._texts: list[tuple[ttk.Widget, str]] = []
        self._bool_vars: dict[str, tk.BooleanVar] = {}
        self._switch_text_vars: dict[str, tk.StringVar] = {}
        self._float_vars: dict[str, tk.DoubleVar] = {}
        self._float_value_vars: dict[str, tk.StringVar] = {}
        self._parameter_rows: dict[str, ttk.Frame] = {}
        self._parameter_labels: dict[str, ttk.Label] = {}
        self._parameter_controls: dict[str, ttk.Widget] = {}
        self._section_pages: dict[str, ttk.Frame] = {}
        self._section_rows: dict[str, list[ttk.Frame]] = {}
        self._section_labels: dict[str, str] = {}
        self._section_columns: dict[str, int] = {}
        self._section_layout_state: dict[str, tuple[int, int]] = {}
        self._parameter_label_state: dict[str, tuple[str, int]] = {}
        self._active_section = SECTIONS[0].section_id
        self._known_keys: set[str] = set()
        self._pending_float_values: dict[str, float] = {}
        self._float_after_ids: dict[str, str] = {}
        self._last_float_send: dict[str, float] = {}
        self._sync_var = tk.StringVar()
        self._direction_elevation_var = tk.DoubleVar(
            value=DEFAULT_ELEVATION_DEGREES
        )
        self._direction_azimuth_var = tk.DoubleVar(
            value=DEFAULT_AZIMUTH_DEGREES
        )
        self._direction_elevation_text = tk.StringVar()
        self._direction_azimuth_text = tk.StringVar()
        self._direction_readout_var = tk.StringVar()
        self._direction_syncing = False
        self._direction_after_id: str | None = None
        self._direction_pending: tuple[float, float] | None = None
        self._direction_last_send = 0.0
        self._dome: SunDirectionDome | None = None
        self._color_hue = DEFAULT_HUE_DEGREES
        self._color_strength = DEFAULT_STRENGTH_PERCENT
        self._color_readout_var = tk.StringVar()
        self._color_field: SunColorField | None = None
        self._color_swatch: tk.Canvas | None = None
        self._color_swatch_item: int | None = None
        self._color_after_id: str | None = None
        self._color_pending: tuple[float, float] | None = None
        self._color_last_send = 0.0
        self._sun_compact_bar: ttk.Frame | None = None
        self._sun_preview_frame: ttk.Frame | None = None
        self._controls_workspace: AdaptivePreviewWorkspace | None = None
        self._sun_color_panel: ttk.Frame | None = None
        self._sun_direction_panel: ttk.Frame | None = None
        self._sun_color_button: ttk.Button | None = None
        self._sun_direction_button: ttk.Button | None = None
        self._sun_hint: ttk.Label | None = None
        self._color_hint: ttk.Label | None = None
        self._color_visual_frame: ttk.Frame | None = None
        self._color_rail_frame: ttk.Frame | None = None
        self._color_footer_frame: ttk.Frame | None = None
        self._color_meta_frame: ttk.Frame | None = None
        self._color_switch_row: ttk.Frame | None = None
        self._color_readout_label: ttk.Label | None = None
        self._color_preset_frame: ttk.Frame | None = None
        self._color_preset_buttons: list[tk.Button] = []
        self._direction_visual_frame: ttk.Frame | None = None
        self._direction_rail_frame: ttk.Frame | None = None
        self._direction_footer_frame: ttk.Frame | None = None
        self._direction_switch_row: ttk.Frame | None = None
        self._direction_readout_label: ttk.Label | None = None
        self._sun_slider_rows: list[ttk.Frame] = []
        self._sun_active_tab = "color"
        self._sun_layout_mode = ""
        self._palette: Any = None
        self._favorites_status_var = tk.StringVar()
        self._search_var = tk.StringVar()
        self._drag_item = ""
        self._drag_moved = False

        self._build_header()
        self._controls_workspace = AdaptivePreviewWorkspace(self.widget)
        self._controls_workspace.grid(
            row=1,
            column=0,
            sticky="nsew",
            padx=4,
            pady=(1, 4),
        )
        self._sun_preview_frame = ttk.Frame(self._controls_workspace)
        self._sun_preview_frame.columnconfigure(0, weight=1)
        self._sun_preview_frame.rowconfigure(1, weight=1)
        self._remember(
            ttk.Label(
                self._sun_preview_frame,
                text=self.tr(
                    "plugins.umhl_lighting_enhancer.sun.tabs.direction"
                ),
                style="BentoTitle.TLabel",
            ),
            "plugins.umhl_lighting_enhancer.sun.tabs.direction",
        ).grid(row=0, column=0, sticky="w", padx=3, pady=(2, 1))
        self._dome = SunDirectionDome(
            self._sun_preview_frame,
            on_change=self._on_direction_drag,
            translate=self.tr,
            height=170,
        )
        self._dome.grid(
            row=1,
            column=0,
            sticky="nsew",
            padx=3,
            pady=1,
        )
        self._remember(
            ttk.Label(
                self._sun_preview_frame,
                textvariable=self._direction_readout_var,
                style="Secondary.TLabel",
                wraplength=190,
                justify="left",
            ),
            "plugins.umhl_lighting_enhancer.dome.readout",
        ).grid(row=2, column=0, sticky="w", padx=5, pady=(0, 3))
        self.notebook = ttk.Notebook(self._controls_workspace)
        self.controls_page = ttk.Frame(self.notebook)
        self.backlight_page = ttk.Frame(self.notebook)
        self.favorites_page = ttk.Frame(self.notebook)
        self.light_page = self.controls_page
        self.presets_page = self.favorites_page
        self.notebook.add(
            self.controls_page,
            text=self.tr("plugins.umhl_lighting_enhancer.tab.light"),
        )
        self.notebook.add(
            self.backlight_page,
            text=self.tr(
                "plugins.umhl_lighting_enhancer.tab.backlight"
            ),
        )
        self.notebook.add(
            self.favorites_page,
            text=self.tr("plugins.umhl_lighting_enhancer.tab.presets"),
        )
        self._controls_workspace.set_panes(
            self._sun_preview_frame,
            self.notebook,
        )
        self._build_controls_page()
        self._build_backlight_page()
        self._build_favorites_page()
        self.widget.after_idle(self._refresh_parameter_labels)
        self.notebook.bind("<<NotebookTabChanged>>", self._on_page_changed)
        initial_page = host.get_plugin_page(
            plugin.manifest.plugin_id,
            self.LIGHT_PAGE,
        )
        self._select_page(initial_page)
        self.sync_all(plugin.current_values(), plugin.known_keys())
        self.refresh_favorites()

    def _build_header(self) -> None:
        header = ttk.Frame(self.widget)
        header.grid(row=0, column=0, sticky="ew", padx=4, pady=(4, 2))
        header.columnconfigure(1, weight=1)
        self._remember(
            ttk.Label(
                header,
                text=self.tr("plugins.umhl_lighting_enhancer.title"),
                style="BentoTitle.TLabel",
            ),
            "plugins.umhl_lighting_enhancer.title",
        ).grid(row=0, column=0, sticky="w")
        self._remember(
            ttk.Button(
                header,
                text=self.tr(
                    "plugins.umhl_lighting_enhancer.apply_defaults"
                ),
                command=self._apply_defaults,
                style="Accent.TButton",
            ),
            "plugins.umhl_lighting_enhancer.apply_defaults",
        ).grid(row=0, column=2, sticky="e")
        ttk.Label(
            header,
            textvariable=self._sync_var,
            style="Secondary.TLabel",
        ).grid(
            row=1,
            column=0,
            columnspan=3,
            sticky="w",
            pady=(2, 0),
        )

    def update_parameter(
        self,
        key: str,
        value: bool | float,
        known_keys: set[str],
    ) -> None:
        self._known_keys = set(known_keys)
        spec = PARAMETERS_BY_KEY.get(key)
        if spec is None:
            return
        if spec.kind == "bool":
            variable = self._bool_vars.get(key)
            if variable is not None and bool(variable.get()) != bool(value):
                variable.set(bool(value))
            self._update_switch_text(key)
            if key == "LE_Flare_SunDirectionOverride" and self._dome:
                self._dome.set_enabled(bool(value))
            if key == "LE_Flare_SunColorOverride" and self._color_field:
                self._color_field.set_enabled(bool(value))
        elif spec.kind == "float":
            if key == COLOR_HUE_KEY:
                _, strength = self._color_values()
                self._set_color_display(
                    value_to_hue_degrees(value),
                    strength,
                )
                self._refresh_sync_status()
                return
            if key == COLOR_SATURATION_KEY:
                hue, _ = self._color_values()
                self._set_color_display(
                    hue,
                    value_to_strength_percent(value),
                )
                self._refresh_sync_status()
                return
            if key == DIRECTION_ELEVATION_KEY:
                _, azimuth = self._direction_values()
                self._set_direction_display(
                    value_to_elevation(value),
                    azimuth,
                )
                self._refresh_sync_status()
                return
            if key == DIRECTION_AZIMUTH_KEY:
                elevation, _ = self._direction_values()
                self._set_direction_display(
                    elevation,
                    value_to_azimuth(value),
                )
                self._refresh_sync_status()
                return
            variable = self._float_vars.get(key)
            if variable is not None:
                numeric = float(value)
                if abs(float(variable.get()) - numeric) > 0.0005:
                    variable.set(numeric)
                self._float_value_vars[key].set(f"{numeric:.2f}")
        self._refresh_sync_status()

    def sync_all(
        self,
        values: Mapping[str, bool | float],
        known_keys: set[str],
    ) -> None:
        self._known_keys = set(known_keys)
        for spec in PARAMETERS:
            if spec.key not in values:
                continue
            value = values[spec.key]
            if spec.kind == "bool":
                variable = self._bool_vars.get(spec.key)
                if variable is not None:
                    variable.set(bool(value))
                self._update_switch_text(spec.key)
            else:
                if spec.key in (
                    DIRECTION_ELEVATION_KEY,
                    DIRECTION_AZIMUTH_KEY,
                    COLOR_HUE_KEY,
                    COLOR_SATURATION_KEY,
                ):
                    continue
                variable = self._float_vars.get(spec.key)
                if variable is not None:
                    numeric = float(value)
                    variable.set(numeric)
                    self._float_value_vars[spec.key].set(f"{numeric:.2f}")
        elevation = (
            value_to_elevation(values[DIRECTION_ELEVATION_KEY])
            if DIRECTION_ELEVATION_KEY in values
            else DEFAULT_ELEVATION_DEGREES
        )
        azimuth = (
            value_to_azimuth(values[DIRECTION_AZIMUTH_KEY])
            if DIRECTION_AZIMUTH_KEY in values
            else DEFAULT_AZIMUTH_DEGREES
        )
        self._set_direction_display(elevation, azimuth)
        hue = (
            value_to_hue_degrees(values[COLOR_HUE_KEY])
            if COLOR_HUE_KEY in values
            else DEFAULT_HUE_DEGREES
        )
        strength = (
            value_to_strength_percent(values[COLOR_SATURATION_KEY])
            if COLOR_SATURATION_KEY in values
            else DEFAULT_STRENGTH_PERCENT
        )
        self._set_color_display(hue, strength)
        if self._color_field is not None:
            self._color_field.set_enabled(
                bool(values.get("LE_Flare_SunColorOverride", False))
            )
        if self._dome is not None:
            self._dome.set_enabled(
                bool(values.get("LE_Flare_SunDirectionOverride", False))
            )
        self._refresh_sync_status()

    def refresh_favorites(self) -> None:
        tree = getattr(self, "favorites_tree", None)
        if tree is None:
            return
        selected = self._selected_favorite_id()
        query = self._search_var.get().strip().casefold()
        for item in tree.get_children():
            tree.delete(item)
        for favorite in self.plugin.favorites.favorites:
            if query and query not in favorite.name.casefold():
                continue
            tree.insert(
                "",
                tk.END,
                iid=favorite.favorite_id,
                values=(
                    favorite.name,
                    self._format_last_used(favorite.last_used_at),
                ),
            )
        if selected and tree.exists(selected):
            tree.selection_set(selected)
        self._refresh_favorite_actions()

    def refresh_texts(self) -> None:
        for widget, key in list(self._texts):
            if widget.winfo_exists():
                widget.configure(text=self.tr(key))
        self.notebook.tab(
            0,
            text=self.tr("plugins.umhl_lighting_enhancer.tab.light"),
        )
        self.notebook.tab(
            1,
            text=self.tr(
                "plugins.umhl_lighting_enhancer.tab.backlight"
            ),
        )
        self.notebook.tab(
            2,
            text=self.tr("plugins.umhl_lighting_enhancer.tab.presets"),
        )
        self._refresh_parameter_labels()
        self._refresh_sun_labels()
        for section in SECTIONS:
            self._section_labels[section.section_id] = self.tr(
                section.label_key
            )
            frame = self._section_pages.get(section.section_id)
            if frame is not None:
                frame.configure(text=self._section_labels[section.section_id])
        for key in self._switch_text_vars:
            self._update_switch_text(key)
        self.favorites_tree.heading(
            "name",
            text=self.tr("plugins.umhl_lighting_enhancer.favorites.name"),
        )
        self.favorites_tree.heading(
            "last_used",
            text=self.tr(
                "plugins.umhl_lighting_enhancer.favorites.last_used"
            ),
        )
        if self._dome is not None:
            elevation, azimuth = self._direction_values()
            self._set_direction_display(elevation, azimuth)
        if self._color_field is not None:
            hue, strength = self._color_values()
            self._set_color_display(hue, strength)
        self._refresh_sync_status()
        self.refresh_favorites()
        self._favorites_status_var.set(
            self.tr("plugins.umhl_lighting_enhancer.favorites.hint")
        )

    def apply_theme(self, palette: Any) -> None:
        self._palette = palette
        self.section_scroll.apply_palette(palette)
        self.backlight_scroll.apply_palette(palette)
        if self._dome is not None:
            self._dome.apply_palette(palette)
        if self._color_field is not None:
            self._color_field.apply_palette(palette)
        self._refresh_color_swatch(palette)

    def _build_controls_page(self) -> None:
        page = self.controls_page
        page.columnconfigure(0, weight=1)
        page.rowconfigure(0, weight=1)
        self.light_scroll = VerticalScrolledFrame(page)
        self.light_scroll.grid(row=0, column=0, sticky="nsew")
        self.section_scroll = self.light_scroll
        body = self.light_scroll.body
        body.columnconfigure(0, weight=1)
        for row, section_id in enumerate(
            ("main", "sun_override", "flare")
        ):
            section = next(
                item for item in SECTIONS
                if item.section_id == section_id
            )
            self._section_labels[section_id] = self.tr(
                section.label_key
            )
            card = ttk.LabelFrame(
                body,
                text=self._section_labels[section_id],
            )
            card.grid(
                row=row,
                column=0,
                sticky="ew",
                padx=3,
                pady=2,
            )
            card.columnconfigure(0, weight=1)
            self._section_pages[section_id] = card
            self._build_section(card, section_id)
        self._active_section = "main"
        self.widget.after_idle(self._layout_sun_override)

    def _build_backlight_page(self) -> None:
        page = self.backlight_page
        page.columnconfigure(0, weight=1)
        page.rowconfigure(0, weight=1)
        self.backlight_scroll = VerticalScrolledFrame(page)
        self.backlight_scroll.grid(row=0, column=0, sticky="nsew")
        body = self.backlight_scroll.body
        body.columnconfigure(0, weight=1)
        section = next(
            item for item in SECTIONS
            if item.section_id == "backlight"
        )
        card = ttk.LabelFrame(
            body,
            text=self.tr(section.label_key),
        )
        card.grid(row=0, column=0, sticky="ew", padx=3, pady=3)
        card.columnconfigure(0, weight=1)
        self._section_pages["backlight"] = card
        self._build_section(card, "backlight")

    def _build_section(self, parent: ttk.Frame, section_id: str) -> None:
        if section_id == "sun_override":
            self._build_sun_override_section(parent)
            return
        rows: list[ttk.Frame] = []
        for spec in parameters_for_section(section_id):
            rows.append(self._build_parameter_row(parent, spec))
        self._section_rows[section_id] = rows
        self._layout_section_rows(section_id, 900)

    def _build_parameter_row(
        self,
        parent: ttk.Frame,
        spec: UMHLParameter,
    ) -> ttk.Frame:
        row = ttk.Frame(parent)
        row.columnconfigure(1, weight=1)
        label = ttk.Label(
            row,
            text=self._parameter_label(spec),
            wraplength=240,
            justify="left",
        )
        label.grid(row=0, column=0, sticky="w", padx=(5, 3), pady=0)
        self._parameter_labels[spec.key] = label
        if spec.kind == "bool":
            variable = tk.BooleanVar(value=False)
            self._bool_vars[spec.key] = variable
            text_var = tk.StringVar(
                value=self.tr(
                    "plugins.umhl_lighting_enhancer.switch.off"
                )
            )
            self._switch_text_vars[spec.key] = text_var
            variable.trace_add(
                "write",
                lambda *_args, key=spec.key: self._update_switch_text(key),
            )
            control = ttk.Checkbutton(
                row,
                variable=variable,
                textvariable=text_var,
                command=lambda key=spec.key, var=variable: self._on_bool(
                    key,
                    bool(var.get()),
                ),
            )
            control.grid(row=0, column=1, sticky="w", padx=3, pady=0)
        else:
            variable = tk.DoubleVar(value=0.0)
            value_var = tk.StringVar(value="—")
            self._float_vars[spec.key] = variable
            self._float_value_vars[spec.key] = value_var
            control = PositionScale(
                row,
                from_=0.0,
                to=1.0,
                variable=variable,
                command=lambda value, key=spec.key: self._on_float(
                    key,
                    float(value),
                ),
            )
            control.grid(row=0, column=1, sticky="ew", padx=3, pady=0)
            control.bind(
                "<ButtonRelease-1>",
                lambda _event, key=spec.key: self._flush_float(key),
            )
            ttk.Label(
                row,
                textvariable=value_var,
                width=5,
                anchor="e",
            ).grid(row=0, column=2, sticky="e", padx=(2, 5))
        self._parameter_controls[spec.key] = control
        self._parameter_rows[spec.key] = row
        return row

    def _build_sun_override_section(self, parent: ttk.Frame) -> None:
        parent.columnconfigure(0, weight=1)
        parent.rowconfigure(1, weight=1)
        self._sun_compact_bar = ttk.Frame(parent)
        self._sun_compact_bar.columnconfigure(2, weight=1)
        self._sun_color_button = self._remember(
            ttk.Button(
                self._sun_compact_bar,
                text=self.tr(
                    "plugins.umhl_lighting_enhancer.sun.tabs.color"
                ),
                command=lambda: self._select_sun_tab("color"),
                width=9,
            ),
            "plugins.umhl_lighting_enhancer.sun.tabs.color",
        )
        self._sun_color_button.grid(row=0, column=0, padx=(2, 1))
        self._sun_direction_button = self._remember(
            ttk.Button(
                self._sun_compact_bar,
                text=self.tr(
                    "plugins.umhl_lighting_enhancer.sun.tabs.direction"
                ),
                command=lambda: self._select_sun_tab("direction"),
                width=9,
            ),
            "plugins.umhl_lighting_enhancer.sun.tabs.direction",
        )
        self._sun_direction_button.grid(row=0, column=1, padx=(1, 2))
        self._update_sun_tab_styles()

        self._sun_color_panel = self._build_color_panel(parent)
        self._sun_direction_panel = self._build_direction_panel(parent)
        self._set_color_display(
            DEFAULT_HUE_DEGREES,
            DEFAULT_STRENGTH_PERCENT,
        )
        self._set_direction_display(
            DEFAULT_ELEVATION_DEGREES,
            DEFAULT_AZIMUTH_DEGREES,
        )
        self.widget.after_idle(self._layout_sun_override)

    def _build_color_panel(self, parent: ttk.Frame) -> ttk.Frame:
        panel = ttk.Frame(parent)
        panel.columnconfigure(0, weight=1)
        self._color_rail_frame = ttk.Frame(panel)
        self._color_switch_row = self._build_parameter_row(
            self._color_rail_frame,
            PARAMETERS_BY_KEY["LE_Flare_SunColorOverride"],
        )
        self._color_switch_row.grid(row=0, column=0, sticky="ew")
        self._color_meta_frame = ttk.Frame(self._color_rail_frame)
        self._color_meta_frame.grid(
            row=1,
            column=0,
            sticky="ew",
            pady=(1, 0),
        )
        self._color_meta_frame.columnconfigure(1, weight=1)
        self._color_swatch = tk.Canvas(
            self._color_meta_frame,
            width=42,
            height=18,
            highlightthickness=1,
            bd=0,
        )
        self._color_swatch.grid(row=0, column=0, padx=(1, 4))
        self._color_swatch_item = self._color_swatch.create_rectangle(
            1,
            1,
            41,
            17,
            fill=color_for(self._color_hue, self._color_strength),
            outline="",
        )
        self._color_readout_label = ttk.Label(
            self._color_meta_frame,
            textvariable=self._color_readout_var,
            style="Secondary.TLabel",
        )
        self._color_readout_label.grid(row=0, column=1, sticky="w")

        self._color_visual_frame = ttk.Frame(panel)
        self._color_visual_frame.columnconfigure(0, weight=1)
        self._color_visual_frame.rowconfigure(0, weight=1)
        self._color_field = SunColorField(
            self._color_visual_frame,
            on_change=self._on_color_drag,
            translate=self.tr,
            height=64,
        )
        self._color_field.grid(row=0, column=0, sticky="nsew")

        self._color_footer_frame = ttk.Frame(panel)
        self._color_footer_frame.columnconfigure(0, weight=1)
        self._color_preset_frame = ttk.Frame(self._color_footer_frame)
        self._color_preset_frame.grid(row=0, column=0, sticky="w")
        for index, (preset_key, hue, color) in enumerate(PRESET_HUES):
            foreground = "#111111" if color in {
                "#ffd23f",
                "#34d058",
                "#22d3d3",
            } else "#ffffff"
            button = tk.Button(
                self._color_preset_frame,
                text=self.tr(
                    "plugins.umhl_lighting_enhancer.color.preset."
                    f"{preset_key}"
                ),
                bg=color,
                activebackground=color,
                fg=foreground,
                activeforeground=foreground,
                bd=0,
                relief="flat",
                width=3,
                command=lambda value=hue: self._on_color_preset(value),
                highlightthickness=1,
            )
            button.grid(row=0, column=index, padx=1)
            self._color_preset_buttons.append(button)
            self._remember(
                button,
                "plugins.umhl_lighting_enhancer.color.preset."
                f"{preset_key}",
            )
        self._color_hint = ttk.Label(
            panel,
            text=self.tr("plugins.umhl_lighting_enhancer.color.hint"),
            style="Secondary.TLabel",
            wraplength=320,
            justify="left",
        )
        self._remember(
            self._color_hint,
            "plugins.umhl_lighting_enhancer.color.hint",
        )
        self._color_rail_frame.grid(
            row=0,
            column=0,
            sticky="ew",
            padx=2,
        )
        self._color_visual_frame.grid(
            row=1,
            column=0,
            sticky="nsew",
            padx=3,
            pady=(1, 2),
        )
        self._color_footer_frame.grid(
            row=2,
            column=0,
            sticky="ew",
            padx=3,
            pady=(0, 2),
        )
        self._color_hint.grid(
            row=3,
            column=0,
            sticky="w",
            padx=6,
            pady=(0, 2),
        )
        return panel

    def _build_direction_panel(self, parent: ttk.Frame) -> ttk.Frame:
        panel = ttk.Frame(parent)
        panel.columnconfigure(0, weight=1)
        self._direction_rail_frame = ttk.Frame(panel)
        self._direction_switch_row = self._build_parameter_row(
            self._direction_rail_frame,
            PARAMETERS_BY_KEY["LE_Flare_SunDirectionOverride"],
        )
        self._direction_switch_row.grid(row=0, column=0, sticky="ew")
        self._direction_visual_frame = None
        self._direction_footer_frame = ttk.Frame(panel)
        self._direction_footer_frame.columnconfigure(0, weight=1)
        elevation_row = self._build_direction_slider_row(
            self._direction_footer_frame,
            key=DIRECTION_ELEVATION_KEY,
            variable=self._direction_elevation_var,
            value_var=self._direction_elevation_text,
            from_=-90.0,
            to=90.0,
        )
        elevation_row.grid(
            row=0,
            column=0,
            sticky="ew",
            padx=2,
            pady=0,
        )
        azimuth_row = self._build_direction_slider_row(
            self._direction_footer_frame,
            key=DIRECTION_AZIMUTH_KEY,
            variable=self._direction_azimuth_var,
            value_var=self._direction_azimuth_text,
            from_=-180.0,
            to=180.0,
        )
        azimuth_row.grid(
            row=1,
            column=0,
            sticky="ew",
            padx=2,
            pady=0,
        )
        self._sun_slider_rows = [elevation_row, azimuth_row]
        self._sun_hint = ttk.Label(
            panel,
            text=self.tr("plugins.umhl_lighting_enhancer.dome.hint"),
            style="Secondary.TLabel",
            wraplength=320,
            justify="left",
        )
        self._remember(
            self._sun_hint,
            "plugins.umhl_lighting_enhancer.dome.hint",
        )
        self._direction_rail_frame.grid(
            row=0,
            column=0,
            sticky="ew",
            padx=2,
        )
        self._direction_footer_frame.grid(
            row=1,
            column=0,
            sticky="ew",
            padx=2,
            pady=0,
        )
        self._sun_hint.grid(
            row=2,
            column=0,
            sticky="w",
            padx=6,
            pady=(0, 2),
        )
        return panel

    def _layout_sun_override(self) -> None:
        if (
            self._sun_color_panel is None
            or self._sun_direction_panel is None
            or self._sun_compact_bar is None
        ):
            return
        self._sun_layout_mode = "stacked"
        parent = self._sun_color_panel.master
        parent.columnconfigure(0, weight=1)
        parent.columnconfigure(1, weight=0)
        self._sun_compact_bar.grid(
            row=0,
            column=0,
            sticky="ew",
            pady=(0, 1),
        )
        if self._color_field is not None:
            self._color_field.configure(height=64)
        self._layout_color_contents("vertical")
        self._layout_direction_contents("vertical")
        if self._sun_hint is not None:
            self._sun_hint.grid_remove()
        if self._color_hint is not None:
            self._color_hint.grid_remove()
        self._apply_sun_tab_visibility()
        self._refresh_sun_labels()

    def _layout_color_contents(self, mode: str) -> None:
        panel = self._sun_color_panel
        if panel is None:
            return
        for widget in (
            self._color_rail_frame,
            self._color_visual_frame,
            self._color_footer_frame,
            self._color_hint,
        ):
            if widget is not None:
                widget.grid_remove()
        for column in (0, 1):
            panel.columnconfigure(column, weight=0)
        for row in (0, 1, 2, 3):
            panel.rowconfigure(row, weight=0)
        self._set_switch_layout(
            "LE_Flare_SunColorOverride",
            stacked=mode == "horizontal",
        )
        if self._color_meta_frame is not None:
            for column in (0, 1):
                self._color_meta_frame.columnconfigure(column, weight=0)
        if mode == "horizontal":
            panel.columnconfigure(0, weight=3, minsize=140)
            panel.columnconfigure(1, weight=2, minsize=100)
            panel.rowconfigure(0, weight=1)
            if self._color_visual_frame is not None:
                self._color_visual_frame.grid(
                    row=0,
                    column=0,
                    sticky="nsew",
                    padx=(2, 1),
                    pady=0,
                )
            if self._color_rail_frame is not None:
                self._color_rail_frame.grid(
                    row=0,
                    column=1,
                    sticky="nsew",
                    padx=(1, 2),
                    pady=0,
                )
            if self._color_footer_frame is not None:
                self._color_footer_frame.grid(
                    row=1,
                    column=0,
                    columnspan=2,
                    sticky="ew",
                    padx=2,
                    pady=(0, 1),
                )
            if self._color_meta_frame is not None:
                self._color_meta_frame.columnconfigure(0, weight=1)
            if self._color_swatch is not None:
                self._color_swatch.grid_configure(
                    row=0,
                    column=0,
                    sticky="w",
                    padx=(0, 0),
                )
            if self._color_readout_label is not None:
                self._color_readout_label.grid_configure(
                    row=1,
                    column=0,
                    sticky="w",
                    pady=(1, 0),
                )
                self._color_readout_label.configure(wraplength=95)
            for index, button in enumerate(self._color_preset_buttons):
                button.grid_configure(
                    row=0,
                    column=index,
                    sticky="",
                    padx=1,
                    pady=0,
                )
            if self._color_preset_frame is not None:
                self._color_preset_frame.columnconfigure(0, weight=0)
                self._color_preset_frame.columnconfigure(1, weight=0)
        else:
            panel.columnconfigure(0, weight=1)
            panel.rowconfigure(1, weight=1)
            if self._color_rail_frame is not None:
                self._color_rail_frame.grid(
                    row=0,
                    column=0,
                    sticky="ew",
                    padx=2,
                )
            if self._color_visual_frame is not None:
                self._color_visual_frame.grid(
                    row=1,
                    column=0,
                    sticky="nsew",
                    padx=3,
                    pady=(1, 2),
                )
            if self._color_footer_frame is not None:
                self._color_footer_frame.grid(
                    row=2,
                    column=0,
                    sticky="ew",
                    padx=3,
                    pady=(0, 2),
                )
            if self._color_hint is not None:
                self._color_hint.grid(
                    row=3,
                    column=0,
                    sticky="w",
                    padx=6,
                    pady=(0, 2),
                )
            if self._color_meta_frame is not None:
                self._color_meta_frame.columnconfigure(1, weight=1)
            if self._color_swatch is not None:
                self._color_swatch.grid_configure(
                    row=0,
                    column=0,
                    sticky="w",
                    padx=(1, 4),
                )
            if self._color_readout_label is not None:
                self._color_readout_label.grid_configure(
                    row=0,
                    column=1,
                    sticky="w",
                    pady=0,
                )
                self._color_readout_label.configure(wraplength=400)
            for index, button in enumerate(self._color_preset_buttons):
                button.grid_configure(
                    row=0,
                    column=index,
                    sticky="",
                    padx=1,
                    pady=0,
                )
            if self._color_preset_frame is not None:
                self._color_preset_frame.columnconfigure(0, weight=0)
                self._color_preset_frame.columnconfigure(1, weight=0)

    def _layout_direction_contents(self, mode: str) -> None:
        panel = self._sun_direction_panel
        if panel is None:
            return
        for widget in (
            self._direction_rail_frame,
            self._direction_visual_frame,
            self._direction_footer_frame,
            self._sun_hint,
        ):
            if widget is not None:
                widget.grid_remove()
        for column in (0, 1):
            panel.columnconfigure(column, weight=0)
        for row in (0, 1, 2, 3):
            panel.rowconfigure(row, weight=0)
        self._set_switch_layout(
            "LE_Flare_SunDirectionOverride",
            stacked=mode == "horizontal",
        )
        if self._direction_footer_frame is not None:
            for column in (0, 1):
                self._direction_footer_frame.columnconfigure(
                    column,
                    weight=0,
                )
        if mode == "horizontal":
            panel.columnconfigure(0, weight=3, minsize=140)
            panel.columnconfigure(1, weight=2, minsize=100)
            panel.rowconfigure(0, weight=1)
            if self._direction_visual_frame is not None:
                self._direction_visual_frame.grid(
                    row=0,
                    column=0,
                    sticky="nsew",
                    padx=(2, 1),
                    pady=0,
                )
            if self._direction_rail_frame is not None:
                self._direction_rail_frame.grid(
                    row=0,
                    column=1,
                    sticky="nsew",
                    padx=(1, 2),
                    pady=0,
                )
            if self._direction_readout_label is not None:
                self._direction_readout_label.configure(wraplength=95)
            if self._direction_footer_frame is not None:
                self._direction_footer_frame.grid(
                    row=1,
                    column=0,
                    columnspan=2,
                    sticky="ew",
                    padx=2,
                    pady=(0, 1),
                )
                self._direction_footer_frame.columnconfigure(0, weight=1)
                self._direction_footer_frame.columnconfigure(1, weight=1)
            for index, row in enumerate(self._sun_slider_rows):
                row.grid_configure(
                    row=0,
                    column=index,
                    sticky="ew",
                    padx=1,
                    pady=0,
                )
        else:
            panel.columnconfigure(0, weight=1)
            panel.rowconfigure(1, weight=1)
            if self._direction_rail_frame is not None:
                self._direction_rail_frame.grid(
                    row=0,
                    column=0,
                    sticky="ew",
                    padx=2,
                )
            if self._direction_visual_frame is not None:
                self._direction_visual_frame.grid(
                    row=1,
                    column=0,
                    sticky="nsew",
                    padx=3,
                    pady=(1, 1),
                )
            if self._direction_readout_label is not None:
                self._direction_readout_label.configure(wraplength=400)
            if self._direction_footer_frame is not None:
                self._direction_footer_frame.grid(
                    row=2,
                    column=0,
                    sticky="ew",
                    padx=2,
                )
                self._direction_footer_frame.columnconfigure(0, weight=1)
            for index, row in enumerate(self._sun_slider_rows):
                row.grid_configure(
                    row=index,
                    column=0,
                    sticky="ew",
                    padx=2,
                    pady=0,
                )
            if self._sun_hint is not None:
                self._sun_hint.grid(
                    row=3,
                    column=0,
                    sticky="w",
                    padx=6,
                    pady=(0, 2),
                )

    def _set_switch_layout(self, key: str, *, stacked: bool) -> None:
        row = self._parameter_rows.get(key)
        label = self._parameter_labels.get(key)
        control = self._parameter_controls.get(key)
        if row is None or label is None or control is None:
            return
        row.columnconfigure(0, weight=1)
        row.columnconfigure(1, weight=0 if stacked else 1)
        if stacked:
            label.grid_configure(
                row=0,
                column=0,
                columnspan=2,
                sticky="w",
                padx=(2, 2),
                pady=0,
            )
            label.configure(wraplength=100)
            control.grid_configure(
                row=1,
                column=0,
                columnspan=2,
                sticky="w",
                padx=(2, 2),
                pady=0,
            )
        else:
            label.grid_configure(
                row=0,
                column=0,
                columnspan=1,
                sticky="w",
                padx=(5, 3),
                pady=0,
            )
            label.configure(wraplength=240)
            control.grid_configure(
                row=0,
                column=1,
                columnspan=1,
                sticky="w",
                padx=3,
                pady=0,
            )

    def _refresh_sun_labels(self) -> None:
        compact = self._sun_layout_mode != "wide"

        def set_label(key: str, compact_key: str) -> None:
            label = self._parameter_labels.get(key)
            if label is None:
                return
            spec = PARAMETERS_BY_KEY.get(key)
            full_text = (
                self._parameter_label(spec)
                if spec is not None
                else key
            )
            label.configure(
                text=self.tr(compact_key) if compact else full_text
            )

        set_label(
            "LE_Flare_SunColorOverride",
            "plugins.umhl_lighting_enhancer.compact.color_switch",
        )
        set_label(
            "LE_Flare_SunDirectionOverride",
            "plugins.umhl_lighting_enhancer.compact.direction_switch",
        )
        set_label(
            DIRECTION_ELEVATION_KEY,
            "plugins.umhl_lighting_enhancer.compact.height",
        )
        set_label(
            DIRECTION_AZIMUTH_KEY,
            "plugins.umhl_lighting_enhancer.compact.azimuth",
        )

    def _select_sun_tab(self, tab: str) -> None:
        if tab not in {"color", "direction"}:
            return
        self._sun_active_tab = tab
        self._update_sun_tab_styles()
        self._apply_sun_tab_visibility()

    def _update_sun_tab_styles(self) -> None:
        if self._sun_color_button is not None:
            self._sun_color_button.configure(
                style=(
                    "PluginTabActive.TButton"
                    if self._sun_active_tab == "color"
                    else "PluginTab.TButton"
                )
            )
        if self._sun_direction_button is not None:
            self._sun_direction_button.configure(
                style=(
                    "PluginTabActive.TButton"
                    if self._sun_active_tab == "direction"
                    else "PluginTab.TButton"
                )
            )

    def _apply_sun_tab_visibility(self) -> None:
        if (
            self._sun_color_panel is None
            or self._sun_direction_panel is None
        ):
            return
        if self._sun_layout_mode == "wide":
            return
        self._sun_color_panel.grid_remove()
        self._sun_direction_panel.grid_remove()
        panel = (
            self._sun_color_panel
            if self._sun_active_tab == "color"
            else self._sun_direction_panel
        )
        panel.grid(
            row=1,
            column=0,
            sticky="nsew",
            padx=2,
            pady=1,
        )

    def _build_direction_slider_row(
        self,
        parent: ttk.Frame,
        *,
        key: str,
        variable: tk.DoubleVar,
        value_var: tk.StringVar,
        from_: float,
        to: float,
    ) -> ttk.Frame:
        spec = PARAMETERS_BY_KEY[key]
        slider_row = ttk.Frame(parent)
        slider_row.columnconfigure(1, weight=1)
        label = ttk.Label(
            slider_row,
            text=self._parameter_label(spec),
            wraplength=260,
            justify="left",
        )
        label.grid(row=0, column=0, sticky="w", padx=(5, 3), pady=0)
        self._parameter_labels[spec.key] = label
        scale_class = (
            CyclicPositionScale
            if key == DIRECTION_AZIMUTH_KEY
            else PositionScale
        )
        scale = scale_class(
            slider_row,
            from_=from_,
            to=to,
            variable=variable,
            command=self._on_direction_slider,
        )
        scale.grid(row=0, column=1, sticky="ew", padx=3, pady=0)
        scale.bind(
            "<ButtonRelease-1>",
            lambda _event: self._flush_direction(),
        )
        ttk.Label(
            slider_row,
            textvariable=value_var,
            width=11,
            anchor="e",
        ).grid(row=0, column=2, sticky="e", padx=(2, 5))
        self._parameter_rows[key] = slider_row
        return slider_row

    def _layout_section_rows(self, section_id: str, width: int) -> None:
        rows = self._section_rows.get(section_id, [])
        if not rows:
            return
        page = self._section_pages[section_id]
        columns = 2 if width >= 560 else 1
        state = (columns, int(width))
        if self._section_layout_state.get(section_id) == state:
            return
        self._section_layout_state[section_id] = state
        self._section_columns[section_id] = columns
        for column in (0, 1):
            page.columnconfigure(column, weight=1 if column < columns else 0)
        for index, row in enumerate(rows):
            row.grid(
                row=index // columns,
                column=index % columns,
                sticky="ew",
                padx=3,
                pady=0,
            )
        self._refresh_parameter_labels()
    def _show_section(self, section_id: str) -> None:
        if section_id not in self._section_pages:
            return
        self._active_section = section_id
        if section_id == "backlight":
            self.notebook.select(self.backlight_page)
        else:
            self.notebook.select(self.controls_page)
        if section_id == "sun_override":
            self.widget.after_idle(self._layout_sun_override)

    def _on_bool(self, key: str, value: bool) -> None:
        self._known_keys.add(key)
        variable = self._bool_vars.get(key)
        if variable is not None and bool(variable.get()) != bool(value):
            variable.set(bool(value))
        self._update_switch_text(key)
        self.plugin.set_bool(key, value)
        if key == "LE_Flare_SunDirectionOverride" and self._dome is not None:
            self._dome.set_enabled(bool(value))
        if key == "LE_Flare_SunColorOverride" and self._color_field is not None:
            self._color_field.set_enabled(bool(value))
        self._refresh_sync_status()

    def _update_switch_text(self, key: str) -> None:
        variable = self._bool_vars.get(key)
        text_var = self._switch_text_vars.get(key)
        if variable is None or text_var is None:
            return
        text_var.set(
            self.tr(
                "plugins.umhl_lighting_enhancer.switch.on"
                if variable.get()
                else "plugins.umhl_lighting_enhancer.switch.off"
            )
        )

    def _color_values(self) -> tuple[float, float]:
        return (
            max(0.0, min(360.0, self._color_hue)),
            max(0.0, min(100.0, self._color_strength)),
        )

    def _set_color_display(
        self,
        hue_degrees: float,
        strength_percent: float,
    ) -> None:
        self._color_hue = max(0.0, min(360.0, float(hue_degrees)))
        self._color_strength = max(
            0.0,
            min(100.0, float(strength_percent)),
        )
        self._color_readout_var.set(
            self.tr(
                "plugins.umhl_lighting_enhancer.color.readout",
                hue=round(self._color_hue),
                strength=round(self._color_strength),
            )
        )
        if self._color_field is not None:
            self._color_field.set_color(
                self._color_hue,
                self._color_strength,
            )
        self._refresh_color_swatch()

    def _refresh_color_swatch(self, palette: Any = None) -> None:
        if self._color_swatch is None or self._color_swatch_item is None:
            return
        palette = palette or self._palette
        self._color_swatch.configure(
            bg=palette.bg_input if palette is not None else "#15171e",
            highlightbackground=(
                palette.border if palette is not None else "#363a47"
            ),
        )
        self._color_swatch.itemconfigure(
            self._color_swatch_item,
            fill=color_for(self._color_hue, self._color_strength),
        )

    def _on_color_drag(self, hue: float, strength: float) -> None:
        self._set_color_display(hue, strength)
        self._queue_color(hue, strength)

    def _on_color_preset(self, hue: float) -> None:
        self._set_color_display(hue, 100.0)
        self._queue_color(hue, 100.0)

    def _queue_color(self, hue: float, strength: float) -> None:
        self._color_pending = (hue, strength)
        now = time.monotonic()
        last = self._color_last_send
        if now - last >= 1.0 / 30.0:
            self._flush_color()
        elif self._color_after_id is None:
            self._color_after_id = self.host.schedule_ui(
                max(1, int((1.0 / 30.0 - (now - last)) * 1000)),
                self._flush_color,
            )

    def _flush_color(self) -> None:
        after_id = self._color_after_id
        self._color_after_id = None
        if after_id:
            self.host.cancel_ui(after_id)
        pending = self._color_pending
        self._color_pending = None
        if pending is None:
            return
        self._color_last_send = time.monotonic()
        self._known_keys.update({COLOR_HUE_KEY, COLOR_SATURATION_KEY})
        self.plugin.set_color(*pending)
        self._refresh_sync_status()

    def _direction_values(self) -> tuple[float, float]:
        try:
            elevation = float(self._direction_elevation_var.get())
        except (tk.TclError, ValueError):
            elevation = DEFAULT_ELEVATION_DEGREES
        try:
            azimuth = float(self._direction_azimuth_var.get())
        except (tk.TclError, ValueError):
            azimuth = DEFAULT_AZIMUTH_DEGREES
        return (
            max(-90.0, min(90.0, elevation)),
            max(-180.0, min(180.0, azimuth)),
        )

    def _set_direction_display(
        self,
        elevation: float,
        azimuth: float,
    ) -> None:
        elevation = max(-90.0, min(90.0, float(elevation)))
        azimuth = max(-180.0, min(180.0, float(azimuth)))
        self._direction_syncing = True
        try:
            self._direction_elevation_var.set(elevation)
            self._direction_azimuth_var.set(azimuth)
        finally:
            self._direction_syncing = False
        self._direction_elevation_text.set(f"{elevation:.0f}°")
        azimuth_percent = ((azimuth + 180.0) / 360.0) * 100.0
        self._direction_azimuth_text.set(
            f"{azimuth_percent:.0f}% · {azimuth:.0f}°"
        )
        self._direction_readout_var.set(
            self.tr(
                "plugins.umhl_lighting_enhancer.dome.readout",
                azimuth=round(azimuth),
                elevation=round(elevation),
            )
        )
        if self._dome is not None:
            self._dome.set_direction(elevation, azimuth)

    def _on_direction_slider(self, _value: str | None = None) -> None:
        if self._direction_syncing:
            return
        elevation, azimuth = self._direction_values()
        self._set_direction_display(elevation, azimuth)
        self._queue_direction(elevation, azimuth)

    def _on_direction_drag(self, elevation: float, azimuth: float) -> None:
        self._set_direction_display(elevation, azimuth)
        self._queue_direction(elevation, azimuth)

    def _queue_direction(self, elevation: float, azimuth: float) -> None:
        self._direction_pending = (elevation, azimuth)
        now = time.monotonic()
        last = self._direction_last_send
        if now - last >= 1.0 / 30.0:
            self._flush_direction()
        elif self._direction_after_id is None:
            self._direction_after_id = self.host.schedule_ui(
                max(1, int((1.0 / 30.0 - (now - last)) * 1000)),
                self._flush_direction,
            )

    def _flush_direction(self) -> None:
        after_id = self._direction_after_id
        self._direction_after_id = None
        if after_id:
            self.host.cancel_ui(after_id)
        pending = self._direction_pending
        self._direction_pending = None
        if pending is None:
            return
        self._direction_last_send = time.monotonic()
        self._known_keys.update(
            {DIRECTION_ELEVATION_KEY, DIRECTION_AZIMUTH_KEY}
        )
        self.plugin.set_direction(*pending)
        self._refresh_sync_status()

    def _on_float(self, key: str, value: float) -> None:
        self._float_value_vars[key].set(f"{value:.2f}")
        self._pending_float_values[key] = value
        now = time.monotonic()
        last = self._last_float_send.get(key, 0.0)
        if now - last >= 1.0 / 30.0:
            self._flush_float(key)
        elif key not in self._float_after_ids:
            self._float_after_ids[key] = self.host.schedule_ui(
                max(1, int((1.0 / 30.0 - (now - last)) * 1000)),
                lambda: self._flush_float(key),
            )

    def _flush_float(self, key: str) -> None:
        after_id = self._float_after_ids.pop(key, None)
        if after_id:
            self.host.cancel_ui(after_id)
        value = self._pending_float_values.pop(key, None)
        if value is None:
            return
        self._last_float_send[key] = time.monotonic()
        self._known_keys.add(key)
        self.plugin.set_float(key, value)
        self._refresh_sync_status()

    def _apply_defaults(self) -> None:
        self.plugin.apply_defaults()

    def _build_favorites_page(self) -> None:
        page = self.favorites_page
        page.columnconfigure(0, weight=1)
        page.rowconfigure(2, weight=1)
        toolbar = ttk.Frame(page)
        toolbar.grid(row=0, column=0, sticky="ew", padx=5, pady=(5, 3))
        toolbar.columnconfigure(1, weight=1)
        self._remember(
            ttk.Label(
                toolbar,
                text=self.tr(
                    "plugins.umhl_lighting_enhancer.favorites.search"
                ),
            ),
            "plugins.umhl_lighting_enhancer.favorites.search",
        ).grid(row=0, column=0, sticky="w", padx=(0, 4))
        search_entry = ttk.Entry(toolbar, textvariable=self._search_var)
        search_entry.grid(row=0, column=1, sticky="ew", padx=(0, 5))
        self._search_var.trace_add(
            "write",
            lambda *_args: self.refresh_favorites(),
        )
        self._remember(
            ttk.Button(
                toolbar,
                text=self.tr(
                    "plugins.umhl_lighting_enhancer.favorites.save"
                ),
                command=self._save_current,
                style="Accent.TButton",
            ),
            "plugins.umhl_lighting_enhancer.favorites.save",
        ).grid(row=0, column=2, padx=2)
        self._remember(
            ttk.Button(
                toolbar,
                text=self.tr(
                    "plugins.umhl_lighting_enhancer.favorites.import"
                ),
                command=self._import_favorites,
            ),
            "plugins.umhl_lighting_enhancer.favorites.import",
        ).grid(row=0, column=3, padx=2)
        self._remember(
            ttk.Button(
                toolbar,
                text=self.tr(
                    "plugins.umhl_lighting_enhancer.favorites.export"
                ),
                command=self._export_favorites,
            ),
            "plugins.umhl_lighting_enhancer.favorites.export",
        ).grid(row=0, column=4, padx=2)

        actions = ttk.Frame(page)
        actions.grid(row=1, column=0, sticky="ew", padx=5, pady=2)
        for column in range(4):
            actions.columnconfigure(column, weight=1)
        self.apply_button = self._remember(
            ttk.Button(
                actions,
                text=self.tr(
                    "plugins.umhl_lighting_enhancer.favorites.apply"
                ),
                command=self._apply_selected,
            ),
            "plugins.umhl_lighting_enhancer.favorites.apply",
        )
        self.apply_button.grid(row=0, column=0, sticky="ew", padx=2)
        self.rename_button = self._remember(
            ttk.Button(
                actions,
                text=self.tr(
                    "plugins.umhl_lighting_enhancer.favorites.rename"
                ),
                command=self._rename_selected,
            ),
            "plugins.umhl_lighting_enhancer.favorites.rename",
        )
        self.rename_button.grid(row=0, column=1, sticky="ew", padx=2)
        self.duplicate_button = self._remember(
            ttk.Button(
                actions,
                text=self.tr(
                    "plugins.umhl_lighting_enhancer.favorites.duplicate"
                ),
                command=self._duplicate_selected,
            ),
            "plugins.umhl_lighting_enhancer.favorites.duplicate",
        )
        self.duplicate_button.grid(row=0, column=2, sticky="ew", padx=2)
        self.delete_button = self._remember(
            ttk.Button(
                actions,
                text=self.tr(
                    "plugins.umhl_lighting_enhancer.favorites.delete"
                ),
                command=self._delete_selected,
            ),
            "plugins.umhl_lighting_enhancer.favorites.delete",
        )
        self.delete_button.grid(row=0, column=3, sticky="ew", padx=2)

        table_frame = ttk.Frame(page)
        table_frame.grid(row=2, column=0, sticky="nsew", padx=5, pady=2)
        table_frame.columnconfigure(0, weight=1)
        table_frame.rowconfigure(0, weight=1)
        self.favorites_tree = ttk.Treeview(
            table_frame,
            columns=("name", "last_used"),
            show="headings",
            selectmode="browse",
        )
        self.favorites_tree.heading(
            "name",
            text=self.tr(
                "plugins.umhl_lighting_enhancer.favorites.name"
            ),
        )
        self.favorites_tree.heading(
            "last_used",
            text=self.tr(
                "plugins.umhl_lighting_enhancer.favorites.last_used"
            ),
        )
        self.favorites_tree.column("name", width=260, minwidth=140, stretch=True)
        self.favorites_tree.column(
            "last_used",
            width=150,
            minwidth=110,
            stretch=False,
        )
        scrollbar = ttk.Scrollbar(
            table_frame,
            orient=tk.VERTICAL,
            command=self.favorites_tree.yview,
        )
        self.favorites_tree.configure(yscrollcommand=scrollbar.set)
        self.favorites_tree.grid(row=0, column=0, sticky="nsew")
        scrollbar.grid(row=0, column=1, sticky="ns")
        self.favorites_tree.bind(
            "<<TreeviewSelect>>",
            self._refresh_favorite_actions,
        )
        self.favorites_tree.bind(
            "<Double-1>",
            lambda _event: self._apply_selected(),
        )
        self.favorites_tree.bind("<ButtonPress-1>", self._drag_start)
        self.favorites_tree.bind("<B1-Motion>", self._drag_motion)
        self.favorites_tree.bind("<ButtonRelease-1>", self._drag_release)
        ttk.Label(
            page,
            textvariable=self._favorites_status_var,
            style="Secondary.TLabel",
        ).grid(row=3, column=0, sticky="w", padx=7, pady=(1, 4))
        self._favorites_status_var.set(
            self.tr("plugins.umhl_lighting_enhancer.favorites.hint")
        )

    def _on_page_changed(self, _event: tk.Event | None = None) -> None:
        try:
            index = self.notebook.index(self.notebook.select())
        except tk.TclError:
            return
        page = self.page_id_at(index)
        self._active_section = (
            "backlight"
            if index == 1
            else "main"
        )
        if self._controls_workspace is not None:
            self._controls_workspace.set_preview_visible(index in (0, 1))
        self.host.set_plugin_page(self.plugin.manifest.plugin_id, page)

    def _select_page(self, page: str) -> None:
        self.notebook.select(self.page_index(page))
        if self._controls_workspace is not None:
            try:
                index = self.notebook.index(self.notebook.select())
            except tk.TclError:
                index = 0
            self._controls_workspace.set_preview_visible(index in (0, 1))

    def _refresh_sync_status(self) -> None:
        count = len(self._known_keys)
        total = len(PARAMETERS)
        if count >= total:
            self._sync_var.set(
                self.tr(
                    "plugins.umhl_lighting_enhancer.sync.complete",
                    count=count,
                )
            )
        else:
            self._sync_var.set(
                self.tr(
                    "plugins.umhl_lighting_enhancer.sync.waiting",
                    count=count,
                )
            )

    def _parameter_label(self, spec: UMHLParameter) -> str:
        translated = self.tr(spec.label_key)
        return spec.label if translated == spec.label_key else translated

    def _compact_parameter_label(self, spec: UMHLParameter) -> str:
        text = self._parameter_label(spec)
        for separator in ("（", " ("):
            if separator in text:
                text = text.split(separator, 1)[0]
        return text.rstrip("：: ")

    def _refresh_parameter_labels(self) -> None:
        for section_id in ("main", "flare", "backlight"):
            frame = self._section_pages.get(section_id)
            if frame is None:
                continue
            width = max(1, frame.winfo_width())
            compact = width < 340
            wraplength = max(74, width - 80)
            for spec in parameters_for_section(section_id):
                label = self._parameter_labels.get(spec.key)
                if label is None:
                    continue
                text = (
                    self._compact_parameter_label(spec)
                    if compact
                    else self._parameter_label(spec)
                )
                wrap = wraplength if compact else 240
                state = (text, wrap)
                if self._parameter_label_state.get(spec.key) == state:
                    continue
                self._parameter_label_state[spec.key] = state
                label.configure(
                    text=text,
                    wraplength=wrap,
                )

    def _save_current(self) -> None:
        values = self.plugin.snapshot_values()
        if values is None:
            messagebox.showinfo(
                self.tr(
                    "plugins.umhl_lighting_enhancer.favorites.title"
                ),
                self.tr(
                    "plugins.umhl_lighting_enhancer.sync.incomplete"
                ),
                parent=self.widget,
            )
            return
        name = simpledialog.askstring(
            self.tr("plugins.umhl_lighting_enhancer.favorites.save"),
            self.tr(
                "plugins.umhl_lighting_enhancer.favorites.enter_name"
            ),
            parent=self.widget,
        )
        if name is None:
            return
        try:
            favorite = self.plugin.favorites.add(name, values)
        except ValueError as exc:
            messagebox.showerror(
                self.tr(
                    "plugins.umhl_lighting_enhancer.favorites.error"
                ),
                str(exc),
                parent=self.widget,
            )
            return
        self._favorites_status_var.set(
            self.tr(
                "plugins.umhl_lighting_enhancer.favorites.saved",
                name=favorite.name,
            )
        )
        self.refresh_favorites()
        self.favorites_tree.selection_set(favorite.favorite_id)

    def _apply_selected(self) -> None:
        favorite = self._get_selected_favorite()
        if favorite is None:
            return
        self.plugin.apply_favorite(favorite)
        self._favorites_status_var.set(
            self.tr(
                "plugins.umhl_lighting_enhancer.favorites.applied",
                name=favorite.name,
            )
        )
        self.refresh_favorites()

    def _rename_selected(self) -> None:
        favorite = self._get_selected_favorite()
        if favorite is None:
            return
        name = simpledialog.askstring(
            self.tr(
                "plugins.umhl_lighting_enhancer.favorites.rename"
            ),
            self.tr(
                "plugins.umhl_lighting_enhancer.favorites.enter_name"
            ),
            initialvalue=favorite.name,
            parent=self.widget,
        )
        if name is None:
            return
        try:
            updated = self.plugin.favorites.rename(favorite.favorite_id, name)
        except ValueError as exc:
            messagebox.showerror(
                self.tr(
                    "plugins.umhl_lighting_enhancer.favorites.error"
                ),
                str(exc),
                parent=self.widget,
            )
            return
        self.refresh_favorites()
        self.favorites_tree.selection_set(updated.favorite_id)

    def _duplicate_selected(self) -> None:
        favorite = self._get_selected_favorite()
        if favorite is None:
            return
        duplicate = self.plugin.favorites.duplicate(favorite.favorite_id)
        self.refresh_favorites()
        self.favorites_tree.selection_set(duplicate.favorite_id)

    def _delete_selected(self) -> None:
        favorite = self._get_selected_favorite()
        if favorite is None:
            return
        if not messagebox.askyesno(
            self.tr(
                "plugins.umhl_lighting_enhancer.favorites.delete"
            ),
            self.tr(
                "plugins.umhl_lighting_enhancer.favorites.delete_confirm",
                name=favorite.name,
            ),
            parent=self.widget,
        ):
            return
        self.plugin.favorites.delete(favorite.favorite_id)
        self.refresh_favorites()

    def _import_favorites(self) -> None:
        selected = filedialog.askopenfilename(
            parent=self.widget,
            title=self.tr(
                "plugins.umhl_lighting_enhancer.favorites.import"
            ),
            filetypes=(("JSON", "*.json"), ("All files", "*.*")),
        )
        if not selected:
            return
        try:
            path = Path(selected)
            if path.stat().st_size > FAVORITES_IMPORT_MAX_BYTES:
                messagebox.showerror(
                    self.tr(
                        "plugins.umhl_lighting_enhancer.favorites.error"
                    ),
                    self.tr(
                        "plugins.umhl_lighting_enhancer.favorites."
                        "import_too_large"
                    ),
                    parent=self.widget,
                )
                return
            payload = read_json_object(path)
            count = self.plugin.favorites.import_payload(payload)
        except (OSError, ValueError, TypeError) as exc:
            messagebox.showerror(
                self.tr(
                    "plugins.umhl_lighting_enhancer.favorites.error"
                ),
                str(exc),
                parent=self.widget,
            )
            return
        self._favorites_status_var.set(
            self.tr(
                "plugins.umhl_lighting_enhancer.favorites.imported",
                count=count,
            )
        )
        self.refresh_favorites()

    def _export_favorites(self) -> None:
        selected = filedialog.asksaveasfilename(
            parent=self.widget,
            title=self.tr(
                "plugins.umhl_lighting_enhancer.favorites.export"
            ),
            defaultextension=".json",
            filetypes=(("JSON", "*.json"),),
            initialfile="UMHL-LightingEnhancer-favorites.json",
        )
        if not selected:
            return
        try:
            atomic_write_json(
                Path(selected),
                self.plugin.favorites.to_export_payload(),
            )
        except OSError as exc:
            messagebox.showerror(
                self.tr(
                    "plugins.umhl_lighting_enhancer.favorites.error"
                ),
                str(exc),
                parent=self.widget,
            )
            return
        self._favorites_status_var.set(
            self.tr(
                "plugins.umhl_lighting_enhancer.favorites.exported"
            )
        )

    def _get_selected_favorite(self) -> Favorite | None:
        favorite_id = self._selected_favorite_id()
        if not favorite_id:
            return None
        try:
            return self.plugin.favorites.get(favorite_id)
        except KeyError:
            return None

    def _selected_favorite_id(self) -> str:
        tree = getattr(self, "favorites_tree", None)
        if tree is None:
            return ""
        selection = tree.selection()
        return str(selection[0]) if selection else ""

    def _refresh_favorite_actions(self, _event: tk.Event | None = None) -> None:
        state = "normal" if self._selected_favorite_id() else "disabled"
        for button in (
            self.apply_button,
            self.rename_button,
            self.duplicate_button,
            self.delete_button,
        ):
            button.configure(state=state)

    def _format_last_used(self, value: str | None) -> str:
        if not value:
            return self.tr(
                "plugins.umhl_lighting_enhancer.favorites.never"
            )
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
            return parsed.astimezone().strftime("%Y-%m-%d %H:%M")
        except ValueError:
            return value

    def _drag_start(self, event: tk.Event) -> None:
        if self._search_var.get().strip():
            return
        self._drag_item = self.favorites_tree.identify_row(event.y)
        self._drag_moved = False

    def _drag_motion(self, event: tk.Event) -> None:
        if not self._drag_item or self._search_var.get().strip():
            return
        target = self.favorites_tree.identify_row(event.y)
        if not target or target == self._drag_item:
            return
        self.favorites_tree.move(
            self._drag_item,
            "",
            self.favorites_tree.index(target),
        )
        self._drag_moved = True

    def _drag_release(self, _event: tk.Event) -> None:
        if self._drag_moved and not self._search_var.get().strip():
            try:
                self.plugin.favorites.reorder(
                    self.favorites_tree.get_children()
                )
            except ValueError:
                pass
        self._drag_item = ""
        self._drag_moved = False

    def _remember(self, widget: ttk.Widget, key: str) -> ttk.Widget:
        self._texts.append((widget, key))
        return widget
