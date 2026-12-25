from __future__ import annotations

import json
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog, ttk
from typing import Any

from core.constants import FAVORITES_IMPORT_MAX_BYTES
from plugins.toneloom.controls import (
    LightDirectionSphere,
    ToneLoomColorPalette,
    ToneLoomHuePalette,
    palette_to_xy,
)
from plugins.toneloom.manifest import (
    BACKLIGHT_COLOR_HUE,
    BACKLIGHT_COLOR_X,
    BACKLIGHT_COLOR_Y,
    LIGHT_DIR_HORIZONTAL,
    LIGHT_DIR_VERTICAL,
    PARAMETERS,
    PARAMETERS_BY_KEY,
    RIM_COLOR_X,
    RIM_COLOR_Y,
    direction_activation_values,
    horizontal_zone,
    vertical_zone,
)
from plugins.toneloom.mapping import Capabilities
from ui.widgets import AdaptivePreviewWorkspace, VerticalScrolledFrame

PAGE_KEYS = ("grade", "form")
PAGE_SECTIONS: dict[str, tuple[str, ...]] = {
    "grade": ("main", "brightness", "grade", "light_adjust"),
    "form": ("backlight", "rim", "shadow", "audiolink"),
}
SECTION_KEYS = {
    "main": "section.main",
    "brightness": "section.brightness",
    "grade": "section.grade",
    "light_adjust": "section.light_adjust",
    "backlight": "section.backlight",
    "rim": "section.rim",
    "shadow": "section.shadow",
    "audiolink": "section.audiolink",
    "direction": "section.direction",
}
WHEEL_KEYS: dict[str, tuple[str, str]] = {
    "backlight": (BACKLIGHT_COLOR_X, BACKLIGHT_COLOR_Y),
    "rim": (RIM_COLOR_X, RIM_COLOR_Y),
}
DIRECTION_CONTROLS = (
    (LIGHT_DIR_VERTICAL, "Vertical", "v", "vertical"),
    (LIGHT_DIR_HORIZONTAL, "Horizontal", "h", "horizontal"),
)


