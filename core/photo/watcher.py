from __future__ import annotations

import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Callable

from PIL import Image

from core.camera.controller import CameraController
from core.photo.exif_writer import PhotoMetadataWriter
from core.photo.metadata import PhotoCaptureMetadata
from core.world.tracker import VRChatLogWorldTracker


class VRChatPhotoWatcher:
    def __init__(
        self,
        photo_dir: str | Path | None = None,
        *,
        camera_controller: CameraController | None = None,
        world_tracker: VRChatLogWorldTracker | None = None,
        photographer: str = "",
        copyright_text: str = "",
        keywords: list[str] | None = None,
        poll_interval_sec: float = 1.0,
        on_photo_tagged: Callable[[Path, PhotoCaptureMetadata], None] | None = None,
        on_photo_created: Callable[[Path], None] | None = None,
        capture_context_provider: (
            Callable[[Path], object | None] | None
        ) = None,
    ) -> None:
        self.photo_dir = (
            Path(photo_dir)
            if photo_dir is not None
            else Path.home() / "Pictures" / "VRChat"
        )
        self.camera_controller = camera_controller
        self.world_tracker = world_tracker
        self.photographer = photographer
        self.copyright_text = copyright_text
        self.keywords = list(keywords or [])
        self.poll_interval_sec = max(0.25, float(poll_interval_sec))
        self.on_photo_tagged = on_photo_tagged
        self.on_photo_created = on_photo_created
        self.capture_context_provider = capture_context_provider
        self._known_files: set[Path] = set()
        self._retry_counts: dict[Path, int] = {}
        self._capture_contexts: dict[Path, object | None] = {}
        self._created_notifications: set[Path] = set()
        self._running = False
        self._thread: threading.Thread | None = None
        self._stop_event = threading.Event()
        self._state_lock = threading.RLock()

    def set_metadata_preferences(
        self,
        *,
        photographer: str,
        copyright_text: str,
        keywords: list[str],
    ) -> None:
        self.photographer = photographer.strip()
        self.copyright_text = copyright_text.strip()
        self.keywords = list(keywords)

    def _list_photo_files(self) -> set[Path]:
        if not self.photo_dir.exists():
            return set()
        files: set[Path] = set()
        try:
            # VRChat creates dated subfolders. A new file in an existing month
            # directory does not change the root directory mtime, so caching by
            # the root mtime can hide every later photo for that month.
            suffixes = {".png", ".jpg", ".jpeg"}
            for path in self.photo_dir.rglob("*"):
                if path.suffix.lower() in suffixes and path.is_file():
                    files.add(path)
        except OSError:
            return set()
        return files

    def initialize_baseline(self) -> None:
        files = self._list_photo_files()
        with self._state_lock:
            self._known_files = files
            self._retry_counts.clear()
            self._capture_contexts.clear()
            self._created_notifications.clear()

    @staticmethod
    def _capture_datetime(path: Path) -> datetime:
        stat = path.stat()
        timestamp = stat.st_ctime if stat.st_ctime > 0 else stat.st_mtime
        if timestamp > time.time() + 86400:
            timestamp = stat.st_mtime
        return datetime.fromtimestamp(timestamp).astimezone()

    def build_current_metadata(
        self,
        file_path: Path | None = None,
        *,
        image_size: tuple[int, int] = (0, 0),
        capture_context: object | None = None,
    ) -> PhotoCaptureMetadata:
        world = self.world_tracker.current() if self.world_tracker else None
        if self.camera_controller:
            state = self.camera_controller.snapshot()
            camera_type = self.camera_controller.camera_type
            controller = self.camera_controller
            focal = controller.current_focal_length_mm
            aperture = controller.current_aperture_f
            exposure = controller.current_exposure_ev
            profile = camera_type.value
            model = camera_type.display_name
            position = (state.pos_x, state.pos_y, state.pos_z)
            rotation = (state.pitch_deg, state.yaw_deg, state.roll_deg)
            zoom = state.zoom_radial
            ap_radial = state.aperture_radial
            exposure_radial = state.exposure_radial
            focus_radial = state.focus_radial
            focus_mode = state.focus_mode.display_name
        else:
            focal, aperture, exposure = 50.0, 2.8, 0.0
            profile = "vrclens"
            model = "VRCLens"
            position = (0.0, 0.0, 0.0)
            rotation = (0.0, 0.0, 0.0)
            zoom, ap_radial, exposure_radial, focus_radial = 0.38, 0.62, 0.5, 0.0
            focus_mode = "Point AF"

        captured_dt = self._capture_datetime(file_path) if file_path else datetime.now().astimezone()
        metadata = PhotoCaptureMetadata(
            world_id=world.world_id if world else "",
            world_name=world.world_name if world else "",
            instance_id=world.instance_id if world else "",
            focal_length_mm=focal,
            aperture_f=aperture,
            exposure_ev=exposure,
            focus_mode=focus_mode,
            camera_model=model,
            camera_profile_id=profile,
            captured_at=captured_dt.strftime("%Y:%m:%d %H:%M:%S"),
            timezone_offset=captured_dt.strftime("%z"),
            photographer=self.photographer,
            copyright=self.copyright_text,
            keywords=list(self.keywords),
            zoom_radial=zoom,
            aperture_radial=ap_radial,
            exposure_radial=exposure_radial,
            focus_radial=focus_radial,
            camera_position=position,
            camera_rotation=rotation,
            image_width=max(0, int(image_size[0])),
            image_height=max(0, int(image_size[1])),
        )
        if capture_context is not None:
            metadata.exposure_ev = float(capture_context.exposure_ev)
            metadata.exposure_radial = float(capture_context.exposure_radial)
        return metadata

    @staticmethod
    def _inspect_complete_image(path: Path) -> tuple[int, int]:
        """Require a complete image before metadata or capture completion."""
        with Image.open(path) as image:
            image.verify()
        with Image.open(path) as image:
            width, height = image.size
        if width <= 0 or height <= 0:
            raise ValueError("photo has no pixels")
        return int(width), int(height)

    def _capture_context(self, path: Path) -> object | None:
        provider = self.capture_context_provider
        if provider is None:
            return None
        try:
            return provider(path)
        except Exception:
            return None

    def _observe_created_file(self, path: Path) -> None:
        """Freeze the plan and notify before decoding or tagging the image."""
        with self._state_lock:
            if path in self._capture_contexts:
                return
        context = self._capture_context(path)
        with self._state_lock:
            self._capture_contexts[path] = context
            if context is None or path in self._created_notifications:
                return
            self._created_notifications.add(path)
        if self.on_photo_created:
            self.on_photo_created(path)

    def tag_latest_photo_manually(self) -> tuple[Path, PhotoCaptureMetadata] | None:
        files = sorted(
            self._list_photo_files(),
            key=lambda path: path.stat().st_mtime,
            reverse=True,
        )
        if not files:
            return None
        path = files[0]
        metadata = self.build_current_metadata(path)
        PhotoMetadataWriter.write_metadata(path, metadata)
        with self._state_lock:
            self._known_files.add(path)
        if self.on_photo_tagged:
            self.on_photo_tagged(path, metadata)
        return path, metadata

    def scan_once(self) -> list[tuple[Path, PhotoCaptureMetadata]]:
        current = self._list_photo_files()
        with self._state_lock:
            new_files = current - self._known_files
        tagged: list[tuple[Path, PhotoCaptureMetadata]] = []
        for path in sorted(new_files, key=lambda item: item.stat().st_mtime):
            self._observe_created_file(path)
            try:
                if path.stat().st_size <= 0:
                    continue
                image_size = self._inspect_complete_image(path)
                with self._state_lock:
                    context = self._capture_contexts.get(path)
                metadata = self.build_current_metadata(
                    path,
                    image_size=image_size,
                    capture_context=context,
                )
                PhotoMetadataWriter.write_metadata(path, metadata)
                with self._state_lock:
                    self._known_files.add(path)
                    self._retry_counts.pop(path, None)
                    self._capture_contexts.pop(path, None)
                    self._created_notifications.discard(path)
                tagged.append((path, metadata))
                if self.on_photo_tagged:
                    self.on_photo_tagged(path, metadata)
            except Exception:
                with self._state_lock:
                    retries = self._retry_counts.get(path, 0) + 1
                    self._retry_counts[path] = retries
                    if retries >= 10:
                        self._known_files.add(path)
                        self._capture_contexts.pop(path, None)
                        self._created_notifications.discard(path)
        return tagged

    def start(self) -> None:
        if self._running:
            return
        self._running = True
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._watch_loop, daemon=True)
        self._thread.start()

    def _watch_loop(self) -> None:
        self.initialize_baseline()
        while not self._stop_event.is_set():
            try:
                self.scan_once()
            except Exception:
                pass
            self._stop_event.wait(self.poll_interval_sec)

    def stop(self) -> None:
        self._running = False
        self._stop_event.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=1.0)
