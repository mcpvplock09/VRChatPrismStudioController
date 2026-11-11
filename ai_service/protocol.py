"""Versioned message and camera types shared by the desktop app and AI service."""

from __future__ import annotations

import math
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Dict, Optional, Tuple

PROTOCOL_VERSION = "1.0"
MESSAGE_TYPES = frozenset(
    {
        "hello",
        "hello_ack",
        "set_mode",
        "frame",
        "frame_ack",
        "observation",
        "camera_recommendation",
        "camera_action",
        "deep_score_request",
        "deep_score_result",
        "event",
        "ping",
        "pong",
        "error",
    }
)


def clamp(value: float, low: float, high: float) -> float:
    return max(float(low), min(float(high), float(value)))


def finite_float(value: Any, default: float = 0.0) -> float:
    try:
        result = float(value)
    except (TypeError, ValueError):
        return float(default)
    return result if math.isfinite(result) else float(default)


def wrap_angle_180(angle_deg: float) -> float:
    angle = (finite_float(angle_deg) + 180.0) % 360.0 - 180.0
    return 180.0 if angle == -180.0 and angle_deg > 0 else angle


@dataclass(frozen=True)
class CameraSnapshot:
    x: float = 0.0
    y: float = 1.5
    z: float = 2.0
    pitch_deg: float = 0.0
    yaw_deg: float = 180.0
    roll_deg: float = 0.0
    zoom_radial: float = 0.38
    aperture_radial: float = 0.62
    exposure_radial: float = 0.5
    focus_mode: str = "Point AF"
    focus_radial: float = 0.25
    focus_x: float = 0.0
    focus_y: float = 0.0
    focus_box_active: bool = False
    camera_type: str = "VRCLens"

    def to_dict(self) -> Dict[str, Any]:
        return {
            "position": [self.x, self.y, self.z],
            "rotation_deg": [self.pitch_deg, self.yaw_deg, self.roll_deg],
            "zoom_radial": self.zoom_radial,
            "aperture_radial": self.aperture_radial,
            "exposure_radial": self.exposure_radial,
            "focus_mode": self.focus_mode,
            "focus_radial": self.focus_radial,
            "focus_xy": [self.focus_x, self.focus_y],
            "focus_box_active": self.focus_box_active,
            "camera_type": self.camera_type,
        }

    @classmethod
    def from_dict(cls, value: Any) -> "CameraSnapshot":
        data = value if isinstance(value, dict) else {}
        position = list(data.get("position") or [0.0, 1.5, 2.0])
        rotation = list(data.get("rotation_deg") or [0.0, 180.0, 0.0])
        focus = list(data.get("focus_xy") or [0.0, 0.0])
        while len(position) < 3:
            position.append(0.0)
        while len(rotation) < 3:
            rotation.append(0.0)
        while len(focus) < 2:
            focus.append(0.0)
        return cls(
            x=finite_float(position[0]),
            y=finite_float(position[1], 1.5),
            z=finite_float(position[2], 2.0),
            pitch_deg=clamp(finite_float(rotation[0]), -89.9, 89.9),
            yaw_deg=wrap_angle_180(finite_float(rotation[1], 180.0)),
            roll_deg=wrap_angle_180(finite_float(rotation[2])),
            zoom_radial=clamp(finite_float(data.get("zoom_radial"), 0.38), 0.0, 1.0),
            aperture_radial=clamp(finite_float(data.get("aperture_radial"), 0.62), 0.0, 1.0),
            exposure_radial=clamp(finite_float(data.get("exposure_radial"), 0.5), 0.0, 1.0),
            focus_mode=str(data.get("focus_mode") or "Point AF"),
            focus_radial=clamp(finite_float(data.get("focus_radial"), 0.25), 0.0, 1.0),
            focus_x=clamp(finite_float(focus[0]), -1.0, 1.0),
            focus_y=clamp(finite_float(focus[1]), -1.0, 1.0),
            focus_box_active=bool(data.get("focus_box_active", False)),
            camera_type=str(data.get("camera_type") or "VRCLens"),
        )


