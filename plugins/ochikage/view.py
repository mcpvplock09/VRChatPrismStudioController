from __future__ import annotations

from datetime import datetime
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk
from typing import Any

from core.constants import FAVORITES_IMPORT_MAX_BYTES
from core.plugins.api import PluginHost
from core.plugins.storage import atomic_write_json, read_json_object
from plugins.ochikage.manifest import (
    AZIMUTH_KEY,
    BLUR_KEY,
    BUILTIN_PRESETS,
    COLOR_A_KEY,
    COLOR_B_KEY,
    COLOR_G_KEY,
    COLOR_KEYS,
    COLOR_R_KEY,
    DIRECTION_TRIGGER_KEY,
    ELEVATION_KEY,
    LOCAL_KEY,
    OFFSET_X_KEY,
    OFFSET_Y_KEY,
    OFFSET_Z_KEY,
    PARAMETERS_BY_KEY,
    POSITION_KEYS,
    SCALE_KEY,
    SCALE_MAX,
    SCALE_MIN,
    SOLID_KEY,
    value_to_centimeters,
    value_to_scale,
)
from plugins.ochikage.mapping import Capabilities
from plugins.ochikage.store import Favorite
from plugins.ochikage.visuals import (
    DirectionDome,
    HSVField,
    hsv_to_rgb,
    rgb_to_hsv,
)
from ui.widgets import (
    AdaptivePreviewWorkspace,
    PositionScale,
    VerticalScrolledFrame,
)


