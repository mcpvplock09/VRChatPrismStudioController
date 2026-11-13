from __future__ import annotations

import ctypes
import dataclasses
import queue
from pathlib import Path
import sys
import threading
import time
import tkinter as tk
from tkinter import filedialog, font as tkfont, ttk
from typing import Any, Callable

from PIL import Image, ImageTk

from ai.aesthetic import (
    AI_BUILTIN_MODEL_KEY,
    AICandidateShot,
    AestheticPredictorEngine,
)
from ai.auto_framing import AIAutoFramingController
from core.camera.calibration import LensCalibrationConfig
from core.camera.controller import CameraController
from core.camera.types import (
    CameraSettings,
    CLIENT_CAMERA_TYPE_ALIASES,
    FOCUS_MODE_ALIASES,
    VL2_RESOLUTION_ALIASES,
    ClientCameraType,
    FocusMode,
    HotkeyControlConfig,
    VL2Resolution,
)
from core.config.schema import AppConfigV2
from core.config.store import ConfigStore
from core.i18n import Translator
from core.math_utils import clamp, clamp01
from core.paths import AppPaths
from core.photo.metadata import PhotoCaptureMetadata
from core.photo.watcher import VRChatPhotoWatcher
from core.preview.renderer import render_camera_overlays
from core.preview.types import GuideLineType, OverlaySettings, ViewportSubRects
from core.spout2.receiver import Spout2FrameReceiver
from core.startup.service_state import ServiceState
from core.startup.task_runner import BackgroundTaskManager, TaskResult
from core.windows import apply_win32_titlebar_dark_mode, disable_windows_background_throttling
from core.world.tracker import VRChatLogWorldTracker, WorldInfo
from ui.docks.ai_timeline import AiTimelineDockMixin
from ui.docks.camera import CameraDockMixin
from ui.docks.preview import PreviewDockMixin
from ui.docks.vrchat import VrchatDockMixin
from ui.theme import (
    OBSThemePalette,
    ThemeMode,
    apply_obs_ttk_theme,
    resolve_obs_palette,
)