@dataclass(frozen=True)
class FrameMessage:
    frame_id: int
    capture_ts: float
    camera_state_seq: int
    slot_name: str
    slot_index: int
    width: int
    height: int
    channels: int
    original_width: int
    original_height: int
    sender: str
    camera: CameraSnapshot
    mode: str = "manual"

    def to_dict(self) -> Dict[str, Any]:
        return {
            "frame_id": int(self.frame_id),
            "capture_ts": float(self.capture_ts),
            "camera_state_seq": int(self.camera_state_seq),
            "slot_name": self.slot_name,
            "slot_index": int(self.slot_index),
            "width": int(self.width),
            "height": int(self.height),
            "channels": int(self.channels),
            "original_width": int(self.original_width),
            "original_height": int(self.original_height),
            "sender": self.sender,
            "camera": self.camera.to_dict(),
            "mode": self.mode,
        }

    @classmethod
    def from_dict(cls, value: Any) -> "FrameMessage":
        if not isinstance(value, dict):
            raise ValueError("frame payload must be an object")
        width = int(value.get("width") or 0)
        height = int(value.get("height") or 0)
        channels = int(value.get("channels") or 3)
        if width <= 0 or height <= 0 or channels not in (3, 4):
            raise ValueError("invalid frame dimensions")
        slot_name = str(value.get("slot_name") or "")
        if not slot_name:
            raise ValueError("slot_name is required")
        return cls(
            frame_id=int(value.get("frame_id") or 0),
            capture_ts=finite_float(value.get("capture_ts"), time.time()),
            camera_state_seq=int(value.get("camera_state_seq") or 0),
            slot_name=slot_name,
            slot_index=int(value.get("slot_index") or 0),
            width=width,
            height=height,
            channels=channels,
            original_width=int(value.get("original_width") or width),
            original_height=int(value.get("original_height") or height),
            sender=str(value.get("sender") or ""),
            camera=CameraSnapshot.from_dict(value.get("camera")),
            mode=str(value.get("mode") or "manual"),
        )


@dataclass(frozen=True)
class CameraAction:
    delta_position_m: Tuple[float, float, float] = (0.0, 0.0, 0.0)
    delta_rotation_deg: Tuple[float, float, float] = (0.0, 0.0, 0.0)
    zoom_delta: float = 0.0
    aperture_delta: float = 0.0
    exposure_delta: float = 0.0
    focus_uv: Optional[Tuple[float, float]] = None
    auto_safe: bool = True
    confidence: float = 0.0
    reason: str = ""
    source: str = "deterministic"
    created_ts: float = field(default_factory=time.time)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "delta_position_m": [float(v) for v in self.delta_position_m],
            "delta_rotation_deg": [float(v) for v in self.delta_rotation_deg],
            "zoom_delta": float(self.zoom_delta),
            "aperture_delta": float(self.aperture_delta),
            "exposure_delta": float(self.exposure_delta),
            "focus_uv": list(self.focus_uv) if self.focus_uv is not None else None,
            "auto_safe": bool(self.auto_safe),
            "confidence": float(self.confidence),
            "reason": self.reason,
            "source": self.source,
            "created_ts": float(self.created_ts),
        }

    @classmethod
    def from_dict(cls, value: Any) -> Optional["CameraAction"]:
        if not isinstance(value, dict):
            return None
        try:
            position = list(value.get("delta_position_m") or [0.0, 0.0, 0.0])
            rotation = list(value.get("delta_rotation_deg") or [0.0, 0.0, 0.0])
            while len(position) < 3:
                position.append(0.0)
            while len(rotation) < 3:
                rotation.append(0.0)
            focus_raw = value.get("focus_uv")
            focus_uv = None
            if isinstance(focus_raw, (list, tuple)) and len(focus_raw) >= 2:
                focus_uv = (
                    clamp(finite_float(focus_raw[0]), 0.0, 1.0),
                    clamp(finite_float(focus_raw[1]), 0.0, 1.0),
                )
            return cls(
                delta_position_m=tuple(finite_float(v) for v in position[:3]),
                delta_rotation_deg=tuple(finite_float(v) for v in rotation[:3]),
                zoom_delta=finite_float(value.get("zoom_delta")),
                aperture_delta=finite_float(value.get("aperture_delta")),
                exposure_delta=finite_float(value.get("exposure_delta")),
                focus_uv=focus_uv,
                auto_safe=bool(value.get("auto_safe", True)),
                confidence=clamp(finite_float(value.get("confidence")), 0.0, 1.0),
                reason=str(value.get("reason") or ""),
                source=str(value.get("source") or "deterministic"),
                created_ts=finite_float(value.get("created_ts"), time.time()),
            )
        except (TypeError, ValueError):
            return None


