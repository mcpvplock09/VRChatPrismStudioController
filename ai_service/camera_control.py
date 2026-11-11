"""Single-owner camera control arbitration and command safety limits."""

from __future__ import annotations

import math
import threading
import time
import uuid
from dataclasses import dataclass, replace
from typing import Any, Callable, Dict, Optional

from .protocol import CameraAction, clamp, wrap_angle_180

CONTROL_MODES = ("manual", "assist", "auto")


@dataclass(frozen=True)
class ArbitratorEvent:
    event_type: str
    message: str
    action: Optional[CameraAction] = None
    lease_id: str = ""
    mode: str = "manual"


class CameraCommandArbiter:
    """Serializes model proposals with manual ownership of the live camera."""

    def __init__(
        self,
        controller: Any,
        on_event: Optional[Callable[[ArbitratorEvent], None]] = None,
        max_translation_m: float = 0.35,
        max_rotation_deg: float = 8.0,
        max_lens_delta: float = 0.08,
        max_travel_m: float = 5.0,
        min_command_interval_sec: float = 0.10,
        smoothing: float = 0.65,
    ) -> None:
        self.controller = controller
        self.on_event = on_event
        self.max_translation_m = float(max_translation_m)
        self.max_rotation_deg = float(max_rotation_deg)
        self.max_lens_delta = float(max_lens_delta)
        self.max_travel_m = float(max_travel_m)
        self.min_command_interval_sec = float(min_command_interval_sec)
        self.smoothing = clamp(smoothing, 0.05, 1.0)
        self._lock = threading.RLock()
        self._mode = "manual"
        self._lease_id = ""
        self._baseline = None
        self._pending_action: Optional[CameraAction] = None
        self._last_recommendation: Optional[CameraAction] = None
        self._pending_created_at = 0.0
        self._last_command_at = 0.0

    @property
    def mode(self) -> str:
        with self._lock:
            return self._mode

    @property
    def lease_id(self) -> str:
        with self._lock:
            return self._lease_id

    @property
    def pending_action(self) -> Optional[CameraAction]:
        with self._lock:
            return self._pending_action

    def _emit(
        self,
        event_type: str,
        message: str,
        action: Optional[CameraAction] = None,
    ) -> None:
        with self._lock:
            event = ArbitratorEvent(
                event_type=event_type,
                message=message,
                action=action,
                lease_id=self._lease_id,
                mode=self._mode,
            )
        if self.on_event is not None:
            try:
                self.on_event(event)
            except Exception:
                pass

    def set_mode(self, mode: str) -> str:
        resolved = str(mode).strip().lower()
        if resolved not in CONTROL_MODES:
            raise ValueError(f"unsupported control mode: {mode!r}")
        with self._lock:
            if resolved == "manual":
                self._mode = "manual"
                self._lease_id = ""
                self._baseline = None
                self._pending_action = None
                self._last_recommendation = None
                self._pending_created_at = 0.0
            else:
                if self._mode == "manual" or not self._lease_id:
                    self._lease_id = uuid.uuid4().hex
                    self._baseline = replace(self.controller.state)
                self._mode = resolved
                if resolved == "auto":
                    self._pending_action = None
            resolved_mode = self._mode
        self._emit("mode_changed", f"camera control mode: {resolved_mode}")
        return resolved_mode

    def note_manual_input(self) -> bool:
        with self._lock:
            was_ai_owned = self._mode != "manual" or bool(self._lease_id)
        if was_ai_owned:
            self.set_mode("manual")
            self._emit("manual_preempt", "manual input reclaimed camera control")
            return True
        return False

    def emergency_stop(self) -> None:
        self.set_mode("manual")
        self._emit("emergency_stop", "AI camera control stopped; manual control restored")

    def present_recommendation(self, action: Optional[CameraAction]) -> bool:
        if action is None:
            return False
        with self._lock:
            self._last_recommendation = action
        self._emit(
            "recommendation_available",
            action.reason or "AI camera recommendation ready",
            action,
        )
        return True

    def propose(self, action: Optional[CameraAction]) -> bool:
        if action is None or action.confidence < 0.20:
            return False
        if time.time() - action.created_ts > 1.5:
            self._emit("stale_action", "AI camera action expired before it could be applied")
            return False
        with self._lock:
            mode = self._mode
        if mode == "manual":
            return False
        if mode == "auto" and not action.auto_safe:
            self._emit(
                "low_confidence_recommendation",
                "low-confidence recommendation is only available in Manual or Assist",
                action,
            )
            return False
        if mode == "assist":
            with self._lock:
                self._pending_action = action
                self._pending_created_at = time.monotonic()
            self._emit("suggestion_ready", action.reason or "AI camera suggestion ready", action)
            return True
        self._apply_action(action)
        return True

    def confirm_pending(self) -> bool:
        with self._lock:
            action = self._pending_action
            pending_at = self._pending_created_at
            self._pending_action = None
            self._pending_created_at = 0.0
            mode = self._mode
        if action is None or mode == "manual":
            return False
        if time.monotonic() - pending_at > 5.0:
            self._emit("suggestion_expired", "AI camera suggestion expired")
            return False
        self._apply_action(action)
        return True

    def _bounded_position(
        self,
        current: tuple[float, float, float],
        delta: tuple[float, float, float],
        baseline: tuple[float, float, float],
    ) -> tuple[float, float, float]:
        length = math.sqrt(sum(v * v for v in delta))
        scale = 1.0
        if length > self.max_translation_m:
            scale = self.max_translation_m / length
        target = tuple(
            float(current[i]) + float(delta[i]) * scale * self.smoothing
            for i in range(3)
        )
        offset = tuple(target[i] - baseline[i] for i in range(3))
        offset_len = math.sqrt(sum(v * v for v in offset))
        if offset_len > self.max_travel_m:
            limit_scale = self.max_travel_m / offset_len
            target = tuple(baseline[i] + offset[i] * limit_scale for i in range(3))
        return target  # type: ignore[return-value]

    def _apply_action(self, action: CameraAction) -> None:
        now = time.monotonic()
        with self._lock:
            if self._mode != "auto" and self._mode != "assist":
                return
            if now - self._last_command_at < self.min_command_interval_sec:
                return
            self._last_command_at = now
            baseline = replace(self._baseline or self.controller.state)
            state = replace(self.controller.state)

        bounded_pos = self._bounded_position(
            (state.pos_x, state.pos_y, state.pos_z),
            action.delta_position_m,
            (baseline.pos_x, baseline.pos_y, baseline.pos_z),
        )
        rotation_length = math.sqrt(sum(v * v for v in action.delta_rotation_deg))
        rotation_scale = (
            self.max_rotation_deg / rotation_length
            if rotation_length > self.max_rotation_deg and rotation_length > 1e-9
            else 1.0
        )
        bounded_rotation = tuple(
            float(v) * rotation_scale for v in action.delta_rotation_deg
        )
        pitch = clamp(
            state.pitch_deg + bounded_rotation[0] * self.smoothing,
            -75.0,
            75.0,
        )
        yaw = wrap_angle_180(state.yaw_deg + bounded_rotation[1] * self.smoothing)
        roll = wrap_angle_180(
            clamp(
                state.roll_deg + bounded_rotation[2] * self.smoothing,
                baseline.roll_deg - 20.0,
                baseline.roll_deg + 20.0,
            )
        )
        zoom = clamp(
            state.zoom_radial + clamp(action.zoom_delta, -self.max_lens_delta, self.max_lens_delta)
            * self.smoothing,
            0.0,
            1.0,
        )
        aperture = clamp(
            state.aperture_radial
            + clamp(action.aperture_delta, -self.max_lens_delta, self.max_lens_delta)
            * self.smoothing,
            0.0,
            1.0,
        )
        exposure = clamp(
            state.exposure_radial
            + clamp(action.exposure_delta, -self.max_lens_delta, self.max_lens_delta)
            * self.smoothing,
            0.0,
            1.0,
        )

        self.controller.set_pose(
            pos_x=bounded_pos[0],
            pos_y=bounded_pos[1],
            pos_z=bounded_pos[2],
            pitch_deg=pitch,
            yaw_deg=yaw,
            roll_deg=roll,
            send_now=False,
        )
        self.controller.set_normalized_properties(
            zoom_radial=zoom,
            aperture_radial=aperture,
            exposure_radial=exposure,
            send_now=False,
        )
        focus_mode = getattr(state, "focus_mode", "")
        focus_mode_value = getattr(focus_mode, "value", str(focus_mode))
        if action.focus_uv is not None and focus_mode_value in ("Point AF", "Manual Focus"):
            self.controller.set_focus_point_uv(
                clamp(action.focus_uv[0], 0.0, 1.0),
                clamp(action.focus_uv[1], 0.0, 1.0),
                send_now=False,
            )
        self.controller.send_camera_point(immediate=True)
        self.controller.send_camera_properties(immediate=True)
        self._emit("command_applied", action.reason or "AI camera action applied", action)

    def snapshot(self) -> Dict[str, Any]:
        with self._lock:
            return {
                "mode": self._mode,
                "lease_id": self._lease_id,
                "has_pending_suggestion": self._pending_action is not None,
                "has_recommendation": self._last_recommendation is not None,
            }
