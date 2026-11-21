from __future__ import annotations

import tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog, ttk
from typing import Any

from core.constants import FAVORITES_IMPORT_MAX_BYTES
from core.plugins.api import PluginHost
from core.plugins.storage import atomic_write_json, read_json_object
from plugins.shadowfield.manifest import (
    BUILTIN_PRESETS,
    PARAMETERS_BY_KEY,
    PITCH_MAX_DEGREES,
    PITCH_MIN_DEGREES,
    YAW_MAX_DEGREES,
    YAW_MIN_DEGREES,
    nearest_yaw,
    value_to_pitch,
)
from plugins.shadowfield.mapping import Capabilities
from plugins.shadowfield.store import Favorite
from plugins.shadowfield.visuals import ShadowFieldDome
from ui.widgets import (
    AdaptivePreviewWorkspace,
    CyclicPositionScale,
    PositionScale,
    VerticalScrolledFrame,
)


class ShadowFieldView:
    SHADOW_PAGE = "shadow"
    EFFECTS_PAGE = "effects"
    PRESETS_PAGE = "presets"
    ECHO_COALESCE_MS = 16

    @classmethod
    def page_index(cls, page: str) -> int:
        return {
            cls.SHADOW_PAGE: 0,
            cls.EFFECTS_PAGE: 1,
            cls.PRESETS_PAGE: 2,
        }.get(str(page), 0)

    @classmethod
    def page_id_at(cls, index: int) -> str:
        return (cls.SHADOW_PAGE, cls.EFFECTS_PAGE, cls.PRESETS_PAGE)[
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
        self._maintenance_buttons: dict[str, ttk.Button] = {}
        self._builtin_buttons: list[ttk.Button] = []
        self._status_var = tk.StringVar()
        self._hint_var = tk.StringVar()
        self._direction_readout = tk.StringVar()
        self._favorites_status = tk.StringVar()
        self._search_var = tk.StringVar()
        self._capabilities: Capabilities = plugin.capabilities
        self._syncing = False
        self._pending_echo_values: dict[str, bool | float] = {}
        self._echo_flush_after_id: str | None = None
        self._shutdown_done = False
        self._dome: ShadowFieldDome | None = None
        self._yaw_var = tk.DoubleVar(value=-180.0)
        self._pitch_var = tk.DoubleVar(value=0.0)
        self._yaw_scale: CyclicPositionScale | None = None
        self._pitch_scale: PositionScale | None = None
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
        self.effects_page = VerticalScrolledFrame(self.notebook)
        self.presets_page = ttk.Frame(self.notebook)
        self.notebook.add(self.shadow_page, text=self.tr("tab.shadow"))
        self.notebook.add(self.effects_page, text=self.tr("tab.effects"))
        self.notebook.add(self.presets_page, text=self.tr("tab.presets"))
        self._build_shadow_page(self.shadow_page.body)
        self._build_effects_page(self.effects_page.body)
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
        self._controls_workspace.set_preview_visible(True)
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
                command=self._apply_defaults,
                style="Accent.TButton",
            ),
            "apply_defaults",
        ).grid(row=0, column=3, sticky="e")
        info = ttk.Frame(self.widget)
        info.grid(row=1, column=0, sticky="ew", padx=7, pady=(2, 0))
        info.columnconfigure(0, weight=1)
        self._remember(
            ttk.Label(
                info,
                textvariable=self._hint_var,
                style="Secondary.TLabel",
                wraplength=620,
            ),
            "",
        ).grid(row=0, column=0, sticky="w")

    def _build_preview_pane(self) -> None:
        self._preview_pane.columnconfigure(0, weight=1)
        self._preview_pane.rowconfigure(1, weight=1)
        self._remember(
            ttk.Label(
                self._preview_pane,
                text=self.tr("preview.direction"),
                style="BentoTitle.TLabel",
            ),
            "preview.direction",
        ).grid(row=0, column=0, sticky="w", padx=3, pady=(2, 1))
        self._dome = ShadowFieldDome(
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
        self._remember(
            ttk.Label(
                body,
                text=self.tr("shadow.heading"),
                style="BentoTitle.TLabel",
            ),
            "shadow.heading",
        ).grid(row=row, column=0, sticky="w", padx=5, pady=(7, 2))
        row += 1

        modes = self._build_card(body, row, "shadow.modes")
        for column in range(2):
            modes.columnconfigure(column, weight=1)
        for index, key in enumerate(
            (
                "ShF_EnableSync",
                "ShF_EnableLocal",
                "ShF_LocalOnly",
                "ShF_Controller",
                "ShF_CamOnly",
                "ShF_ForGimmickCamera",
                "ShF_WorldFix",
            )
        ):
            self._add_bool(
                modes,
                key,
                row=index // 2,
                column=index % 2,
            )
        row += 1

        direction = self._build_card(body, row, "shadow.direction")
        self._add_direction_controls(direction)
        row += 1

        shadow = self._build_card(body, row, "shadow.shadow")
        for key in (
            "ShF_Shadow",
            "ShF_ShadowBlur",
            "ShF_Shade",
            "ShF_LightSize",
            "ShF_AreaRadius",
        ):
            self._add_float(shadow, key)
        self._add_bool(shadow, "ShF_EditAreaRadius")
        row += 1

        ambient = self._build_card(body, row, "shadow.ambient")
        for key in (
            "ShF_AOIntensity",
            "ShF_AORange",
            "ShF_Exposure",
            "ShF_Brightness",
            "ShF_Saturation",
        ):
            self._add_float(ambient, key)
        row += 1

        local = self._build_card(body, row, "shadow.local")
        for key in ("ShF_PBSize_Stretch", "ShF_PBSize_Squish"):
            self._add_float(local, key)
        self._remember(
            ttk.Label(
                body,
                text=self.tr("shadow.local_hint"),
                style="Secondary.TLabel",
                wraplength=620,
            ),
            "shadow.local_hint",
        ).grid(row=row + 1, column=0, sticky="w", padx=8, pady=(2, 8))

    def _build_effects_page(self, body: ttk.Frame) -> None:
        body.columnconfigure(0, weight=1)
        row = 0
        self._remember(
            ttk.Label(
                body,
                text=self.tr("effects.heading"),
                style="BentoTitle.TLabel",
            ),
            "effects.heading",
        ).grid(row=row, column=0, sticky="w", padx=5, pady=(7, 2))
        row += 1

        bloom = self._build_card(body, row, "effects.bloom")
        for key in (
            "ShF_BloomIntensity",
            "ShF_BloomRange",
        ):
            self._add_float(bloom, key)
        self._add_bool(bloom, "ShF_BloomRed")
        self._add_bool(bloom, "ShF_BloomRand")
        row += 1

        volume = self._build_card(body, row, "effects.volume")
        for key in (
            "ShF_VolumeShadow",
            "ShF_VolumeFogIntensity",
        ):
            self._add_float(volume, key)
        row += 1

        composition = self._build_card(body, row, "effects.composition")
        self._add_bool(composition, "ShF_Vignette")
        self._add_bool(composition, "ShF_LetterBox")
        self._add_bool(composition, "ShF_Hatching")
        self._add_float(composition, "ShF_HatchingAngle")

    def _build_presets_page(self) -> None:
        page = self.presets_page
        page.columnconfigure(0, weight=1)
        page.rowconfigure(4, weight=1)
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
        for index, preset in enumerate(BUILTIN_PRESETS):
            builtin.columnconfigure(index % 4, weight=1)
            button = self._remember(
                ttk.Button(
                    builtin,
                    text=self.tr(preset.label_key),
                    command=lambda preset_id=preset.preset_id: (
                        self._apply_builtin(preset_id)
                    ),
                ),
                preset.label_key,
            )
            button.grid(
                row=index // 4,
                column=index % 4,
                sticky="ew",
                padx=2,
                pady=2,
            )
            self._builtin_buttons.append(button)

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

        maintenance = ttk.LabelFrame(
            page,
            text=self.tr("maintenance.title"),
        )
        self._remember(maintenance, "maintenance.title")
        maintenance.grid(row=3, column=0, sticky="ew", padx=5, pady=2)
        maintenance.columnconfigure(0, weight=1)
        maintenance.columnconfigure(1, weight=1)
        for column, (key, command) in enumerate(
            (
                ("ShF_ParamReset", self._confirm_reset),
                ("ShF_ParamClear", self._confirm_clear),
            )
        ):
            button = self._remember(
                ttk.Button(
                    maintenance,
                    text=self.tr(PARAMETERS_BY_KEY[key].label_key),
                    command=command,
                ),
                PARAMETERS_BY_KEY[key].label_key,
            )
            button.grid(row=0, column=column, sticky="ew", padx=4, pady=4)
            self._maintenance_buttons[key] = button

        controls = ttk.Frame(page)
        controls.grid(row=4, column=0, sticky="nsew", padx=5, pady=2)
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
        self.favorites_tree.column("name", width=240, stretch=True)
        self.favorites_tree.column(
            "last_used",
            width=140,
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
        actions.grid(row=5, column=0, sticky="ew", padx=5, pady=2)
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
        ).grid(row=6, column=0, sticky="w", padx=7, pady=(2, 5))
        self._favorites_status.set(self.tr("favorites.hint"))

    def _build_card(
        self,
        body: ttk.Frame,
        row: int,
        label_key: str,
    ) -> ttk.LabelFrame:
        frame = ttk.LabelFrame(body, text=self.tr(label_key))
        self._remember(frame, label_key)
        frame.grid(
            row=row,
            column=0,
            sticky="ew",
            padx=5,
            pady=3,
        )
        frame.columnconfigure(1, weight=1)
        return frame

    def _add_bool(
        self,
        parent: ttk.Frame,
        key: str,
        *,
        row: int | None = None,
        column: int = 0,
    ) -> None:
        if row is None:
            row = self._next_row(parent)
        spec = PARAMETERS_BY_KEY[key]
        variable = self._bool_vars.setdefault(key, tk.BooleanVar())
        widget = self._remember(
            ttk.Checkbutton(
                parent,
                text=self.tr(spec.label_key),
                variable=variable,
                command=lambda selected=key: self._on_bool(selected),
            ),
            spec.label_key,
        )
        widget.grid(
            row=row,
            column=column,
            sticky="w",
            padx=8,
            pady=3,
        )
        self._bool_widgets[key] = widget

    def _add_float(
        self,
        parent: ttk.Frame,
        key: str,
    ) -> None:
        spec = PARAMETERS_BY_KEY[key]
        row = self._next_row(parent)
        self._remember(
            ttk.Label(parent, text=self.tr(spec.label_key)),
            spec.label_key,
        ).grid(row=row, column=0, sticky="w", padx=8, pady=(2, 0))
        readout = tk.StringVar()
        self._float_readouts[key] = readout
        ttk.Label(
            parent,
            textvariable=readout,
            style="Secondary.TLabel",
            width=8,
            anchor="e",
        ).grid(row=row, column=2, sticky="e", padx=8)
        variable = tk.DoubleVar(value=0.0)
        self._float_vars[key] = variable
        scale = PositionScale(
            parent,
            from_=0.0,
            to=1.0,
            variable=variable,
            command=lambda value, selected=key: self._on_float(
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

    @staticmethod
    def _next_row(parent: ttk.Frame) -> int:
        rows = []
        for child in parent.winfo_children():
            info = child.grid_info()
            if "row" in info:
                try:
                    rows.append(int(info["row"]))
                except (TypeError, ValueError):
                    continue
        return max(rows, default=-1) + 1

    def _add_direction_controls(self, parent: ttk.Frame) -> None:
        for index, (key, minimum, maximum) in enumerate(
            (
                ("ShF_OffsetYaw", YAW_MIN_DEGREES, YAW_MAX_DEGREES),
                ("ShF_OffsetPitch", PITCH_MIN_DEGREES, PITCH_MAX_DEGREES),
            )
        ):
            spec = PARAMETERS_BY_KEY[key]
            label = self._remember(
                ttk.Label(parent, text=self.tr(spec.label_key)),
                spec.label_key,
            )
            label.grid(row=index * 2, column=0, sticky="w", padx=8)
            variable = (
                self._yaw_var if key == "ShF_OffsetYaw" else self._pitch_var
            )
            scale_class = (
                CyclicPositionScale
                if key == "ShF_OffsetYaw"
                else PositionScale
            )
            scale = scale_class(
                parent,
                from_=minimum,
                to=maximum,
                variable=variable,
                command=(
                    self._on_yaw_scale
                    if key == "ShF_OffsetYaw"
                    else self._on_pitch_scale
                ),
            )
            scale.grid(
                row=index * 2 + 1,
                column=0,
                sticky="ew",
                padx=8,
                pady=(0, 3),
            )
            self._direction_widgets.extend((label, scale))
            if key == "ShF_OffsetYaw":
                self._yaw_scale = scale
            else:
                self._pitch_scale = scale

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
        direction_changed = False
        changed_float = False
        try:
            for key, value in values.items():
                if key not in PARAMETERS_BY_KEY:
                    continue
                changed = self._set_parameter_value(key, value)
                direction_changed = direction_changed or (
                    changed
                    and key
                    in {"ShF_OffsetYaw", "ShF_OffsetPitch"}
                )
                changed_float = changed_float or (
                    changed
                    and key in self._float_vars
                )
        finally:
            self._syncing = False
        if direction_changed:
            self._refresh_direction_readout()
        if changed_float:
            self._refresh_all_float_readouts()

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
        self.notebook.tab(1, text=self.tr("tab.effects"))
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
        self.effects_page.apply_palette(palette)
        if self._dome is not None:
            self._dome.apply_palette(palette)

    def shutdown(self) -> None:
        if self._shutdown_done:
            return
        self._clear_pending_echo_updates()
        self._shutdown_done = True

    def _flush_echo_updates(self) -> None:
        self._echo_flush_after_id = None
        pending = dict(self._pending_echo_values)
        self._pending_echo_values.clear()
        if not pending:
            return
        direction_changed = False
        float_changed = False
        self._syncing = True
        try:
            for key, value in pending.items():
                if not self._set_parameter_value(key, value):
                    continue
                if key in {"ShF_OffsetYaw", "ShF_OffsetPitch"}:
                    direction_changed = True
                elif key in self._float_vars:
                    float_changed = True
        finally:
            self._syncing = False
        if direction_changed:
            self._refresh_direction_readout()
        if float_changed:
            self._refresh_all_float_readouts()

    def _clear_pending_echo_updates(self) -> None:
        self._pending_echo_values.clear()
        self.host.cancel_ui(self._echo_flush_after_id)
        self._echo_flush_after_id = None

    def _set_parameter_value(
        self,
        key: str,
        value: bool | float,
    ) -> bool:
        parameter = PARAMETERS_BY_KEY[key]
        if parameter.kind == "bool":
            variable = self._bool_vars.get(key)
            if variable is None:
                return False
            normalized = bool(value)
            if bool(variable.get()) == normalized:
                return False
            variable.set(normalized)
            return True
        if key == "ShF_OffsetYaw":
            current = float(self._yaw_var.get())
            angle = nearest_yaw(float(value), current)
            if abs(current - angle) <= 1e-6:
                return False
            self._yaw_var.set(angle)
            return True
        if key == "ShF_OffsetPitch":
            current = float(self._pitch_var.get())
            angle = value_to_pitch(float(value))
            if abs(current - angle) <= 1e-6:
                return False
            self._pitch_var.set(angle)
            return True
        variable = self._float_vars.get(key)
        if variable is None:
            return False
        normalized = max(0.0, min(1.0, float(value)))
        if abs(float(variable.get()) - normalized) <= 1e-6:
            return False
        variable.set(normalized)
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
        direction_ready = {
            "ShF_OffsetYaw",
            "ShF_OffsetPitch",
        }.issubset(supported)
        for widget in self._direction_widgets:
            widget.configure(
                state="normal" if direction_ready else "disabled"
            )
        if self._dome is not None:
            self._dome.set_enabled(direction_ready)
        for key, button in self._maintenance_buttons.items():
            button.configure(
                state="normal" if key in supported else "disabled"
            )
        preset_state = (
            "normal" if self._capabilities.detected else "disabled"
        )
        for button in self._builtin_buttons:
            button.configure(state=preset_state)
        self._refresh_favorite_actions()

    def _refresh_status(self) -> None:
        capabilities = self._capabilities
        if not capabilities.detected:
            self._status_var.set(self.tr("status.missing"))
            self._hint_var.set(self.tr("status.install"))
            return
        if capabilities.status == "partial":
            self._status_var.set(
                self.tr(
                    "status.partial",
                    count=len(capabilities.missing_optional),
                )
            )
            self._hint_var.set(self.tr("status.partial_hint"))
        else:
            self._status_var.set(self.tr("status.ready"))
            self._hint_var.set(self.tr("status.ready_hint"))

    def _refresh_readouts(self) -> None:
        self._refresh_direction_readout()
        self._refresh_all_float_readouts()

    def _refresh_all_float_readouts(self) -> None:
        for key, readout in self._float_readouts.items():
            variable = self._float_vars.get(key)
            if variable is not None:
                readout.set(f"{float(variable.get()) * 100.0:.0f}%")

    def _refresh_direction_readout(self) -> None:
        yaw = float(self._yaw_var.get())
        pitch = float(self._pitch_var.get())
        if self._dome is not None:
            self._dome.set_direction(yaw, pitch)
        self._direction_readout.set(
            self.tr(
                "dome.readout",
                yaw=f"{yaw:.1f}",
                pitch=f"{pitch:.1f}",
            )
        )

    def _on_bool(self, key: str) -> None:
        if not self._syncing:
            self.plugin.set_bool(key, bool(self._bool_vars[key].get()))

    def _on_float(self, key: str, value: str) -> None:
        if self._syncing:
            return
        self.plugin.set_float(key, float(value))
        self._float_readouts[key].set(f"{float(value) * 100.0:.0f}%")

    def _on_yaw_scale(self, value: str) -> None:
        if not self._syncing:
            self.plugin.set_direction(
                float(value),
                float(self._pitch_var.get()),
            )
            self._refresh_direction_readout()

    def _on_pitch_scale(self, value: str) -> None:
        if not self._syncing:
            self.plugin.set_direction(
                float(self._yaw_var.get()),
                float(value),
            )
            self._refresh_direction_readout()

    def _on_direction_drag(self, yaw: float, pitch: float) -> None:
        if self._syncing:
            return
        self._syncing = True
        try:
            self._yaw_var.set(yaw)
            self._pitch_var.set(pitch)
        finally:
            self._syncing = False
        self.plugin.set_direction(yaw, pitch)
        self._refresh_direction_readout()

    def _on_page_changed(self, _event: tk.Event | None = None) -> None:
        try:
            index = self.notebook.index(self.notebook.select())
        except tk.TclError:
            return
        self._controls_workspace.set_preview_visible(True)
        self.host.set_plugin_page(
            self.plugin.manifest.plugin_id,
            self.page_id_at(index),
        )

    def _redetect(self) -> None:
        capabilities = self.plugin.redetect_current_avatar()
        self.on_capabilities_changed(
            capabilities,
            self.plugin.current_values(),
            self.plugin.known_keys(),
        )

    def _apply_defaults(self) -> None:
        self.plugin.apply_defaults()
        self._favorites_status.set(self.tr("favorites.defaults_applied"))

    def _apply_builtin(self, preset_id: str) -> None:
        skipped = self.plugin.apply_builtin_preset(preset_id)
        self._favorites_status.set(
            self.tr(
                "presets.applied",
                skipped=skipped,
            )
        )

    def _confirm_reset(self) -> None:
        if messagebox.askyesno(
            self.tr("maintenance.title"),
            self.tr("maintenance.reset_confirm"),
            parent=self.widget,
        ):
            self.plugin.trigger("ShF_ParamReset")

    def _confirm_clear(self) -> None:
        if messagebox.askyesno(
            self.tr("maintenance.title"),
            self.tr("maintenance.clear_confirm"),
            parent=self.widget,
        ):
            self.plugin.trigger("ShF_ParamClear")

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
            updated = self.plugin.favorites.rename(
                favorite.favorite_id,
                name,
            )
        except (KeyError, ValueError) as exc:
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
        path = filedialog.askopenfilename(
            title=self.tr("favorites.import"),
            filetypes=(
                (self.tr("favorites.json"), "*.json"),
                (self.tr("favorites.all_files"), "*.*"),
            ),
            parent=self.widget,
        )
        if not path:
            return
        try:
            source = Path(path)
            if source.stat().st_size > FAVORITES_IMPORT_MAX_BYTES:
                raise ValueError(self.tr("favorites.import_too_large"))
            payload = read_json_object(source)
            count = self.plugin.favorites.import_payload(payload)
        except (OSError, TypeError, ValueError) as exc:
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
        path = filedialog.asksaveasfilename(
            title=self.tr("favorites.export"),
            defaultextension=".json",
            filetypes=((self.tr("favorites.json"), "*.json"),),
            parent=self.widget,
        )
        if not path:
            return
        try:
            atomic_write_json(
                Path(path),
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

    def _refresh_favorite_actions(self, _event: Any = None) -> None:
        buttons = getattr(self, "_favorite_action_buttons", ())
        state = "normal" if self._selected_favorite_id() else "disabled"
        if not self._capabilities.detected and buttons:
            state = "disabled"
        for button in buttons:
            button.configure(state=state)

    def _selected_favorite_id(self) -> str:
        tree = getattr(self, "favorites_tree", None)
        if tree is None:
            return ""
        selected = tree.selection()
        return str(selected[0]) if selected else ""

    def _get_selected_favorite(self) -> Favorite | None:
        favorite_id = self._selected_favorite_id()
        if not favorite_id:
            return None
        try:
            return self.plugin.favorites.get(favorite_id)
        except KeyError:
            return None

    def _format_last_used(self, raw: str | None) -> str:
        if not raw:
            return self.tr("favorites.never")
        try:
            timestamp = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        except ValueError:
            return raw
        return timestamp.astimezone().strftime("%Y-%m-%d %H:%M")

    def _drag_start(self, event: tk.Event) -> None:
        item = self.favorites_tree.identify_row(event.y)
        self._drag_item = item
        self._drag_moved = False

    def _drag_motion(self, event: tk.Event) -> None:
        if not self._drag_item:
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
        if self._drag_item and self._drag_moved:
            ordered = list(self.favorites_tree.get_children())
            try:
                self.plugin.favorites.reorder(ordered)
            except (KeyError, ValueError):
                pass
        self._drag_item = ""
        self._drag_moved = False

    def _remember(self, widget: ttk.Widget, key: str) -> ttk.Widget:
        self._texts.append((widget, key))
        return widget