@dataclass(frozen=True)
class CameraRestorePoint:
    restore_id: str
    source: str
    created_at: float
    score: float
    model_name: str
    camera: CameraSnapshot
    elapsed_sec: float = 0.0
    frame_id: int = 0
    caption: str = ""

    @classmethod
    def create(
        cls,
        source: str,
        score: float,
        model_name: str,
        camera: CameraSnapshot,
        elapsed_sec: float = 0.0,
        frame_id: int = 0,
        caption: str = "",
    ) -> "CameraRestorePoint":
        return cls(
            restore_id=uuid.uuid4().hex,
            source=str(source),
            created_at=time.time(),
            score=clamp(finite_float(score, 1.0), 1.0, 10.0),
            model_name=str(model_name),
            camera=camera,
            elapsed_sec=finite_float(elapsed_sec),
            frame_id=int(frame_id),
            caption=str(caption),
        )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "restore_id": self.restore_id,
            "source": self.source,
            "created_at": self.created_at,
            "score": self.score,
            "model_name": self.model_name,
            "camera": self.camera.to_dict(),
            "elapsed_sec": self.elapsed_sec,
            "frame_id": self.frame_id,
            "caption": self.caption,
        }

    @classmethod
    def from_dict(cls, value: Any) -> "CameraRestorePoint":
        if not isinstance(value, dict):
            raise ValueError("restore point must be an object")
        return cls(
            restore_id=str(value.get("restore_id") or uuid.uuid4().hex),
            source=str(value.get("source") or "unknown"),
            created_at=finite_float(value.get("created_at"), time.time()),
            score=clamp(finite_float(value.get("score"), 1.0), 1.0, 10.0),
            model_name=str(value.get("model_name") or "unknown"),
            camera=CameraSnapshot.from_dict(value.get("camera")),
            elapsed_sec=finite_float(value.get("elapsed_sec")),
            frame_id=int(value.get("frame_id") or 0),
            caption=str(value.get("caption") or ""),
        )


def make_message(message_type: str, **payload: Any) -> Dict[str, Any]:
    if message_type not in MESSAGE_TYPES:
        raise ValueError(f"unsupported message type: {message_type}")
    return {
        "version": PROTOCOL_VERSION,
        "type": message_type,
        "message_id": uuid.uuid4().hex,
        "sent_at": time.time(),
        "payload": payload,
    }


def decode_message(value: Any) -> Tuple[str, Dict[str, Any]]:
    if not isinstance(value, dict):
        raise ValueError("message must be an object")
    if str(value.get("version") or "") != PROTOCOL_VERSION:
        raise ValueError(f"unsupported protocol version: {value.get('version')!r}")
    message_type = str(value.get("type") or "")
    if message_type not in MESSAGE_TYPES:
        raise ValueError(f"unsupported message type: {message_type!r}")
    payload = value.get("payload")
    if not isinstance(payload, dict):
        payload = {}
    return message_type, payload
