from __future__ import annotations

import dataclasses
import logging
import queue
import threading
import time
from typing import Any, Optional, Protocol, Tuple

from PIL import Image

from core.camera.types import ClientCameraType
from core.capture.types import CapturedFrame, NormalizedCrop
from core.constants import PREVIEW_RENDER_FPS_CAP
from core.preview.renderer import (
    render_camera_overlays,
    render_integral_dual_preview,
)
from core.preview.types import (
    LAST_VIEWPORT_RECTS,
    OverlaySettings,
    ViewportSubRects,
)
from core.spout2.receiver import Spout2FrameReceiver

logger = logging.getLogger(__name__)


class PreviewWorkerHost(Protocol):
    """Explicit contract between the Tk thread and the preview worker."""

    camera: Any
    world_tracker: Any
    palette: Any
    frame_queue: "queue.Queue[Tuple[int, Image.Image, ViewportSubRects]]"
    service_queue: "queue.Queue[Tuple[str, Any]]"
    stop_event: threading.Event

    # Integral capture state published by the UI thread.
    _integral_capture_enabled: bool
    _integral_pip_visible: bool
    _integral_window_process: str
    _integral_crop: NormalizedCrop
    _integral_main_is_viewfinder: bool
    translator_language: str

    def tr(self, key: str, **params: Any) -> str: ...

    def overlay_snapshot(self) -> OverlaySettings: ...

    def preview_render_size(self) -> Tuple[int, int]: ...

    def take_pending_spout_sender(self) -> Optional[str]: ...

    def take_pending_integral_restart(self) -> bool: ...

    def take_pending_integral_crop(self) -> Optional[NormalizedCrop]: ...

    def set_integral_window_source(self, source: Optional[object]) -> None: ...


