from __future__ import annotations

import dataclasses
import queue
from pathlib import Path
import threading
import time
import tkinter as tk
from tkinter import filedialog, ttk
from typing import Any, Callable

from PIL import Image, ImageTk

from core.camera.calibration import LensCalibrationConfig
from core.camera.controller import CameraController
from core.camera.types import (
    CLIENT_CAMERA_TYPE_ALIASES,
    ClientCameraType,
    HotkeyControlConfig,
)
from core.capture.types import NormalizedCrop
from core.constants import RESIZE_DEBOUNCE_MS, SAVE_DEBOUNCE_MS, UI_TICK_MS
from core.config.schema import AppConfigV2
from core.config.store import ConfigStore
from core.i18n import SUPPORTED_LANGUAGES, Translator
from core.math_utils import clamp
from core.paths import AppPaths
from core.photo.metadata import PhotoCaptureMetadata
from core.photo.watcher import VRChatPhotoWatcher
from core.preview.types import GuideLineType, OverlaySettings, ViewportSubRects
from core.preview.worker import PreviewWorker
from core.startup.task_runner import BackgroundTaskManager, TaskResult
from core.windows import apply_win32_titlebar_dark_mode, disable_windows_background_throttling
from core.world.tracker import VRChatLogWorldTracker
from ui.docks.camera import CameraDockMixin
from ui.docks.preview import PreviewDockMixin
from ui.docks.vrchat import VrchatDockMixin
from ui.input_controller import CameraInputController
from ui.integral_calibration import IntegralCropDialog
from ui.plugins import PluginWorkspace
from ui.preview_presenter import PreviewPresenter
from ui.theme import (
    OBSThemePalette,
    ThemeMode,
    apply_obs_ttk_theme,
    resolve_obs_palette,
)
from ui.widgets import VerticalScrolledFrame


