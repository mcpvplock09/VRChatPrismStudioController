from __future__ import annotations

import time
import tkinter as tk
from pathlib import Path
from tkinter import ttk

from core.camera.adapters.virtual_lens2 import VL2Resolution
from core.camera.types import ClientCameraType

HIGHRES_CAPTURE_SETTLE_MS = 750
HIGHRES_CAPTURE_TIMEOUT_MS = 15_000


class VrchatDockMixin:
    def _init_highres_capture_state(self) -> None:
        self._highres_capture_active = False
        self._highres_capture_phase = "idle"
        self._highres_capture_target: VL2Resolution | None = None
        self._highres_capture_after_id: str | None = None
        self._highres_capture_photo_after: float | None = None
        self._highres_capture_button_visible = False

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

        self.highres_capture_button = ttk.Menubutton(
            actions,
            text=self.tr("vrchat.highres_capture"),
        )
        self._text_widgets.append(
            (self.highres_capture_button, "vrchat.highres_capture")
        )
        self.highres_capture_menu = tk.Menu(
            self.highres_capture_button,
            tearoff=False,
        )
        self.highres_capture_menu.add_command(
            label=self.tr("vrchat.highres_capture_4k"),
            command=lambda: self._start_highres_capture(
                VL2Resolution.UHD_4K_2160P
            ),
        )
        self.highres_capture_menu.add_command(
            label=self.tr("vrchat.highres_capture_8k"),
            command=lambda: self._start_highres_capture(
                VL2Resolution.UHD_8K_4320P
            ),
        )
        self.highres_capture_button.configure(menu=self.highres_capture_menu)
        self._refresh_highres_capture_control()
        return frame

    def _highres_capture_supported(self) -> bool:
        return (
            getattr(self.camera, "camera_type", None)
            == ClientCameraType.VIRTUALLENS2
        )

    def _refresh_highres_capture_menu_labels(self) -> None:
        menu = getattr(self, "highres_capture_menu", None)
        if menu is None:
            return
        selected = self.config.camera.highres_capture_resolution
        labels = (
            (
                "4k",
                self.tr("vrchat.highres_capture_4k"),
            ),
            (
                "8k",
                self.tr("vrchat.highres_capture_8k"),
            ),
        )
        for index, (value, label) in enumerate(labels):
            if value == selected:
                label = f"✓ {label}"
            try:
                menu.entryconfigure(index, label=label)
            except tk.TclError:
                return

    def _refresh_highres_capture_control(self) -> None:
        button = getattr(self, "highres_capture_button", None)
        if button is None:
            return
        self._refresh_highres_capture_menu_labels()
        supported = self._highres_capture_supported()
        if supported and not self._highres_capture_button_visible:
            button.pack(
                side=tk.LEFT,
                fill=tk.X,
                expand=True,
                padx=2,
                before=self.tag_latest_photo_button,
            )
            self._highres_capture_button_visible = True
        elif not supported and self._highres_capture_button_visible:
            button.pack_forget()
            self._highres_capture_button_visible = False

    def _set_highres_capture_busy(self, busy: bool) -> None:
        state = ("disabled",) if busy else ("!disabled",)
        self.normal_capture_button.configure(state=state)
        self.highres_capture_button.configure(state=state)

    def _start_highres_capture(self, resolution: VL2Resolution) -> None:
        try:
            target = (
                resolution
                if isinstance(resolution, VL2Resolution)
                else VL2Resolution(resolution)
            )
        except ValueError:
            return
        if (
            target
            not in (
                VL2Resolution.UHD_4K_2160P,
                VL2Resolution.UHD_8K_4320P,
            )
            or self._highres_capture_active
            or not self._highres_capture_supported()
        ):
            return

        self._highres_capture_active = True
        self._highres_capture_phase = "switching"
        self._highres_capture_target = target
        self._set_highres_capture_busy(True)
        self.status_var.set(
            self.tr(
                "vrchat.highres_switching",
                resolution=target.value.upper(),
            )
        )
        try:
            applied = self.camera.set_vl2_resolution(target, send_now=True)
        except Exception as exc:
            self._finish_highres_capture("error", announce=False)
            self.status_var.set(
                self.tr(
                    "vrchat.highres_apply_failed",
                    resolution=target.value.upper(),
                    error=exc,
                )
            )
            return

        applied_value = getattr(applied, "value", applied)
        if applied_value != target.value:
            self._finish_highres_capture("error", announce=False)
            self.status_var.set(
                self.tr(
                    "vrchat.highres_apply_failed",
                    resolution=target.value.upper(),
                    error=applied_value,
                )
            )
            return

        self.config.camera.highres_capture_resolution = target.value
        self._refresh_highres_capture_control()
        self._schedule_save()
        if hasattr(self, "adapter_settings_builder"):
            self.adapter_settings_builder.sync_from_controller()
        self._highres_capture_after_id = self.root.after(
            HIGHRES_CAPTURE_SETTLE_MS,
            self._send_highres_capture,
        )

    def _send_highres_capture(self) -> None:
        self._highres_capture_after_id = None
        if (
            not self._highres_capture_active
            or self._highres_capture_phase != "switching"
        ):
            return
        if not self._highres_capture_supported():
            self._finish_highres_capture("cancelled")
            return

        self._highres_capture_photo_after = time.time()
        self._highres_capture_phase = "waiting"
        try:
            self.camera.trigger_vrchat_capture()
        except Exception as exc:
            self._finish_highres_capture("error", announce=False)
            self.status_var.set(
                self.tr("vrchat.highres_capture_failed", error=exc)
            )
            return

        target = self._highres_capture_target
        resolution = target.value.upper() if target is not None else "HD"
        self.status_var.set(
            self.tr(
                "vrchat.highres_waiting",
                resolution=resolution,
            )
        )
        self._highres_capture_after_id = self.root.after(
            HIGHRES_CAPTURE_TIMEOUT_MS,
            self._highres_capture_timeout,
        )

    def _highres_capture_timeout(self) -> None:
        self._finish_highres_capture("timeout")

    def _on_highres_photo_ready(self, path: Path) -> bool:
        if (
            not self._highres_capture_active
            or self._highres_capture_phase != "waiting"
        ):
            return False
        if self._highres_capture_photo_after is not None:
            try:
                if path.stat().st_mtime < self._highres_capture_photo_after - 1.0:
                    return False
            except OSError:
                pass
        return self._finish_highres_capture("completed")

    def _cancel_highres_capture(
        self,
        *,
        announce: bool = True,
    ) -> bool:
        return self._finish_highres_capture("cancelled", announce=announce)

    def _finish_highres_capture(
        self,
        outcome: str,
        *,
        announce: bool = True,
    ) -> bool:
        if not self._highres_capture_active:
            return False
        target = self._highres_capture_target
        if self._highres_capture_after_id is not None:
            try:
                self.root.after_cancel(self._highres_capture_after_id)
            except Exception:
                pass
            self._highres_capture_after_id = None

        restore_error: Exception | None = None
        try:
            if self._highres_capture_supported():
                self.camera.set_vl2_resolution(
                    VL2Resolution.FHD_1080P,
                    send_now=True,
                )
        except Exception as exc:
            restore_error = exc

        self._highres_capture_active = False
        self._highres_capture_phase = "idle"
        self._highres_capture_photo_after = None
        self._set_highres_capture_busy(False)
        if hasattr(self, "adapter_settings_builder"):
            self.adapter_settings_builder.sync_from_controller()
        self._refresh_highres_capture_control()
        self._schedule_save()

        if announce:
            resolution = target.value.upper() if target is not None else "HD"
            if restore_error is not None:
                self.status_var.set(
                    self.tr(
                        "vrchat.highres_restore_failed",
                        error=restore_error,
                    )
                )
            elif outcome == "timeout":
                self.status_var.set(
                    self.tr(
                        "vrchat.highres_timeout",
                        resolution=resolution,
                    )
                )
            elif outcome == "cancelled":
                self.status_var.set(self.tr("vrchat.highres_cancelled"))
            else:
                self.status_var.set(
                    self.tr(
                        "vrchat.highres_completed",
                        resolution=resolution,
                    )
                )
        return True