class PreviewWorker:
    """Receives Spout frames, composes overlays, and feeds the UI frame queue."""

    def __init__(
        self,
        host: PreviewWorkerHost,
        initial_spout_sender: str,
    ) -> None:
        self.host = host
        self.initial_spout_sender = initial_spout_sender
        self.window_source: Optional[object] = None

    def run(self) -> None:
        host = self.host
        receiver: Optional[Spout2FrameReceiver] = None
        window_source: Optional[object] = None
        try:
            receiver = Spout2FrameReceiver(
                sender_name=self.initial_spout_sender,
                width=640,
                height=360,
            )
            host.service_queue.put(("spout_ready", None))
            sequence = 0
            last_integral_status = 0.0
            while not host.stop_event.is_set():
                started = time.perf_counter()
                requested = host.take_pending_spout_sender()
                if requested is not None:
                    receiver.set_sender_name(requested)

                state = host.camera.snapshot()
                focal = host.camera.current_focal_length_mm
                aperture = host.camera.current_aperture_f
                exposure = host.camera.current_exposure_ev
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
                result_live = bool(receiver.is_receiving_live)
                result_frame = raw if result_live else None
                integral_mode = (
                    host.camera.camera_type == ClientCameraType.INTEGRAL
                    and host._integral_capture_enabled
                )
                if integral_mode:
                    if window_source is None or host.take_pending_integral_restart():
                        if window_source is not None:
                            close_source = getattr(window_source, "close", None)
                            if callable(close_source):
                                close_source()
                        from core.capture.window import VRChatWindowFrameSource

                        window_source = VRChatWindowFrameSource(
                            process_name=host._integral_window_process,
                            crop=host._integral_crop,
                            fps=30,
                        )
                        window_source.ensure_started()
                        self.window_source = window_source
                        host.set_integral_window_source(window_source)
                    pending_crop = host.take_pending_integral_crop()
                    if pending_crop is not None:
                        window_source.set_crop(pending_crop)
                    viewfinder_capture: Optional[CapturedFrame] = (
                        window_source.latest_crop()
                    )
                    viewfinder_frame = (
                        viewfinder_capture.rgb
                        if viewfinder_capture is not None
                        else None
                    )
                else:
                    if window_source is not None:
                        close_source = getattr(window_source, "close", None)
                        if callable(close_source):
                            close_source()
                        window_source = None
                        self.window_source = None
                        host.set_integral_window_source(None)
                    viewfinder_frame = None

                world = host.world_tracker.current()
                settings = dataclasses.replace(host.overlay_snapshot())
                spout_status = (
                    host.tr("preview.live", sender=receiver.connected_sender)
                    if receiver.is_receiving_live
                    else host.tr("preview.preview")
                )
                width, height = host.preview_render_size()
                viewfinder_status = ""
                result_status = ""
                if integral_mode:
                    viewfinder_status = (
                        host.tr("preview.integral.status_live")
                        if viewfinder_frame is not None
                        else host.tr("preview.integral.status_offline")
                    )
                    result_status = (
                        host.tr(
                            "preview.integral.status_result_live",
                            sender=receiver.connected_sender,
                        )
                        if result_live
                        else host.tr("preview.integral.status_offline")
                    )

                composed: Optional[Any] = None
                # Always compose each paced iteration. Spout's isUpdated()
                # cannot be used after receiveImage() (the receive already
                # consumed the update counter), and skipping composition
                # froze live previews. The 30fps pace bounds CPU cost.
                if integral_mode:
                    main_frame = (
                        viewfinder_frame
                        if host._integral_main_is_viewfinder
                        else result_frame
                    )
                    secondary_frame = (
                        result_frame
                        if host._integral_main_is_viewfinder
                        else viewfinder_frame
                    )
                    composed = render_integral_dual_preview(
                        main_frame,
                        secondary_frame,
                        settings,
                        main_is_viewfinder=(
                            host._integral_main_is_viewfinder
                        ),
                        pip_visible=host._integral_pip_visible,
                        viewfinder_status=viewfinder_status,
                        result_status=result_status,
                        focal_mm=focal,
                        aperture_f=aperture,
                        exposure_ev=exposure,
                        focus_mode_str=host.tr(
                            state.focus_mode.translation_key
                        ),
                        focus_point_xy=(state.focus_x, state.focus_y),
                        focus_box_active=state.focus_box_active,
                        world_name=world.world_name
                        or host.tr("vrchat.unknown_world"),
                        world_id=world.world_id,
                        camera_pose=pose,
                        target_width=width,
                        target_height=height,
                        palette=host.palette,
                        language=host.translator_language,
                        translate=host.tr,
                        focus_mode=state.focus_mode,
                    )
                else:
                    composed = render_camera_overlays(
                        raw,
                        settings,
                        focal_mm=focal,
                        aperture_f=aperture,
                        exposure_ev=exposure,
                        focus_mode_str=host.tr(
                            state.focus_mode.translation_key
                        ),
                        focus_point_xy=(state.focus_x, state.focus_y),
                        focus_box_active=state.focus_box_active,
                        world_name=world.world_name
                        or host.tr("vrchat.unknown_world"),
                        world_id=world.world_id,
                        camera_pose=pose,
                        spout_status=spout_status,
                        target_width=width,
                        target_height=height,
                        palette=host.palette,
                        language=host.translator_language,
                        translate=host.tr,
                        focus_mode=state.focus_mode,
                    )
                rects = self._snapshot_viewport_rects()
                sequence += 1
                item = (sequence, Image.fromarray(composed), rects)
                try:
                    host.frame_queue.put_nowait(item)
                except queue.Full:
                    try:
                        host.frame_queue.get_nowait()
                    except queue.Empty:
                        pass
                    host.frame_queue.put_nowait(item)

                if integral_mode and window_source is not None:
                    now = time.perf_counter()
                    if now - last_integral_status >= 0.5:
                        last_integral_status = now
                        current_window = window_source.window
                        host.service_queue.put(
                            (
                                "integral_status",
                                {
                                    "viewfinder_live": viewfinder_frame
                                    is not None,
                                    "result_live": result_live,
                                    "window": (
                                        current_window.display_name
                                        if current_window is not None
                                        else ""
                                    ),
                                    "error": window_source.last_error,
                                },
                            )
                        )
                self._pace(started, rendered=composed is not None)
        except Exception as exc:
            host.service_queue.put(("spout_error", str(exc)))
        finally:
            if window_source is not None:
                close_source = getattr(window_source, "close", None)
                if callable(close_source):
                    close_source()
            self.window_source = None
            host.set_integral_window_source(None)
            if receiver:
                receiver.close()

    @staticmethod
    def _snapshot_viewport_rects() -> ViewportSubRects:
        rects = ViewportSubRects()
        rects.rect_0 = LAST_VIEWPORT_RECTS.rect_0
        rects.rect_90 = LAST_VIEWPORT_RECTS.rect_90
        rects.dual_mode = LAST_VIEWPORT_RECTS.dual_mode
        rects.main_rect = LAST_VIEWPORT_RECTS.main_rect
        rects.pip_rect = LAST_VIEWPORT_RECTS.pip_rect
        rects.integral_mode = LAST_VIEWPORT_RECTS.integral_mode
        rects.main_is_viewfinder = LAST_VIEWPORT_RECTS.main_is_viewfinder
        rects.pip_visible = LAST_VIEWPORT_RECTS.pip_visible
        rects.main_valid = LAST_VIEWPORT_RECTS.main_valid
        return rects

    @staticmethod
    def _pace(started: float, *, rendered: bool) -> None:
        now = time.perf_counter()
        if rendered:
            remaining = max(0.0, 1.0 / PREVIEW_RENDER_FPS_CAP - (now - started))
            time.sleep(max(0.002, min(remaining, 0.030)))
        else:
            time.sleep(0.010)