class OchikageView:
    SHADOW_PAGE = "shadow"
    COLOR_PAGE = "color"
    PRESETS_PAGE = "presets"
    ECHO_COALESCE_MS = 16

    @classmethod
    def page_index(cls, page: str) -> int:
        return {
            cls.SHADOW_PAGE: 0,
            cls.COLOR_PAGE: 1,
            cls.PRESETS_PAGE: 2,
        }.get(str(page), 0)

    @classmethod
    def page_id_at(cls, index: int) -> str:
        return (cls.SHADOW_PAGE, cls.COLOR_PAGE, cls.PRESETS_PAGE)[
            max(0, min(2, int(index)))
        ]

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
        self._float_vars: dict[str, tk.DoubleVar] = {}
        self._float_scales: dict[str, ttk.Scale] = {}
        self._float_readouts: dict[str, tk.StringVar] = {}
        self._direction_widgets: list[ttk.Widget] = []
        self._position_widgets: list[ttk.Widget] = []
        self._scale_widgets: list[ttk.Widget] = []
        self._color_widgets: list[ttk.Widget] = []
        self._status_var = tk.StringVar()
        self._bridge_hint_var = tk.StringVar()
        self._direction_readout = tk.StringVar()
        self._color_readout = tk.StringVar()
        self._favorites_status = tk.StringVar()
        self._search_var = tk.StringVar()
        self._capabilities: Capabilities = plugin.capabilities
        self._syncing = False
        self._pending_echo_values: dict[str, bool | float] = {}
        self._echo_flush_after_id: str | None = None
        self._shutdown_done = False
        self._dome: DirectionDome | None = None
        self._color_field: HSVField | None = None
        self._color_swatch: tk.Canvas | None = None
        self._native_direction_button: ttk.Button | None = None
        self._bridge_badge: ttk.Label | None = None
        self._hue = 0.0
        self._saturation = 0.0
        self._value = 0.0
        self._alpha = 0.5
        self._hue_var = tk.DoubleVar(value=0.0)
        self._saturation_var = tk.DoubleVar(value=0.0)
        self._value_var = tk.DoubleVar(value=0.0)
        self._alpha_var = tk.DoubleVar(value=0.5)
        self._rgb_vars = {
            key: tk.DoubleVar(value=0.0) for key in COLOR_KEYS[:3]
        }
        self._palette: Any = None
        self._drag_item = ""
        self._drag_moved = False

        self._build_header()
        self._controls_workspace = AdaptivePreviewWorkspace(self.widget)
        self._controls_workspace.grid(
            row=2,
            column=0,
            sticky="nsew",
            padx=4,
            pady=(1, 4),
        )
        self._preview_pane = ttk.Frame(self._controls_workspace)
        self._build_preview_pane()
        self.notebook = ttk.Notebook(self._controls_workspace)
        self.shadow_page = VerticalScrolledFrame(self.notebook)
        self.color_page = VerticalScrolledFrame(self.notebook)
        self.presets_page = ttk.Frame(self.notebook)
        self.notebook.add(self.shadow_page, text=self.tr("tab.shadow"))
        self.notebook.add(self.color_page, text=self.tr("tab.color"))
        self.notebook.add(self.presets_page, text=self.tr("tab.presets"))
        self._build_shadow_page(self.shadow_page.body)
        self._build_color_page(self.color_page.body)
        self._build_presets_page()
        self._controls_workspace.set_panes(
            self._preview_pane,
            self.notebook,
        )
        self.notebook.bind("<<NotebookTabChanged>>", self._on_page_changed)
        self.notebook.select(
            self.page_index(
                host.get_plugin_page(
                    plugin.manifest.plugin_id,
                    self.SHADOW_PAGE,
                )
            )
        )
        self._apply_page_visibility()
        self.sync_all(plugin.current_values(), plugin.known_keys())
        self.on_capabilities_changed(
            plugin.capabilities,
            plugin.current_values(),
            plugin.known_keys(),
        )
        self.refresh_favorites()

    def _build_header(self) -> None:
        header = ttk.Frame(self.widget)
        header.grid(row=0, column=0, sticky="ew", padx=5, pady=(5, 0))
        header.columnconfigure(1, weight=1)
        self._remember(
            ttk.Label(
                header,
                text=self.tr("title"),
                style="BentoTitle.TLabel",
            ),
            "title",
        ).grid(row=0, column=0, sticky="w")
        self._remember(
            ttk.Label(
                header,
                textvariable=self._status_var,
                style="Secondary.TLabel",
            ),
            "",
        ).grid(row=1, column=0, columnspan=3, sticky="w")
        self._remember(
            ttk.Button(
                header,
                text=self.tr("redetect"),
                command=self._redetect,
            ),
            "redetect",
        ).grid(row=0, column=2, sticky="e", padx=2)
        self._remember(
            ttk.Button(
                header,
                text=self.tr("apply_defaults"),
                command=self.plugin.apply_defaults,
                style="Accent.TButton",
            ),
            "apply_defaults",
        ).grid(row=0, column=3, sticky="e")
        info = ttk.Frame(self.widget)
        info.grid(row=1, column=0, sticky="ew", padx=7, pady=(2, 0))
        info.columnconfigure(0, weight=1)
        self._bridge_badge = self._remember(
            ttk.Label(
                info,
                textvariable=self._bridge_hint_var,
                style="Secondary.TLabel",
                wraplength=620,
            ),
            "",
        )
        self._bridge_badge.grid(row=0, column=0, sticky="w")

    def _build_preview_pane(self) -> None:
        self._preview_pane.columnconfigure(0, weight=1)
        self._preview_pane.rowconfigure(1, weight=1)
        self._remember(
            ttk.Label(
                self._preview_pane,
                text=self.tr("shadow.direction"),
                style="BentoTitle.TLabel",
            ),
            "shadow.direction",
        ).grid(row=0, column=0, sticky="w", padx=3, pady=(2, 1))
        self._dome = DirectionDome(
            self._preview_pane,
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
                self._preview_pane,
                textvariable=self._direction_readout,
                style="Secondary.TLabel",
                wraplength=190,
                justify="left",
            ),
            "",
        ).grid(row=2, column=0, sticky="w", padx=5, pady=(0, 3))

    def _build_shadow_page(self, body: ttk.Frame) -> None:
        body.columnconfigure(0, weight=1)
        row = 0
        title = self._remember(
            ttk.Label(
                body,
                text=self.tr("shadow.heading"),
                style="BentoTitle.TLabel",
            ),
            "shadow.heading",
        )
        title.grid(row=row, column=0, sticky="w", padx=5, pady=(7, 2))
        row += 1

        quick = ttk.Frame(body)
        quick.grid(row=row, column=0, sticky="ew", padx=5, pady=2)
        for index in range(3):
            quick.columnconfigure(index, weight=1)
        for column, key in enumerate(
            ("Ochikage/Enable", LOCAL_KEY, SOLID_KEY)
        ):
            spec = PARAMETERS_BY_KEY[key]
            variable = self._bool_vars.setdefault(key, tk.BooleanVar())
            widget = self._remember(
                ttk.Checkbutton(
                    quick,
                    text=self.tr(spec.label_key),
                    variable=variable,
                    command=lambda selected=key: self._on_bool(selected),
                ),
                spec.label_key,
            )
            widget.grid(
                row=0,
                column=column,
                sticky="w",
                padx=3,
                pady=4,
            )
            self._bool_widgets[key] = widget
        row += 1

        direction_frame = ttk.LabelFrame(
            body,
            text=self.tr("shadow.direction"),
        )
        self._remember(direction_frame, "shadow.direction")
        direction_frame.grid(
            row=row,
            column=0,
            sticky="ew",
            padx=5,
            pady=3,
        )
        direction_frame.columnconfigure(0, weight=1)
        self._add_direction_slider(
            direction_frame,
            0,
            "shadow.azimuth",
            -180.0,
            180.0,
            True,
        )
        self._add_direction_slider(
            direction_frame,
            2,
            "shadow.elevation",
            -90.0,
            90.0,
            False,
        )
        self._native_direction_button = self._remember(
            ttk.Button(
                direction_frame,
                text=self.tr("shadow.capture_hand"),
                command=self.plugin.trigger_native_direction,
            ),
            "shadow.capture_hand",
        )
        self._native_direction_button.grid(
            row=4,
            column=0,
            sticky="w",
            padx=8,
            pady=(3, 6),
        )
        row += 1

        framing = ttk.LabelFrame(
            body,
            text=self.tr("shadow.framing"),
        )
        self._remember(framing, "shadow.framing")
        framing.grid(
            row=row,
            column=0,
            sticky="ew",
            padx=5,
            pady=3,
        )
        framing.columnconfigure(1, weight=1)
        for index, (key, label_key) in enumerate(
            (
                (OFFSET_X_KEY, "shadow.offset_x"),
                (OFFSET_Y_KEY, "shadow.offset_y"),
                (OFFSET_Z_KEY, "shadow.offset_z"),
                (SCALE_KEY, "shadow.scale"),
            )
        ):
            start, end = (
                (2.0, 50.0)
                if key == SCALE_KEY
                else (-100.0, 100.0)
            )
            widget = self._add_position_slider(
                framing,
                index * 2,
                key,
                label_key,
                start,
                end,
            )
            self._position_widgets.extend(widget)
        row += 1

        effects = ttk.LabelFrame(body, text=self.tr("shadow.effects"))
        self._remember(effects, "shadow.effects")
        effects.grid(
            row=row,
            column=0,
            sticky="ew",
            padx=5,
            pady=3,
        )
        effects.columnconfigure(1, weight=1)
        self._add_unit_slider(
            effects,
            0,
            BLUR_KEY,
            "shadow.blur",
        )
        self._remember(
            ttk.Label(
                body,
                text=self.tr("shadow.local_only_note"),
                style="Secondary.TLabel",
                wraplength=620,
            ),
            "shadow.local_only_note",
        ).grid(
            row=row + 1,
            column=0,
            sticky="w",
            padx=8,
            pady=(2, 8),
        )

    def _add_direction_slider(
        self,
        parent: ttk.Frame,
        row: int,
        label_key: str,
        start: float,
        end: float,
        azimuth: bool,
    ) -> None:
        label = self._remember(
            ttk.Label(parent, text=self.tr(label_key)),
            label_key,
        )
        label.grid(row=row, column=0, sticky="w", padx=8, pady=(2, 0))
        variable = tk.DoubleVar()
        scale = PositionScale(
            parent,
            from_=start,
            to=end,
            variable=variable,
            command=(
                self._on_azimuth_scale
                if azimuth
                else self._on_elevation_scale
            ),
        )
        scale.grid(
            row=row + 1,
            column=0,
            sticky="ew",
            padx=8,
            pady=(0, 3),
        )
        self._direction_widgets.extend((label, scale))
        if azimuth:
            self._azimuth_scale = scale
            self._azimuth_var = variable
        else:
            self._elevation_scale = scale
            self._elevation_var = variable

    def _add_position_slider(
        self,
        parent: ttk.Frame,
        row: int,
        key: str,
        label_key: str,
        start: float,
        end: float,
    ) -> tuple[ttk.Widget, ttk.Widget, ttk.Widget]:
        label = self._remember(
            ttk.Label(parent, text=self.tr(label_key)),
            label_key,
        )
        label.grid(row=row, column=0, sticky="w", padx=8, pady=(2, 0))
        readout = tk.StringVar()
        self._float_readouts[key] = readout
        value_label = ttk.Label(
            parent,
            textvariable=readout,
            style="Secondary.TLabel",
            width=10,
            anchor="e",
        )
        value_label.grid(row=row, column=2, sticky="e", padx=8)
        variable = tk.DoubleVar()
        self._float_vars[key] = variable
        scale = PositionScale(
            parent,
            from_=start,
            to=end,
            variable=variable,
            command=lambda value, selected=key: self._on_framing_scale(
                selected,
                value,
            ),
        )
        scale.grid(
            row=row + 1,
            column=0,
            columnspan=3,
            sticky="ew",
            padx=8,
            pady=(0, 3),
        )
        self._float_scales[key] = scale
        return label, value_label, scale

    def _add_unit_slider(
        self,
        parent: ttk.Frame,
        row: int,
        key: str,
        label_key: str,
    ) -> None:
        label = self._remember(
            ttk.Label(parent, text=self.tr(label_key)),
            label_key,
        )
        label.grid(row=row, column=0, sticky="w", padx=8, pady=(2, 0))
        readout = tk.StringVar()
        self._float_readouts[key] = readout
        ttk.Label(
            parent,
            textvariable=readout,
            style="Secondary.TLabel",
            width=8,
            anchor="e",
        ).grid(row=row, column=2, sticky="e", padx=8)
        variable = tk.DoubleVar()
        self._float_vars[key] = variable
        scale = PositionScale(
            parent,
            from_=0.0,
            to=1.0,
            variable=variable,
            command=lambda value, selected=key: self._on_float_scale(
                selected,
                value,
            ),
        )
        scale.grid(
            row=row + 1,
            column=0,
            columnspan=3,
            sticky="ew",
            padx=8,
            pady=(0, 3),
        )
        self._float_scales[key] = scale

    def _build_color_page(self, body: ttk.Frame) -> None:
        body.columnconfigure(0, weight=1)
        self._remember(
            ttk.Label(
                body,
                text=self.tr("color.heading"),
                style="BentoTitle.TLabel",
            ),
            "color.heading",
        ).grid(row=0, column=0, sticky="w", padx=5, pady=(7, 2))
        self._color_field = HSVField(
            body,
            on_change=self._on_hsv_field,
        )
        self._color_field.grid(
            row=1,
            column=0,
            sticky="ew",
            padx=5,
            pady=3,
        )
        self._remember(
            ttk.Label(
                body,
                textvariable=self._color_readout,
                style="Secondary.TLabel",
            ),
            "",
        ).grid(row=2, column=0, sticky="w", padx=8, pady=2)
        for index, (label_key, variable, command, maximum) in enumerate(
            (
                ("color.hue", self._hue_var, self._on_hue_scale, 360.0),
                (
                    "color.saturation",
                    self._saturation_var,
                    self._on_saturation_scale,
                    100.0,
                ),
                (
                    "color.value",
                    self._value_var,
                    self._on_value_scale,
                    100.0,
                ),
            )
        ):
            label = self._remember(
                ttk.Label(body, text=self.tr(label_key)),
                label_key,
            )
            label.grid(
                row=3 + index * 2,
                column=0,
                sticky="w",
                padx=8,
            )
            scale = PositionScale(
                body,
                from_=0.0,
                to=maximum,
                variable=variable,
                command=command,
            )
            scale.grid(
                row=4 + index * 2,
                column=0,
                sticky="ew",
                padx=8,
                pady=(0, 2),
            )
            self._color_widgets.append(scale)
        alpha_row = 9
        self._remember(
            ttk.Label(body, text=self.tr("color.alpha")),
            "color.alpha",
        ).grid(row=alpha_row, column=0, sticky="w", padx=8)
        alpha_scale = PositionScale(
            body,
            from_=0.0,
            to=100.0,
            variable=self._alpha_var,
            command=self._on_alpha_scale,
        )
        alpha_scale.grid(
            row=alpha_row + 1,
            column=0,
            sticky="ew",
            padx=8,
        )
        self._color_widgets.append(alpha_scale)
        rgba = ttk.LabelFrame(body, text=self.tr("color.rgba"))
        self._remember(rgba, "color.rgba")
        rgba.grid(
            row=alpha_row + 2,
            column=0,
            sticky="ew",
            padx=5,
            pady=6,
        )
        for index, (key, label_key) in enumerate(
            (
                (COLOR_R_KEY, "color.red"),
                (COLOR_G_KEY, "color.green"),
                (COLOR_B_KEY, "color.blue"),
            )
        ):
            label = self._remember(
                ttk.Label(rgba, text=self.tr(label_key)),
                label_key,
            )
            label.grid(row=index * 2, column=0, sticky="w", padx=8)
            scale = PositionScale(
                rgba,
                from_=0.0,
                to=1.0,
                variable=self._rgb_vars[key],
                command=lambda value, selected=key: self._on_rgb_scale(
                    selected,
                    value,
                ),
            )
            scale.grid(
                row=index * 2 + 1,
                column=0,
                sticky="ew",
                padx=8,
                pady=(0, 3),
            )
            self._color_widgets.append(scale)
        self._color_swatch = tk.Canvas(
            body,
            height=34,
            highlightthickness=1,
            borderwidth=0,
        )
        self._color_swatch.grid(
            row=alpha_row + 3,
            column=0,
            sticky="ew",
            padx=8,
            pady=4,
        )
        self._color_swatch.bind(
            "<Configure>",
            lambda _event: self._refresh_color_swatch(),
        )
        self._remember(
            ttk.Label(
                body,
                text=self.tr("color.hint"),
                style="Secondary.TLabel",
                wraplength=620,
            ),
            "color.hint",
        ).grid(row=alpha_row + 4, column=0, sticky="w", padx=8, pady=4)

    def _build_presets_page(self) -> None:
        page = self.presets_page
        page.columnconfigure(0, weight=1)
        page.rowconfigure(3, weight=1)
        self._remember(
            ttk.Label(
                page,
                text=self.tr("presets.builtin"),
                style="BentoTitle.TLabel",
            ),
            "presets.builtin",
        ).grid(row=0, column=0, sticky="w", padx=6, pady=(6, 2))
        builtin = ttk.Frame(page)
        builtin.grid(row=1, column=0, sticky="ew", padx=5, pady=2)
        for index, (preset_id, label_key, _values) in enumerate(
            BUILTIN_PRESETS
        ):
            builtin.columnconfigure(index % 4, weight=1)
            button = self._remember(
                ttk.Button(
                    builtin,
                    text=self.tr(label_key),
                    command=lambda value=preset_id: self.plugin.apply_builtin_preset(
                        value
                    ),
                ),
                label_key,
            )
            button.grid(
                row=index // 4,
                column=index % 4,
                sticky="ew",
                padx=2,
                pady=2,
            )
            self._scale_widgets.append(button)
        toolbar = ttk.Frame(page)
        toolbar.grid(row=2, column=0, sticky="ew", padx=5, pady=(5, 2))
        toolbar.columnconfigure(1, weight=1)
        self._remember(
            ttk.Label(toolbar, text=self.tr("favorites.search")),
            "favorites.search",
        ).grid(row=0, column=0, padx=(0, 4))
        search = ttk.Entry(toolbar, textvariable=self._search_var)
        search.grid(row=0, column=1, sticky="ew", padx=(0, 5))
        self._search_var.trace_add(
            "write",
            lambda *_args: self.refresh_favorites(),
        )
        for column, (key, command, style) in enumerate(
            (
                ("favorites.save", self._save_current, "Accent.TButton"),
                ("favorites.import", self._import_favorites, ""),
                ("favorites.export", self._export_favorites, ""),
            ),
            start=2,
        ):
            self._remember(
                ttk.Button(
                    toolbar,
                    text=self.tr(key),
                    command=command,
                    style=style,
                ),
                key,
            ).grid(row=0, column=column, padx=2)
        controls = ttk.Frame(page)
        controls.grid(row=3, column=0, sticky="nsew", padx=5, pady=2)
        controls.columnconfigure(0, weight=1)
        controls.rowconfigure(0, weight=1)
        self.favorites_tree = ttk.Treeview(
            controls,
            columns=("name", "last_used"),
            show="headings",
            selectmode="browse",
        )
        self.favorites_tree.heading(
            "name",
            text=self.tr("favorites.name"),
        )
        self.favorites_tree.heading(
            "last_used",
            text=self.tr("favorites.last_used"),
        )
        self.favorites_tree.column("name", width=260, stretch=True)
        self.favorites_tree.column(
            "last_used",
            width=150,
            stretch=False,
        )
        scrollbar = ttk.Scrollbar(
            controls,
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
        actions = ttk.Frame(page)
        actions.grid(row=4, column=0, sticky="ew", padx=5, pady=2)
        for column in range(4):
            actions.columnconfigure(column, weight=1)
        self._favorite_action_buttons: list[ttk.Button] = []
        for column, (key, command) in enumerate(
            (
                ("favorites.apply", self._apply_selected),
                ("favorites.rename", self._rename_selected),
                ("favorites.duplicate", self._duplicate_selected),
                ("favorites.delete", self._delete_selected),
            )
        ):
            button = self._remember(
                ttk.Button(
                    actions,
                    text=self.tr(key),
                    command=command,
                ),
                key,
            )
            button.grid(row=0, column=column, sticky="ew", padx=2)
            self._favorite_action_buttons.append(button)
        self._remember(
            ttk.Label(
                page,
                textvariable=self._favorites_status,
                style="Secondary.TLabel",
                wraplength=620,
            ),
            "",
        ).grid(row=5, column=0, sticky="w", padx=7, pady=(2, 5))
        self._favorites_status.set(self.tr("favorites.hint"))

    def update_parameter(
        self,
        key: str,
        value: bool | float,
        known_keys: set[str],
    ) -> None:
        del known_keys
        if key not in PARAMETERS_BY_KEY:
            return
        self._pending_echo_values[key] = value
        if self._echo_flush_after_id is None:
            self._echo_flush_after_id = self.host.schedule_ui(
                self.ECHO_COALESCE_MS,
                self._flush_echo_updates,
            )

    def sync_all(
        self,
        values: dict[str, bool | float],
        known_keys: set[str],
    ) -> None:
        del known_keys
        self._clear_pending_echo_updates()
        self._syncing = True
        color_changed = False
        try:
            for key, value in values.items():
                if key in PARAMETERS_BY_KEY:
                    changed = self._set_parameter_value(key, value)
                    color_changed = color_changed or (
                        changed and key in COLOR_KEYS
                    )
        finally:
            self._syncing = False
        if color_changed:
            self._refresh_color_from_rgb()
        self._refresh_readouts()

    def on_capabilities_changed(
        self,
        capabilities: Capabilities,
        values: dict[str, bool | float],
        known_keys: set[str],
    ) -> None:
        self._clear_pending_echo_updates()
        self._capabilities = capabilities
        self.sync_all(values, known_keys)
        self._refresh_status()
        self._refresh_control_states()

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
            if key and widget.winfo_exists():
                widget.configure(text=self.tr(key))
        self.notebook.tab(0, text=self.tr("tab.shadow"))
        self.notebook.tab(1, text=self.tr("tab.color"))
        self.notebook.tab(2, text=self.tr("tab.presets"))
        self.favorites_tree.heading(
            "name",
            text=self.tr("favorites.name"),
        )
        self.favorites_tree.heading(
            "last_used",
            text=self.tr("favorites.last_used"),
        )
        self._refresh_status()
        self._refresh_readouts()
        self._favorites_status.set(self.tr("favorites.hint"))
        self.refresh_favorites()

    def apply_theme(self, palette: Any) -> None:
        self._palette = palette
        self.shadow_page.apply_palette(palette)
        self.color_page.apply_palette(palette)
        if self._dome is not None:
            self._dome.apply_palette(palette)
        if self._color_field is not None:
            self._color_field.apply_palette(palette)
        if self._color_swatch is not None:
            self._color_swatch.configure(
                bg=palette.bg_input,
                highlightbackground=palette.border,
            )
            self._refresh_color_swatch()

    def shutdown(self) -> None:
        self._clear_pending_echo_updates()
        self._shutdown_done = True

    def _flush_echo_updates(self) -> None:
        self._echo_flush_after_id = None
        pending = dict(self._pending_echo_values)
        self._pending_echo_values.clear()
        if not pending:
            return
        direction_changed = False
        color_changed = False
        framing_changed: set[str] = set()
        blur_changed = False
        self._syncing = True
        try:
            for key, value in pending.items():
                if not self._set_parameter_value(key, value):
                    continue
                if key in (AZIMUTH_KEY, ELEVATION_KEY):
                    direction_changed = True
                elif key in COLOR_KEYS:
                    color_changed = True
                elif key in POSITION_KEYS or key == SCALE_KEY:
                    framing_changed.add(key)
                elif key == BLUR_KEY:
                    blur_changed = True
        finally:
            self._syncing = False
        if direction_changed:
            self._refresh_direction_readout()
        for key in framing_changed:
            self._refresh_framing_readout(key)
        if blur_changed:
            self._refresh_float_readout(BLUR_KEY)
        if color_changed:
            self._refresh_color_from_rgb()

    def _clear_pending_echo_updates(self) -> None:
        self._pending_echo_values.clear()
        self.host.cancel_ui(self._echo_flush_after_id)
        self._echo_flush_after_id = None

    def _set_parameter_value(
        self,
        key: str,
        value: bool | float,
    ) -> bool:
        spec = PARAMETERS_BY_KEY[key]
        if spec.kind == "bool":
            variable = self._bool_vars.get(key)
            if variable is None:
                return False
            normalized = bool(value)
            if bool(variable.get()) == normalized:
                return False
            variable.set(normalized)
            return True
        if key == BLUR_KEY:
            variable = self._float_vars.get(key)
            return self._set_double_if_changed(variable, float(value))
        if key == AZIMUTH_KEY:
            return self._set_double_if_changed(
                self._azimuth_var,
                -180.0 + float(value) * 360.0,
            )
        if key == ELEVATION_KEY:
            return self._set_double_if_changed(
                self._elevation_var,
                -90.0 + float(value) * 180.0,
            )
        if key in POSITION_KEYS:
            variable = self._float_vars.get(key)
            return self._set_double_if_changed(
                variable,
                value_to_centimeters(float(value)),
            )
        if key == SCALE_KEY:
            variable = self._float_vars.get(key)
            return self._set_double_if_changed(
                variable,
                value_to_scale(float(value)),
            )
        if key in COLOR_KEYS:
            if key == COLOR_A_KEY:
                alpha = float(value)
                if abs(self._alpha - alpha) <= 1e-6:
                    return False
                self._alpha = alpha
                self._alpha_var.set(self._alpha * 100.0)
                return True
            variable = self._rgb_vars.get(key)
            return self._set_double_if_changed(variable, float(value))
        return False

    @staticmethod
    def _set_double_if_changed(
        variable: tk.DoubleVar | None,
        value: float,
    ) -> bool:
        if variable is None:
            return False
        if abs(float(variable.get()) - value) <= 1e-6:
            return False
        variable.set(value)
        return True

    def _refresh_control_states(self) -> None:
        supported = set(self._capabilities.supported_keys)
        for key, widget in self._bool_widgets.items():
            widget.configure(
                state="normal" if key in supported else "disabled"
            )
        for key, widget in self._float_scales.items():
            widget.configure(
                state="normal" if key in supported else "disabled"
            )
        bridge_ready = self._capabilities.bridge_ready
        for widget in self._direction_widgets + self._position_widgets:
            widget.configure(state="normal" if bridge_ready else "disabled")
        for widget in self._scale_widgets:
            widget.configure(state="normal" if bridge_ready else "disabled")
        for widget in (
            self._dome,
            self._azimuth_scale,
            self._elevation_scale,
        ):
            if widget is not None and hasattr(widget, "set_enabled"):
                widget.set_enabled(bridge_ready)
        if self._native_direction_button is not None:
            if bridge_ready:
                self._native_direction_button.grid_remove()
            else:
                self._native_direction_button.grid()
                self._native_direction_button.configure(
                    state=(
                        "normal"
                        if DIRECTION_TRIGGER_KEY in supported
                        else "disabled"
                    )
                )
        color_supported = all(key in supported for key in COLOR_KEYS)
        for widget in self._color_widgets:
            widget.configure(
                state="normal" if color_supported else "disabled"
            )
        for key in (
            SCALE_KEY,
            OFFSET_X_KEY,
            OFFSET_Y_KEY,
            OFFSET_Z_KEY,
        ):
            widget = self._float_scales.get(key)
            if widget is not None:
                widget.configure(state="normal" if bridge_ready else "disabled")
        if self._color_field is not None:
            self._color_field.set_enabled(color_supported)

    def _refresh_status(self) -> None:
        capabilities = self._capabilities
        if not capabilities.native_detected:
            self._status_var.set(self.tr("status.not_detected"))
            self._bridge_hint_var.set(self.tr("status.install_native"))
            return
        if capabilities.bridge_status == "ready":
            self._status_var.set(self.tr("status.ready"))
            self._bridge_hint_var.set(self.tr("status.bridge_ready"))
        elif capabilities.bridge_status == "partial":
            self._status_var.set(
                self.tr(
                    "status.partial",
                    count=len(capabilities.missing_bridge_keys),
                )
            )
            self._bridge_hint_var.set(self.tr("status.partial_hint"))
        else:
            self._status_var.set(self.tr("status.native_only"))
            self._bridge_hint_var.set(self.tr("status.bridge_missing"))

    def _refresh_readouts(self) -> None:
        self._refresh_direction_readout()
        for key in (BLUR_KEY, OFFSET_X_KEY, OFFSET_Y_KEY, OFFSET_Z_KEY, SCALE_KEY):
            if key == BLUR_KEY:
                self._refresh_float_readout(key)
            else:
                self._refresh_framing_readout(key)
        self._refresh_color_readout()

    def _refresh_direction_readout(self) -> None:
        azimuth = float(self._azimuth_var.get())
        elevation = float(self._elevation_var.get())
        if self._dome is not None:
            self._dome.set_direction(azimuth, elevation)
        self._direction_readout.set(
            self.tr(
                "dome.readout",
                azimuth=f"{azimuth:.1f}",
                elevation=f"{elevation:.1f}",
            )
        )

    def _refresh_framing_readout(self, key: str) -> None:
        variable = self._float_vars.get(key)
        readout = self._float_readouts.get(key)
        if variable is None or readout is None:
            return
        value = float(variable.get())
        if key == SCALE_KEY:
            readout.set(f"{value:.2f}")
        else:
            readout.set(f"{value:+.0f} cm")

    def _refresh_float_readout(self, key: str) -> None:
        variable = self._float_vars.get(key)
        readout = self._float_readouts.get(key)
        if variable is not None and readout is not None:
            readout.set(f"{float(variable.get()):.2f}")

    def _refresh_color_readout(self) -> None:
        self._color_readout.set(
            self.tr(
                "color.readout",
                hue=f"{self._hue * 360.0:.0f}",
                saturation=f"{self._saturation * 100.0:.0f}",
                value=f"{self._value * 100.0:.0f}",
                alpha=f"{self._alpha * 100.0:.0f}",
            )
        )
        if self._color_field is not None:
            self._color_field.set_hsv(
                self._hue,
                self._saturation,
                self._value,
            )
        self._refresh_color_swatch()

    def _refresh_color_swatch(self) -> None:
        if self._color_swatch is None:
            return
        red, green, blue = hsv_to_rgb(
            self._hue,
            self._saturation,
            self._value,
        )
        color = "#{:02x}{:02x}{:02x}".format(
            int(red * 255),
            int(green * 255),
            int(blue * 255),
        )
        self._color_swatch.delete("all")
        width = max(2, self._color_swatch.winfo_width())
        self._color_swatch.create_rectangle(
            0,
            0,
            width,
            34,
            fill=color,
            outline="",
        )

    def _refresh_color_from_rgb(self) -> None:
        red = float(self._rgb_vars[COLOR_R_KEY].get())
        green = float(self._rgb_vars[COLOR_G_KEY].get())
        blue = float(self._rgb_vars[COLOR_B_KEY].get())
        hue, saturation, value = rgb_to_hsv(red, green, blue)
        if value > 1e-6:
            self._hue = hue
            self._saturation = saturation
        self._value = value
        if not self._syncing:
            self._hue_var.set(self._hue * 360.0)
            self._saturation_var.set(self._saturation * 100.0)
            self._value_var.set(self._value * 100.0)
        self._refresh_color_readout()

    def _set_hsv(self, hue: float, saturation: float, value: float) -> None:
        self._hue = (float(hue) / 360.0) % 1.0
        self._saturation = max(0.0, min(1.0, float(saturation) / 100.0))
        self._value = max(0.0, min(1.0, float(value) / 100.0))
        red, green, blue = hsv_to_rgb(
            self._hue,
            self._saturation,
            self._value,
        )
        if not self._syncing:
            self._rgb_vars[COLOR_R_KEY].set(red)
            self._rgb_vars[COLOR_G_KEY].set(green)
            self._rgb_vars[COLOR_B_KEY].set(blue)
            self.plugin.set_color(red, green, blue, self._alpha)
        self._refresh_color_readout()

    def _on_bool(self, key: str) -> None:
        if self._syncing:
            return
        self.plugin.set_bool(key, bool(self._bool_vars[key].get()))

    def _on_float_scale(self, key: str, value: str) -> None:
        if self._syncing:
            return
        self.plugin.set_float(key, float(value))
        self._refresh_float_readout(key)

    def _on_framing_scale(self, key: str, value: str) -> None:
        if self._syncing:
            return
        numeric = float(value)
        if key == SCALE_KEY:
            self.plugin.set_scale(numeric)
        elif key in POSITION_KEYS:
            x, y, z = self.plugin.position_centimeters()
            values = {
                OFFSET_X_KEY: x,
                OFFSET_Y_KEY: y,
                OFFSET_Z_KEY: z,
            }
            values[key] = numeric
            self.plugin.set_position(
                values[OFFSET_X_KEY],
                values[OFFSET_Y_KEY],
                values[OFFSET_Z_KEY],
            )
        self._refresh_framing_readout(key)
        self._float_readouts[key].set(
            f"{value:.2f}" if key == SCALE_KEY else f"{numeric:+.0f} cm"
        )

    def _on_azimuth_scale(self, value: str) -> None:
        if not self._syncing:
            self.plugin.set_direction(
                float(value),
                float(self._elevation_var.get()),
            )
            self._refresh_direction_readout()

    def _on_elevation_scale(self, value: str) -> None:
        if not self._syncing:
            self.plugin.set_direction(
                float(self._azimuth_var.get()),
                float(value),
            )
            self._refresh_direction_readout()

    def _on_direction_drag(
        self,
        azimuth: float,
        elevation: float,
    ) -> None:
        if self._syncing:
            return
        self._syncing = True
        try:
            self._azimuth_var.set(azimuth)
            self._elevation_var.set(elevation)
        finally:
            self._syncing = False
        self.plugin.set_direction(azimuth, elevation)
        self._refresh_direction_readout()

    def _on_hsv_field(
        self,
        hue: float,
        saturation: float,
        value: float,
    ) -> None:
        if self._syncing:
            return
        self._syncing = True
        try:
            self._hue_var.set(hue * 360.0)
            self._saturation_var.set(saturation * 100.0)
            self._value_var.set(value * 100.0)
        finally:
            self._syncing = False
        self._set_hsv(hue * 360.0, saturation * 100.0, value * 100.0)

    def _on_hue_scale(self, value: str) -> None:
        if not self._syncing:
            self._set_hsv(
                float(value),
                float(self._saturation_var.get()),
                float(self._value_var.get()),
            )

    def _on_saturation_scale(self, value: str) -> None:
        if not self._syncing:
            self._set_hsv(
                float(self._hue_var.get()),
                float(value),
                float(self._value_var.get()),
            )

    def _on_value_scale(self, value: str) -> None:
        if not self._syncing:
            self._set_hsv(
                float(self._hue_var.get()),
                float(self._saturation_var.get()),
                float(value),
            )

    def _on_alpha_scale(self, value: str) -> None:
        if self._syncing:
            return
        self._alpha = max(0.0, min(1.0, float(value) / 100.0))
        self._set_hsv(
            float(self._hue_var.get()),
            float(self._saturation_var.get()),
            float(self._value_var.get()),
        )

    def _on_rgb_scale(self, key: str, value: str) -> None:
        if self._syncing:
            return
        self._rgb_vars[key].set(float(value))
        self._refresh_color_from_rgb()
        self.plugin.set_color(
            float(self._rgb_vars[COLOR_R_KEY].get()),
            float(self._rgb_vars[COLOR_G_KEY].get()),
            float(self._rgb_vars[COLOR_B_KEY].get()),
            self._alpha,
        )

    def _on_page_changed(self, _event: tk.Event | None = None) -> None:
        try:
            index = self.notebook.index(self.notebook.select())
        except tk.TclError:
            return
        self._apply_page_visibility(index)
        self.host.set_plugin_page(
            self.plugin.manifest.plugin_id,
            self.page_id_at(index),
        )

    def _apply_page_visibility(self, index: int | None = None) -> None:
        if index is None:
            try:
                index = self.notebook.index(self.notebook.select())
            except tk.TclError:
                index = 0
        self._controls_workspace.set_preview_visible(index in (0, 1))

    def _redetect(self) -> None:
        capabilities = self.plugin.redetect_current_avatar()
        self.on_capabilities_changed(
            capabilities,
            self.plugin.current_values(),
            self.plugin.known_keys(),
        )

    def _save_current(self) -> None:
        values = self.plugin.snapshot_values()
        if not values:
            messagebox.showinfo(
                self.tr("favorites.title"),
                self.tr("favorites.nothing_to_save"),
                parent=self.widget,
            )
            return
        name = simpledialog.askstring(
            self.tr("favorites.save"),
            self.tr("favorites.enter_name"),
            parent=self.widget,
        )
        if name is None:
            return
        try:
            favorite = self.plugin.favorites.add(name, values)
        except ValueError as exc:
            messagebox.showerror(
                self.tr("favorites.error"),
                str(exc),
                parent=self.widget,
            )
            return
        self._favorites_status.set(
            self.tr("favorites.saved", name=favorite.name)
        )
        self.refresh_favorites()
        self.favorites_tree.selection_set(favorite.favorite_id)

    def _apply_selected(self) -> None:
        favorite = self._get_selected_favorite()
        if favorite is None:
            return
        skipped = self.plugin.apply_favorite(favorite)
        self._favorites_status.set(
            self.tr(
                "favorites.applied",
                name=favorite.name,
                skipped=skipped,
            )
        )
        self.refresh_favorites()

    def _rename_selected(self) -> None:
        favorite = self._get_selected_favorite()
        if favorite is None:
            return
        name = simpledialog.askstring(
            self.tr("favorites.rename"),
            self.tr("favorites.enter_name"),
            initialvalue=favorite.name,
            parent=self.widget,
        )
        if name is None:
            return
        try:
            updated = self.plugin.favorites.rename(favorite.favorite_id, name)
        except ValueError as exc:
            messagebox.showerror(
                self.tr("favorites.error"),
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
            self.tr("favorites.delete"),
            self.tr("favorites.delete_confirm", name=favorite.name),
            parent=self.widget,
        ):
            return
        self.plugin.favorites.delete(favorite.favorite_id)
        self.refresh_favorites()

    def _import_favorites(self) -> None:
        selected = filedialog.askopenfilename(
            parent=self.widget,
            title=self.tr("favorites.import"),
            filetypes=(
                (self.tr("favorites.json"), "*.json"),
                (self.tr("favorites.all_files"), "*.*"),
            ),
        )
        if not selected:
            return
        try:
            path = Path(selected)
            if path.stat().st_size > FAVORITES_IMPORT_MAX_BYTES:
                raise ValueError(self.tr("favorites.import_too_large"))
            count = self.plugin.favorites.import_payload(
                read_json_object(path)
            )
        except (OSError, ValueError, TypeError) as exc:
            messagebox.showerror(
                self.tr("favorites.error"),
                str(exc),
                parent=self.widget,
            )
            return
        self._favorites_status.set(
            self.tr("favorites.imported", count=count)
        )
        self.refresh_favorites()

    def _export_favorites(self) -> None:
        selected = filedialog.asksaveasfilename(
            parent=self.widget,
            title=self.tr("favorites.export"),
            defaultextension=".json",
            filetypes=((self.tr("favorites.json"), "*.json"),),
            initialfile="Ochikage-favorites.json",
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
                self.tr("favorites.error"),
                str(exc),
                parent=self.widget,
            )
            return
        self._favorites_status.set(self.tr("favorites.exported"))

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

    def _refresh_favorite_actions(
        self,
        _event: tk.Event | None = None,
    ) -> None:
        state = "normal" if self._selected_favorite_id() else "disabled"
        for button in getattr(self, "_favorite_action_buttons", ()):
            button.configure(state=state)

    def _format_last_used(self, value: str | None) -> str:
        if not value:
            return self.tr("favorites.never")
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
        if target and target != self._drag_item:
            self.favorites_tree.move(
                self._drag_item,
                "",
                self.favorites_tree.index(target),
            )
            self._drag_moved = True

    def _drag_release(self, _event: tk.Event) -> None:
        if self._drag_moved and not self._search_var.get().strip():
            self.plugin.favorites.reorder(self.favorites_tree.get_children())
        self._drag_item = ""
        self._drag_moved = False

    def _remember(self, widget: ttk.Widget, key: str) -> ttk.Widget:
        self._texts.append((widget, key))
        return widget
