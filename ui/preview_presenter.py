from __future__ import annotations

import queue
import time
from typing import Any

from PIL import ImageTk

from core.constants import (
    ADAPTER_UI_SYNC_INTERVAL_SEC,
    FRAME_DISPLAY_MIN_INTERVAL_MS,
    RUNTIME_LABEL_REFRESH_MIN_INTERVAL_SEC,
)


class PreviewPresenter:
    """Displays preview frames and refreshes runtime labels without churn."""

    def __init__(self, app: Any) -> None:
        self.app = app
        self._last_frame_display = 0.0
        self._last_label_refresh = 0.0
        self._label_cache: dict[str, str] = {}

    def tick(self, now: float) -> None:
        self.consume_frame(now)
        self.refresh_runtime_labels(now)

    def consume_frame(self, now: float) -> None:
        if now - self._last_frame_display < FRAME_DISPLAY_MIN_INTERVAL_MS / 1000.0:
            return
        try:
            item = self.app._frame_queue.get_nowait()
        except queue.Empty:
            return
        sequence, image, rects = item
        if sequence == self.app._displayed_seq:
            return
        self._last_frame_display = now
        self.app._displayed_seq = sequence
        self.app._viewport_rects = rects
        self.app._photo_image = ImageTk.PhotoImage(image)
        self.app.video_label.configure(image=self.app._photo_image)
        self.app.video_label.image = self.app._photo_image  # type: ignore[attr-defined]

    def _set_if_changed(self, key: str, variable: Any, text: str) -> None:
        if self._label_cache.get(key) == text:
            return
        self._label_cache[key] = text
        variable.set(text)

    def format_pose(self) -> str:
        state = self.app.camera.snapshot()
        return self.app.tr(
            "dock.pose",
            x=state.pos_x,
            y=state.pos_y,
            z=state.pos_z,
            pitch=state.pitch_deg,
            yaw=state.yaw_deg,
            roll=state.roll_deg,
        )

    def world_text(self, world: Any) -> str:
        if not world.vrchat_running:
            return self.app.tr("vrchat.not_running")
        if not world.world_id:
            return self.app.tr("vrchat.waiting_log")
        name = world.world_name or self.app.tr("vrchat.unknown_world")
        return f"{name} ({world.world_id})"

    def refresh_runtime_labels(self, now: float) -> None:
        if now - self._last_label_refresh < RUNTIME_LABEL_REFRESH_MIN_INTERVAL_SEC:
            return
        self._last_label_refresh = now
        camera = self.app.camera
        self._set_if_changed(
            "focal",
            self.app.focal_value_var,
            f"{camera.current_focal_length_mm:.1f} mm",
        )
        self._set_if_changed(
            "aperture",
            self.app.aperture_value_var,
            f"f/{camera.current_aperture_f:.2f}",
        )
        self._set_if_changed(
            "sensitivity",
            self.app.sensitivity_value_var,
            f"{camera.current_sensitivity:.2f}x",
        )
        self._set_if_changed("pose", self.app.pose_var, self.format_pose())
        if now - self.app._last_adapter_ui_sync >= ADAPTER_UI_SYNC_INTERVAL_SEC:
            self.app._last_adapter_ui_sync = now
            self.app.adapter_settings_builder.sync_from_controller()
        world = self.app.world_tracker.current()
        if self.app.world_ready_ms is None and world.world_id:
            self.app.world_ready_ms = (
                time.perf_counter() - self.app.started_at
            ) * 1000.0
        self._set_if_changed(
            "world",
            self.app.world_display_var,
            self.world_text(world),
        )