class DesktopApplication(
    CameraDockMixin,
    PreviewDockMixin,
    VrchatDockMixin,
    AiTimelineDockMixin,
):
    AI_TIMELINE_MIN_WIDTH = 220
    AI_PREVIEW_MIN_WIDTH = 300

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
        self.ai_ready_ms: float | None = None
        self.closing = False
        self.preserve_geometry_on_close = False
        self._save_after_id: str | None = None
        self._status_after_id: str | None = None
        self._text_widgets: list[tuple[ttk.Widget, str]] = []
        self._frame_queue: queue.Queue[
            tuple[int, Image.Image, ViewportSubRects]
        ] = queue.Queue(maxsize=1)
        self._service_queue: queue.Queue[tuple[str, Any]] = queue.Queue()
        self._latest_frame: tuple[int, Image.Image, ViewportSubRects] | None = None
        self._viewport_rects = ViewportSubRects()
        self._pending_ai_request = False
        self._ai_scan_thread: threading.Thread | None = None
        self._spout_receiver: Spout2FrameReceiver | None = None
        self._spout_ready = False
        self._preview_stop = threading.Event()
        self._preview_thread: threading.Thread | None = None
        self._pending_spout_sender: str | None = None
        self._detected_senders: list[str] = []
        self._worker_running = True
        self._last_tick = time.perf_counter()
        self._displayed_seq = 0
        self._photo_image: ImageTk.PhotoImage | None = None
        self._pressed_keys: set[str] = set()
        self._dock_height_ready = False
        self._timeline_width_ready = False
        self._rmb_active = False
        self._rmb_last = (0, 0)
        self._rmb_center = (0, 0)
        self._ai_records: list[AICandidateShot] = []
        self._timeline_font = tkfont.nametofont("TkDefaultFont").copy()
        self._timeline_font.configure(size=9)
        self._timeline_bold = self._timeline_font.copy()
        self._timeline_bold.configure(weight="bold")
        self._timeline_score = self._timeline_font.copy()
        self._timeline_score.configure(size=14, weight="bold")

        disable_windows_background_throttling()
        self.palette: OBSThemePalette = self._resolve_theme()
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
        focus = FOCUS_MODE_ALIASES.get(
            config.camera.default_focus_mode, FocusMode.POINT_AF
        )
        resolution = VL2_RESOLUTION_ALIASES.get(
            config.camera.vl2_resolution, VL2Resolution.FHD_1080P
        )
        self.camera = CameraController(
            sender_ip=config.osc.sender_ip,
            sender_port=config.osc.sender_port,
            listen_ip=config.osc.listen_ip,
            listen_port=config.osc.listen_port,
            camera_type=profile,
            calibration=self.calibration,
            hotkey_config=hotkeys,
        )
        self.camera.state.focus_mode = focus
        self.camera.state.vl2_resolution = resolution
        self.world_tracker = VRChatLogWorldTracker(
            config.paths.vrchat_log_dir or None,
            poll_interval_sec=1.0,
        )
        model_dir = Path(config.paths.model_dir) if config.paths.model_dir else paths.model_dir
        self.aesthetic_engine = AestheticPredictorEngine(model_dir=model_dir)
        self.photo_watcher = VRChatPhotoWatcher(
            photo_dir=config.paths.photo_dir,
            camera_controller=self.camera,
            world_tracker=self.world_tracker,
            photographer=config.metadata.photographer,
            copyright_text=config.metadata.copyright,
            keywords=config.metadata.keywords,
            on_photo_tagged=self._on_photo_tagged,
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
        self.root.after(16, self._update_frame)

    @property
    def tr(self) -> Callable[..., str]:
        return self.translator.translate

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

        main_pane = ttk.PanedWindow(self.root, orient=tk.VERTICAL)
        main_pane.pack(fill=tk.BOTH, expand=True, padx=4, pady=(4, 0))
        self.main_pane = main_pane
        preview_row = ttk.PanedWindow(main_pane, orient=tk.HORIZONTAL)
        preview_frame = ttk.Frame(preview_row, style="Preview.TFrame")
        timeline_panel = ttk.Frame(preview_row)
        dock_outer = ttk.Frame(main_pane, height=282)
        preview_row.add(preview_frame, weight=5)
        if self.config.ai.enabled:
            preview_row.add(timeline_panel, weight=2)
        main_pane.add(preview_row, weight=1)
        main_pane.add(dock_outer, weight=0)
        self.preview_row = preview_row
        self.timeline_panel = timeline_panel
        timeline_panel.bind(
            "<Configure>",
            self._on_timeline_configure,
            add="+",
        )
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

        self._build_timeline(timeline_panel)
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
        self.root.after_idle(self._restore_timeline_width)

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
    def _clamp_timeline_width(cls, value: int, total_width: int) -> int:
        maximum = max(
            cls.AI_TIMELINE_MIN_WIDTH,
            int(total_width) - cls.AI_PREVIEW_MIN_WIDTH,
        )
        return int(
            clamp(
                int(value),
                cls.AI_TIMELINE_MIN_WIDTH,
                maximum,
            )
        )

    def _timeline_is_managed(self) -> bool:
        try:
            return str(self.timeline_panel) in self.preview_row.panes()
        except tk.TclError:
            return False

    def _restore_timeline_width(self) -> None:
        if self.closing or not self.config.ai.enabled:
            return
        if not self._timeline_is_managed():
            return
        try:
            self.root.update_idletasks()
            total_width = int(self.preview_row.winfo_width())
            if total_width <= 1:
                self.root.after(30, self._restore_timeline_width)
                return
            timeline_width = self._clamp_timeline_width(
                self.config.ai.timeline_width,
                total_width,
            )
            sash_position = max(1, total_width - timeline_width)
            self.preview_row.sashpos(0, sash_position)
            self.root.update_idletasks()
            actual_width = int(self.timeline_panel.winfo_width())
            if actual_width > 1 and actual_width != timeline_width:
                correction = timeline_width - actual_width
                self.preview_row.sashpos(
                    0,
                    max(1, sash_position - correction),
                )
                self.root.update_idletasks()
        except tk.TclError:
            pass
        self.root.after_idle(self._enable_timeline_width_persistence)

    def _enable_timeline_width_persistence(self) -> None:
        self._timeline_width_ready = (
            self.config.ai.enabled and self._timeline_is_managed()
        )

    def _on_timeline_configure(self, _event: tk.Event) -> None:
        if (
            self._timeline_width_ready
            and self.config.ai.enabled
            and not self.closing
        ):
            self._schedule_save()

    def _current_timeline_width(self) -> int | None:
        if not self._timeline_is_managed():
            return None
        try:
            width = int(self.timeline_panel.winfo_width())
            total_width = int(self.preview_row.winfo_width())
        except (AttributeError, tk.TclError):
            return None
        if width <= 1 or total_width <= 1:
            return None
        return self._clamp_timeline_width(width, total_width)

    def _build_dock_area(self, parent: ttk.Frame) -> None:
        canvas = tk.Canvas(parent, highlightthickness=0, height=278)
        scroll = ttk.Scrollbar(parent, orient=tk.VERTICAL, command=canvas.yview)
        self.dock_canvas = canvas
        self.dock_inner = ttk.Frame(canvas)
        self.dock_window_id = canvas.create_window(
            (0, 0), window=self.dock_inner, anchor="nw"
        )
        canvas.configure(yscrollcommand=scroll.set)
        canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scroll.pack(side=tk.RIGHT, fill=tk.Y)
        self.dock_panels: list[ttk.Widget] = []
        self._dock_mode: int | None = None
        canvas.bind("<Configure>", self._on_dock_configure)
        self.dock_inner.bind(
            "<Configure>",
            lambda _event: canvas.configure(scrollregion=canvas.bbox("all")),
        )

        self._build_camera_dock()
        self._build_preview_dock()
        self._build_vrchat_dock()
        self._relayout_docks(1200)

    def _append_dock(self, frame: ttk.Widget) -> None:
        self.dock_panels.append(frame)




    def _model_choices(self) -> list[str]:
        return [self.tr("ai.builtin")] + [
            path.name for path in self.aesthetic_engine.discover_model_files()
        ]

    def _model_display(self, key: str) -> str:
        if not key or key == AI_BUILTIN_MODEL_KEY:
            return self.tr("ai.builtin")
        return key

    def _model_key(self, display: str) -> str:
        return AI_BUILTIN_MODEL_KEY if display == self.tr("ai.builtin") else display

    def _on_dock_configure(self, event: tk.Event) -> None:
        self.dock_canvas.itemconfigure(self.dock_window_id, width=event.width)
        self._relayout_docks(event.width)

    def _relayout_docks(self, width: int) -> None:
        mode = 3 if width >= 1500 else (2 if width >= 760 else 1)
        if mode == self._dock_mode:
            return
        self._dock_mode = mode
        for panel in self.dock_panels:
            panel.grid_forget()
        for column in range(3):
            self.dock_inner.columnconfigure(column, weight=0)
        for row in range(3):
            self.dock_inner.rowconfigure(row, weight=0)
        if mode == 3:
            for column, panel in enumerate(self.dock_panels[:3]):
                panel.grid(row=0, column=column, sticky="nsew", padx=3, pady=2)
                self.dock_inner.columnconfigure(column, weight=1, uniform="dock")
            self.dock_inner.rowconfigure(0, weight=1)
        elif mode == 2:
            self.dock_panels[0].grid(row=0, column=0, sticky="nsew", padx=3, pady=2)
            self.dock_panels[1].grid(row=0, column=1, sticky="nsew", padx=3, pady=2)
            self.dock_panels[2].grid(
                row=1, column=0, columnspan=2, sticky="nsew", padx=3, pady=2
            )
            self.dock_inner.columnconfigure(0, weight=1, uniform="dock2")
            self.dock_inner.columnconfigure(1, weight=1, uniform="dock2")
        else:
            for row, panel in enumerate(self.dock_panels[:3]):
                panel.grid(row=row, column=0, sticky="nsew", padx=3, pady=2)
            self.dock_inner.columnconfigure(0, weight=1)

    def _format_pose(self) -> str:
        state = self.camera.snapshot()
        return self.tr(
            "dock.pose",
            x=state.pos_x,
            y=state.pos_y,
            z=state.pos_z,
            pitch=state.pitch_deg,
            yaw=state.yaw_deg,
            roll=state.roll_deg,
        )

    def _start_deferred_services(self) -> None:
        if self.closing:
            return
        self.first_paint_ms = (time.perf_counter() - self.started_at) * 1000.0
        self.root.after_idle(self._start_camera_listener)
        self.world_tracker.start()
        self.photo_watcher.start()
        self._preview_thread = threading.Thread(
            target=self._preview_worker_loop,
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

    def _apply_config_notice(self) -> None:
        notice = self.config_store.last_notice
        if notice == "config_migrated_v1":
            self.status_var.set(self.tr("config.migrated"))
        elif notice.startswith("config_invalid"):
            self.status_var.set(self.tr("config.invalid"))
        elif notice == "config_newer_than_application":
            self.status_var.set(self.tr("config.newer"))

    def _preview_worker_loop(self) -> None:
        receiver: Spout2FrameReceiver | None = None
        try:
            receiver = Spout2FrameReceiver(
                sender_name=self.spout_sender_var.get(),
                width=640,
                height=360,
            )
            self._spout_receiver = receiver
            self._service_queue.put(("spout_ready", None))
            sequence = 0
            while not self._preview_stop.is_set():
                requested = self._pending_spout_sender
                if requested is not None:
                    self._pending_spout_sender = None
                    receiver.set_sender_name(requested)
                state = self.camera.snapshot()
                focal = self.camera.current_focal_length_mm
                aperture = self.camera.current_aperture_f
                exposure = self.camera.current_exposure_ev
                pose = (
                    state.pos_x,
                    state.pos_y,
                    state.pos_z,
                    state.pitch_deg,
                    state.yaw_deg,
                    state.roll_deg,
                )
                raw = receiver.receive_frame(
                    focal_mm=focal,
                    aperture_f=aperture,
                    camera_pose=pose,
                    exposure_ev=exposure,
                )
                world = self.world_tracker.current()
                settings = self._overlay_settings()
                spout_status = (
                    self.tr("preview.live", sender=receiver.connected_sender)
                    if receiver.is_receiving_live
                    else self.tr("preview.preview")
                )
                width = max(200, self.video_label.winfo_width())
                height = max(120, self.video_label.winfo_height())
                ai_status = ""
                if self._ai_scan_thread and self._ai_scan_thread.is_alive():
                    ai_status = self.status_var.get()
                composed = render_camera_overlays(
                    raw,
                    settings,
                    focal_mm=focal,
                    aperture_f=aperture,
                    exposure_ev=exposure,
                    focus_mode_str=self.tr(state.focus_mode.translation_key),
                    focus_point_xy=(state.focus_x, state.focus_y),
                    focus_box_active=state.focus_box_active,
                    world_name=world.world_name or self.tr("vrchat.unknown_world"),
                    world_id=world.world_id,
                    camera_pose=pose,
                    spout_status=spout_status,
                    target_width=width,
                    target_height=height,
                    palette=self.palette,
                    ai_status_text=ai_status,
                    language=self.translator.language,
                    translate=self.tr,
                    focus_mode=state.focus_mode,
                )
                rects = dataclasses.replace(self._viewport_rects)
                # Renderer writes the shared viewport object; snapshot it before
                # handing the frame to the Tk thread.
                from core.preview.types import LAST_VIEWPORT_RECTS

                rects.rect_0 = LAST_VIEWPORT_RECTS.rect_0
                rects.rect_90 = LAST_VIEWPORT_RECTS.rect_90
                rects.dual_mode = LAST_VIEWPORT_RECTS.dual_mode
                sequence += 1
                item = (sequence, Image.fromarray(composed), rects)
                try:
                    self._frame_queue.put_nowait(item)
                except queue.Full:
                    try:
                        self._frame_queue.get_nowait()
                    except queue.Empty:
                        pass
                    self._frame_queue.put_nowait(item)
                time.sleep(max(0.002, 0.015 - ((time.perf_counter() % 0.015))))
        except Exception as exc:
            self._service_queue.put(("spout_error", str(exc)))
        finally:
            if receiver:
                receiver.close()
            self._spout_receiver = None

    def _overlay_settings(self) -> OverlaySettings:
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
        self._consume_latest_frame()
        self._refresh_runtime_labels()
        if self._camera_controls_enabled() and self._pressed_keys:
            self.camera.apply_keyboard_controls(self._pressed_keys, dt, send_now=True)
        self.root.after(16, self._update_frame)

    def _drain_tasks(self) -> None:
        def handle(result: TaskResult) -> None:
            if result.name == "ai_model":
                self._finish_model_load(result)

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
                self.ai_button.configure(
                    state="normal" if self.config.ai.enabled else "disabled"
                )
                self.preview_status_var.set(self.tr("preview.preview"))
                self.status_var.set(self.tr("app.ready"))
            elif event == "spout_error":
                self.preview_status_var.set(self.tr("errors.spout", error=value))
            elif event == "photo_tagged":
                self.status_var.set(self.tr("metadata.write_success", name=value))
            elif event == "ai_progress":
                self.ai_timeline_meta_var.set(
                    self.tr("ai.scan_progress", **value)
                )
            elif event == "ai_status":
                self.status_var.set(str(value))
            elif event == "ai_record":
                self._append_timeline_record(value)
            elif event == "ai_done":
                best, framer, error = value
                self._finish_ai_scan(best, framer, error)

    def _consume_latest_frame(self) -> None:
        try:
            item = self._frame_queue.get_nowait()
        except queue.Empty:
            return
        sequence, image, rects = item
        if sequence == self._displayed_seq:
            return
        self._displayed_seq = sequence
        self._viewport_rects = rects
        self._photo_image = ImageTk.PhotoImage(image)
        self.video_label.configure(image=self._photo_image)
        self.video_label.image = self._photo_image  # type: ignore[attr-defined]

    def _refresh_runtime_labels(self) -> None:
        self.focal_value_var.set(f"{self.camera.current_focal_length_mm:.1f} mm")
        self.aperture_value_var.set(f"f/{self.camera.current_aperture_f:.2f}")
        self.exposure_value_var.set(f"{self.camera.current_exposure_ev:+.2f} EV")
        self.sensitivity_value_var.set(f"{self.camera.current_sensitivity:.2f}x")
        self.pose_var.set(self._format_pose())
        state = self.camera.snapshot()
        if state.focus_mode == FocusMode.MANUAL_FOCUS:
            self.focus_value_var.set(f"{state.focus_radial * 100:.0f}%")
        else:
            self.focus_value_var.set(self.tr("camera.af_auto"))
        world = self.world_tracker.current()
        if self.world_ready_ms is None and world.world_id:
            self.world_ready_ms = (time.perf_counter() - self.started_at) * 1000.0
        self.world_display_var.set(self._world_text(world))

    def _world_text(self, world: WorldInfo) -> str:
        if not world.vrchat_running:
            return self.tr("vrchat.not_running")
        if not world.world_id:
            return self.tr("vrchat.waiting_log")
        name = world.world_name or self.tr("vrchat.unknown_world")
        return f"{name} ({world.world_id})"

    def _typing_in_entry(self) -> bool:
        focused = self.root.focus_get()
        return isinstance(focused, (tk.Entry, ttk.Entry, ttk.Combobox, ttk.Spinbox))

    def _camera_controls_enabled(self) -> bool:
        return bool(self._rmb_active and not self._typing_in_entry())

    def _on_key_press(self, event: tk.Event) -> None:
        if self._typing_in_entry():
            return
        key = (event.keysym or "").lower()
        if key == "home":
            if self._rmb_active:
                self._reset_camera_pose()
            return
        if key:
            self._pressed_keys.add(key)

    def _on_key_release(self, event: tk.Event) -> None:
        self._pressed_keys.discard((event.keysym or "").lower())

    def _on_focus_out(self, event: tk.Event) -> None:
        if getattr(event, "widget", None) is self.video_label:
            self._end_camera_control()
        else:
            self._pressed_keys.clear()

    def _on_left_click_focus(self, event: tk.Event) -> None:
        self.video_label.focus_set()
        state = self.camera.snapshot()
        if state.focus_mode not in (FocusMode.POINT_AF, FocusMode.MANUAL_FOCUS):
            self.status_var.set(self.tr("camera.point_disabled"))
            return
        uv = self._viewport_rects.map_click_to_uv(event.x, event.y)
        if uv is None:
            return
        result = self.camera.set_focus_point_uv(uv[0], uv[1], send_now=True)
        if result:
            self.status_var.set(
                self.tr(
                    "camera.focus_set",
                    mode=self.tr(state.focus_mode.translation_key),
                    x=result[0],
                    y=result[1],
                )
            )

    def _on_right_press(self, event: tk.Event) -> None:
        self.video_label.focus_set()
        self._rmb_active = True
        self._rmb_last = (event.x_root, event.y_root)
        self._rmb_center = (
            self.video_label.winfo_rootx() + self.video_label.winfo_width() // 2,
            self.video_label.winfo_rooty() + self.video_label.winfo_height() // 2,
        )
        self.video_label.configure(cursor="none")

    def _on_right_motion(self, event: tk.Event) -> None:
        if not self._rmb_active:
            return
        dx = event.x_root - self._rmb_last[0]
        dy = event.y_root - self._rmb_last[1]
        if not dx and not dy:
            return
        self.camera.apply_mouse_look(dx, dy, send_now=True)
        if sys.platform == "win32":
            try:
                ctypes.windll.user32.SetCursorPos(*self._rmb_center)
                self._rmb_last = self._rmb_center
                return
            except Exception:
                pass
        self._rmb_last = (event.x_root, event.y_root)

    def _on_right_release(self, _event: tk.Event) -> None:
        self._end_camera_control()

    def _end_camera_control(self) -> None:
        self._rmb_active = False
        self._pressed_keys.clear()
        try:
            self.video_label.configure(cursor="crosshair")
        except tk.TclError:
            pass

    def _wheel_steps(self, event: tk.Event) -> float:
        if getattr(event, "num", None) == 4:
            return 1.0
        if getattr(event, "num", None) == 5:
            return -1.0
        delta = int(getattr(event, "delta", 0) or 0)
        return delta / 120.0 if delta else 0.0

    def _ctrl_pressed(self, event: tk.Event | None = None) -> bool:
        event_state = int(getattr(event, "state", 0) or 0)
        if event_state & 0x0004:
            return True
        if any(key.startswith("control") for key in self._pressed_keys):
            return True
        if sys.platform == "win32":
            try:
                return bool(ctypes.windll.user32.GetAsyncKeyState(0x11) & 0x8000)
            except Exception:
                pass
        return False

    def _on_preview_wheel(self, event: tk.Event) -> str:
        steps = self._wheel_steps(event)
        if steps and self._ctrl_pressed(event):
            self._adjust_sensitivity_from_wheel(steps)
        elif steps and self._rmb_active:
            new_focal = self.camera.apply_mouse_wheel_zoom(steps, True)
            self.zoom_var.set(self.camera.state.zoom_radial)
            self.focal_value_var.set(f"{new_focal:.1f} mm")
        return "break"

    def _on_global_mouse_wheel(self, event: tk.Event) -> str | None:
        if not self._ctrl_pressed(event):
            return None
        steps = self._wheel_steps(event)
        if not steps:
            return None
        self._adjust_sensitivity_from_wheel(steps)
        return "break"

    def _adjust_sensitivity_from_wheel(self, steps: float) -> float:
        value = self.camera.apply_ctrl_wheel_sensitivity(steps)
        self.sensitivity_var.set(value)
        self.sensitivity_value_var.set(f"{value:.2f}x")
        self.status_var.set(self.tr("status.sensitivity", value=value))
        self._schedule_save()
        return value

    def _on_zoom_slider(self, value: str) -> None:
        self.camera.apply_settings(
            CameraSettings(zoom_radial=clamp01(float(value))),
            send_now=True,
        )
        self._schedule_save()

    def _on_aperture_slider(self, value: str) -> None:
        self.camera.set_aperture_slider_pos(float(value), send_now=True)
        self._schedule_save()

    def _on_exposure_slider(self, value: str) -> None:
        self.camera.apply_settings(
            CameraSettings(exposure_radial=clamp01(float(value))),
            send_now=True,
        )
        self._schedule_save()

    def _on_focus_slider(self, value: str) -> None:
        if self.camera.state.focus_mode == FocusMode.MANUAL_FOCUS:
            self.camera.set_focus_radial(float(value), True)
            self._schedule_save()

    def _on_focus_mode_change(self, _event: tk.Event | None = None) -> None:
        selected = self.focus_mode_var.get()
        mode = next(
            (
                value
                for value in FocusMode
                if self.tr(value.translation_key) == selected
            ),
            FocusMode.POINT_AF,
        )
        self.camera.set_focus_mode(mode, send_now=True)
        self.config.camera.default_focus_mode = mode.value
        self._refresh_focus_widgets()
        self._schedule_save()

    def _refresh_focus_widgets(self) -> None:
        manual = self.camera.state.focus_mode == FocusMode.MANUAL_FOCUS
        self.focus_scale.configure(state="normal" if manual else "disabled")
        self.focus_value_var.set(
            f"{self.camera.state.focus_radial * 100:.0f}%"
            if manual
            else self.tr("camera.af_auto")
        )

    def _on_sensitivity_slider(self, value: str) -> None:
        self.camera.set_sensitivity(float(value))
        self._schedule_save()

    def _reset_camera_pose(self) -> None:
        self.camera.reset_camera_pose(send_now=True)
        self.pose_var.set(self._format_pose())
        self.status_var.set(self.tr("camera.reset_done"))

    def _on_camera_profile_change(self, _event: tk.Event | None = None) -> None:
        display = self.camera_profile_var.get()
        profile = next(
            (value for value in ClientCameraType if value.display_name == display),
            ClientCameraType.VRCLENS,
        )
        self.camera.set_camera_type(profile, send_now=True)
        self.config.camera.profile = profile.value
        self.status_var.set(self.tr("camera.profile_switched", profile=display))
        self._schedule_save()

    def _on_vl2_resolution_change(self, _event: tk.Event | None = None) -> None:
        display = self.vl2_resolution_var.get()
        resolution = next(
            (value for value in VL2Resolution if value.display_name == display),
            VL2Resolution.FHD_1080P,
        )
        self.camera.set_vl2_resolution(resolution, True)
        self.config.camera.vl2_resolution = resolution.value
        self._schedule_save()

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

    def _on_photo_tagged(self, path: Path, _metadata: PhotoCaptureMetadata) -> None:
        if not self.closing:
            self._service_queue.put(("photo_tagged", path.name))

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
                for value in ("auto", "en", "zh-TW", "zh-CN", "ja")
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
        if hasattr(self, "timeline_canvas"):
            self.timeline_canvas.configure(
                bg=self.palette.bg_dock,
                highlightbackground=self.palette.border,
            )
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
            text=self.tr("app.version", version="2.0.0"),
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
                for value in ("auto", "en", "zh-TW", "zh-CN", "ja")
            ]
        )
        self.theme_var.set(self.tr(f"theme.{self.config.app.theme}"))
        self.theme_combo.configure(
            values=[self.tr(f"theme.{value}") for value in ("auto", "dark", "light")]
        )
        self.focus_mode_var.set(
            self.tr(self.camera.state.focus_mode.translation_key)
        )
        self.focus_mode_combo.configure(
            values=[self.tr(value.translation_key) for value in FocusMode]
        )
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
        self.ai_model_combo.configure(values=self._model_choices())
        self.ai_model_var.set(self._model_display(self.config.ai.selected_model))
        self.ai_threshold_label.set(
            self.tr("ai.threshold", score=self.ai_threshold_var.get())
        )
        self.ai_timeline_meta_var.set(self.tr("ai.not_started"))
        self._refresh_ai_button_text()
        self._draw_timeline()

    def _ai_is_busy(self) -> bool:
        return bool(
            self._pending_ai_request
            or (
                self._ai_scan_thread is not None
                and self._ai_scan_thread.is_alive()
            )
        )

    def _on_ai_enabled_changed(self) -> None:
        enabled = bool(self.ai_enabled_var.get())
        if enabled == self.config.ai.enabled:
            return
        if not enabled and self._ai_is_busy():
            self.ai_enabled_var.set(True)
            self.status_var.set(self.tr("ai.disable_while_running"))
            return

        if enabled:
            self.config.ai.enabled = True
            self.ai_frame.grid()
            if not self._timeline_is_managed():
                self.preview_row.add(self.timeline_panel, weight=2)
                self._timeline_width_ready = False
                self.root.after_idle(self._restore_timeline_width)
            self.ai_button.configure(
                state="normal" if self._spout_ready else "disabled"
            )
            self.status_var.set(self.tr("ai.enabled_status"))
        else:
            timeline_width = self._current_timeline_width()
            if timeline_width is not None:
                self.config.ai.timeline_width = timeline_width
            self.config.ai.enabled = False
            self._timeline_width_ready = False
            if self._timeline_is_managed():
                self.preview_row.forget(self.timeline_panel)
            self.ai_frame.grid_remove()
            self.ai_button.configure(state="disabled")
            self.status_var.set(self.tr("ai.disabled_status"))
        self._schedule_save()

    def _on_ai_settings_changed(self) -> None:
        self._refresh_ai_button_text()
        self._schedule_save()

    def _on_timeline_settings(self) -> None:
        self.ai_threshold_label.set(
            self.tr("ai.threshold", score=self.ai_threshold_var.get())
        )
        self.ai_timeline_meta_var.set(
            self.tr("ai.record_enabled")
            if self.ai_record_var.get()
            else self.tr("ai.record_disabled")
        )
        self._schedule_save()

    def _on_ai_model_changed(self, _event: tk.Event | None = None) -> None:
        key = self._model_key(self.ai_model_var.get())
        self.config.ai.selected_model = key
        self.aesthetic_engine.selected_model_key = key
        self._schedule_save()

    def _rescan_models(self) -> None:
        self.ai_model_combo.configure(values=self._model_choices())
        key = self._model_key(self.ai_model_var.get())
        if key not in self._model_choices():
            key = AI_BUILTIN_MODEL_KEY
            self.config.ai.selected_model = key
            self.ai_model_var.set(self._model_display(key))
        self._schedule_save()

    def _refresh_ai_button_text(self) -> None:
        seconds = max(1, int(self.ai_duration_var.get()))
        self.ai_button_text_var.set(self.tr("ai.start", seconds=seconds))

    def _start_ai_framing(self) -> None:
        if not self.config.ai.enabled:
            return
        if not self._spout_ready:
            self.status_var.set(self.tr("status.service_loading", service="Spout2"))
            return
        if self._ai_scan_thread and self._ai_scan_thread.is_alive():
            self.status_var.set(self.tr("ai.in_progress"))
            return
        selected = self._model_key(self.ai_model_var.get())
        self.config.ai.selected_model = selected
        needs_model = (
            selected != AI_BUILTIN_MODEL_KEY
            and self.aesthetic_engine.loaded_model_path is None
        )
        if needs_model:
            self._pending_ai_request = True
            self.ai_button.configure(state="disabled")
            self.ai_button_text_var.set(self.tr("ai.loading_model"))

            def load_model() -> bool:
                return self.aesthetic_engine.select_model(selected)

            self.tasks.submit("ai_model", load_model)
            return
        self._run_ai_scan()

    def _finish_model_load(self, result: TaskResult) -> None:
        self.ai_ready_ms = (time.perf_counter() - self.started_at) * 1000.0
        self.ai_button.configure(state="normal")
        self._refresh_ai_button_text()
        if result.error:
            self.status_var.set(
                self.tr("status.service_error", service="AI", error=result.error)
            )
        elif result.value:
            self.status_var.set(
                self.tr(
                    "ai.model_ready",
                    model=self.aesthetic_engine.model_display_name,
                )
            )
        else:
            self.status_var.set(self.tr("ai.fallback"))
        if self._pending_ai_request:
            self._pending_ai_request = False
            if self.config.ai.enabled:
                self._run_ai_scan()

    def _run_ai_scan(self) -> None:
        if not self.config.ai.enabled:
            return
        receiver = self._spout_receiver
        if receiver is None:
            self.status_var.set(self.tr("status.service_loading", service="Spout2"))
            return
        duration = max(1, min(60, int(self.ai_duration_var.get())))
        self.ai_button.configure(state="disabled")
        self.ai_button_text_var.set(self.tr("ai.scanning", seconds=duration))
        self.ai_timeline_meta_var.set(self.tr("ai.scanning", seconds=duration))
        self._ai_records.clear()
        self._draw_timeline()
        framer = AIAutoFramingController(
            osc_controller=self.camera,
            spout_receiver=receiver,
            aesthetic_engine=self.aesthetic_engine,
            duration_sec=float(duration),
            orbit_radius_m=self.config.ai.orbit_radius_m,
            translate=self.tr,
        )
        framer.record_each_second = bool(self.ai_record_var.get())
        framer.score_threshold = clamp(self.ai_threshold_var.get(), 1.0, 10.0)

        def progress(
            current: int,
            total: int,
            shot: AICandidateShot,
            _best: AICandidateShot,
        ) -> None:
            self._service_queue.put(
                (
                    "ai_progress",
                    {
                        "current": current,
                        "total": total,
                        "elapsed": shot.elapsed_sec,
                        "score": shot.evaluation.total_score,
                        "records": framer.recorded_count,
                        "filtered": framer.filtered_count,
                    },
                )
            )
            self._service_queue.put(("ai_status", framer.status_overlay_text))

        def timeline_record(shot: AICandidateShot) -> None:
            self._service_queue.put(("ai_record", shot))

        def run() -> None:
            try:
                best = framer.execute_auto_framing_capture(
                    on_progress=progress,
                    on_timeline_record=timeline_record,
                )
                self._service_queue.put(("ai_done", (best, framer, None)))
            except Exception as exc:
                self._service_queue.put(("ai_done", (None, framer, exc)))

        self._ai_scan_thread = threading.Thread(
            target=run, name="vrcpsc-ai-scan", daemon=True
        )
        self._ai_scan_thread.start()

    def _append_timeline_record(self, shot: AICandidateShot) -> None:
        self._ai_records.append(shot)
        limit = max(20, int(self.config.ai.timeline_max_entries))
        if len(self._ai_records) > limit:
            self._ai_records = self._ai_records[-limit:]
        self.ai_timeline_meta_var.set(
            self.tr(
                "ai.records_summary",
                records=len(self._ai_records),
                elapsed=shot.elapsed_sec,
                score=shot.evaluation.total_score,
            )
        )
        self._draw_timeline()

    def _finish_ai_scan(
        self,
        best: AICandidateShot | None,
        framer: AIAutoFramingController,
        error: BaseException | None = None,
    ) -> None:
        self.ai_button.configure(state="normal")
        self._refresh_ai_button_text()
        self.zoom_var.set(self.camera.state.zoom_radial)
        self.aperture_var.set(self.camera.current_aperture_slider_pos)
        if best is None:
            self.ai_timeline_meta_var.set(self.tr("ai.scan_unfinished"))
            self.status_var.set(
                self.tr("status.ai_failed", error=error or self.tr("ai.scan_unfinished"))
            )
        else:
            self.ai_timeline_meta_var.set(
                self.tr(
                    "ai.complete",
                    records=framer.recorded_count,
                    filtered=framer.filtered_count,
                    best=best.evaluation.total_score,
                )
            )
            self.status_var.set(framer.status_overlay_text)
        self._schedule_save()

    def _clear_timeline(self) -> None:
        self._ai_records.clear()
        self.ai_timeline_meta_var.set(self.tr("ai.cleared"))
        self._draw_timeline()

    def _draw_timeline(self) -> None:
        canvas = getattr(self, "timeline_canvas", None)
        if canvas is None:
            return
        canvas.delete("all")
        width = max(240, canvas.winfo_width())
        if not self._ai_records:
            canvas.create_text(
                width // 2,
                70,
                text=self.tr("ai.empty"),
                fill=self.palette.fg_secondary,
                font=self._timeline_font,
                justify="center",
            )
            canvas.configure(scrollregion=(0, 0, width, 150))
            return
        y = 6
        for shot in reversed(self._ai_records):
            canvas.create_text(
                8,
                y,
                anchor="nw",
                text=f"{shot.elapsed_sec:.1f}s",
                fill=self.palette.fg_secondary,
                font=self._timeline_font,
            )
            canvas.create_text(
                width - 8,
                y,
                anchor="ne",
                text=f"{shot.evaluation.total_score:.2f}",
                fill=self.palette.accent_light,
                font=self._timeline_score,
            )
            detail = (
                f"{shot.focal_mm:.1f}mm  f/{shot.aperture_f:.2f}\n"
                f"({shot.pos_x:+.2f}, {shot.pos_y:+.2f}, {shot.pos_z:+.2f}) m\n"
                f"({shot.pitch_deg:+.1f}°, {shot.yaw_deg:+.1f}°, {shot.roll_deg:+.1f}°)"
            )
            canvas.create_text(
                60,
                y + 1,
                anchor="nw",
                text=detail,
                fill=self.palette.fg_primary,
                font=self._timeline_font,
            )
            y += 72
            canvas.create_line(
                8, y - 5, width - 8, y - 5, fill=self.palette.border
            )
        canvas.configure(scrollregion=(0, 0, width, max(150, y)))

    def _schedule_save(self) -> None:
        if self.closing:
            return
        if self._save_after_id:
            try:
                self.root.after_cancel(self._save_after_id)
            except Exception:
                pass
        self._save_after_id = self.root.after(300, self._flush_save)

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
        self.config.camera.default_focus_mode = self.camera.state.focus_mode.value
        self.config.camera.vl2_resolution = self.camera.state.vl2_resolution.value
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
        self.config.input.sensitivity = self.camera.current_sensitivity
        self.config.input.move_speed_mps = self.camera.hotkey_config.move_speed_mps
        self.config.input.sprint_multiplier = self.camera.hotkey_config.sprint_multiplier
        self.config.input.roll_speed_dps = self.camera.hotkey_config.roll_speed_dps
        self.config.input.wheel_zoom_step_radial = self.camera.hotkey_config.wheel_zoom_step_radial
        self.config.input.mouse_sensitivity = self.camera.hotkey_config.mouse_sensitivity
        self.config.paths.photo_dir = self.photo_dir_var.get().strip()
        self.config.ai.scan_duration_sec = float(max(1, min(60, self.ai_duration_var.get())))
        self.config.ai.selected_model = self._model_key(self.ai_model_var.get())
        self.config.ai.record_timeline = bool(self.ai_record_var.get())
        self.config.ai.score_threshold = clamp(self.ai_threshold_var.get(), 1.0, 10.0)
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
            if self._timeline_width_ready and self.config.ai.enabled:
                timeline_width = self._current_timeline_width()
                if timeline_width is not None:
                    self.config.ai.timeline_width = timeline_width
        try:
            self.config_store.save(self.config)
        except OSError as exc:
            self.status_var.set(self.tr("config.readonly", error=exc))

    def _on_close(self) -> None:
        if self.closing:
            return
        self._flush_save()
        self.closing = True
        self._worker_running = False
        self._preview_stop.set()
        self.tasks.cancel_all(0.5)
        self.world_tracker.stop()
        self.photo_watcher.stop()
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
