from __future__ import annotations

from datetime import datetime
from pathlib import Path
import time
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk
from typing import Any, Mapping

from core.plugins.api import PluginHost
from core.plugins.storage import atomic_write_json, read_json_object
from core.constants import FAVORITES_IMPORT_MAX_BYTES
from plugins.decovision.manifest import (
    PARAMETERS,
    PARAMETERS_BY_KEY,
    RESET_KEY,
    SECTIONS,
    VISION_MODE_KEYS,
    DecoVisionParameter,
    parameters_for_section,
)
from plugins.decovision.store import Favorite, FavoritesRepository
from ui.widgets import PositionScale, VerticalScrolledFrame


class DecoVisionView:
    CONTROL_PAGE = "controls"
    FAVORITES_PAGE = "favorites"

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
        self.widget.rowconfigure(0, weight=1)
        self._texts: list[tuple[ttk.Widget, str]] = []
        self._bool_vars: dict[str, tk.BooleanVar] = {}
        self._float_vars: dict[str, tk.DoubleVar] = {}
        self._float_value_vars: dict[str, tk.StringVar] = {}
        self._parameter_rows: dict[str, ttk.Frame] = {}
        self._section_pages: dict[str, ttk.Frame] = {}
        self._section_rows: dict[str, list[ttk.Frame]] = {}
        self._section_buttons: dict[str, ttk.Button] = {}
        self._section_columns: dict[str, int] = {}
        self._active_section = SECTIONS[0].section_id
        self._known_keys: set[str] = set()
        self._pending_float_values: dict[str, float] = {}
        self._float_after_ids: dict[str, str] = {}
        self._last_float_send: dict[str, float] = {}
        self._vision_var = tk.StringVar(value="")
        self._sync_var = tk.StringVar()
        self._favorites_status_var = tk.StringVar()
        self._search_var = tk.StringVar()
        self._drag_item = ""
        self._drag_moved = False

        self.notebook = ttk.Notebook(self.widget)
        self.notebook.grid(row=0, column=0, sticky="nsew")
        self.controls_page = ttk.Frame(self.notebook)
        self.favorites_page = ttk.Frame(self.notebook)
        self.notebook.add(
            self.controls_page,
            text=self.tr("plugins.decovision.controls"),
        )
        self.notebook.add(
            self.favorites_page,
            text=self.tr("plugins.decovision.favorites_tab"),
        )
        self._build_controls_page()
        self._build_favorites_page()
        self.notebook.bind("<<NotebookTabChanged>>", self._on_page_changed)
        initial_page = host.get_plugin_page(
            plugin.manifest.plugin_id,
            self.CONTROL_PAGE,
        )
        self._select_page(initial_page)
        self.sync_all(plugin.current_values(), plugin.known_keys())
        self.refresh_favorites()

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
        if key in VISION_MODE_KEYS:
            if bool(value):
                self._vision_var.set(key)
            elif self._vision_var.get() == key:
                self._vision_var.set("")
        elif spec.kind == "bool":
            variable = self._bool_vars.get(key)
            if variable is not None and bool(variable.get()) != bool(value):
                variable.set(bool(value))
        elif spec.kind == "float":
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
        active_vision = ""
        for spec in PARAMETERS:
            if spec.key not in values:
                continue
            value = values[spec.key]
            if spec.key in VISION_MODE_KEYS:
                if bool(value):
                    active_vision = spec.key
                continue
            if spec.control == "reset":
                continue
            if spec.kind == "bool":
                variable = self._bool_vars.get(spec.key)
                if variable is not None:
                    variable.set(bool(value))
            else:
                variable = self._float_vars.get(spec.key)
                if variable is not None:
                    numeric = float(value)
                    variable.set(numeric)
                    self._float_value_vars[spec.key].set(f"{numeric:.2f}")
        self._vision_var.set(active_vision)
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
            text=self.tr("plugins.decovision.controls"),
        )
        self.notebook.tab(
            1,
            text=self.tr("plugins.decovision.favorites_tab"),
        )
        for spec in PARAMETERS:
            row = self._parameter_rows.get(spec.key)
            if row is not None:
                for child in row.winfo_children():
                    if isinstance(child, ttk.Label):
                        child.configure(text=self._parameter_label(spec))
                        break
        self.favorites_tree.heading(
            "name",
            text=self.tr("plugins.decovision.favorites.name"),
        )
        self.favorites_tree.heading(
            "last_used",
            text=self.tr("plugins.decovision.favorites.last_used"),
        )
        self._refresh_sync_status()
        self.refresh_favorites()
        self._favorites_status_var.set(
            self.tr("plugins.decovision.favorites.hint")
        )

    def apply_theme(self, palette: Any) -> None:
        self.section_scroll.apply_palette(palette)

    def _build_controls_page(self) -> None:
        page = self.controls_page
        page.columnconfigure(0, weight=1)
        page.rowconfigure(1, weight=1)
        summary = ttk.Frame(page)
        summary.grid(row=0, column=0, sticky="ew", padx=5, pady=(5, 3))
        summary.columnconfigure(0, weight=1)
        ttk.Label(
            summary,
            textvariable=self._sync_var,
            style="Secondary.TLabel",
        ).grid(row=0, column=0, sticky="w")
        self._remember(
            ttk.Button(
                summary,
                text=self.tr("plugins.decovision.reset"),
                command=self.plugin.trigger_reset,
            ),
            "plugins.decovision.reset",
        ).grid(row=0, column=1, padx=(6, 0))

        body = ttk.Frame(page)
        body.grid(row=1, column=0, sticky="nsew", padx=4, pady=(0, 4))
        body.columnconfigure(1, weight=1)
        body.rowconfigure(0, weight=1)
        navigation = ttk.Frame(body)
        navigation.grid(row=0, column=0, sticky="ns", padx=(0, 4))
        self.section_scroll = VerticalScrolledFrame(body)
        self.section_scroll.grid(row=0, column=1, sticky="nsew")
        self.section_scroll.body.columnconfigure(0, weight=1)

        for section in SECTIONS:
            button = self._remember(
                ttk.Button(
                    navigation,
                    text=self.tr(section.label_key),
                    command=lambda value=section.section_id: self._show_section(
                        value
                    ),
                    width=15,
                ),
                section.label_key,
            )
            button.pack(fill=tk.X, pady=1)
            self._section_buttons[section.section_id] = button
            section_page = ttk.Frame(self.section_scroll.body)
            section_page.columnconfigure(0, weight=1)
            section_page.columnconfigure(1, weight=1)
            self._section_pages[section.section_id] = section_page
            self._build_section(section_page, section.section_id)
            section_page.grid(row=0, column=0, sticky="nsew")
            section_page.grid_remove()
        self._show_section(self._active_section)

    def _build_section(self, parent: ttk.Frame, section_id: str) -> None:
        rows: list[ttk.Frame] = []
        if section_id == "vision_reset":
            self._build_vision_section(parent, rows)
            return
        for index, spec in enumerate(parameters_for_section(section_id)):
            row = ttk.Frame(parent)
            row.columnconfigure(1, weight=1)
            label = ttk.Label(
                row,
                text=self._parameter_label(spec),
                width=22,
            )
            label.grid(row=0, column=0, sticky="w", padx=(5, 3), pady=2)
            if spec.kind == "bool":
                variable = tk.BooleanVar(value=False)
                self._bool_vars[spec.key] = variable
                control = ttk.Checkbutton(
                    row,
                    variable=variable,
                    command=lambda key=spec.key, var=variable: self._on_bool(
                        key,
                        bool(var.get()),
                    ),
                )
                control.grid(row=0, column=1, sticky="w", padx=3, pady=2)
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
                control.grid(row=0, column=1, sticky="ew", padx=3, pady=2)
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
            self._parameter_rows[spec.key] = row
            rows.append(row)
        self._section_rows[section_id] = rows
        parent.bind(
            "<Configure>",
            lambda event, sid=section_id: self._layout_section_rows(
                sid,
                event.width,
            ),
        )
        self._layout_section_rows(section_id, 900)

    def _build_vision_section(
        self,
        parent: ttk.Frame,
        rows: list[ttk.Frame],
    ) -> None:
        reset_row = ttk.Frame(parent)
        reset_row.columnconfigure(0, weight=1)
        ttk.Label(
            reset_row,
            text=self.tr("plugins.decovision.reset_hint"),
            style="Secondary.TLabel",
        ).grid(row=0, column=0, sticky="w", padx=5, pady=4)
        self._remember(
            ttk.Button(
                reset_row,
                text=self.tr("plugins.decovision.reset"),
                command=self.plugin.trigger_reset,
                style="Accent.TButton",
            ),
            "plugins.decovision.reset",
        ).grid(row=0, column=1, padx=5, pady=4)
        rows.append(reset_row)

        hold_spec = PARAMETERS_BY_KEY["VisionMode/Hold"]
        hold_row = ttk.Frame(parent)
        hold_row.columnconfigure(1, weight=1)
        ttk.Label(
            hold_row,
            text=self._parameter_label(hold_spec),
            width=22,
        ).grid(row=0, column=0, sticky="w", padx=5, pady=2)
        hold_var = tk.BooleanVar(value=False)
        self._bool_vars[hold_spec.key] = hold_var
        ttk.Checkbutton(
            hold_row,
            variable=hold_var,
            command=lambda: self._on_bool(
                hold_spec.key,
                bool(hold_var.get()),
            ),
        ).grid(row=0, column=1, sticky="w", padx=3, pady=2)
        self._parameter_rows[hold_spec.key] = hold_row
        rows.append(hold_row)

        vision_group = ttk.LabelFrame(
            parent,
            text=self.tr("plugins.decovision.vision_mode"),
        )
        self._remember(vision_group, "plugins.decovision.vision_mode")
        vision_group.columnconfigure(0, weight=1)
        for index, key in enumerate(VISION_MODE_KEYS):
            spec = PARAMETERS_BY_KEY[key]
            ttk.Radiobutton(
                vision_group,
                text=self._parameter_label(spec),
                value=key,
                variable=self._vision_var,
                command=lambda value=key: self._on_vision_mode(value),
            ).grid(row=index, column=0, sticky="w", padx=6, pady=2)
        rows.append(vision_group)
        self._section_rows["vision_reset"] = rows
        parent.bind(
            "<Configure>",
            lambda event: self._layout_section_rows(
                "vision_reset",
                event.width,
            ),
        )
        self._layout_section_rows("vision_reset", 900)

    def _layout_section_rows(self, section_id: str, width: int) -> None:
        rows = self._section_rows.get(section_id, [])
        if not rows:
            return
        page = self._section_pages[section_id]
        columns = 2 if width >= 720 else 1
        if self._section_columns.get(section_id) == columns:
            return
        self._section_columns[section_id] = columns
        for column in (0, 1):
            page.columnconfigure(column, weight=1 if column < columns else 0)
        for index, row in enumerate(rows):
            row.grid(
                row=index // columns,
                column=index % columns,
                sticky="ew",
                padx=3,
                pady=2,
            )
        if section_id == "vision_reset":
            reset_row, hold_row, vision_group = rows
            span = 2 if columns == 2 else 1
            reset_row.grid_configure(column=0, columnspan=span)
            vision_group.grid_configure(column=0, columnspan=span)

    def _show_section(self, section_id: str) -> None:
        if section_id not in self._section_pages:
            return
        self._active_section = section_id
        for key, page in self._section_pages.items():
            if key == section_id:
                page.grid()
            else:
                page.grid_remove()
        for key, button in self._section_buttons.items():
            button.configure(
                style=(
                    "PluginTabActive.TButton"
                    if key == section_id
                    else "PluginTab.TButton"
                )
            )

    def _on_bool(self, key: str, value: bool) -> None:
        self._known_keys.add(key)
        self.plugin.set_bool(key, value)
        self._refresh_sync_status()

    def _on_vision_mode(self, key: str) -> None:
        self._known_keys.update(VISION_MODE_KEYS)
        self.plugin.set_bool(key, True)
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

    def _build_favorites_page(self) -> None:
        page = self.favorites_page
        page.columnconfigure(0, weight=1)
        page.rowconfigure(2, weight=1)
        toolbar = ttk.Frame(page)
        toolbar.grid(row=0, column=0, sticky="ew", padx=5, pady=(5, 3))
        toolbar.columnconfigure(1, weight=1)
        self._remember(
            ttk.Label(toolbar, text=self.tr("plugins.decovision.favorites.search")),
            "plugins.decovision.favorites.search",
        ).grid(row=0, column=0, sticky="w", padx=(0, 4))
        search_entry = ttk.Entry(toolbar, textvariable=self._search_var)
        search_entry.grid(row=0, column=1, sticky="ew", padx=(0, 5))
        self._search_var.trace_add("write", lambda *_args: self.refresh_favorites())
        self._remember(
            ttk.Button(
                toolbar,
                text=self.tr("plugins.decovision.favorites.save"),
                command=self._save_current,
                style="Accent.TButton",
            ),
            "plugins.decovision.favorites.save",
        ).grid(row=0, column=2, padx=2)
        self._remember(
            ttk.Button(
                toolbar,
                text=self.tr("plugins.decovision.favorites.import"),
                command=self._import_favorites,
            ),
            "plugins.decovision.favorites.import",
        ).grid(row=0, column=3, padx=2)
        self._remember(
            ttk.Button(
                toolbar,
                text=self.tr("plugins.decovision.favorites.export"),
                command=self._export_favorites,
            ),
            "plugins.decovision.favorites.export",
        ).grid(row=0, column=4, padx=2)

        actions = ttk.Frame(page)
        actions.grid(row=1, column=0, sticky="ew", padx=5, pady=2)
        for column in range(4):
            actions.columnconfigure(column, weight=1)
        self.apply_button = self._remember(
            ttk.Button(
                actions,
                text=self.tr("plugins.decovision.favorites.apply"),
                command=self._apply_selected,
            ),
            "plugins.decovision.favorites.apply",
        )
        self.apply_button.grid(row=0, column=0, sticky="ew", padx=2)
        self.rename_button = self._remember(
            ttk.Button(
                actions,
                text=self.tr("plugins.decovision.favorites.rename"),
                command=self._rename_selected,
            ),
            "plugins.decovision.favorites.rename",
        )
        self.rename_button.grid(row=0, column=1, sticky="ew", padx=2)
        self.duplicate_button = self._remember(
            ttk.Button(
                actions,
                text=self.tr("plugins.decovision.favorites.duplicate"),
                command=self._duplicate_selected,
            ),
            "plugins.decovision.favorites.duplicate",
        )
        self.duplicate_button.grid(row=0, column=2, sticky="ew", padx=2)
        self.delete_button = self._remember(
            ttk.Button(
                actions,
                text=self.tr("plugins.decovision.favorites.delete"),
                command=self._delete_selected,
            ),
            "plugins.decovision.favorites.delete",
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
            text=self.tr("plugins.decovision.favorites.name"),
        )
        self.favorites_tree.heading(
            "last_used",
            text=self.tr("plugins.decovision.favorites.last_used"),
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
        self.favorites_tree.bind("<<TreeviewSelect>>", self._refresh_favorite_actions)
        self.favorites_tree.bind("<Double-1>", lambda _event: self._apply_selected())
        self.favorites_tree.bind("<ButtonPress-1>", self._drag_start)
        self.favorites_tree.bind("<B1-Motion>", self._drag_motion)
        self.favorites_tree.bind("<ButtonRelease-1>", self._drag_release)
        ttk.Label(
            page,
            textvariable=self._favorites_status_var,
            style="Secondary.TLabel",
        ).grid(row=3, column=0, sticky="w", padx=7, pady=(1, 4))
        self._favorites_status_var.set(
            self.tr("plugins.decovision.favorites.hint")
        )

    def _on_page_changed(self, _event: tk.Event | None = None) -> None:
        try:
            index = self.notebook.index(self.notebook.select())
        except tk.TclError:
            return
        page = self.CONTROL_PAGE if index == 0 else self.FAVORITES_PAGE
        self.host.set_plugin_page(self.plugin.manifest.plugin_id, page)

    def _select_page(self, page: str) -> None:
        if page == self.FAVORITES_PAGE:
            self.notebook.select(self.favorites_page)
        else:
            self.notebook.select(self.controls_page)

    def _refresh_sync_status(self) -> None:
        count = len(self._known_keys)
        total = len(PARAMETERS)
        if count >= total:
            self._sync_var.set(
                self.tr("plugins.decovision.sync.complete", count=count)
            )
        else:
            self._sync_var.set(
                self.tr("plugins.decovision.sync.waiting", count=count)
            )

    def _parameter_label(self, spec: DecoVisionParameter) -> str:
        translated = self.tr(spec.label_key)
        return spec.label if translated == spec.label_key else translated

    def _save_current(self) -> None:
        values = self.plugin.snapshot_values()
        if values is None:
            messagebox.showinfo(
                self.tr("plugins.decovision.favorites.title"),
                self.tr("plugins.decovision.sync.incomplete"),
                parent=self.widget,
            )
            return
        name = simpledialog.askstring(
            self.tr("plugins.decovision.favorites.save"),
            self.tr("plugins.decovision.favorites.enter_name"),
            parent=self.widget,
        )
        if name is None:
            return
        try:
            favorite = self.plugin.favorites.add(name, values)
        except ValueError as exc:
            messagebox.showerror(
                self.tr("plugins.decovision.favorites.error"),
                str(exc),
                parent=self.widget,
            )
            return
        self._favorites_status_var.set(
            self.tr(
                "plugins.decovision.favorites.saved",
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
                "plugins.decovision.favorites.applied",
                name=favorite.name,
            )
        )
        self.refresh_favorites()

    def _rename_selected(self) -> None:
        favorite = self._get_selected_favorite()
        if favorite is None:
            return
        name = simpledialog.askstring(
            self.tr("plugins.decovision.favorites.rename"),
            self.tr("plugins.decovision.favorites.enter_name"),
            initialvalue=favorite.name,
            parent=self.widget,
        )
        if name is None:
            return
        try:
            updated = self.plugin.favorites.rename(favorite.favorite_id, name)
        except ValueError as exc:
            messagebox.showerror(
                self.tr("plugins.decovision.favorites.error"),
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
            self.tr("plugins.decovision.favorites.delete"),
            self.tr(
                "plugins.decovision.favorites.delete_confirm",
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
            title=self.tr("plugins.decovision.favorites.import"),
            filetypes=(("JSON", "*.json"), ("All files", "*.*")),
        )
        if not selected:
            return
        try:
            path = Path(selected)
            if path.stat().st_size > FAVORITES_IMPORT_MAX_BYTES:
                messagebox.showerror(
                    self.tr("plugins.decovision.favorites.error"),
                    self.tr("plugins.decovision.favorites.import_too_large"),
                    parent=self.widget,
                )
                return
            payload = read_json_object(path)
            count = self.plugin.favorites.import_payload(payload)
        except (OSError, ValueError, TypeError) as exc:
            messagebox.showerror(
                self.tr("plugins.decovision.favorites.error"),
                str(exc),
                parent=self.widget,
            )
            return
        self._favorites_status_var.set(
            self.tr(
                "plugins.decovision.favorites.imported",
                count=count,
            )
        )
        self.refresh_favorites()

    def _export_favorites(self) -> None:
        selected = filedialog.asksaveasfilename(
            parent=self.widget,
            title=self.tr("plugins.decovision.favorites.export"),
            defaultextension=".json",
            filetypes=(("JSON", "*.json"),),
            initialfile="DecoVision-favorites.json",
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
                self.tr("plugins.decovision.favorites.error"),
                str(exc),
                parent=self.widget,
            )
            return
        self._favorites_status_var.set(
            self.tr("plugins.decovision.favorites.exported")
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
            return self.tr("plugins.decovision.favorites.never")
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
                self.plugin.favorites.reorder(self.favorites_tree.get_children())
            except ValueError:
                pass
        self._drag_item = ""
        self._drag_moved = False

    def _remember(self, widget: ttk.Widget, key: str) -> ttk.Widget:
        self._texts.append((widget, key))
        return widget
