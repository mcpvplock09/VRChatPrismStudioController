from __future__ import annotations

import tkinter as tk
from pathlib import Path
from tkinter import ttk

from core.camera.adapters.virtual_lens2 import VL2Resolution
from core.camera.highres_capture import (
    CapturePhase,
    CaptureUpdate,
    HighresCaptureRequest,
    HighresCaptureSession,
)
from core.camera.types import ClientCameraType
from ui.highres_capture import BracketExposurePanel, HighresResolutionMenu


class _TkCaptureScheduler:
    def __init__(self, root: tk.Misc) -> None:
        self.root = root

    def after(self, delay_ms: int, callback: object) -> str:
        return self.root.after(delay_ms, callback)

    def after_cancel(self, after_id: str) -> None:
        self.root.after_cancel(after_id)


class VrchatDockMixin:
    def _init_highres_capture_state(self) -> None:
        self._highres_capture_button_visible = False
        self._highres_capture_busy = False
        self.highres_capture_session = HighresCaptureSession(
            self.camera,
            self.calibration,
            _TkCaptureScheduler(self.root),
            on_update=self._on_highres_capture_update,
        )
        self.bracket_exposure_panel = BracketExposurePanel(self)
        self.highres_resolution_menu: HighresResolutionMenu | None = None

    def _build_vrchat_dock(
        self,
        parent: tk.Misc | None = None,
    ) -> ttk.LabelFrame:
        host = parent if parent is not None else self.dock_inner
        frame = self._labelframe(host, "vrchat.dock")
        if parent is None:
            frame.pack(fill=tk.BOTH, expand=True, padx=2, pady=2)
        frame.columnconfigure(1, weight=1)
        self._label(frame, "vrchat.world").grid(
            row=0, column=0, sticky="w", padx=4, pady=2
        )
        ttk.Label(
            frame,
            textvariable=self.world_display_var,
            style="Secondary.TLabel",
        ).grid(row=0, column=1, columnspan=2, sticky="w", padx=2, pady=2)

        self._label(frame, "vrchat.photo_dir").grid(
            row=1, column=0, sticky="w", padx=4, pady=2
        )
        self.photo_dir_var = tk.StringVar(value=self.config.paths.photo_dir)
        ttk.Entry(frame, textvariable=self.photo_dir_var).grid(
            row=1, column=1, sticky="ew", padx=2, pady=2
        )
        self._button(frame, "vrchat.browse", self._choose_photo_dir, width=7).grid(
            row=1, column=2, sticky="e", padx=2, pady=2
        )
        self.photo_dir_var.trace_add("write", lambda *_args: self._schedule_save())

        self._label(frame, "metadata.photographer").grid(
            row=2, column=0, sticky="w", padx=4, pady=2
        )
        self.photographer_var = tk.StringVar(value=self.config.metadata.photographer)
        ttk.Entry(frame, textvariable=self.photographer_var).grid(
            row=2, column=1, columnspan=2, sticky="ew", padx=2, pady=2
        )
        self._label(frame, "metadata.copyright").grid(
            row=3, column=0, sticky="w", padx=4, pady=2
        )
        self.copyright_var = tk.StringVar(value=self.config.metadata.copyright)
        ttk.Entry(frame, textvariable=self.copyright_var).grid(
            row=3, column=1, columnspan=2, sticky="ew", padx=2, pady=2
        )
        self._label(frame, "metadata.keywords").grid(
            row=4, column=0, sticky="w", padx=4, pady=2
        )
        self.keywords_var = tk.StringVar(
            value=", ".join(self.config.metadata.keywords)
        )
        ttk.Entry(frame, textvariable=self.keywords_var).grid(
            row=4, column=1, columnspan=2, sticky="ew", padx=2, pady=2
        )
        for variable in (
            self.photographer_var,
            self.copyright_var,
            self.keywords_var,
        ):
            variable.trace_add("write", lambda *_args: self._on_metadata_change())

        actions = ttk.Frame(frame)
        actions.grid(row=5, column=0, columnspan=3, sticky="ew", padx=2, pady=2)
        self.normal_capture_button = self._button(
            actions,
            "vrchat.capture",
            self.camera.trigger_vrchat_capture,
        )
        self.normal_capture_button.pack(
            side=tk.LEFT,
            fill=tk.X,
            expand=True,
            padx=2,
        )
        self.tag_latest_photo_button = self._button(
            actions,
            "vrchat.tag_latest",
            self._tag_latest_photo,
        )
        self.tag_latest_photo_button.pack(
            side=tk.LEFT,
            fill=tk.X,
            expand=True,
            padx=2,
        )

        features = ttk.LabelFrame(
            frame,
            text=self.tr("vrchat.vl2_features"),
            padding=4,
        )
        features.grid(
            row=6,
            column=0,
            columnspan=3,
            sticky="ew",
            padx=3,
            pady=(5, 2),
        )
        features.columnconfigure(0, weight=1)
        features.columnconfigure(1, weight=1)
        self.vl2_features_frame = features
        self.highres_resolution_menu = HighresResolutionMenu(self, features)
        self.highres_capture_button = self.highres_resolution_menu.button
        self.highres_capture_button.grid(
            row=0,
            column=0,
            sticky="ew",
            padx=(0, 2),
        )
        self.bracket_capture_button = ttk.Button(
            features,
            command=self._open_bracket_exposure_panel,
        )
        self.bracket_capture_button.grid(
            row=0,
            column=1,
            sticky="ew",
            padx=(2, 0),
        )
        self._refresh_highres_capture_control()
        return frame

    def _highres_capture_supported(self) -> bool:
        return getattr(self.camera, "camera_type", None) == ClientCameraType.VIRTUALLENS2

    def _refresh_highres_capture_control(self) -> None:
        features = getattr(self, "vl2_features_frame", None)
        if features is None:
            return
        supported = self._highres_capture_supported()
        if supported and not self._highres_capture_button_visible:
            features.grid()
            self._highres_capture_button_visible = True
        elif not supported and self._highres_capture_button_visible:
            features.grid_remove()
            self._highres_capture_button_visible = False
        features.configure(text=self.tr("vrchat.vl2_features"))
        if self.highres_resolution_menu is not None:
            self.highres_resolution_menu.set_enabled(
                supported and not self._highres_capture_busy
            )
            self.highres_resolution_menu.refresh()
        update = self.highres_capture_session.update
        if (
            self.highres_capture_session.is_active
            and update.request is not None
            and update.request.is_bracket
            and update.total
        ):
            label = self.tr(
                "vrchat.exposure_bracket_progress",
                index=min(update.shot.index if update.shot else 1, update.total),
                total=update.total,
            )
        else:
            label = self.tr("vrchat.exposure_bracket")
        self.bracket_capture_button.configure(text=label)

    def _set_highres_capture_busy(self, busy: bool) -> None:
        self._highres_capture_busy = bool(busy)
        state = ("disabled",) if busy else ("!disabled",)
        normal = getattr(self, "normal_capture_button", None)
        if normal is not None:
            normal.configure(state=state)
        profile = getattr(self, "camera_profile_combo", None)
        if profile is not None:
            profile.configure(state="disabled" if busy else "readonly")
        builder = getattr(self, "adapter_settings_builder", None)
        if builder is not None and hasattr(builder, "set_locked_keys"):
            builder.set_locked_keys({"resolution", "exposure"} if busy else set())
            builder.sync_from_controller()
        self._refresh_highres_capture_control()
        panel = getattr(self, "bracket_exposure_panel", None)
        if panel is not None:
            panel.refresh()

    def _open_bracket_exposure_panel(self) -> None:
        self.bracket_exposure_panel.show()

    def _start_highres_capture_request(
        self,
        request: HighresCaptureRequest,
    ) -> bool:
        if not self._highres_capture_supported():
            return False
        validation_error = self.highres_capture_session.validate_request(request)
        if validation_error is not None:
            self.status_var.set(
                self.tr(
                    "vrchat.highres_start_failed",
                    error=validation_error,
                )
            )
            return False
        self.config.camera.highres_capture_resolution = request.resolution.value
        self._schedule_save()
        started = self.highres_capture_session.start(request)
        if not started:
            self.status_var.set(
                self.tr(
                    "vrchat.highres_start_failed",
                    error=self.tr("vrchat.highres_busy"),
                )
            )
        self.bracket_exposure_panel.refresh()
        return started

    def _start_highres_capture(
        self,
        resolution: VL2Resolution,
    ) -> bool:
        try:
            request = HighresCaptureRequest.single(resolution)
        except ValueError:
            return False
        return self._start_highres_capture_request(request)

    def _start_exposure_bracket(
        self,
        resolution: VL2Resolution,
        offsets_ev: tuple[float, ...],
    ) -> bool:
        try:
            request = HighresCaptureRequest(resolution, offsets_ev)
        except ValueError:
            return False
        return self._start_highres_capture_request(request)

    def _on_highres_capture_update(self, update: CaptureUpdate) -> None:
        self._set_highres_capture_busy(
            update.phase
            in (
                CapturePhase.PREPARING,
                CapturePhase.GUARDING,
                CapturePhase.WAITING,
            )
            and self.highres_capture_session.is_active
        )
        shot = update.shot
        total = update.total
        if update.phase in (CapturePhase.PREPARING, CapturePhase.GUARDING):
            if shot is None:
                return
            self.status_var.set(
                self.tr(
                    "vrchat.highres_preparing_shot",
                    index=shot.index,
                    total=total,
                    resolution=shot.resolution.value.upper(),
                    exposure=f"{shot.exposure_ev:+.2f}",
                )
            )
            return
        if update.phase == CapturePhase.WAITING and shot is not None:
            self.status_var.set(
                self.tr(
                    "vrchat.highres_waiting_shot",
                    index=shot.index,
                    total=total,
                    exposure=f"{shot.exposure_ev:+.2f}",
                )
            )
            return
        if update.phase == CapturePhase.IDLE:
            return
        resolution = (
            update.request.resolution.value.upper()
            if update.request is not None
            else "HD"
        )
        if update.restore_errors:
            message = self.tr(
                "vrchat.highres_restore_failed",
                errors="; ".join(update.restore_errors),
            )
        elif update.phase == CapturePhase.COMPLETED:
            message = self.tr(
                "vrchat.highres_completed_many",
                completed=update.completed_count,
                total=update.total,
                resolution=resolution,
            )
        elif update.phase == CapturePhase.CANCELLED:
            message = self.tr(
                "vrchat.highres_cancelled_many",
                completed=update.completed_count,
                total=update.total,
            )
        elif update.phase == CapturePhase.TIMEOUT:
            message = self.tr(
                "vrchat.highres_timeout_many",
                completed=update.completed_count,
                total=update.total,
                resolution=resolution,
            )
        else:
            message = self.tr(
                "vrchat.highres_failed_many",
                error=update.failure or self.tr("vrchat.highres_unknown_error"),
                completed=update.completed_count,
                total=update.total,
            )
        self.status_var.set(message)

    def _cancel_highres_capture(
        self,
        *,
        announce: bool = True,
    ) -> bool:
        return self.highres_capture_session.cancel(announce=announce)

    def _on_highres_photo_ready(
        self,
        path: Path,
        metadata: object | None = None,
    ) -> bool:
        width = int(getattr(metadata, "image_width", 0) or 0)
        height = int(getattr(metadata, "image_height", 0) or 0)
        return self.highres_capture_session.accept_photo(path, width, height)

    def _on_highres_file_created(self, path: Path) -> bool:
        return self.highres_capture_session.accept_photo_file(path)