class ToneLoomView:
    def __init__(self, parent: tk.Misc, plugin: Any, host: Any) -> None:
        self.plugin = plugin
        self.host = host
        self.tr = host.translate
        self.widget = ttk.Frame(parent)
        self.widget.columnconfigure(0, weight=1)
        self.widget.rowconfigure(1, weight=1)
        self._palette: Any = None
        self._syncing = False
        self._shutdown = False
        self._supported: frozenset[str] = frozenset()
        self._transport_signature: tuple[tuple[str, str], ...] = ()
        self._capabilities = plugin.capabilities()
        self._bool_vars: dict[str, tk.BooleanVar] = {}
        self._float_vars: dict[str, tk.DoubleVar] = {}
        self._readouts: dict[str, tk.StringVar] = {}
        self._scrolls: list[VerticalScrolledFrame] = []
        self._workspace: AdaptivePreviewWorkspace | None = None
        self._color_palettes: dict[str, ToneLoomColorPalette] = {}
        self._color_readouts: dict[str, tk.StringVar] = {}
        self._hue_palette: ToneLoomHuePalette | None = None
        self._hue_readout: tk.StringVar | None = None
        self._sphere: LightDirectionSphere | None = None
        self._direction_vars: dict[str, tk.DoubleVar] = {}
        self._direction_readouts: dict[str, tk.StringVar] = {}
        self._direction_values = (0.0, 0.5)
        self._favorite_tree: ttk.Treeview | None = None
        self._favorite_entry: ttk.Entry | None = None
        self._favorite_name_var = tk.StringVar()
        self._favorite_status_var = tk.StringVar()
        self._rebuild()

    def _tr(self, key: str, default: str) -> str:
        value = self.tr(key)
        return default if not value or value == key else str(value)

    def _transport_signature_for(self, capabilities: Capabilities) -> tuple[tuple[str, str], ...]:
        return tuple(sorted((slot.logical_key, slot.address) for slot in capabilities.slots))

    def _rebuild(self) -> None:
        for child in self.widget.winfo_children():
            child.destroy()
        self._bool_vars.clear()
        self._float_vars.clear()
        self._readouts.clear()
        self._scrolls.clear()
        self._workspace = None
        self._color_palettes.clear()
        self._color_readouts.clear()
        self._hue_palette = None
        self._hue_readout = None
        self._sphere = None
        self._direction_vars.clear()
        self._direction_readouts.clear()
        self._favorite_tree = None
        self._favorite_entry = None
        self._favorite_status_var = tk.StringVar()
        capabilities = self.plugin.capabilities()
        self._capabilities = capabilities
        self._supported = capabilities.supported_keys
        self._transport_signature = self._transport_signature_for(capabilities)
        snapshot = self.plugin.current_snapshot()
        self._build_header()
        self._build_status(capabilities)
        self._build_pages(snapshot)
        self.sync_all(snapshot, capabilities)
        if self._palette is not None:
            self.apply_theme(self._palette)

    def _build_header(self) -> None:
        header = ttk.Frame(self.widget)
        header.grid(row=0, column=0, sticky="ew", padx=8, pady=(7, 2))
        header.columnconfigure(1, weight=1)
        ttk.Label(
            header,
            text=self._tr("title", "ToneLoom"),
            style="BentoTitle.TLabel",
        ).grid(row=0, column=0, sticky="w")
        self._status_var = tk.StringVar()
        ttk.Label(header, textvariable=self._status_var).grid(row=0, column=1, sticky="e")
        ttk.Label(
            header,
            text=self._tr(
                "subtitle",
                "Experimental native OSC workbench for ToneLoom lighting",
            ),
        ).grid(row=1, column=0, columnspan=2, sticky="w", pady=(2, 0))

    def _build_status(self, capabilities: Capabilities) -> None:
        bar = ttk.Frame(self.widget)
        bar.grid(row=1, column=0, sticky="ew", padx=8, pady=(4, 2))
        bar.columnconfigure(0, weight=1)
        ttk.Label(
            bar,
            text=self._tr(
                "transport.note",
                "Native controls are sent unchanged. Compressed controls use ToneLoom's local …/Raw input.",
            ),
            wraplength=720,
        ).grid(row=0, column=0, sticky="w")
        ttk.Button(
            bar,
            text=self._tr("action.reset", "Reset controls"),
            command=self._reset_defaults,
        ).grid(row=0, column=1, padx=(8, 0))
        ttk.Button(
            bar,
            text=self._tr("action.redetect", "Redetect"),
            command=self.plugin.redetect,
        ).grid(row=0, column=2, padx=(6, 0))
        ttk.Button(
            bar,
            text=self._tr("action.resend", "Resend saved"),
            command=self.plugin.send_all_known,
        ).grid(row=0, column=3, padx=(6, 0))
        self._refresh_status()

    def _page_label(self, page: str) -> str:
        defaults = {
            "grade": "Light & color",
            "form": "Contours & effects",
            "direction": "Light direction",
        }
        return self._tr("page." + page, defaults[page])

    def _section_label(self, section: str) -> str:
        defaults = {
            "main": "Master",
            "brightness": "Brightness",
            "grade": "Color",
            "light_adjust": "Light response",
            "backlight": "Backlight",
            "rim": "Rim light",
            "shadow": "Shadows",
            "audiolink": "AudioLink emission",
            "direction": "Light direction",
        }
        return self._tr(SECTION_KEYS[section], defaults[section])

    def _build_pages(self, snapshot: dict[str, bool | float]) -> None:
        if not self._supported:
            empty = ttk.Frame(self.widget)
            empty.grid(row=2, column=0, sticky="nsew", padx=12, pady=12)
            self.widget.rowconfigure(2, weight=1)
            ttk.Label(
                empty,
                text=self._tr(
                    "status.empty",
                    "No ToneLoom controls were detected. Enable ToneLoom gimmicks and upload the avatar, then choose Redetect.",
                ),
                wraplength=680,
            ).pack(anchor="w")
            return
        self.widget.rowconfigure(2, weight=1)
        workspace = AdaptivePreviewWorkspace(self.widget)
        workspace.COMPACT_HEIGHT = 430
        workspace.grid(
            row=2,
            column=0,
            sticky="nsew",
            padx=4,
            pady=(1, 4),
        )
        self._workspace = workspace
        direction_pane = ttk.Frame(workspace)
        self._build_direction_pane(direction_pane, snapshot)
        notebook = ttk.Notebook(workspace)
        page_count = 0
        for page in PAGE_KEYS:
            sections = [
                section
                for section in PAGE_SECTIONS[page]
                if any(
                    parameter.section == section and parameter.key in self._supported
                    for parameter in PARAMETERS
                )
            ]
            if not sections:
                continue
            scroll = VerticalScrolledFrame(notebook)
            self._scrolls.append(scroll)
            notebook.add(scroll, text=self._page_label(page))
            page_count += 1
            body = scroll.body
            body.columnconfigure(0, weight=1)
            for row, section in enumerate(sections):
                self._build_section(body, section, row, snapshot)
        self._build_favorites_page(notebook)
        notebook.add(
            self._favorites_page,
            text=self._tr("page.favorites", "Favorites"),
        )
        page_count += 1
        if page_count:
            detail: ttk.Frame = notebook
        else:
            detail = ttk.Frame(workspace)
            ttk.Label(
                detail,
                text=self._tr(
                    "status.direction_only",
                    "Direction lighting is ready. Other ToneLoom controls are not advertised by this avatar.",
                ),
                wraplength=360,
            ).pack(anchor="w", padx=10, pady=10)
        workspace.set_panes(direction_pane, detail)
        # Like ShadowField, the light-source pane is persistent on every
        # content page and is never hidden by page selection.
        workspace.set_preview_visible(True)

    def _build_section(
        self,
        body: ttk.Frame,
        section: str,
        row: int,
        snapshot: dict[str, bool | float],
    ) -> None:
        frame = ttk.LabelFrame(body, text=self._section_label(section))
        frame.grid(row=row, column=0, sticky="ew", padx=8, pady=6)
        frame.columnconfigure(1, weight=1)
        if section == "direction":
            self._build_direction(frame, snapshot)
            return
        row_index = 0
        if section in WHEEL_KEYS and all(key in self._supported for key in WHEEL_KEYS[section]):
            self._build_color_palette(frame, section, row_index)
            row_index += 1
        if section == "backlight" and BACKLIGHT_COLOR_HUE in self._supported:
            self._build_hue(frame, row_index)
            row_index += 1
        paired = set()
        if section in WHEEL_KEYS and all(key in self._supported for key in WHEEL_KEYS[section]):
            paired.update(WHEEL_KEYS[section])
        if section == "backlight" and BACKLIGHT_COLOR_HUE in self._supported:
            paired.add(BACKLIGHT_COLOR_HUE)
        for parameter in PARAMETERS:
            if parameter.section != section or parameter.key not in self._supported:
                continue
            if parameter.key in paired or parameter.control.startswith("direction_"):
                continue
            if parameter.control == "toggle":
                self._build_toggle(frame, parameter, row_index)
            elif parameter.control == "slider":
                self._build_slider(frame, parameter, row_index)
            else:
                # A single signed axis without its partner remains usable.
                self._build_axis_fallback(frame, parameter, row_index)
            row_index += 1

    def _build_toggle(self, frame: ttk.Frame, parameter: Any, row: int) -> None:
        variable = tk.BooleanVar(value=bool(self.plugin.current_snapshot()[parameter.key]))
        self._bool_vars[parameter.key] = variable
        ttk.Checkbutton(
            frame,
            text=self._parameter_label(parameter),
            variable=variable,
            command=lambda key=parameter.key, var=variable: self._on_toggle(key, var),
        ).grid(row=row, column=0, columnspan=3, sticky="w", padx=10, pady=7)

    def _build_slider(self, frame: ttk.Frame, parameter: Any, row: int) -> None:
        value = float(self.plugin.current_snapshot()[parameter.key])
        variable = tk.DoubleVar(value=value)
        readout = tk.StringVar(value=self._percent(value))
        self._float_vars[parameter.key] = variable
        self._readouts[parameter.key] = readout
        ttk.Label(frame, text=self._parameter_label(parameter)).grid(
            row=row, column=0, sticky="w", padx=(10, 8), pady=5
        )
        ttk.Scale(
            frame,
            from_=float(parameter.minimum),
            to=float(parameter.maximum),
            orient=tk.HORIZONTAL,
            variable=variable,
            command=lambda raw, key=parameter.key: self._on_slider(key, raw),
        ).grid(row=row, column=1, sticky="ew", padx=5, pady=5)
        ttk.Label(frame, textvariable=readout, width=8, anchor="e").grid(
            row=row, column=2, sticky="e", padx=(6, 10), pady=5
        )

    def _build_axis_fallback(self, frame: ttk.Frame, parameter: Any, row: int) -> None:
        value = float(self.plugin.current_snapshot()[parameter.key])
        variable = tk.DoubleVar(value=value)
        readout = tk.StringVar(value=f"{value:+.2f}")
        self._float_vars[parameter.key] = variable
        self._readouts[parameter.key] = readout
        ttk.Label(frame, text=self._parameter_label(parameter)).grid(
            row=row, column=0, sticky="w", padx=(10, 8), pady=5
        )
        ttk.Scale(
            frame,
            from_=-1.0,
            to=1.0,
            orient=tk.HORIZONTAL,
            variable=variable,
            command=lambda raw, key=parameter.key: self._on_axis(key, raw),
        ).grid(row=row, column=1, sticky="ew", padx=5, pady=5)
        ttk.Label(frame, textvariable=readout, width=8, anchor="e").grid(
            row=row, column=2, sticky="e", padx=(6, 10), pady=5
        )

    def _build_color_palette(
        self,
        frame: ttk.Frame,
        section: str,
        row: int,
    ) -> None:
        x_key, y_key = WHEEL_KEYS[section]
        snapshot = self.plugin.current_snapshot()
        holder = ttk.Frame(frame)
        holder.grid(row=row, column=0, columnspan=3, sticky="ew", padx=10, pady=8)
        holder.columnconfigure(0, weight=1)
        ttk.Label(
            holder,
            text=self._tr("color_palette.title", "Color palette · Hue / saturation"),
        ).grid(row=0, column=0, sticky="w", pady=(0, 4))
        palette = ToneLoomColorPalette(
            holder,
            on_change=lambda hue, strength, name=section: self._on_color_palette(
                name,
                hue,
                strength,
            ),
        )
        palette.grid(row=1, column=0, sticky="ew")
        self._color_palettes[section] = palette
        readout = tk.StringVar()
        self._color_readouts[section] = readout
        ttk.Label(
            holder,
            textvariable=readout,
            style="Secondary.TLabel",
        ).grid(row=2, column=0, sticky="w", pady=(4, 0))
        palette.set_from_xy(float(snapshot[x_key]), float(snapshot[y_key]))
        self._refresh_color_readout(section)

    def _build_hue(self, frame: ttk.Frame, row: int) -> None:
        snapshot = self.plugin.current_snapshot()
        holder = ttk.Frame(frame)
        holder.grid(row=row, column=0, columnspan=3, sticky="ew", padx=10, pady=8)
        holder.columnconfigure(0, weight=1)
        ttk.Label(
            holder,
            text=self._tr("color_palette.backlight", "Backlight color palette"),
        ).grid(row=0, column=0, sticky="w", pady=(0, 4))
        palette = ToneLoomHuePalette(holder, on_change=self._on_hue)
        palette.grid(row=1, column=0, sticky="ew")
        palette.set_value(float(snapshot[BACKLIGHT_COLOR_HUE]))
        self._hue_palette = palette
        readout = tk.StringVar()
        self._hue_readout = readout
        ttk.Label(
            holder,
            textvariable=readout,
            style="Secondary.TLabel",
        ).grid(row=2, column=0, sticky="w", pady=(4, 0))
        self._refresh_hue_readout()

    def _build_direction_pane(
        self,
        frame: ttk.Frame,
        snapshot: dict[str, bool | float],
    ) -> None:
        frame.columnconfigure(0, weight=1)
        ttk.Label(
            frame,
            text=self._tr("direction.workspace", "Light source"),
            style="BentoTitle.TLabel",
        ).grid(row=0, column=0, sticky="w", padx=4, pady=(2, 1))
        controls = [p for p in PARAMETERS if p.section == "direction"]
        for parameter in controls:
            if parameter.control == "toggle" and parameter.key in self._supported:
                self._build_toggle(frame, parameter, 1)
        sphere = LightDirectionSphere(
            frame,
            on_change=self._on_direction,
            size=188,
        )
        sphere.grid(row=2, column=0, pady=(0, 3))
        self._sphere = sphere
        bars = ttk.Frame(frame)
        bars.grid(row=3, column=0, sticky="ew", padx=5, pady=(0, 2))
        bars.columnconfigure(0, weight=1)
        row_index = 0
        for index, (key, default, label_suffix, guide_suffix) in enumerate(DIRECTION_CONTROLS):
            if key not in self._supported:
                continue
            variable = tk.DoubleVar(
                value=float(snapshot.get(key, 0.0 if index == 0 else 0.5)) * 100.0
            )
            self._direction_vars[key] = variable
            box = ttk.Frame(bars)
            box.grid(row=row_index, column=0, sticky="ew", pady=(1, 4))
            box.columnconfigure(0, weight=1)
            ttk.Label(
                box,
                text=self._tr(f"direction.{label_suffix}", default),
            ).grid(row=0, column=0, sticky="w")
            readout = tk.StringVar()
            self._direction_readouts[key] = readout
            ttk.Label(
                box,
                textvariable=readout,
                style="Secondary.TLabel",
                justify="right",
            ).grid(row=0, column=1, sticky="e")
            ttk.Scale(
                box,
                from_=0.0,
                to=100.0,
                orient=tk.HORIZONTAL,
                variable=variable,
                command=lambda raw, axis=key: self._on_direction_scale(
                    axis,
                    raw,
                ),
            ).grid(row=1, column=0, columnspan=2, sticky="ew", pady=(1, 0))
            ttk.Label(
                box,
                text=self._tr(
                    f"direction.{guide_suffix}_guide",
                    (
                        "0 top · 25 front · 50 bottom · 75 behind"
                        if index == 0
                        else "0 behind · 25 left · 50 front · 75 right"
                    ),
                ),
                wraplength=198,
                style="Secondary.TLabel",
                justify="left",
            ).grid(row=2, column=0, columnspan=2, sticky="w", pady=(1, 0))
            row_index += 1
        if not self._direction_vars:
            ttk.Label(
                frame,
                text=self._tr(
                    "direction.unavailable",
                    "This avatar does not advertise ToneLoom light direction controls.",
                ),
                wraplength=198,
                style="Secondary.TLabel",
            ).grid(row=4, column=0, sticky="w", padx=8, pady=4)
        ttk.Label(
            frame,
            text=self._tr(
                "direction.drag_hint",
                "Drag the sphere to orbit the light; drag right turns horizontally, drag down advances vertically.",
            ),
            wraplength=198,
            style="Secondary.TLabel",
        ).grid(row=5, column=0, sticky="w", padx=8, pady=(2, 6))
        self._sync_direction(snapshot)

    def _build_favorites_page(self, parent: ttk.Notebook) -> None:
        frame = ttk.Frame(parent)
        self._favorites_page = frame
        frame.columnconfigure(0, weight=1)
        frame.rowconfigure(3, weight=1)
        ttk.Label(
            frame,
            text=self._tr("favorite.title", "ToneLoom favorites"),
            style="BentoTitle.TLabel",
        ).grid(row=0, column=0, sticky="w", padx=8, pady=(7, 2))
        capture = ttk.Frame(frame)
        capture.grid(row=1, column=0, sticky="ew", padx=8, pady=(2, 5))
        capture.columnconfigure(1, weight=1)
        ttk.Label(
            capture,
            text=self._tr("favorite.name", "Favorite name"),
        ).grid(row=0, column=0, sticky="w", padx=(0, 7))
        entry = ttk.Entry(capture, textvariable=self._favorite_name_var)
        entry.grid(row=0, column=1, sticky="ew")
        entry.bind("<Return>", lambda _event: self._add_favorite())
        self._favorite_entry = entry
        ttk.Button(
            capture,
            text=self._tr("favorite.add", "Add current"),
            command=self._add_favorite,
        ).grid(row=0, column=2, padx=(7, 0))
        ttk.Label(
            frame,
            text=self._tr(
                "favorite.note",
                "Favorites store the currently supported ToneLoom controls. Apply only overwrites controls present in the selected favorite.",
            ),
            wraplength=650,
            style="Secondary.TLabel",
        ).grid(row=2, column=0, sticky="w", padx=8, pady=(0, 5))
        tree_holder = ttk.Frame(frame)
        tree_holder.grid(row=3, column=0, sticky="nsew", padx=8, pady=2)
        tree_holder.columnconfigure(0, weight=1)
        tree_holder.rowconfigure(0, weight=1)
        tree = ttk.Treeview(
            tree_holder,
            columns=("name",),
            show="headings",
            selectmode="browse",
            height=12,
        )
        tree.heading(
            "name",
            text=self._tr("favorite.column.name", "Name"),
        )
        tree.column("name", anchor="w", stretch=True)
        tree.grid(row=0, column=0, sticky="nsew")
        scrollbar = ttk.Scrollbar(
            tree_holder,
            orient=tk.VERTICAL,
            command=tree.yview,
        )
        tree.configure(yscrollcommand=scrollbar.set)
        scrollbar.grid(row=0, column=1, sticky="ns")
        tree.bind("<Double-1>", lambda _event: self._apply_selected_favorite())
        self._favorite_tree = tree
        actions = ttk.Frame(frame)
        actions.grid(row=4, column=0, sticky="ew", padx=8, pady=(5, 2))
        for column in range(4):
            actions.columnconfigure(column, weight=1)
        action_specs = (
            ("favorite.apply", "Apply", self._apply_selected_favorite),
            ("favorite.rename", "Rename", self._rename_selected_favorite),
            ("favorite.duplicate", "Duplicate", self._duplicate_selected_favorite),
            ("favorite.delete", "Delete", self._delete_selected_favorite),
        )
        for column, (key, default, command) in enumerate(action_specs):
            ttk.Button(
                actions,
                text=self._tr(key, default),
                command=command,
            ).grid(row=0, column=column, sticky="ew", padx=2)
        transfer = ttk.Frame(frame)
        transfer.grid(row=5, column=0, sticky="ew", padx=8, pady=(3, 5))
        for column in range(4):
            transfer.columnconfigure(column, weight=1)
        transfer_specs = (
            ("favorite.up", "Move up", lambda: self._move_selected_favorite(-1)),
            ("favorite.down", "Move down", lambda: self._move_selected_favorite(1)),
            ("favorite.import", "Import", self._import_favorites),
            ("favorite.export", "Export", self._export_favorites),
        )
        for column, (key, default, command) in enumerate(transfer_specs):
            ttk.Button(
                transfer,
                text=self._tr(key, default),
                command=command,
            ).grid(row=0, column=column, sticky="ew", padx=2)
        ttk.Label(
            frame,
            textvariable=self._favorite_status_var,
            wraplength=650,
            style="Secondary.TLabel",
        ).grid(row=6, column=0, sticky="w", padx=8, pady=(3, 7))
        self._refresh_favorites()

    def _parameter_label(self, parameter: Any) -> str:
        fallback = parameter.key.rsplit("/", 1)[-1]
        return self._tr(parameter.label_key, fallback)

    @staticmethod
    def _percent(value: float) -> str:
        return f"{round(float(value) * 100):d}%"

    # Widget events -------------------------------------------------------

    def _on_toggle(self, key: str, variable: tk.BooleanVar) -> None:
        if self._syncing:
            return
        self.plugin.update_values({key: bool(variable.get())})

    def _on_slider(self, key: str, raw: Any) -> None:
        if self._syncing:
            return
        value = float(raw)
        readout = self._readouts.get(key)
        if readout is not None:
            readout.set(self._percent(value))
        self.plugin.update_values({key: value})

    def _on_axis(self, key: str, raw: Any) -> None:
        if self._syncing:
            return
        value = max(-1.0, min(1.0, float(raw)))
        self._readouts[key].set(f"{value:+.2f}")
        self.plugin.update_values({key: value})

    def _on_color_palette(
        self,
        section: str,
        hue: float,
        strength: float,
    ) -> None:
        if self._syncing:
            return
        x, y = palette_to_xy(hue, strength)
        x_key, y_key = WHEEL_KEYS[section]
        self.plugin.update_values({x_key: x, y_key: y})
        self._refresh_color_readout(section)

    def _refresh_color_readout(self, section: str) -> None:
        palette = self._color_palettes.get(section)
        readout = self._color_readouts.get(section)
        if palette is not None and readout is not None:
            hue, strength = palette.color
            x, y = palette_to_xy(hue, strength)
            readout.set(
                self._tr(
                    "color_palette.readout",
                    "Hue {hue}° · saturation {saturation}% · X {x:+.2f} / Y {y:+.2f}",
                ).format(
                    hue=round(hue * 360),
                    saturation=round(strength * 50),
                    x=x,
                    y=y,
                )
            )

    def _on_hue(self, value: float) -> None:
        if self._syncing:
            return
        self.plugin.update_values({BACKLIGHT_COLOR_HUE: value})
        self._refresh_hue_readout()

    def _refresh_hue_readout(self) -> None:
        if self._hue_palette is not None and self._hue_readout is not None:
            self._hue_readout.set(
                self._tr(
                    "color_palette.hue_readout",
                    "Hue rotation {angle}°",
                ).format(angle=round(self._hue_palette.value * 360))
            )

    def _on_direction(self, vertical: float, horizontal: float) -> None:
        if self._syncing:
            return
        vertical %= 1.0
        horizontal %= 1.0
        self._direction_values = (vertical, horizontal)
        if self._sphere is not None:
            self._sphere.set_direction(
                vertical,
                horizontal,
                vertical_enabled=LIGHT_DIR_VERTICAL in self._supported,
                horizontal_enabled=LIGHT_DIR_HORIZONTAL in self._supported,
            )
        if LIGHT_DIR_VERTICAL in self._direction_vars:
            self._direction_vars[LIGHT_DIR_VERTICAL].set(vertical * 100.0)
        if LIGHT_DIR_HORIZONTAL in self._direction_vars:
            self._direction_vars[LIGHT_DIR_HORIZONTAL].set(horizontal * 100.0)
        # ToneLoom's native direction layer is gated by both parameters when
        # the main switch was generated. Merely sending Vertical/Horizontal
        # otherwise updates animator values without changing the local avatar.
        # Enabling these gates here makes direction controls effective on the
        # first drag while leaving every other effect switch untouched.
        current = self.plugin.current_snapshot()
        activations = direction_activation_values(self._supported, current)
        values: dict[str, bool | float] = dict(activations)
        for gate in activations:
            variable = self._bool_vars.get(gate)
            if variable is not None:
                variable.set(True)
        if LIGHT_DIR_VERTICAL in self._supported:
            values[LIGHT_DIR_VERTICAL] = vertical
        if LIGHT_DIR_HORIZONTAL in self._supported:
            values[LIGHT_DIR_HORIZONTAL] = horizontal
        self.plugin.update_values(values)
        self._refresh_direction_readouts()

    def _on_direction_scale(self, axis: str, raw: Any) -> None:
        if self._syncing:
            return
        vertical, horizontal = self._direction_values
        value = max(0.0, min(1.0, float(raw) / 100.0))
        if axis == LIGHT_DIR_VERTICAL:
            vertical = value
        else:
            horizontal = value
        self._on_direction(vertical, horizontal)

    # Favorites and resetting -------------------------------------------

    def _reset_defaults(self) -> None:
        applied = self.plugin.apply_defaults()
        self._favorite_status_var.set(
            self._tr(
                "favorite.reset_done",
                "Reset {count} ToneLoom controls to PCS defaults.",
            ).format(count=applied)
        )

    def _refresh_favorites(self, selected_id: str | None = None) -> None:
        tree = self._favorite_tree
        if tree is None:
            return
        tree.delete(*tree.get_children())
        for favorite in self.plugin.favorites.favorites:
            tree.insert(
                "",
                "end",
                iid=favorite.favorite_id,
                values=(favorite.name,),
            )
        if selected_id and tree.exists(selected_id):
            tree.selection_set(selected_id)
            tree.focus(selected_id)
            tree.see(selected_id)

    def _selected_favorite_id(self) -> str | None:
        tree = self._favorite_tree
        if tree is None:
            return None
        selection = tree.selection()
        return str(selection[0]) if selection else None

    def _require_favorite_selection(self) -> str | None:
        favorite_id = self._selected_favorite_id()
        if favorite_id is None:
            self._favorite_status_var.set(
                self._tr(
                    "favorite.select_first",
                    "Select a favorite first.",
                )
            )
        return favorite_id

    def _favorite_error(self, detail: object) -> None:
        self._favorite_status_var.set(
            self._tr(
                "favorite.operation_failed",
                "Favorite operation failed: {detail}",
            ).format(detail=detail)
        )

    def _add_favorite(self) -> None:
        try:
            favorite = self.plugin.add_favorite(self._favorite_name_var.get())
        except (OSError, ValueError, KeyError, TypeError) as exc:
            self._favorite_error(exc)
            return
        self._favorite_name_var.set("")
        self._refresh_favorites(favorite.favorite_id)
        self._favorite_status_var.set(
            self._tr(
                "favorite.added",
                "Saved favorite “{name}”.",
            ).format(name=favorite.name)
        )

    def _apply_selected_favorite(self) -> None:
        favorite_id = self._require_favorite_selection()
        if favorite_id is None:
            return
        try:
            favorite = self.plugin.favorites.get(favorite_id)
            applied, skipped = self.plugin.apply_favorite(favorite_id)
        except (OSError, ValueError, KeyError, TypeError) as exc:
            self._favorite_error(exc)
            return
        self._refresh_favorites(favorite_id)
        self._favorite_status_var.set(
            self._tr(
                "favorite.applied",
                "Applied “{name}”: {applied} controls, skipped {skipped} unsupported controls.",
            ).format(
                name=favorite.name,
                applied=applied,
                skipped=skipped,
            )
        )

    def _rename_selected_favorite(self) -> None:
        favorite_id = self._require_favorite_selection()
        if favorite_id is None:
            return
        current = self.plugin.favorites.get(favorite_id)
        name = simpledialog.askstring(
            self._tr("favorite.rename", "Rename"),
            self._tr("favorite.rename_prompt", "New favorite name:"),
            initialvalue=current.name,
            parent=self.widget,
        )
        if name is None:
            return
        try:
            updated = self.plugin.rename_favorite(favorite_id, name)
        except (OSError, ValueError, KeyError, TypeError) as exc:
            self._favorite_error(exc)
            return
        self._refresh_favorites(updated.favorite_id)
        self._favorite_status_var.set(
            self._tr(
                "favorite.renamed",
                "Renamed favorite to “{name}”.",
            ).format(name=updated.name)
        )

    def _duplicate_selected_favorite(self) -> None:
        favorite_id = self._require_favorite_selection()
        if favorite_id is None:
            return
        try:
            duplicate = self.plugin.duplicate_favorite(favorite_id)
        except (OSError, ValueError, KeyError, TypeError) as exc:
            self._favorite_error(exc)
            return
        self._refresh_favorites(duplicate.favorite_id)
        self._favorite_status_var.set(
            self._tr(
                "favorite.duplicated",
                "Duplicated favorite as “{name}”.",
            ).format(name=duplicate.name)
        )

    def _delete_selected_favorite(self) -> None:
        favorite_id = self._require_favorite_selection()
        if favorite_id is None:
            return
        favorite = self.plugin.favorites.get(favorite_id)
        confirmed = messagebox.askyesno(
            self._tr("favorite.delete", "Delete"),
            self._tr(
                "favorite.delete_confirm",
                "Delete favorite “{name}”?",
            ).format(name=favorite.name),
            parent=self.widget,
        )
        if not confirmed:
            return
        try:
            self.plugin.delete_favorite(favorite_id)
        except (OSError, ValueError, KeyError, TypeError) as exc:
            self._favorite_error(exc)
            return
        self._refresh_favorites()
        self._favorite_status_var.set(
            self._tr(
                "favorite.deleted",
                "Deleted favorite “{name}”.",
            ).format(name=favorite.name)
        )

    def _move_selected_favorite(self, offset: int) -> None:
        favorite_id = self._require_favorite_selection()
        if favorite_id is None:
            return
        ids = [item.favorite_id for item in self.plugin.favorites.favorites]
        index = ids.index(favorite_id)
        target = index + offset
        if target < 0 or target >= len(ids):
            return
        ids[index], ids[target] = ids[target], ids[index]
        try:
            self.plugin.reorder_favorites(ids)
        except (OSError, ValueError, KeyError, TypeError) as exc:
            self._favorite_error(exc)
            return
        self._refresh_favorites(favorite_id)

    def _import_favorites(self) -> None:
        filename = filedialog.askopenfilename(
            parent=self.widget,
            title=self._tr("favorite.import", "Import"),
            filetypes=((self._tr("favorite.json_files", "JSON files"), "*.json"),),
        )
        if not filename:
            return
        try:
            path = Path(filename)
            if path.stat().st_size > FAVORITES_IMPORT_MAX_BYTES:
                raise ValueError("favorites file is too large")
            payload = json.loads(path.read_text(encoding="utf-8-sig"))
            imported = self.plugin.import_favorites(payload)
        except (OSError, ValueError, KeyError, TypeError) as exc:
            self._favorite_error(exc)
            return
        self._refresh_favorites()
        self._favorite_status_var.set(
            self._tr(
                "favorite.imported",
                "Imported {count} favorites.",
            ).format(count=imported)
        )

    def _export_favorites(self) -> None:
        filename = filedialog.asksaveasfilename(
            parent=self.widget,
            title=self._tr("favorite.export", "Export"),
            defaultextension=".json",
            initialfile="toneloom-favorites.json",
            filetypes=((self._tr("favorite.json_files", "JSON files"), "*.json"),),
        )
        if not filename:
            return
        try:
            Path(filename).write_text(
                json.dumps(
                    self.plugin.export_favorites(),
                    ensure_ascii=False,
                    indent=2,
                )
                + "\n",
                encoding="utf-8",
            )
        except (OSError, ValueError, TypeError) as exc:
            self._favorite_error(exc)
            return
        self._favorite_status_var.set(
            self._tr(
                "favorite.exported",
                "Exported {count} favorites.",
            ).format(count=len(self.plugin.favorites.favorites))
        )

    # Runtime synchronization -------------------------------------------

    def sync_all(
        self,
        values: dict[str, bool | float],
        capabilities: Capabilities | None = None,
        *,
        rebuild: bool = False,
    ) -> None:
        if capabilities is None:
            capabilities = self.plugin.capabilities()
        signature = self._transport_signature_for(capabilities)
        if rebuild or signature != self._transport_signature:
            self._rebuild()
            return
        self._syncing = True
        try:
            self._capabilities = capabilities
            self._supported = capabilities.supported_keys
            for key, variable in self._bool_vars.items():
                variable.set(bool(values.get(key, PARAMETERS_BY_KEY[key].default)))
            for key, variable in self._float_vars.items():
                value = float(values.get(key, PARAMETERS_BY_KEY[key].default))
                variable.set(value)
                readout = self._readouts.get(key)
                if readout is not None:
                    parameter = PARAMETERS_BY_KEY[key]
                    readout.set(
                        f"{value:+.2f}" if parameter.minimum == -1.0 else self._percent(value)
                    )
            for section, palette in self._color_palettes.items():
                x_key, y_key = WHEEL_KEYS[section]
                palette.set_from_xy(
                    float(values.get(x_key, 0.0)),
                    float(values.get(y_key, 0.0)),
                )
                self._refresh_color_readout(section)
            if self._hue_palette is not None:
                self._hue_palette.set_value(float(values.get(BACKLIGHT_COLOR_HUE, 0.0)))
                self._refresh_hue_readout()
            self._sync_direction(values)
        finally:
            self._syncing = False
        self._refresh_status()

    def _sync_direction(self, values: dict[str, bool | float]) -> None:
        vertical = float(values.get(LIGHT_DIR_VERTICAL, 0.0))
        horizontal = float(values.get(LIGHT_DIR_HORIZONTAL, 0.5))
        self._direction_values = (vertical, horizontal)
        if self._sphere is not None:
            self._sphere.set_direction(
                vertical,
                horizontal,
                vertical_enabled=LIGHT_DIR_VERTICAL in self._supported,
                horizontal_enabled=LIGHT_DIR_HORIZONTAL in self._supported,
            )
        if LIGHT_DIR_VERTICAL in self._direction_vars:
            self._direction_vars[LIGHT_DIR_VERTICAL].set(vertical * 100.0)
        if LIGHT_DIR_HORIZONTAL in self._direction_vars:
            self._direction_vars[LIGHT_DIR_HORIZONTAL].set(horizontal * 100.0)
        self._refresh_direction_readouts()

    def _refresh_direction_readouts(self) -> None:
        vertical, horizontal = self._direction_values
        if LIGHT_DIR_VERTICAL in self._direction_readouts:
            zone = self._tr(
                "zone." + vertical_zone(vertical),
                vertical_zone(vertical).title(),
            )
            self._direction_readouts[LIGHT_DIR_VERTICAL].set(
                self._tr(
                    "direction.vertical_readout",
                    "{value}% · {zone}",
                ).format(value=round(vertical * 100), zone=zone)
            )
        if LIGHT_DIR_HORIZONTAL in self._direction_readouts:
            zone = self._tr(
                "zone." + horizontal_zone(horizontal),
                horizontal_zone(horizontal).title(),
            )
            self._direction_readouts[LIGHT_DIR_HORIZONTAL].set(
                self._tr(
                    "direction.horizontal_readout",
                    "{value}% · {zone}",
                ).format(value=round(horizontal * 100), zone=zone)
            )

    def sync_value(self, key: str, value: bool | float) -> None:
        self.sync_all(self.plugin.current_snapshot(), self.plugin.capabilities())

    def _refresh_status(self) -> None:
        detected, count, compressed = self.plugin.status_snapshot()
        if not detected:
            text = self._tr("status.waiting", "Waiting for ToneLoom OSC parameters")
        elif compressed:
            text = self._tr(
                "status.raw",
                "{count} controls · {compressed} via …/Raw",
            ).format(count=count, compressed=compressed)
        else:
            text = self._tr(
                "status.direct",
                "{count} controls · native inputs",
            ).format(count=count)
        self._status_var.set(text)

    def refresh_texts(self) -> None:
        self._rebuild()

    def apply_theme(self, palette: Any) -> None:
        self._palette = palette
        for scroll in self._scrolls:
            scroll.apply_palette(palette)
        for color_palette in self._color_palettes.values():
            color_palette.apply_palette(palette)
        if self._hue_palette is not None:
            self._hue_palette.apply_palette(palette)
        if self._sphere is not None:
            self._sphere.apply_palette(palette)

    def shutdown(self) -> None:
        self._shutdown = True
