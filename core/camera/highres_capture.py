from __future__ import annotations

import math
import re
import threading
import time
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Protocol, Sequence

from core.camera.adapters.virtual_lens2 import VL2Resolution
from core.camera.calibration import LensCalibrationConfig
from core.camera.types import ClientCameraType

HIGHRES_CAPTURE_SETTLE_MS = 750
HIGHRES_CAPTURE_TIMEOUT_MS = 15_000
BRACKET_EV_MIN = -3.0
BRACKET_EV_MAX = 3.0
BRACKET_EV_STEP = 1.0 / 3.0
DEFAULT_BRACKET_OFFSETS_EV = (-1.0, 0.0, 1.0)
BRACKET_PRESET_OFFSETS_EV: dict[str, tuple[float, ...]] = {
    "standard": (-1.0, 0.0, 1.0),
    "high_contrast": (-2.0, 0.0, 2.0),
    "fine": (-2.0, -1.0, 0.0, 1.0, 2.0),
}
BRACKET_PRESETS_EV = ("standard", "high_contrast", "fine")
BRACKET_PRESET_CUSTOM = "custom"
BRACKET_PRESET_VALUES = (*BRACKET_PRESETS_EV, BRACKET_PRESET_CUSTOM)
_FILENAME_RESOLUTION = re.compile(r"_(?P<width>\d+)x(?P<height>\d+)(?=\.[^.]+$)")

HIGHRES_IMAGE_SIZES: dict[VL2Resolution, tuple[int, int]] = {
    VL2Resolution.UHD_4K_2160P: (3840, 2160),
    VL2Resolution.UHD_8K_4320P: (7680, 4320),
}


def photo_matches_resolution(
    width: int,
    height: int,
    resolution: VL2Resolution,
) -> bool:
    """Match the pixel count in either camera orientation.

    VRChat keeps the nominal width in the filename, but portrait captures
    arrive with their pixel dimensions swapped (for example 4320 x 7680).
    """
    expected = HIGHRES_IMAGE_SIZES.get(resolution)
    if expected is None:
        return False
    actual = (int(width), int(height))
    return actual == expected or actual == (expected[1], expected[0])


def photo_filename_matches_resolution(
    path: Path,
    resolution: VL2Resolution,
) -> bool:
    """Check the nominal resolution in VRChat's filename without opening it."""
    expected = HIGHRES_IMAGE_SIZES.get(resolution)
    if expected is None:
        return False
    match = _FILENAME_RESOLUTION.search(path.name)
    if match is None:
        # Older/custom VRChat capture names may omit the dimensions. The
        # freshness check and single outstanding shutter still apply.
        return True
    actual = (int(match.group("width")), int(match.group("height")))
    return actual == expected or actual == (expected[1], expected[0])


def capture_offsets_in_order(
    offsets: Sequence[float],
) -> tuple[float, ...]:
    """Shoot the unchanged baseline first, then the remaining offsets."""
    normalized = tuple(sorted(offsets))
    if len(normalized) > 1 and 0.0 in normalized:
        return (0.0, *(value for value in normalized if value != 0.0))
    return normalized


def bracket_ev_options() -> tuple[float, ...]:
    """Return canonical third-stop offsets from -3 through +3 EV."""
    count = int(round((BRACKET_EV_MAX - BRACKET_EV_MIN) / BRACKET_EV_STEP))
    return tuple(
        round(BRACKET_EV_MIN + index * BRACKET_EV_STEP, 6)
        for index in range(count + 1)
    )


def canonical_bracket_offset(value: object) -> float | None:
    """Convert a stored/UI value to the nearest supported third-stop value."""
    try:
        numeric = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(numeric):
        return None
    index = int(round(numeric / BRACKET_EV_STEP))
    candidate = round(index * BRACKET_EV_STEP, 6)
    if abs(candidate) < 1e-9:
        candidate = 0.0
    if abs(numeric - candidate) > 1e-4:
        return None
    if not BRACKET_EV_MIN - 1e-9 <= candidate <= BRACKET_EV_MAX + 1e-9:
        return None
    return candidate