class DesktopApplication(
    CameraDockMixin,
    PreviewDockMixin,
    VrchatDockMixin,
):
    MONITOR_PANEL_MIN_WIDTH = 360
    MONITOR_SIDE_BY_SIDE_MIN_WIDTH = 660
    MONITOR_SIDE_BY_SIDE_HEIGHT = 460

    def __init__(
        self,
        root: tk.Tk,
        *,
        paths: AppPaths,
        config_store: ConfigStore,
        config: AppConfigV2,
        translator: Translator,
    ) -> None:
        self.root = root
        self.paths = paths
        self.config_store = config_store
        self.config = config
        self.translator = translator
        self.tasks = BackgroundTaskManager()
        self.started_at = time.perf_counter()
        self.first_paint_ms: float | None = None
        self.world_ready_ms: float | None = None
        self.preview_ready_ms: float | None = None
        self.closing = False
        self.preserve_geometry_on_close = False
        self._save_after_id: str | None = None
        self._status_after_id: str | None = None
        self._text_widgets: list[tuple[ttk.Widget, str]] = []
        self._frame_queue: queue.Queue[
            tuple[int, Image.Image, ViewportSubRects]
        ] = queue.Queue(maxsize=1)
        self._service_queue: queue.Queue[tuple[str, Any]] = queue.Queue()
        self._viewport_rects = ViewportSubRects()
        self._spout_ready = False
        self._preview_stop = threading.Event()
        self._preview_thread: threading.Thread | None = None
        self._pending_spout_sender: str | None = None
        self._initial_spout_sender = config.preview.spout_sender_name
        self._preview_render_size = (860, 440)
        self._overlay_snapshot = OverlaySettings()
        self._detected_senders: list[str] = []
        self._last_tick = time.perf_counter()
        self._last_adapter_ui_sync = 0.0
        self._resize_after_id: str | None = None
        self._pending_preview_size = (860, 440)
        self._integral_capture_enabled = bool(
            config.preview.integral_capture_enabled
        )
        self._integral_pip_visible = bool(config.preview.integral_pip_visible)
        self._integral_window_process = config.preview.integral_window_process
        self._integral_crop = NormalizedCrop.from_values(
            config.preview.integral_crop
        )
        self._pending_integral_crop: NormalizedCrop | None = None
        self._pending_integral_restart = False
        self._integral_window_source: object | None = None
        self._integral_main_is_viewfinder = True
        self._integral_viewfinder_live = False
        self._integral_result_live = False
        self._displayed_seq = 0
        self._photo_image: ImageTk.PhotoImage | None = None
        self._dock_height_ready = False
        self._monitor_panel_width_ready = False
        self._workspace_tabs_ready = False
        self._monitor_controls_mode: str | None = None
        disable_windows_background_throttling()
        self.palette: OBSThemePalette = self._resolve_theme()
        self.input_controller = CameraInputController(self)
        self.presenter = PreviewPresenter(self)
        self.calibration = LensCalibrationConfig(
            min_focal_mm=config.camera.lens.min_focal_mm,
            max_focal_mm=config.camera.lens.max_focal_mm,
            min_aperture_f=config.camera.lens.min_aperture_f,
            max_aperture_f=config.camera.lens.max_aperture_f,
        )
        hotkeys = HotkeyControlConfig(
            sensitivity=config.input.sensitivity,
            move_speed_mps=config.input.move_speed_mps,
            sprint_multiplier=config.input.sprint_multiplier,
            roll_speed_dps=config.input.roll_speed_dps,
            wheel_zoom_step_radial=config.input.wheel_zoom_step_radial,
            mouse_sensitivity=config.input.mouse_sensitivity,
        )
        profile = CLIENT_CAMERA_TYPE_ALIASES.get(
            config.camera.profile, ClientCameraType.VRCLENS
        )
        self.camera = CameraController(
            sender_ip=config.osc.sender_ip,
            sender_port=config.osc.sender_port,
            listen_ip=config.osc.listen_ip,
            listen_port=config.osc.listen_port,
            camera_type=profile,
            calibration=self.calibration,
            hotkey_config=hotkeys,
            adapter_settings=config.camera.adapters,
        )
        self._init_highres_capture_state()
        self.world_tracker = VRChatLogWorldTracker(
            config.paths.vrchat_log_dir or None,
            poll_interval_sec=1.0,
        )
        self.photo_watcher = VRChatPhotoWatcher(
            photo_dir=config.paths.photo_dir,
            camera_controller=self.camera,
            world_tracker=self.world_tracker,
            photographer=config.metadata.photographer,
            copyright_text=config.metadata.copyright,
            keywords=config.metadata.keywords,
            on_photo_tagged=self._on_photo_tagged,
            on_photo_created=self._on_photo_created,
            capture_context_provider=(
                self.highres_capture_session.photo_context_for_file
            ),
            poll_interval_sec=0.25,
        )

        self._configure_window()
        self._build_ui()
        self._apply_theme()
        self._refresh_texts()
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self.root.bind_all("<KeyPress>", self._on_key_press)
        self.root.bind_all("<KeyRelease>", self._on_key_release)
        self.root.bind_all("<FocusOut>", self._on_focus_out)
        self.root.after(0, self._start_deferred_services)
        self.root.after(UI_TICK_MS, self._update_frame)

    @property
    def tr(self) -> Callable[..., str]:
        return self.translator.translate

    @property
    def stop_event(self) -> threading.Event:
        return self._preview_stop

    @property
    def frame_queue(self) -> queue.Queue:
        return self._frame_queue

    @property
    def service_queue(self) -> queue.Queue:
        return self._service_queue

    @property
    def translator_language(self) -> str:
        return self.translator.language

    def _ensure_input_controller(self) -> CameraInputController:
        if not hasattr(self, "input_controller"):
            self.input_controller = CameraInputController(self)
        return self.input_controller

    @property
    def _pressed_keys(self) -> set[str]:
        return self._ensure_input_controller().pressed_keys

    @_pressed_keys.setter
    def _pressed_keys(self, value: set[str]) -> None:
        self._ensure_input_controller().pressed_keys = set(value)

    @property
    def _rmb_active(self) -> bool:
        return self._ensure_input_controller().rmb_active

    @_rmb_active.setter
    def _rmb_active(self, value: bool) -> None:
        self._ensure_input_controller().rmb_active = bool(value)

    # --- PreviewWorkerHost protocol -------------------------------------

    def overlay_snapshot(self) -> OverlaySettings:
        return dataclasses.replace(self._overlay_snapshot)

    def preview_render_size(self) -> tuple[int, int]:
        return self._preview_render_size

    def take_pending_spout_sender(self) -> str | None:
        requested = self._pending_spout_sender
        self._pending_spout_sender = None
        return requested

    def take_pending_integral_restart(self) -> bool:
        pending = self._pending_integral_restart
        self._pending_integral_restart = False
        return pending

    def take_pending_integral_crop(self) -> NormalizedCrop | None:
        pending = self._pending_integral_crop
        self._pending_integral_crop = None
        return pending

    def set_integral_window_source(self, source: object | None) -> None:
        self._integral_window_source = source

    # --------------------------------------------------------------------

    def _resolve_theme(self) -> OBSThemePalette:
        try:
            mode = ThemeMode(self.config.app.theme)
        except ValueError:
            mode = ThemeMode.AUTO
        return resolve_obs_palette(mode)

    def _configure_window(self) -> None:
        self.root.title(self.tr("app.title"))
        try:
            self.root.geometry(self.config.app.window_geometry or "1120x820")
        except tk.TclError:
            self.root.geometry("1120x820")
        self.root.minsize(700, 500)
        icon_path = self.paths.icon_path
        if icon_path.exists():
            try:
                icon = Image.open(icon_path).convert("RGBA")
                self._window_icon = ImageTk.PhotoImage(icon)
                self.root.iconphoto(True, self._window_icon)
            except Exception:
                self._window_icon = None
        try:
            apply_win32_titlebar_dark_mode(self.root.winfo_id(), self.palette.is_dark)
        except Exception:
            pass

    def _remember_text(self, widget: ttk.Widget, key: str) -> ttk.Widget:
        self._text_widgets.append((widget, key))
        return widget

    def _label(self, parent: tk.Misc, key: str, **kwargs: Any) -> ttk.Label:
        label = ttk.Label(parent, text=self.tr(key), **kwargs)
        return self._remember_text(label, key)  # type: ignore[return-value]

    def _button(
        self,
        parent: tk.Misc,
        key: str,
        command: Callable[[], None],
        **kwargs: Any,
    ) -> ttk.Button:
        button = ttk.Button(parent, text=self.tr(key), command=command, **kwargs)
        return self._remember_text(button, key)  # type: ignore[return-value]

    def _checkbutton(
        self,
        parent: tk.Misc,
        key: str,
        variable: tk.Variable,
        command: Callable[[], None],
    ) -> ttk.Checkbutton:
        button = ttk.Checkbutton(
            parent,
            text=self.tr(key),
            variable=variable,
            command=command,
        )
        return self._remember_text(button, key)  # type: ignore[return-value]

    def _labelframe(
        self,
        parent: tk.Misc,
        key: str,
        **kwargs: Any,
    ) -> ttk.LabelFrame:
        frame = ttk.LabelFrame(parent, text=self.tr(key), **kwargs)
        return self._remember_text(frame, key)  # type: ignore[return-value]

    def _build_ui(self) -> None:
        style = ttk.Style(self.root)
        self.style = style
        self.status_var = tk.StringVar(value=self.tr("app.loading"))
        self.world_display_var = tk.StringVar(value=self.tr("vrchat.waiting_log"))
        self.preview_status_var = tk.StringVar(value=self.tr("app.loading"))

        self._build_toolbar()
        main_pane = ttk.PanedWindow(self.root, orient=tk.VERTICAL)
        main_pane.pack(fill=tk.BOTH, expand=True, padx=4, pady=(4, 0))
        self.main_pane = main_pane
        preview_frame = ttk.Frame(main_pane, style="Preview.TFrame")
        dock_outer = ttk.Frame(main_pane, height=282)
        main_pane.add(preview_frame, weight=1)
        main_pane.add(dock_outer, weight=0)
        self.preview_frame = preview_frame
        self.dock_outer = dock_outer
        dock_outer.bind(
            "<Configure>",
            self._on_dock_outer_configure,
            add="+",
        )

        self.video_label = tk.Label(
            preview_frame,
            bg=self.palette.bg_preview_well,
            takefocus=1,
            cursor="crosshair",
        )
        self.video_label.pack(fill=tk.BOTH, expand=True)
        self.video_label.bind("<ButtonPress-1>", self._on_left_click_focus)
        self.video_label.bind("<ButtonPress-3>", self._on_right_press)
        self.video_label.bind("<B3-Motion>", self._on_right_motion)
        self.video_label.bind("<ButtonRelease-3>", self._on_right_release)
        self.video_label.bind("<MouseWheel>", self._on_preview_wheel)
        self.video_label.bind("<Button-4>", self._on_preview_wheel)
        self.video_label.bind("<Button-5>", self._on_preview_wheel)
        self.video_label.bind("<Configure>", self._on_preview_configure)

        self._build_dock_area(dock_outer)

        status_bar = ttk.Label(
            self.root,
            textvariable=self.status_var,
            style="StatusBar.TLabel",
            anchor="w",
        )
        status_bar.pack(fill=tk.X, side=tk.BOTTOM)
        self.status_bar = status_bar
        self.root.bind_all("<MouseWheel>", self._on_global_mouse_wheel)
        self.root.bind_all("<Button-4>", self._on_global_mouse_wheel)
        self.root.bind_all("<Button-5>", self._on_global_mouse_wheel)
        self.root.after_idle(self._restore_dock_height)
        self.root.after_idle(self._restore_monitor_panel_width)

    def _build_toolbar(self) -> None:
        toolbar = ttk.Frame(self.root)
        toolbar.pack(fill=tk.X, side=tk.TOP, padx=6, pady=(6, 0))
        self.toolbar = toolbar
        self._label(
            toolbar,
            "app.title",
            style="Secondary.TLabel",
        ).pack(side=tk.LEFT, padx=(2, 8))

        tools = ttk.Frame(toolbar)
        tools.pack(side=tk.RIGHT)
        self._label(
            tools,
            "language.label",
            style="Secondary.TLabel",
        ).pack(side=tk.LEFT, padx=(4, 3))
        self.language_var = tk.StringVar(
            value=self.translator.language_label(self.config.app.language)
        )
        self.language_combo = ttk.Combobox(
            tools,
            textvariable=self.language_var,
            values=[
                self.translator.language_label(value)
                for value in ("auto", *SUPPORTED_LANGUAGES)
            ],
            state="readonly",
            width=12,
        )
        self.language_combo.pack(side=tk.LEFT, padx=(2, 10), pady=2)
        self.language_combo.bind("<<ComboboxSelected>>", self._on_language_change)

        self._label(
            tools,
            "theme.label",
            style="Secondary.TLabel",
        ).pack(side=tk.LEFT, padx=(4, 3))
        self.theme_var = tk.StringVar(
            value=self.tr(f"theme.{self.config.app.theme}")
        )
        self.theme_combo = ttk.Combobox(
            tools,
            textvariable=self.theme_var,
            values=[
                self.tr(f"theme.{value}")
                for value in ("auto", "dark", "light")
            ],
            state="readonly",
            width=11,
        )
        self.theme_combo.pack(side=tk.LEFT, padx=(2, 10), pady=2)
        self.theme_combo.bind("<<ComboboxSelected>>", self._on_theme_change)
        self._button(tools, "app.about", self._show_about, width=8).pack(
            side=tk.LEFT,
            padx=(2, 2),
        )

    @staticmethod
    def _clamp_dock_height(value: int, total_height: int) -> int:
        minimum = 96
        maximum = max(minimum, int(total_height) - 180)
        return int(clamp(int(value), minimum, maximum))

    def _restore_dock_height(self) -> None:
        if self.closing:
            return
        try:
            self.root.update_idletasks()
            total_height = self.main_pane.winfo_height()
            if total_height <= 1:
                self.root.after(30, self._restore_dock_height)
                return
            dock_height = self._clamp_dock_height(
                self.config.app.dock_height,
                total_height,
            )
            sash_position = max(1, total_height - dock_height)
            self.main_pane.sashpos(0, sash_position)
            self.root.update_idletasks()
            actual_height = int(self.dock_outer.winfo_height())
            if actual_height > 1 and actual_height != dock_height:
                correction = dock_height - actual_height
                self.main_pane.sashpos(
                    0,
                    max(1, sash_position - correction),
                )
                self.root.update_idletasks()
        except tk.TclError:
            pass
        self.root.after_idle(self._enable_dock_height_persistence)

    def _enable_dock_height_persistence(self) -> None:
        self._dock_height_ready = True

    def _on_dock_outer_configure(self, _event: tk.Event) -> None:
        if self._dock_height_ready and not self.closing:
            self._schedule_save()

    def _current_dock_height(self) -> int | None:
        try:
            height = int(self.dock_outer.winfo_height())
            total_height = int(self.main_pane.winfo_height())
        except (AttributeError, tk.TclError):
            return None
        if height <= 1 or total_height <= 1:
            return None
        return self._clamp_dock_height(height, total_height)

    @classmethod
    def _clamp_monitor_panel_width(
        cls,
        value: int,
        total_width: int,
    ) -> int:
        maximum = max(
            cls.MONITOR_PANEL_MIN_WIDTH,
            int(total_width) - 420,
        )
        return int(
            clamp(
                int(value),
                cls.MONITOR_PANEL_MIN_WIDTH,
                maximum,
            )
        )

    def _restore_monitor_panel_width(self) -> None:
        if self.closing:
            return
        try:
            self.root.update_idletasks()
            total_width = int(self.dock_split.winfo_width())
            if total_width <= 1:
                self.root.after(30, self._restore_monitor_panel_width)
                return
            monitor_width = self._clamp_monitor_panel_width(
                self.config.app.monitor_panel_width,
                total_width,
            )
            sash_position = max(1, total_width - monitor_width)
            self.dock_split.sashpos(0, sash_position)
            self.root.update_idletasks()
            actual_width = int(self.monitor_panel.winfo_width())
            if actual_width > 1 and actual_width != monitor_width:
                correction = monitor_width - actual_width
                self.dock_split.sashpos(
                    0,
                    max(1, sash_position - correction),
                )
                self.root.update_idletasks()
        except tk.TclError:
            pass
        self.root.after_idle(self._enable_monitor_panel_width_persistence)

    def _enable_monitor_panel_width_persistence(self) -> None:
        self._monitor_panel_width_ready = True

    def _on_monitor_panel_configure(self, event: tk.Event) -> None:
        self._layout_monitor_docks(int(event.width), int(event.height))
        if self._monitor_panel_width_ready and not self.closing:
            self._schedule_save()

    def _current_monitor_panel_width(self) -> int | None:
        try:
            width = int(self.monitor_panel.winfo_width())
            total_width = int(self.dock_split.winfo_width())
        except (AttributeError, tk.TclError):
            return None
        if width <= 1 or total_width <= 1:
            return None
        return self._clamp_monitor_panel_width(width, total_width)

    def _build_dock_area(self, parent: ttk.Frame) -> None:
        dock_split = ttk.PanedWindow(parent, orient=tk.HORIZONTAL)
        dock_split.pack(fill=tk.BOTH, expand=True)
        self.dock_split = dock_split

        workspace = ttk.Frame(dock_split)
        workspace.rowconfigure(0, weight=1)
        workspace.columnconfigure(0, minsize=112)
        workspace.columnconfigure(2, weight=1)
        self.workspace_container = workspace
        self._workspace_tab_ids = ("camera", "plugins")
        self._workspace_tab_keys = (
            "workspace.camera",
            "workspace.plugins",
        )
        master_list = ttk.Frame(workspace)
        master_list.grid(
            row=0,
            column=0,
            sticky="ns",
            padx=(3, 4),
            pady=3,
        )
        self.workspace_master = master_list
        self.workspace_buttons: dict[str, ttk.Button] = {}
        for tab_id, key in zip(
            self._workspace_tab_ids,
            self._workspace_tab_keys,
        ):
            button = self._button(
                master_list,
                key,
                lambda selected=tab_id: self._select_workspace(selected),
                style="WorkspaceTab.TButton",
            )
            button.pack(fill=tk.X, pady=(0, 3))
            self.workspace_buttons[tab_id] = button
        ttk.Separator(workspace, orient=tk.VERTICAL).grid(
            row=0,
            column=1,
            sticky="ns",
        )
        detail_host = ttk.Frame(workspace)
        detail_host.grid(row=0, column=2, sticky="nsew")
        detail_host.rowconfigure(0, weight=1)
        detail_host.columnconfigure(0, weight=1)
        self.workspace_host = detail_host

        camera_page = ttk.Frame(detail_host)
        camera_page.columnconfigure(0, weight=1)
        camera_page.rowconfigure(0, weight=1)
        camera_scroll = VerticalScrolledFrame(camera_page)
        camera_scroll.grid(row=0, column=0, sticky="nsew")
        camera_scroll.body.columnconfigure(0, weight=1)
        self.camera_dock_page = camera_scroll.body
        self._build_camera_dock(camera_scroll.body)

        monitor_panel = ttk.Frame(
            dock_split,
            width=self.config.app.monitor_panel_width,
        )
        monitor_panel.rowconfigure(1, weight=1)
        monitor_panel.columnconfigure(0, weight=1)
        monitor_header = ttk.Frame(monitor_panel)
        monitor_header.grid(row=0, column=0, sticky="ew", padx=5, pady=(3, 1))
        self._label(
            monitor_header,
            "workspace.monitor",
            style="Secondary.TLabel",
        ).pack(side=tk.LEFT)
        monitor_scroll = VerticalScrolledFrame(monitor_panel)
        monitor_scroll.grid(row=1, column=0, sticky="nsew")
        monitor_scroll.body.columnconfigure(0, weight=1)
        monitor_scroll.body.columnconfigure(1, weight=1)
        self.monitor_dock_page = monitor_scroll.body
        self.monitor_preview_card = self._build_preview_dock(monitor_scroll.body)
        self.monitor_vrchat_card = self._build_vrchat_dock(monitor_scroll.body)
        monitor_scroll.canvas.bind(
            "<Configure>",
            self._on_monitor_page_configure,
            add="+",
        )
        self.monitor_scroll = monitor_scroll
        self.monitor_panel = monitor_panel
        monitor_panel.bind(
            "<Configure>",
            self._on_monitor_panel_configure,
            add="+",
        )

        plugin_page = ttk.Frame(detail_host)
        plugin_page.columnconfigure(0, weight=1)
        plugin_page.rowconfigure(0, weight=1)
        self.plugin_workspace = PluginWorkspace(plugin_page, self)
        self.plugin_workspace.grid(row=0, column=0, sticky="nsew")

        self.workspace_pages = {
            "camera": camera_page,
            "plugins": plugin_page,
        }

        dock_split.add(workspace, weight=1)
        dock_split.add(monitor_panel, weight=0)
        self._workspace_scrolls = (camera_scroll, monitor_scroll)
        self.dock_canvas = camera_scroll.canvas
        self.dock_inner = camera_scroll.body
        saved_tab = self.config.plugins.active_workspace
        selected_tab = (
            saved_tab
            if saved_tab in self._workspace_tab_ids
            else self._workspace_tab_ids[0]
        )
        self._select_workspace(selected_tab, persist=False)
        self._workspace_tabs_ready = True
        self._layout_monitor_docks(
            self.config.app.monitor_panel_width,
            self.config.app.dock_height,
        )

    def _select_workspace(
        self,
        tab_id: str,
        *,
        persist: bool = True,
    ) -> None:
        page = self.workspace_pages.get(tab_id)
        if page is None:
            return
        for candidate in self.workspace_pages.values():
            candidate.grid_forget()
        page.grid(row=0, column=0, sticky="nsew")
        for candidate_id, button in self.workspace_buttons.items():
            button.configure(
                style=(
                    "WorkspaceTabActive.TButton"
                    if candidate_id == tab_id
                    else "WorkspaceTab.TButton"
                )
            )
        self.config.plugins.active_workspace = tab_id
        if persist and self._workspace_tabs_ready:
            self._schedule_save()

    def _on_monitor_page_configure(self, event: tk.Event) -> None:
        self._layout_monitor_docks(
            int(event.width),
            int(event.height),
        )

    @classmethod
    def _monitor_controls_side_by_side(
        cls,
        width: int,
        height: int,
    ) -> bool:
        return (
            int(width) >= cls.MONITOR_SIDE_BY_SIDE_MIN_WIDTH
            and int(height) < cls.MONITOR_SIDE_BY_SIDE_HEIGHT
        )

    def _layout_monitor_docks(self, width: int, height: int) -> None:
        side_by_side = self._monitor_controls_side_by_side(width, height)
        mode = "side_by_side" if side_by_side else "stacked"
        if mode == self._monitor_controls_mode:
            return
        self._monitor_controls_mode = mode
        cards = (self.monitor_preview_card, self.monitor_vrchat_card)
        for card in cards:
            if card is not None:
                card.grid_forget()
        for column in (0, 1):
            self.monitor_dock_page.columnconfigure(
                column,
                weight=1 if side_by_side or column == 0 else 0,
            )
        for row in (0, 1):
            self.monitor_dock_page.rowconfigure(
                row,
                weight=0,
            )
        if any(card is None for card in cards):
            return
        cards[0].grid(
            row=0,
            column=0,
            sticky="nsew",
            padx=(2, 4) if side_by_side else 2,
            pady=2,
        )
        cards[1].grid(
            row=0 if side_by_side else 1,
            column=1 if side_by_side else 0,
            sticky="nsew",
            padx=(4, 2) if side_by_side else 2,
            pady=2,
        )

    def _format_pose(self) -> str:
        return self.presenter.format_pose()

    def _on_preview_configure(self, event: tk.Event) -> None:
        width = max(200, int(event.width))
        height = max(120, int(event.height))
        self._pending_preview_size = (width, height)
        if self._resize_after_id is not None:
            try:
                self.root.after_cancel(self._resize_after_id)
            except tk.TclError:
                pass
        self._resize_after_id = self.root.after(
            RESIZE_DEBOUNCE_MS,
            self._apply_pending_preview_size,
        )

    def _apply_pending_preview_size(self) -> None:
        self._resize_after_id = None
        if self.closing:
            return
        self._preview_render_size = self._pending_preview_size

    def _start_deferred_services(self) -> None:
        if self.closing:
            return
        self.first_paint_ms = (time.perf_counter() - self.started_at) * 1000.0
        self.root.after_idle(self._start_camera_listener)
        self.world_tracker.start()
        self.photo_watcher.start()
        preview_worker = PreviewWorker(
            self,
            initial_spout_sender=self._initial_spout_sender,
        )
        self._preview_thread = threading.Thread(
            target=preview_worker.run,
            name="vrcpsc-preview",
            daemon=True,
        )
        self._preview_thread.start()
        self._apply_config_notice()

    def _start_camera_listener(self) -> None:
        try:
            self.camera.start_listener()
        except Exception as exc:
            self.preview_status_var.set(self.tr("errors.camera_listener", error=exc))
        else:
            self.plugin_workspace.on_listener_started()

    def _apply_config_notice(self) -> None:
        notice = self.config_store.last_notice
        if notice == "config_migrated":
            self.status_var.set(self.tr("config.migrated"))
        elif notice.startswith("config_invalid"):
            self.status_var.set(self.tr("config.invalid"))
        elif notice == "config_newer_than_application":
            self.status_var.set(self.tr("config.newer"))
        try:
            import ipaddress

            listen_ip = ipaddress.ip_address(self.config.osc.listen_ip)
            if not listen_ip.is_loopback:
                self.status_var.set(
                    self.tr(
                        "config.listen_warning",
                        ip=self.config.osc.listen_ip,
                    )
                )
        except ValueError:
            pass

    def _read_overlay_settings(self) -> OverlaySettings:
        guide_display = self.guide_var.get()
        guide = next(
            (
                value
                for value in GuideLineType
                if self.tr(value.translation_key) == guide_display
            ),
            GuideLineType.RULE_OF_THIRDS,
        )
        return OverlaySettings(
            show_histogram=self.histogram_var.get(),
            guide_type=guide,
            show_safe_area=self.safe_area_var.get(),
            show_crosshair=self.crosshair_var.get(),
            show_hud_info=self.osd_var.get(),
            dual_view_0_and_90=self.dual_view_var.get(),
        )

    def _update_frame(self) -> None:
        if self.closing:
            return
        now = time.perf_counter()
        dt = min(0.1, max(0.001, now - self._last_tick))
        self._last_tick = now
        self._drain_tasks()
        self._drain_service_events()
        self.presenter.tick(now)
        self.input_controller.tick_keyboard(dt)
        self.root.after(UI_TICK_MS, self._update_frame)

    def _drain_tasks(self) -> None:
        def handle(result: TaskResult) -> None:
            if result.name == "integral_calibration":
                if result.error is not None or result.value is None:
                    self.status_var.set(
                        self.tr(
                            "preview.integral.calibration_unavailable",
                            error=result.error or "",
                        )
                    )
                    return
                image = Image.fromarray(result.value)
                IntegralCropDialog(
                    self.root,
                    image,
                    self._integral_crop,
                    self.translator,
                    self._apply_integral_crop,
                )

        self.tasks.drain(handle)

    def _drain_service_events(self) -> None:
        while True:
            try:
                event, value = self._service_queue.get_nowait()
            except queue.Empty:
                return
            if event == "spout_ready":
                self._spout_ready = True
                self.preview_ready_ms = (time.perf_counter() - self.started_at) * 1000.0
                self.preview_status_var.set(self.tr("preview.preview"))
                self.status_var.set(self.tr("app.ready"))
            elif event == "spout_error":
                self.preview_status_var.set(self.tr("errors.spout", error=value))
            elif event == "integral_status":
                payload = value if isinstance(value, dict) else {}
                self._integral_viewfinder_live = bool(
                    payload.get("viewfinder_live")
                )
                self._integral_result_live = bool(
                    payload.get("result_live")
                )
                window_name = str(payload.get("window") or "")
                if self._integral_viewfinder_live:
                    self.integral_viewfinder_status_var.set(
                        self.tr(
                            "preview.integral.viewfinder_live_window",
                            window=window_name or self._integral_window_process,
                        )
                    )
                else:
                    error = str(payload.get("error") or "")
                    self.integral_viewfinder_status_var.set(
                        self.tr(
                            "preview.integral.capture_error",
                            error=error,
                        )
                        if error
                        else self.tr("preview.integral.viewfinder_offline")
                    )
                if self._integral_result_live:
                    self.integral_result_status_var.set(
                        self.tr(
                            "preview.integral.result_live",
                            sender=self.spout_sender_var.get()
                            or "VRCSender1",
                        )
                    )
                else:
                    self.integral_result_status_var.set(
                        self.tr("preview.integral.result_offline")
                    )
                self.preview_status_var.set(
                    self.tr(
                        "preview.integral.overall_status",
                        viewfinder=self.tr(
                            "preview.integral.status_live"
                        )
                        if self._integral_viewfinder_live
                        else self.tr(
                            "preview.integral.status_offline"
                        ),
                        result=self.tr(
                            "preview.integral.status_live"
                        )
                        if self._integral_result_live
                        else self.tr(
                            "preview.integral.status_offline"
                        ),
                    )
                )
            elif event == "capture_file_created":
                path = value if isinstance(value, Path) else Path(str(value))
                self._on_highres_file_created(path)
            elif event == "photo_tagged":
                if isinstance(value, tuple) and len(value) == 2:
                    path, metadata = value
                    path = path if isinstance(path, Path) else Path(str(path))
                else:
                    path = value if isinstance(value, Path) else Path(str(value))
                    metadata = None
                if (
                    not self.highres_capture_session.was_accepted(path)
                    and not self._on_highres_photo_ready(path, metadata)
                ):
                    self.status_var.set(
                        self.tr(
                            "metadata.write_success",
                            name=path.name,
                        )
                    )
            elif event in ("plugin_osc", "plugin_avatar_change"):
                self.plugin_workspace.drain_event(event, value)

    def _typing_in_entry(self) -> bool:
        return self.input_controller.typing_in_entry()

    def _camera_controls_enabled(self) -> bool:
        return self.input_controller.controls_enabled()

    def _on_key_press(self, event: tk.Event) -> None:
        self.input_controller.key_press(event)

    def _on_key_release(self, event: tk.Event) -> None:
        self.input_controller.key_release(event)

    def _on_focus_out(self, event: tk.Event) -> None:
        self.input_controller.focus_out(event)

    def _on_left_click_focus(self, event: tk.Event) -> None:
        self.input_controller.left_click_focus(event)

    def _on_right_press(self, event: tk.Event) -> None:
        self.input_controller.right_press(event)

    def _on_right_motion(self, event: tk.Event) -> None:
        self.input_controller.right_motion(event)

    def _on_right_release(self, _event: tk.Event) -> None:
        self.input_controller.right_release(_event)

    def _end_camera_control(self) -> None:
        self.input_controller.end_camera_control()

    def _on_preview_wheel(self, event: tk.Event) -> str:
        return self.input_controller.preview_wheel(event)

    def _on_global_mouse_wheel(self, event: tk.Event) -> str | None:
        return self.input_controller.global_mouse_wheel(event)

    def _adjust_sensitivity_from_wheel(self, steps: float) -> float:
        value = self.camera.apply_ctrl_wheel_sensitivity(steps)
        self.sensitivity_var.set(value)
        self.sensitivity_value_var.set(f"{value:.2f}x")
        self.status_var.set(self.tr("status.sensitivity", value=value))
        self._schedule_save()
        return value

    def _on_zoom_slider(self, value: str) -> None:
        self.input_controller.on_zoom_slider(value)

    def _on_aperture_slider(self, value: str) -> None:
        self.camera.set_aperture_slider_pos(float(value), send_now=False)
        self.camera.queue_property_send()
        self._schedule_save()

    def _on_sensitivity_slider(self, value: str) -> None:
        self.camera.set_sensitivity(float(value))
        self._schedule_save()

    def _reset_camera_pose(self) -> None:
        self.camera.reset_camera_pose(send_now=True)
        self.pose_var.set(self._format_pose())
        self.status_var.set(self.tr("camera.reset_done"))

    def _on_camera_profile_change(self, _event: tk.Event | None = None) -> None:
        if self.highres_capture_session.is_active:
            self.camera_profile_var.set(self.camera.camera_type.display_name)
            return
        display = self.camera_profile_var.get()
        profile = next(
            (value for value in ClientCameraType if value.display_name == display),
            ClientCameraType.VRCLENS,
        )
        self._cancel_highres_capture(announce=False)
        try:
            self.camera.set_camera_type(profile, send_now=True)
        except Exception as exc:
            self.camera_profile_var.set(self.camera.camera_type.display_name)
            self.status_var.set(
                self.tr(
                    "status.service_error",
                    service=profile.display_name,
                    error=exc,
                )
            )
            return
        self.config.camera.profile = profile.value
        self.adapter_settings_builder.refresh()
        self._refresh_highres_capture_control()
        self._refresh_integral_controls()
        self._refresh_integral_status_texts()
        self.zoom_var.set(self.camera.state.zoom_radial)
        self.aperture_var.set(self.camera.current_aperture_slider_pos)
        self.status_var.set(self.tr("camera.profile_switched", profile=display))
        self._schedule_save()

    def _on_integral_capture_change(self) -> None:
        self._integral_capture_enabled = bool(
            self.integral_capture_var.get()
        )
        self.config.preview.integral_capture_enabled = (
            self._integral_capture_enabled
        )
        self._pending_integral_restart = True
        self._schedule_save()

    def _on_integral_pip_change(self) -> None:
        self._integral_pip_visible = bool(self.integral_pip_var.get())
        self.config.preview.integral_pip_visible = self._integral_pip_visible
        self._schedule_save()

    def _swap_integral_main_source(self) -> None:
        if self.camera.camera_type != ClientCameraType.INTEGRAL:
            return
        self._integral_main_is_viewfinder = (
            not self._integral_main_is_viewfinder
        )
        self.status_var.set(
            self.tr("preview.integral.swapped")
        )

    def _open_integral_calibration(self) -> None:
        source = self._integral_window_source
        if source is None or not hasattr(source, "latest_full"):
            self.status_var.set(
                self.tr("preview.integral.capture_not_ready")
            )
            return
        self.tasks.submit(
            "integral_calibration",
            lambda: source.latest_full(timeout=1.5),
        )
        self.status_var.set(
            self.tr("preview.integral.calibration_loading")
        )

    def _apply_integral_crop(self, crop: NormalizedCrop) -> None:
        self._integral_crop = crop
        self._pending_integral_crop = crop
        self.config.preview.integral_crop = crop.as_tuple()
        self.status_var.set(
            self.tr("preview.integral.calibration_saved")
        )
        self._schedule_save()

    def _refresh_integral_status_texts(self) -> None:
        if not hasattr(self, "integral_viewfinder_status_var"):
            return
        self.integral_viewfinder_status_var.set(
            self.tr("preview.integral.viewfinder_live")
            if self._integral_viewfinder_live
            else self.tr("preview.integral.viewfinder_offline")
        )
        self.integral_result_status_var.set(
            self.tr(
                "preview.integral.result_live",
                sender=self.spout_sender_var.get() or "VRCSender1",
            )
            if self._integral_result_live
            else self.tr("preview.integral.result_offline")
        )

    def _refresh_spout(self) -> None:
        self._pending_spout_sender = self.spout_sender_var.get().strip()
        self.preview_status_var.set(self.tr("preview.preview"))
        self.status_var.set(
            self.tr("status.spout_reconnect", source=self._pending_spout_sender)
        )
        self._schedule_save()

    def _clear_focus(self) -> None:
        self.camera.clear_focus_point(send_now=True)

    def _choose_photo_dir(self) -> None:
        selected = filedialog.askdirectory(initialdir=self.photo_dir_var.get())
        if not selected:
            return
        self.photo_dir_var.set(selected)
        self.photo_watcher.photo_dir = Path(selected)
        self._schedule_save()

    def _tag_latest_photo(self) -> None:
        try:
            result = self.photo_watcher.tag_latest_photo_manually()
        except Exception as exc:
            self.status_var.set(self.tr("status.service_error", service="metadata", error=exc))
            return
        if result is None:
            self.status_var.set(
                self.tr("vrchat.no_photos", path=self.photo_watcher.photo_dir)
            )

    def _on_photo_tagged(self, path: Path, metadata: PhotoCaptureMetadata) -> None:
        if not self.closing:
            self._service_queue.put(("photo_tagged", (path, metadata)))

    def _on_photo_created(self, path: Path) -> None:
        if not self.closing:
            self._service_queue.put(("capture_file_created", path))

    def _on_metadata_change(self) -> None:
        keywords = [
            item.strip()
            for item in self.keywords_var.get().split(",")
            if item.strip()
        ]
        self.photo_watcher.set_metadata_preferences(
            photographer=self.photographer_var.get(),
            copyright_text=self.copyright_var.get(),
            keywords=keywords,
        )
        self._schedule_save()

    def _on_language_change(self, _event: tk.Event | None = None) -> None:
        display = self.language_var.get()
        code = next(
            (
                value
                for value in ("auto", *SUPPORTED_LANGUAGES)
                if self.translator.language_label(value) == display
            ),
            "auto",
        )
        self.config.app.language = code
        self.translator.set_language(code)
        self._refresh_texts()
        self._schedule_save()

    def _on_theme_change(self, _event: tk.Event | None = None) -> None:
        display = self.theme_var.get()
        code = next(
            (
                value
                for value in ("auto", "dark", "light")
                if self.tr(f"theme.{value}") == display
            ),
            "auto",
        )
        self.config.app.theme = code
        self.palette = self._resolve_theme()
        self._apply_theme()
        self._refresh_texts()
        self._schedule_save()

    def _apply_theme(self) -> None:
        try:
            apply_obs_ttk_theme(
                self.root,
                self.style,
                self.palette,
                dock_canvas=self.dock_canvas,
                video_label=self.video_label,
                status_bar=self.status_bar,
            )
        except Exception:
            pass
        for scroll in getattr(self, "_workspace_scrolls", ()):
            scroll.apply_palette(self.palette)
        if hasattr(self, "bracket_exposure_panel"):
            self.bracket_exposure_panel.apply_theme(self.palette)
        if getattr(self, "highres_resolution_menu", None) is not None:
            self.highres_resolution_menu.apply_theme(self.palette)
        if hasattr(self, "plugin_workspace"):
            self.plugin_workspace.apply_theme(self.palette)
        try:
            apply_win32_titlebar_dark_mode(
                self.root.winfo_id(), self.palette.is_dark
            )
        except Exception:
            pass

    def _show_about(self) -> None:
        dialog = tk.Toplevel(self.root)
        dialog.title(self.tr("app.about"))
        dialog.transient(self.root)
        dialog.resizable(False, False)
        logo_path = (
            self.paths.transparent_logo_path
            if self.paths.transparent_logo_path.exists()
            else self.paths.icon_path
        )
        if logo_path.exists():
            image = Image.open(logo_path).convert("RGBA")
            image.thumbnail((256, 256), Image.Resampling.LANCZOS)
            photo = ImageTk.PhotoImage(image)
            label = tk.Label(dialog, image=photo)
            label.image = photo
            label.pack(padx=18, pady=(18, 8))
        ttk.Label(
            dialog,
            text=self.tr("app.version", version="2.9.0"),
            anchor="center",
        ).pack(padx=18, pady=(0, 18))

    def _refresh_texts(self) -> None:
        self.root.title(self.tr("app.title"))
        for widget, key in list(self._text_widgets):
            if widget.winfo_exists():
                widget.configure(text=self.tr(key))
        self.language_var.set(
            self.translator.language_label(self.config.app.language)
        )
        self.language_combo.configure(
            values=[
                self.translator.language_label(value)
                for value in ("auto", *SUPPORTED_LANGUAGES)
            ]
        )
        self.theme_var.set(self.tr(f"theme.{self.config.app.theme}"))
        self.theme_combo.configure(
            values=[self.tr(f"theme.{value}") for value in ("auto", "dark", "light")]
        )
        self.adapter_settings_builder.refresh()
        self._refresh_highres_capture_control()
        if hasattr(self, "bracket_exposure_panel"):
            self.bracket_exposure_panel.refresh()
        if getattr(self, "highres_resolution_menu", None) is not None:
            self.highres_resolution_menu.refresh()
        if hasattr(self, "plugin_workspace"):
            self.plugin_workspace.refresh_texts()
        self._refresh_integral_controls()
        self._refresh_integral_status_texts()
        self.guide_combo.configure(
            values=[self.tr(value.translation_key) for value in GuideLineType]
        )
        guide = next(
            (
                value
                for value in GuideLineType
                if value.value == self.config.preview.guide_type
            ),
            GuideLineType.RULE_OF_THIRDS,
        )
        self.guide_var.set(self.tr(guide.translation_key))

    def _schedule_save(self) -> None:
        if self.closing:
            return
        if self._save_after_id:
            try:
                self.root.after_cancel(self._save_after_id)
            except Exception:
                pass
        self._save_after_id = self.root.after(SAVE_DEBOUNCE_MS, self._flush_save)

    def _flush_save(self) -> None:
        self._save_after_id = None
        if self.closing and not hasattr(self, "config"):
            return
        try:
            self.calibration.min_focal_mm = float(self.min_focal_var.get())
            self.calibration.max_focal_mm = float(self.max_focal_var.get())
            self.calibration.min_aperture_f = float(self.min_aperture_var.get())
            self.calibration.max_aperture_f = float(self.max_aperture_var.get())
        except (tk.TclError, ValueError):
            pass
        self.config.camera.lens.min_focal_mm = self.calibration.min_focal_mm
        self.config.camera.lens.max_focal_mm = self.calibration.max_focal_mm
        self.config.camera.lens.min_aperture_f = self.calibration.min_aperture_f
        self.config.camera.lens.max_aperture_f = self.calibration.max_aperture_f
        self.config.camera.profile = self.camera.camera_type.value
        self.config.camera.adapters = self.camera.export_adapter_settings()
        self.config.preview.spout_sender_name = self.spout_sender_var.get().strip()
        self.config.preview.dual_view = bool(self.dual_view_var.get())
        self.config.preview.show_histogram = bool(self.histogram_var.get())
        guide = next(
            (
                value
                for value in GuideLineType
                if self.tr(value.translation_key) == self.guide_var.get()
            ),
            GuideLineType.RULE_OF_THIRDS,
        )
        self.config.preview.guide_type = guide.value
        self.config.preview.show_crosshair = bool(self.crosshair_var.get())
        self.config.preview.show_safe_area = bool(self.safe_area_var.get())
        self.config.preview.show_hud_info = bool(self.osd_var.get())
        if hasattr(self, "integral_capture_var"):
            self._integral_capture_enabled = bool(
                self.integral_capture_var.get()
            )
            self._integral_pip_visible = bool(self.integral_pip_var.get())
            self._integral_window_process = (
                self.integral_process_var.get().strip() or "VRChat.exe"
            )
        self.config.preview.integral_capture_enabled = (
            self._integral_capture_enabled
        )
        self.config.preview.integral_window_process = (
            self._integral_window_process
        )
        self.config.preview.integral_crop = self._integral_crop.as_tuple()
        self.config.preview.integral_pip_visible = (
            self._integral_pip_visible
        )
        self.config.input.sensitivity = self.camera.current_sensitivity
        self.config.input.move_speed_mps = self.camera.hotkey_config.move_speed_mps
        self.config.input.sprint_multiplier = self.camera.hotkey_config.sprint_multiplier
        self.config.input.roll_speed_dps = self.camera.hotkey_config.roll_speed_dps
        self.config.input.wheel_zoom_step_radial = self.camera.hotkey_config.wheel_zoom_step_radial
        self.config.input.mouse_sensitivity = self.camera.hotkey_config.mouse_sensitivity
        self.config.paths.photo_dir = self.photo_dir_var.get().strip()
        self.config.metadata.photographer = self.photographer_var.get().strip()
        self.config.metadata.copyright = self.copyright_var.get().strip()
        self.config.metadata.keywords = [
            item.strip()
            for item in self.keywords_var.get().split(",")
            if item.strip()
        ]
        if not self.preserve_geometry_on_close:
            try:
                self.config.app.window_geometry = self.root.geometry()
            except tk.TclError:
                pass
            if self._dock_height_ready:
                dock_height = self._current_dock_height()
                if dock_height is not None:
                    self.config.app.dock_height = dock_height
            if self._monitor_panel_width_ready:
                monitor_width = self._current_monitor_panel_width()
                if monitor_width is not None:
                    self.config.app.monitor_panel_width = monitor_width
        try:
            self.config_store.save(self.config)
        except OSError as exc:
            self.status_var.set(self.tr("config.readonly", error=exc))

    def _on_close(self) -> None:
        if self.closing:
            return
        self._cancel_highres_capture(announce=False)
        self.bracket_exposure_panel.destroy()
        if self.highres_resolution_menu is not None:
            self.highres_resolution_menu.destroy()
        self._flush_save()
        self.closing = True
        self._preview_stop.set()
        self.tasks.cancel_all(0.5)
        self.world_tracker.stop()
        self.photo_watcher.stop()
        if hasattr(self, "plugin_workspace"):
            self.plugin_workspace.shutdown()
        self.camera.stop()
        if self._preview_thread and self._preview_thread.is_alive():
            self._preview_thread.join(timeout=0.8)
        self.root.destroy()


def launch_desktop_gui(
    config_path: str | Path | None = None,
    *,
    paths: AppPaths | None = None,
) -> None:
    paths = paths or AppPaths.discover()
    paths.ensure_user_dirs()
    store = ConfigStore(config_path or paths.config_path)
    config = store.load()
    translator = Translator(config.app.language, lang_dir=paths.lang_dir)
    root = tk.Tk()
    DesktopApplication(
        root,
        paths=paths,
        config_store=store,
        config=config,
        translator=translator,
    )
    root.mainloop()