def normalize_bracket_offsets(
    values: Sequence[object],
    *,
    minimum_count: int = 2,
) -> tuple[float, ...]:
    if isinstance(values, (str, bytes)):
        raise ValueError("EV offsets must be a sequence of numbers")
    normalized: set[float] = set()
    for value in values:
        offset = canonical_bracket_offset(value)
        if offset is None:
            raise ValueError(f"unsupported EV offset: {value!r}")
        normalized.add(offset)
    if len(normalized) < minimum_count:
        raise ValueError(f"at least {minimum_count} distinct EV offsets are required")
    return tuple(sorted(normalized))


def bracket_offsets_for_preset(
    preset: str,
    custom_offsets: Sequence[object] = DEFAULT_BRACKET_OFFSETS_EV,
) -> tuple[float, ...]:
    if preset in BRACKET_PRESET_OFFSETS_EV:
        return BRACKET_PRESET_OFFSETS_EV[preset]
    if preset == BRACKET_PRESET_CUSTOM:
        try:
            return normalize_bracket_offsets(custom_offsets)
        except ValueError:
            return BRACKET_PRESET_OFFSETS_EV["standard"]
    return BRACKET_PRESET_OFFSETS_EV["standard"]


def infer_bracket_preset(
    custom_offsets: Sequence[object],
) -> str:
    normalized = tuple(sorted(float(value) for value in custom_offsets))
    for preset, offsets in BRACKET_PRESET_OFFSETS_EV.items():
        if normalized == offsets:
            return preset
    return BRACKET_PRESET_CUSTOM


@dataclass(frozen=True)
class HighresCaptureRequest:
    resolution: VL2Resolution
    offsets_ev: tuple[float, ...]

    def __post_init__(self) -> None:
        try:
            resolution = (
                self.resolution
                if isinstance(self.resolution, VL2Resolution)
                else VL2Resolution(self.resolution)
            )
        except ValueError as exc:
            raise ValueError(f"unsupported high-resolution target: {self.resolution!r}") from exc
        if resolution not in HIGHRES_IMAGE_SIZES:
            raise ValueError(f"unsupported high-resolution target: {resolution.value}")
        raw_offsets = tuple(self.offsets_ev)
        minimum = 1 if len(raw_offsets) == 1 else 2
        offsets = normalize_bracket_offsets(
            raw_offsets,
            minimum_count=minimum,
        )
        if len(offsets) == 1 and offsets[0] != 0.0:
            raise ValueError("a single high-resolution photo uses the current exposure")
        object.__setattr__(self, "resolution", resolution)
        object.__setattr__(self, "offsets_ev", offsets)

    @classmethod
    def single(cls, resolution: VL2Resolution | str) -> HighresCaptureRequest:
        return cls(VL2Resolution(resolution), (0.0,))

    @property
    def is_bracket(self) -> bool:
        return len(self.offsets_ev) > 1


@dataclass(frozen=True)
class CaptureBaseline:
    resolution: VL2Resolution
    exposure_radial: float
    exposure_ev: float


@dataclass(frozen=True)
class ShotPlan:
    index: int
    total: int
    delta_ev: float
    exposure_ev: float
    exposure_radial: float
    resolution: VL2Resolution


@dataclass(frozen=True)
class PhotoCaptureContext:
    exposure_ev: float
    exposure_radial: float
    delta_ev: float
    shot_index: int
    shot_total: int
    resolution: VL2Resolution


class CapturePhase(str, Enum):
    IDLE = "idle"
    PREPARING = "preparing"
    GUARDING = "guarding"
    WAITING = "waiting"
    COMPLETED = "completed"
    CANCELLED = "cancelled"
    TIMEOUT = "timeout"
    ERROR = "error"


@dataclass(frozen=True)
class CaptureUpdate:
    phase: CapturePhase = CapturePhase.IDLE
    shot: ShotPlan | None = None
    completed_count: int = 0
    total: int = 0
    request: HighresCaptureRequest | None = None
    failure: str | None = None
    restore_errors: tuple[str, ...] = ()


class CaptureCamera(Protocol):
    camera_type: ClientCameraType

    def snapshot_vl2_capture_baseline(self) -> tuple[VL2Resolution, float, float]: ...

    def set_vl2_resolution(
        self,
        resolution: object,
        send_now: bool = True,
    ) -> object: ...

    def set_exposure_radial(
        self,
        exposure_radial: float,
        send_now: bool = True,
    ) -> float: ...

    def trigger_vrchat_capture(self) -> None: ...


class CaptureScheduler(Protocol):
    def after(self, delay_ms: int, callback: object) -> str: ...

    def after_cancel(self, after_id: str) -> None: ...


class HighresCaptureSession:
    """Own one VirtualLens2 high-resolution capture or exposure bracket."""

    def __init__(
        self,
        camera: CaptureCamera,
        calibration: LensCalibrationConfig,
        scheduler: CaptureScheduler,
        *,
        on_update: object | None = None,
        settle_ms: int = HIGHRES_CAPTURE_SETTLE_MS,
        timeout_ms: int = HIGHRES_CAPTURE_TIMEOUT_MS,
    ) -> None:
        self.camera = camera
        self.calibration = calibration
        self.scheduler = scheduler
        self.on_update = on_update
        self.settle_ms = max(0, int(settle_ms))
        self.timeout_ms = max(1, int(timeout_ms))
        self._lock = threading.RLock()
        self._active = False
        self._generation = 0
        self._request: HighresCaptureRequest | None = None
        self._baseline: CaptureBaseline | None = None
        self._shots: tuple[ShotPlan, ...] = ()
        self._shot_index = 0
        self._completed_count = 0
        self._phase = CapturePhase.IDLE
        self._timer_id: str | None = None
        self._triggered_at_wall: float | None = None
        self._update = CaptureUpdate()
        self._accepted_paths: set[str] = set()
        self._accepted_path_order: list[str] = []

    @property
    def is_active(self) -> bool:
        with self._lock:
            return self._active

    @property
    def update(self) -> CaptureUpdate:
        with self._lock:
            return self._update

    @property
    def baseline(self) -> CaptureBaseline | None:
        with self._lock:
            return self._baseline

    def supports_camera(self) -> bool:
        return getattr(self.camera, "camera_type", None) == ClientCameraType.VIRTUALLENS2

    def validate_request(self, request: HighresCaptureRequest) -> str | None:
        with self._lock:
            return self._validate_request(request)

    def _validate_request(self, request: HighresCaptureRequest) -> str | None:
        if not self.supports_camera():
            return "VirtualLens2 is not the active camera"
        try:
            baseline = self.camera.snapshot_vl2_capture_baseline()
        except Exception as exc:
            return str(exc)
        for offset in request.offsets_ev:
            target = baseline[2] + offset
            if not (
                self.calibration.min_exposure_ev - 1e-6
                <= target
                <= self.calibration.max_exposure_ev + 1e-6
            ):
                return f"{target:+.2f} EV is outside the VirtualLens2 exposure range"
        return None

    def start(self, request: HighresCaptureRequest) -> bool:
        with self._lock:
            if self._active or not self.supports_camera():
                return False
            try:
                resolution, exposure_radial, exposure_ev = (
                    self.camera.snapshot_vl2_capture_baseline()
                )
                resolution = (
                    resolution
                    if isinstance(resolution, VL2Resolution)
                    else VL2Resolution(resolution)
                )
            except Exception:
                return False
            baseline = CaptureBaseline(
                resolution=resolution,
                exposure_radial=float(exposure_radial),
                exposure_ev=float(exposure_ev),
            )
            shots: list[ShotPlan] = []
            ordered_offsets = capture_offsets_in_order(request.offsets_ev)
            for index, offset in enumerate(ordered_offsets, start=1):
                target_ev = baseline.exposure_ev + offset
                if not (
                    self.calibration.min_exposure_ev - 1e-6
                    <= target_ev
                    <= self.calibration.max_exposure_ev + 1e-6
                ):
                    return False
                target_radial = (
                    baseline.exposure_radial
                    if abs(offset) < 1e-9
                    else self.calibration.exposure_ev_to_radial(target_ev)
                )
                target_radial = min(1.0, max(0.0, float(target_radial)))
                shots.append(
                    ShotPlan(
                        index=index,
                        total=len(ordered_offsets),
                        delta_ev=offset,
                        exposure_ev=target_ev,
                        exposure_radial=target_radial,
                        resolution=request.resolution,
                    )
                )
            self._generation += 1
            self._active = True
            self._request = request
            self._baseline = baseline
            self._shots = tuple(shots)
            self._shot_index = 0
            self._completed_count = 0
            self._triggered_at_wall = None
            self._update = CaptureUpdate(
                phase=CapturePhase.PREPARING,
                shot=self._shots[0],
                total=len(self._shots),
                request=request,
            )
            generation = self._generation
            self._set_update(self._update)
        self._prepare_shot(generation)
        return True

    def _prepare_shot(self, generation: int) -> None:
        with self._lock:
            if not self._is_current(generation, CapturePhase.PREPARING):
                return
            shot = self._shots[self._shot_index]
            self._set_update(
                CaptureUpdate(
                    phase=CapturePhase.PREPARING,
                    shot=shot,
                    completed_count=self._completed_count,
                    total=len(self._shots),
                    request=self._request,
                )
            )
        if not self._apply_shot_settings(generation, CapturePhase.PREPARING):
            return
        self._schedule(
            self.settle_ms,
            lambda: self._guard_before_shutter(generation),
            generation,
            CapturePhase.PREPARING,
        )

    def _guard_before_shutter(self, generation: int) -> None:
        with self._lock:
            if not self._is_current(generation, CapturePhase.PREPARING):
                return
            self._timer_id = None
            shot = self._shots[self._shot_index]
            self._set_update(
                CaptureUpdate(
                    phase=CapturePhase.GUARDING,
                    shot=shot,
                    completed_count=self._completed_count,
                    total=len(self._shots),
                    request=self._request,
                )
            )
        if not self._apply_shot_settings(generation, CapturePhase.GUARDING):
            return
        self._schedule(
            self.settle_ms,
            lambda: self._send_shutter(generation),
            generation,
            CapturePhase.GUARDING,
        )

    def _apply_shot_settings(
        self,
        generation: int,
        expected_phase: CapturePhase,
    ) -> bool:
        try:
            with self._lock:
                if not self._is_current(generation, expected_phase):
                    return False
                shot = self._shots[self._shot_index]
            applied = self.camera.set_vl2_resolution(
                shot.resolution,
                send_now=False,
            )
            applied_value = getattr(applied, "value", applied)
            if applied_value != shot.resolution.value:
                raise RuntimeError(
                    f"resolution stayed at {applied_value!r} instead of {shot.resolution.value}"
                )
            radial = self.camera.set_exposure_radial(
                shot.exposure_radial,
                send_now=True,
            )
            if abs(float(radial) - shot.exposure_radial) > 1e-6:
                raise RuntimeError("VirtualLens2 exposure did not accept the target value")
            return True
        except Exception as exc:
            self._fail(generation, str(exc))
            return False

    def _send_shutter(self, generation: int) -> None:
        with self._lock:
            if not self._is_current(generation, CapturePhase.GUARDING):
                return
            self._timer_id = None
            shot = self._shots[self._shot_index]
            self._triggered_at_wall = time.time()
            self._set_update(
                CaptureUpdate(
                    phase=CapturePhase.WAITING,
                    shot=shot,
                    completed_count=self._completed_count,
                    total=len(self._shots),
                    request=self._request,
                )
            )
        try:
            self.camera.trigger_vrchat_capture()
        except Exception as exc:
            self._fail(generation, str(exc))
            return
        with self._lock:
            if self._is_current(generation, CapturePhase.WAITING):
                self._schedule(
                    self.timeout_ms,
                    lambda: self._timeout(generation),
                    generation,
                    CapturePhase.WAITING,
                )

    def _timeout(self, generation: int) -> None:
        with self._lock:
            if not self._is_current(generation, CapturePhase.WAITING):
                return
            self._timer_id = None
            self._finish(CapturePhase.TIMEOUT, generation=generation)

    def photo_context_for(
        self,
        width: int,
        height: int,
        *,
        path: Path | None = None,
    ) -> PhotoCaptureContext | None:
        """Return exposure data for the single outstanding shutter, if any."""
        with self._lock:
            shot = self._waiting_shot()
            if shot is None:
                return None
            if not photo_matches_resolution(width, height, shot.resolution):
                return None
            if path is not None and not self._source_is_fresh(path):
                return None
            return self._photo_context(shot)

    def photo_context_for_file(
        self,
        path: Path,
    ) -> PhotoCaptureContext | None:
        """Freeze the active plan as soon as the new photo file appears.

        This runs before the image is decoded or tagged, so the next exposure
        can start without waiting for metadata generation.
        """
        with self._lock:
            shot = self._waiting_shot()
            if shot is None or not self._source_is_fresh(path):
                return None
            if not photo_filename_matches_resolution(path, shot.resolution):
                return None
            return self._photo_context(shot)

    def _waiting_shot(self) -> ShotPlan | None:
        if not self._active or self._phase != CapturePhase.WAITING:
            return None
        if not self._shots:
            return None
        return self._shots[self._shot_index]

    @staticmethod
    def _photo_context(shot: ShotPlan) -> PhotoCaptureContext:
        return PhotoCaptureContext(
            exposure_ev=shot.exposure_ev,
            exposure_radial=shot.exposure_radial,
            delta_ev=shot.delta_ev,
            shot_index=shot.index,
            shot_total=shot.total,
            resolution=shot.resolution,
        )

    def accept_photo(
        self,
        path: Path,
        width: int,
        height: int,
    ) -> bool:
        """Consume one completed photo; the caller must be on the UI thread."""
        with self._lock:
            shot = self._waiting_shot()
            if shot is None:
                return False
            if not photo_matches_resolution(width, height, shot.resolution):
                return False
            return self._consume_photo_locked(path)

    def accept_photo_file(self, path: Path) -> bool:
        """Advance as soon as VRChat creates the new photo file."""
        with self._lock:
            shot = self._waiting_shot()
            if shot is None:
                return False
            if not photo_filename_matches_resolution(path, shot.resolution):
                return False
            return self._consume_photo_locked(path)

    def was_accepted(self, path: Path) -> bool:
        with self._lock:
            return self._path_key(path) in self._accepted_paths

    def _consume_photo_locked(self, path: Path) -> bool:
        if not self._source_is_fresh(path):
            return False
        generation = self._generation
        self._remember_accepted_path(path)
        self._cancel_timer()
        self._triggered_at_wall = None
        self._completed_count += 1
        if self._shot_index + 1 >= len(self._shots):
            self._finish(CapturePhase.COMPLETED, generation=generation)
            return True
        self._shot_index += 1
        self._phase = CapturePhase.PREPARING
        self._set_update(
            CaptureUpdate(
                phase=CapturePhase.PREPARING,
                shot=self._shots[self._shot_index],
                completed_count=self._completed_count,
                total=len(self._shots),
                request=self._request,
            )
        )
        self._prepare_shot(generation)
        return True

    @staticmethod
    def _path_key(path: Path) -> str:
        try:
            return str(path.resolve(strict=False)).casefold()
        except OSError:
            return str(path.absolute()).casefold()

    def _remember_accepted_path(self, path: Path) -> None:
        key = self._path_key(path)
        if key in self._accepted_paths:
            return
        self._accepted_paths.add(key)
        self._accepted_path_order.append(key)
        while len(self._accepted_path_order) > 64:
            expired = self._accepted_path_order.pop(0)
            self._accepted_paths.discard(expired)

    def _source_is_fresh(self, path: Path) -> bool:
        if path.suffix.lower() not in {".png", ".jpg", ".jpeg"}:
            return False
        if self._triggered_at_wall is None:
            return False
        try:
            return path.stat().st_mtime >= self._triggered_at_wall - 1.0
        except OSError:
            return False

    def cancel(self, *, announce: bool = True) -> bool:
        with self._lock:
            if not self._active:
                return False
            generation = self._generation
            self._finish(CapturePhase.CANCELLED, generation=generation)
            return True

    def shutdown(self) -> bool:
        return self.cancel(announce=False)

    def _fail(self, generation: int, message: str) -> None:
        with self._lock:
            if not self._active or generation != self._generation:
                return
            self._finish(
                CapturePhase.ERROR,
                generation=generation,
                failure=message,
            )

    def _finish(
        self,
        outcome: CapturePhase,
        *,
        generation: int,
        failure: str | None = None,
    ) -> None:
        if not self._active or generation != self._generation:
            return
        self._cancel_timer()
        baseline = self._baseline
        restore_errors: list[str] = []
        if baseline is not None:
            if self.supports_camera():
                try:
                    restored = self.camera.set_exposure_radial(
                        baseline.exposure_radial,
                        send_now=True,
                    )
                    if abs(float(restored) - baseline.exposure_radial) > 1e-9:
                        raise RuntimeError("exposure value was not restored")
                except Exception as exc:
                    restore_errors.append(f"exposure: {exc}")
                try:
                    restored_resolution = self.camera.set_vl2_resolution(
                        baseline.resolution,
                        send_now=True,
                    )
                    value = getattr(
                        restored_resolution,
                        "value",
                        restored_resolution,
                    )
                    if value != baseline.resolution.value:
                        raise RuntimeError("resolution was not restored")
                except Exception as exc:
                    restore_errors.append(f"resolution: {exc}")
            else:
                restore_errors.append("VirtualLens2 is no longer the active camera")

        request = self._request
        completed_count = self._completed_count
        total = len(self._shots)
        final_shot = self._shots[self._shot_index] if self._shots else None
        self._active = False
        self._timer_id = None
        self._triggered_at_wall = None
        self._phase = outcome
        self._set_update(
            CaptureUpdate(
                phase=outcome,
                shot=final_shot,
                completed_count=completed_count,
                total=total,
                request=request,
                failure=failure,
                restore_errors=tuple(restore_errors),
            )
        )

    def _is_current(
        self,
        generation: int,
        phase: CapturePhase,
    ) -> bool:
        return (
            self._active
            and generation == self._generation
            and self._phase == phase
        )

    def _schedule(
        self,
        delay_ms: int,
        callback: object,
        generation: int,
        phase: CapturePhase,
    ) -> None:
        try:
            token = self.scheduler.after(int(delay_ms), callback)
        except Exception as exc:
            self._fail(generation, f"could not schedule capture: {exc}")
            return
        with self._lock:
            if self._is_current(generation, phase):
                self._timer_id = token
            else:
                try:
                    self.scheduler.after_cancel(token)
                except Exception:
                    pass

    def _cancel_timer(self) -> None:
        timer = self._timer_id
        self._timer_id = None
        if timer is None:
            return
        try:
            self.scheduler.after_cancel(timer)
        except Exception:
            pass

    def _set_update(self, update: CaptureUpdate) -> None:
        self._update = update
        self._phase = update.phase
        callback = self.on_update
        if callable(callback):
            callback(update)
