from __future__ import annotations

import dataclasses
import copy
import logging
import math
import queue
import socket
import threading
import time
from typing import (
    Any,
    Callable,
    Dict,
    List,
    Mapping,
    Optional,
    Sequence,
    Set,
    Tuple,
)

from core.camera.adapters.base import (
    CameraAdapter,
    CameraSettingSpec,
    CameraSettingsSchema,
    PoseVectors,
)
from core.camera.calibration import LensCalibrationConfig
from core.camera.osc_codec import (
    decode_osc_packet,
    encode_osc_bundle,
    encode_osc_message,
)
from core.camera.registry import get_camera_adapter
from core.camera.types import (
    CameraSettings,
    ClientCameraType,
    FocusMode,
    HotkeyControlConfig,
    PrismCameraState,
)
from core.constants import POSE_SEND_MAX_HZ, PROPERTY_SEND_MAX_HZ
from core.math_utils import (
    clamp,
    clamp01,
    euler_unity_basis_vectors,
    euler_unity_to_vectors,
    vectors_to_euler_unity,
    wrap_angle_180,
)

logger = logging.getLogger(__name__)


class CameraController:
    """VRCPrismStudio 雙向 OSC 核心控制器。"""

    BONE_SUFFIXES = ("root", "head", "chest", "hips", "lhand", "rhand", "lfoot", "rfoot")
    POSE_VECTOR_ADDRESSES = frozenset(
        (
            "/avatar/parameters/ps_rx",
            "/avatar/parameters/ps_ry",
            "/avatar/parameters/ps_rz",
            "/avatar/parameters/ps_ux",
            "/avatar/parameters/ps_uy",
            "/avatar/parameters/ps_uz",
        )
    )
    POSE_SYNC_QUIET_SECONDS = 0.005
    POSE_FEEDBACK_GRACE_SECONDS = 0.100
    POLE_YAW_LOCK_DEG = 1.0

    def __init__(
        self,
        sender_ip: str = "127.0.0.1",
        sender_port: int = 9000,
        listen_ip: str = "127.0.0.1",
        listen_port: int = 9001,
        camera_type: ClientCameraType = ClientCameraType.VRCLENS,
        calibration: Optional[LensCalibrationConfig] = None,
        hotkey_config: Optional[HotkeyControlConfig] = None,
        adapter_settings: Optional[Mapping[str, Mapping[str, Any]]] = None,
        on_state_updated: Optional[Callable[[PrismCameraState], None]] = None,
    ) -> None:
        self.sender_ip = sender_ip
        self.sender_port = int(sender_port)
        self.listen_ip = listen_ip
        self.listen_port = int(listen_port)
        self.camera_type = camera_type
        self.calibration = calibration or LensCalibrationConfig()
        self.hotkey_config = hotkey_config or HotkeyControlConfig()
        self.state = PrismCameraState()
        self.on_state_updated = on_state_updated

        self._tx_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._rx_sock: Optional[socket.socket] = None
        self._rx_thread: Optional[threading.Thread] = None
        self._running = False
        self._lock = threading.Lock()
        self._last_sent_values: Dict[str, Any] = {}
        self._parameter_listeners: list[
            Callable[[str, List[Any]], bool]
        ] = []
        self._pose_sync_pending = False
        self._pose_sync_timer: Optional[threading.Timer] = None
        self._pose_feedback_ignore_until = 0.0
        self._recv_forward_vec = [0.0, 0.0, 50.0]
        self._recv_up_vec = [0.0, 1.0, 0.0]
        self._tx_queue: queue.Queue[str] = queue.Queue()
        self._tx_thread: Optional[threading.Thread] = None
        self._tx_running = False
        self._last_pose_send = 0.0
        self._last_prop_send = 0.0
        self._adapter_settings: Dict[str, Dict[str, Any]] = {
            str(key): copy.deepcopy(dict(value))
            for key, value in (adapter_settings or {}).items()
            if isinstance(value, Mapping)
        }
        with self._lock:
            normalized = self.camera_adapter.apply_settings(
                self._adapter_settings.get(camera_type.value, {}),
                self.state,
                self.calibration,
            )
            self._adapter_settings[camera_type.value] = normalized

    @property
    def camera_type(self) -> ClientCameraType:
        return self._camera_type

    @camera_type.setter
    def camera_type(self, camera_type: ClientCameraType) -> None:
        self._camera_type = camera_type

    @property
    def camera_adapter(self) -> CameraAdapter:
        return get_camera_adapter(self.camera_type)

    def snapshot(self) -> PrismCameraState:
        with self._lock:
            snapshot = dataclasses.replace(self.state)
            snapshot.adapter_values = copy.deepcopy(self.state.adapter_values)
            return snapshot

    def current_adapter_schema(self) -> CameraSettingsSchema:
        return self.camera_adapter.settings_schema()

    def get_adapter_setting(self, key: str) -> Any:
        with self._lock:
            return self.camera_adapter.read_setting(
                key,
                self.state,
                self.calibration,
            )

    def set_adapter_setting(
        self,
        key: str,
        value: Any,
        *,
        send_now: bool = True,
    ) -> bool:
        with self._lock:
            changed = self.camera_adapter.write_setting(
                key,
                value,
                self.state,
                self.calibration,
            )
        if changed and send_now:
            self.send_camera_properties(immediate=True)
        return changed

    def format_adapter_setting(self, key: str, value: Any) -> str:
        return self.camera_adapter.format_setting(
            key,
            value,
            self.calibration,
        )

    def adapter_setting_is_visible(
        self,
        field: CameraSettingSpec,
    ) -> bool:
        with self._lock:
            return self.camera_adapter.setting_is_visible(
                field,
                self.state,
                self.calibration,
            )

    def export_adapter_settings(self) -> Dict[str, Dict[str, Any]]:
        with self._lock:
            self._adapter_settings[
                self.camera_type.value
            ] = self.camera_adapter.capture_settings(
                self.state,
                self.calibration,
            )
            return copy.deepcopy(self._adapter_settings)

    def apply_settings(
        self,
        settings: CameraSettings,
        *,
        send_now: bool = True,
    ) -> PrismCameraState:
        with self._lock:
            if settings.pos_x is not None:
                self.state.pos_x = float(settings.pos_x)
            if settings.pos_y is not None:
                self.state.pos_y = float(settings.pos_y)
            if settings.pos_z is not None:
                self.state.pos_z = float(settings.pos_z)
            if settings.pitch_deg is not None:
                self.state.pitch_deg = clamp(float(settings.pitch_deg), -90.0, 90.0)
            if settings.yaw_deg is not None:
                self.state.yaw_deg = wrap_angle_180(float(settings.yaw_deg))
            if settings.roll_deg is not None:
                self.state.roll_deg = wrap_angle_180(float(settings.roll_deg))
            if settings.zoom_radial is not None:
                self.state.zoom_radial = clamp01(settings.zoom_radial)
            if settings.aperture_radial is not None:
                self.state.aperture_radial = clamp01(settings.aperture_radial)
            if settings.exposure_radial is not None:
                self.state.exposure_radial = clamp01(settings.exposure_radial)
            if settings.focus_radial is not None:
                self.state.focus_radial = clamp01(settings.focus_radial)
            if settings.focus_x is not None:
                self.state.focus_x = clamp(settings.focus_x, -1.0, 1.0)
            if settings.focus_y is not None:
                self.state.focus_y = clamp(settings.focus_y, -1.0, 1.0)
            if settings.focus_box_active is not None:
                self.state.focus_box_active = bool(settings.focus_box_active)
            if settings.focus_mode is not None:
                self.state.focus_mode = settings.focus_mode
            snapshot = dataclasses.replace(self.state)
            snapshot.adapter_values = copy.deepcopy(self.state.adapter_values)
        if send_now:
            self.send_all(immediate=True)
        return snapshot

    def set_camera_type(
        self,
        camera_type: ClientCameraType,
        *,
        send_now: bool = True,
    ) -> None:
        with self._lock:
            if camera_type == self.camera_type:
                return
            self._adapter_settings[
                self.camera_type.value
            ] = self.camera_adapter.capture_settings(
                self.state,
                self.calibration,
            )
            previous_state = dataclasses.replace(self.state)
            previous_state.adapter_values = copy.deepcopy(
                self.state.adapter_values
            )
            try:
                target_adapter = get_camera_adapter(camera_type)
                normalized = target_adapter.apply_settings(
                    self._adapter_settings.get(camera_type.value, {}),
                    self.state,
                    self.calibration,
                )
            except Exception:
                self.state = previous_state
                raise
            self._adapter_settings[camera_type.value] = normalized
            self.camera_type = camera_type
        if send_now:
            self.send_all(immediate=True)

    @property
    def current_focal_length_mm(self) -> float:
        with self._lock:
            return self.calibration.radial_to_focal_mm(self.state.zoom_radial)

    @property
    def current_aperture_f(self) -> float:
        with self._lock:
            return self.calibration.radial_to_aperture_f(self.state.aperture_radial)

    @property
    def current_aperture_slider_pos(self) -> float:
        with self._lock:
            return clamp01(1.0 - self.state.aperture_radial)

    def set_aperture_slider_pos(self, slider_pos: float, send_now: bool = True) -> float:
        with self._lock:
            s_pos = clamp01(slider_pos)
            self.state.aperture_radial = clamp01(1.0 - s_pos)
            f_val = self.calibration.radial_to_aperture_f(self.state.aperture_radial)
        if send_now:
            self.send_camera_properties(immediate=True)
        return f_val

    @property
    def current_focus_distance_m(self) -> float:
        with self._lock:
            if self.state.focus_mode != FocusMode.MANUAL_FOCUS:
                return 0.0
            return self.calibration.radial_to_focus_m(self.state.focus_radial)

    @property
    def current_exposure_ev(self) -> float:
        with self._lock:
            return self.calibration.radial_to_exposure_ev(self.state.exposure_radial)

    def snapshot_vl2_capture_baseline(self) -> Tuple[Any, float, float]:
        """Read the VirtualLens2 resolution and exposure as one locked snapshot."""
        with self._lock:
            if self.camera_type != ClientCameraType.VIRTUALLENS2:
                raise ValueError("VirtualLens2 is not the active camera")
            resolution = self.camera_adapter.resolve_resolution(
                self.state.adapter_values.get("resolution")
            )
            if resolution is None:
                return None, 0.5, self.calibration.radial_to_exposure_ev(0.5)
            radial = clamp01(float(self.state.exposure_radial))
            return (
                resolution,
                radial,
                self.calibration.radial_to_exposure_ev(radial),
            )

    def set_exposure_radial(
        self,
        exposure_radial: float,
        send_now: bool = True,
    ) -> float:
        """Restore a raw OSC exposure value without an EV round trip."""
        with self._lock:
            self.state.exposure_radial = clamp01(float(exposure_radial))
            radial = self.state.exposure_radial
        if send_now:
            self.send_camera_properties(immediate=True)
        return radial

    def set_focal_length_mm(self, focal_mm: float, send_now: bool = True) -> float:
        with self._lock:
            self.state.zoom_radial = self.calibration.focal_mm_to_radial(focal_mm)
            radial = self.state.zoom_radial
        if send_now:
            self.send_camera_properties(immediate=True)
        return radial

    def set_aperture_f(self, aperture_f: float, send_now: bool = True) -> float:
        with self._lock:
            self.state.aperture_radial = self.calibration.aperture_f_to_radial(aperture_f)
            radial = self.state.aperture_radial
        if send_now:
            self.send_camera_properties(immediate=True)
        return radial

    def set_exposure_ev(self, exposure_ev: float, send_now: bool = True) -> float:
        with self._lock:
            self.state.exposure_radial = self.calibration.exposure_ev_to_radial(exposure_ev)
            radial = self.state.exposure_radial
        if send_now:
            self.send_camera_properties(immediate=True)
        return radial

    def set_focus_mode(self, mode: FocusMode | str, send_now: bool = True) -> FocusMode:
        resolved = FocusMode(mode) if not isinstance(mode, FocusMode) else mode
        self.set_adapter_setting(
            "focus_mode",
            resolved.value,
            send_now=send_now,
        )
        with self._lock:
            return self.state.focus_mode

    def set_vl2_resolution(self, resolution: Any, send_now: bool = True) -> Any:
        self.set_adapter_setting(
            "resolution",
            resolution,
            send_now=send_now,
        )
        return self.get_adapter_setting("resolution")

    def set_focus_radial(self, focus_radial: float, send_now: bool = True) -> float:
        with self._lock:
            self.state.focus_radial = clamp01(focus_radial)
            val = self.state.focus_radial
        if send_now:
            self.send_camera_properties(immediate=True)
        return val

    def set_focus_point_uv(self, u: float, v: float, send_now: bool = True) -> Optional[Tuple[float, float]]:
        with self._lock:
            if self.state.focus_mode not in (FocusMode.POINT_AF, FocusMode.MANUAL_FOCUS):
                return None
            u_clamped = clamp01(u)
            v_clamped = clamp01(v)
            fx = clamp(2.0 * u_clamped - 1.0, -1.0, 1.0)
            fy = clamp(1.0 - 2.0 * v_clamped, -1.0, 1.0)
            self.state.focus_x = fx
            self.state.focus_y = fy
            self.state.focus_box_active = True

        if send_now:
            self.send_camera_properties(immediate=True)
        return (fx, fy)

    def clear_focus_point(self, send_now: bool = True) -> None:
        with self._lock:
            self.state.focus_x = 0.0
            self.state.focus_y = 0.0
            self.state.focus_box_active = False
        if send_now:
            self.send_camera_properties(immediate=True)

    def set_pose(
        self,
        pos_x: Optional[float] = None,
        pos_y: Optional[float] = None,
        pos_z: Optional[float] = None,
        pitch_deg: Optional[float] = None,
        yaw_deg: Optional[float] = None,
        roll_deg: Optional[float] = None,
        send_now: bool = True,
    ) -> None:
        with self._lock:
            if pos_x is not None:
                self.state.pos_x = float(pos_x)
            if pos_y is not None:
                self.state.pos_y = float(pos_y)
            if pos_z is not None:
                self.state.pos_z = float(pos_z)
            if pitch_deg is not None:
                self.state.pitch_deg = clamp(float(pitch_deg), -90.0, 90.0)
            if yaw_deg is not None:
                self.state.yaw_deg = wrap_angle_180(float(yaw_deg))
            if roll_deg is not None:
                self.state.roll_deg = wrap_angle_180(float(roll_deg))
        if send_now:
            self.send_camera_point(immediate=True)

    def reset_camera_pose(
        self,
        pos_x: float = 0.0,
        pos_y: float = 0.0,
        pos_z: float = 0.0,
        pitch_deg: float = 0.0,
        yaw_deg: float = 0.0,
        roll_deg: float = 0.0,
        send_now: bool = True,
    ) -> Tuple[float, float, float, float, float, float]:
        with self._lock:
            self.state.pos_x = float(pos_x)
            self.state.pos_y = float(pos_y)
            self.state.pos_z = float(pos_z)
            self.state.pitch_deg = clamp(float(pitch_deg), -90.0, 90.0)
            self.state.yaw_deg = wrap_angle_180(float(yaw_deg))
            self.state.roll_deg = wrap_angle_180(float(roll_deg))
            fwd, up = euler_unity_to_vectors(
                self.state.pitch_deg,
                self.state.yaw_deg,
                self.state.roll_deg,
                forward_distance=self.state.point_forward_distance,
            )
            self._recv_forward_vec = [float(fwd[0]), float(fwd[1]), float(fwd[2])]
            self._recv_up_vec = [float(up[0]), float(up[1]), float(up[2])]
            pose = (
                self.state.pos_x,
                self.state.pos_y,
                self.state.pos_z,
                self.state.pitch_deg,
                self.state.yaw_deg,
                self.state.roll_deg,
            )
        if send_now:
            self.send_camera_point(immediate=True)
        return pose

    @property
    def current_sensitivity(self) -> float:
        with self._lock:
            return clamp(
                self.hotkey_config.sensitivity,
                self.hotkey_config.min_sensitivity,
                self.hotkey_config.max_sensitivity,
            )

    def set_sensitivity(self, sensitivity: float) -> float:
        with self._lock:
            cfg = self.hotkey_config
            cfg.sensitivity = round(clamp(float(sensitivity), cfg.min_sensitivity, cfg.max_sensitivity), 3)
            return cfg.sensitivity

    def apply_ctrl_wheel_sensitivity(self, wheel_steps: float) -> float:
        with self._lock:
            cfg = self.hotkey_config
            new_val = cfg.sensitivity + float(wheel_steps) * cfg.wheel_sensitivity_step
            cfg.sensitivity = round(clamp(new_val, cfg.min_sensitivity, cfg.max_sensitivity), 3)
            return cfg.sensitivity

    def apply_keyboard_controls(
        self,
        pressed_keys: Set[str],
        dt: float,
        send_now: bool = True,
    ) -> Tuple[bool, bool]:
        if dt <= 0.0 or not pressed_keys:
            return (False, False)

        keys = {k.lower() for k in pressed_keys}
        cfg = self.hotkey_config
        sens_scale = clamp(cfg.sensitivity, cfg.min_sensitivity, cfg.max_sensitivity)
        speed_mult = cfg.sprint_multiplier if ("shift_l" in keys or "shift_r" in keys or "shift" in keys) else 1.0
        move_step = cfg.move_speed_mps * sens_scale * speed_mult * dt
        roll_step = cfg.roll_speed_dps * sens_scale * dt
        look_step = cfg.look_speed_dps * sens_scale * dt

        pose_changed = False
        lens_changed = False

        with self._lock:
            if "up" in keys:
                self.state.pitch_deg = clamp(self.state.pitch_deg - look_step, -90.0, 90.0)
                pose_changed = True
            if "down" in keys:
                self.state.pitch_deg = clamp(self.state.pitch_deg + look_step, -90.0, 90.0)
                pose_changed = True
            if not self._near_vertical_pole(self.state.pitch_deg):
                if "left" in keys:
                    self.state.yaw_deg = wrap_angle_180(self.state.yaw_deg - look_step)
                    pose_changed = True
                if "right" in keys:
                    self.state.yaw_deg = wrap_angle_180(self.state.yaw_deg + look_step)
                    pose_changed = True

            if "q" in keys:
                self.state.roll_deg = wrap_angle_180(self.state.roll_deg + roll_step)
                pose_changed = True
            if "e" in keys:
                self.state.roll_deg = wrap_angle_180(self.state.roll_deg - roll_step)
                pose_changed = True

            fwd_input = (1.0 if "w" in keys else 0.0) - (1.0 if "s" in keys else 0.0)
            right_input = (1.0 if "d" in keys else 0.0) - (1.0 if "a" in keys else 0.0)
            height_input = (1.0 if "r" in keys else 0.0) - (1.0 if "f" in keys else 0.0)

            if abs(fwd_input) > 1e-6 or abs(right_input) > 1e-6 or abs(height_input) > 1e-6:
                right_vec, _, fwd_vec = euler_unity_basis_vectors(
                    self.state.pitch_deg, self.state.yaw_deg, self.state.roll_deg
                )
                dx = (fwd_vec[0] * fwd_input + right_vec[0] * right_input) * move_step
                dy = (fwd_vec[1] * fwd_input + right_vec[1] * right_input + height_input) * move_step
                dz = (fwd_vec[2] * fwd_input + right_vec[2] * right_input) * move_step
                self.state.pos_x += dx
                self.state.pos_y += dy
                self.state.pos_z += dz
                pose_changed = True

        if pose_changed:
            if send_now:
                self.send_camera_point(immediate=True)
            else:
                self.queue_pose_send()

        return (pose_changed, lens_changed)

    def apply_mouse_wheel_zoom(self, wheel_steps: float, send_now: bool = True) -> float:
        step = self.hotkey_config.wheel_zoom_step_radial
        with self._lock:
            self.state.zoom_radial = clamp01(self.state.zoom_radial + float(wheel_steps) * step)
            focal_mm = self.calibration.radial_to_focal_mm(self.state.zoom_radial)
        if send_now:
            self.send_camera_properties(immediate=True)
        else:
            self.queue_property_send()
        return focal_mm

    def apply_mouse_look(self, delta_x: float, delta_y: float, send_now: bool = True) -> None:
        cfg = self.hotkey_config
        sens = cfg.mouse_sensitivity * clamp(cfg.sensitivity, cfg.min_sensitivity, cfg.max_sensitivity)
        with self._lock:
            self.state.pitch_deg = clamp(self.state.pitch_deg + float(delta_y) * sens, -90.0, 90.0)
            if not self._near_vertical_pole(self.state.pitch_deg):
                self.state.yaw_deg = wrap_angle_180(self.state.yaw_deg + float(delta_x) * sens)
        if send_now:
            self.send_camera_point(immediate=True)
        else:
            self.queue_pose_send()

    def _near_vertical_pole(self, pitch_deg: float) -> bool:
        return abs(float(pitch_deg)) >= 90.0 - self.POLE_YAW_LOCK_DEG

    def build_camera_point_messages(self) -> List[Tuple[str, Tuple[Any, ...]]]:
        with self._lock:
            state = dataclasses.replace(self.state)
        adapter = self.camera_adapter

        fwd, up = euler_unity_to_vectors(
            state.pitch_deg,
            state.yaw_deg,
            state.roll_deg,
            forward_distance=state.point_forward_distance,
        )
        messages: List[Tuple[str, Tuple[Any, ...]]] = [
            ("/avatar/parameters/ps_x", (float(state.pos_x),)),
            ("/avatar/parameters/ps_y", (float(state.pos_y),)),
            ("/avatar/parameters/ps_z", (float(state.pos_z),)),
            ("/avatar/parameters/ps_rx", (float(fwd[0]),)),
            ("/avatar/parameters/ps_ry", (float(fwd[1]),)),
            ("/avatar/parameters/ps_rz", (float(fwd[2]),)),
            ("/avatar/parameters/ps_ux", (float(up[0]),)),
            ("/avatar/parameters/ps_uy", (float(up[1]),)),
            ("/avatar/parameters/ps_uz", (float(up[2]),)),
        ]
        messages.extend(
            adapter.build_pose_messages(
                state,
                PoseVectors(
                    position=(state.pos_x, state.pos_y, state.pos_z),
                    rotation=(state.pitch_deg, state.yaw_deg, state.roll_deg),
                    forward=(fwd[0], fwd[1], fwd[2]),
                    up=(up[0], up[1], up[2]),
                ),
            )
        )
        return messages

    def build_camera_property_messages(self) -> List[Tuple[str, Tuple[Any, ...]]]:
        with self._lock:
            s = dataclasses.replace(self.state)
            cal = dataclasses.replace(self.calibration)
        adapter = self.camera_adapter
        messages = adapter.build_property_messages(s, cal)

        messages.extend(
            [
            ("/avatar/parameters/ps_fx", (float(s.focus_x),)),
            ("/avatar/parameters/ps_fy", (float(s.focus_y),)),
            ("/avatar/parameters/ps_incognito", (bool(s.incognito),)),
            ("/avatar/parameters/ps_rp", (float(s.camera_root_pos_active),)),
            ("/avatar/parameters/ps_rr", (float(s.camera_root_rot_active),)),
            ("/avatar/parameters/ps_l", (float(s.lookat_active),)),
            ("/avatar/parameters/ps_lx", (float(s.lookat_offset_x),)),
            ("/avatar/parameters/ps_ly", (float(s.lookat_offset_y),)),
            ("/avatar/parameters/ps_lz", (float(s.lookat_offset_z),)),
            ]
        )

        for bone in self.BONE_SUFFIXES:
            active_val = 1.0 if s.anchor_bone == bone else 0.0
            messages.append((f"/avatar/parameters/ps_rp_{bone}", (active_val,)))
            messages.append((f"/avatar/parameters/ps_rr_{bone}", (active_val,)))

        return messages

    def _send_messages(self, messages: List[Tuple[str, Tuple[Any, ...]]], immediate: bool) -> int:
        sent_count = 0
        target = (self.sender_ip, self.sender_port)
        for addr, args in messages:
            if not immediate and self._last_sent_values.get(addr) == args:
                continue
            pkt = encode_osc_message(addr, *args)
            self._tx_sock.sendto(pkt, target)
            self._last_sent_values[addr] = args
            sent_count += 1
        return sent_count

    def send_camera_point(self, immediate: bool = True) -> int:
        if not immediate:
            self.queue_pose_send()
            return 0
        with self._lock:
            self._pose_feedback_ignore_until = (
                time.monotonic() + self.POSE_FEEDBACK_GRACE_SECONDS
            )
        return self._send_messages(self.build_camera_point_messages(), immediate=immediate)

    def send_camera_properties(self, immediate: bool = True) -> int:
        if not immediate:
            self.queue_property_send()
            return 0
        return self._send_messages(self.build_camera_property_messages(), immediate=immediate)

    def send_all(self, immediate: bool = True) -> int:
        c1 = self.send_camera_point(immediate=immediate)
        c2 = self.send_camera_properties(immediate=immediate)
        return c1 + c2

    def queue_pose_send(self) -> None:
        """Rate-limited, non-blocking pose transmission for continuous input."""
        self._ensure_tx_thread()
        try:
            self._tx_queue.put_nowait("pose")
        except queue.Full:
            pass

    def queue_property_send(self) -> None:
        """Rate-limited, non-blocking property transmission for slider drags."""
        self._ensure_tx_thread()
        try:
            self._tx_queue.put_nowait("props")
        except queue.Full:
            pass

    def queue_full_sync(self) -> None:
        """Rate-limited, non-blocking transmission of pose and properties."""
        self._ensure_tx_thread()
        try:
            self._tx_queue.put_nowait("all")
        except queue.Full:
            pass

    def _ensure_tx_thread(self) -> None:
        if self._tx_thread is not None and self._tx_thread.is_alive():
            return
        self._tx_running = True
        self._tx_thread = threading.Thread(
            target=self._tx_loop,
            name="vrcpsc-osc-tx",
            daemon=True,
        )
        self._tx_thread.start()

    def _send_pose_bundle(self) -> int:
        with self._lock:
            self._pose_feedback_ignore_until = (
                time.monotonic() + self.POSE_FEEDBACK_GRACE_SECONDS
            )
        messages = self.build_camera_point_messages()
        for address, args in messages:
            self._last_sent_values[address] = args
        packet = encode_osc_bundle(messages)
        self._tx_sock.sendto(packet, (self.sender_ip, self.sender_port))
        return len(messages)

    def _tx_loop(self) -> None:
        pending_pose = False
        pending_props = False
        try:
            while self._tx_running:
                kind: Optional[str] = None
                try:
                    kind = self._tx_queue.get(timeout=0.05)
                except queue.Empty:
                    pass
                if kind == "stop":
                    break
                if kind == "pose":
                    pending_pose = True
                elif kind == "props":
                    pending_props = True
                elif kind == "all":
                    pending_pose = True
                    pending_props = True

                now = time.monotonic()
                if pending_pose and now - self._last_pose_send >= (
                    1.0 / POSE_SEND_MAX_HZ
                ):
                    self._send_pose_bundle()
                    self._last_pose_send = time.monotonic()
                    pending_pose = False
                if pending_props and now - self._last_prop_send >= (
                    1.0 / PROPERTY_SEND_MAX_HZ
                ):
                    self._send_messages(
                        self.build_camera_property_messages(),
                        immediate=True,
                    )
                    self._last_prop_send = time.monotonic()
                    pending_props = False
        except Exception:
            logger.exception("OSC transmitter loop terminated unexpectedly")
        finally:
            try:
                if pending_pose:
                    self._send_pose_bundle()
            except Exception:
                logger.exception("Failed to flush pending pose bundle")
            try:
                if pending_props:
                    self._send_messages(
                        self.build_camera_property_messages(),
                        immediate=True,
                    )
            except Exception:
                logger.exception("Failed to flush pending properties")
            self._tx_running = False

    def trigger_vrchat_capture(self) -> None:
        pkt_true = encode_osc_message("/usercamera/Capture", True)
        self._tx_sock.sendto(pkt_true, (self.sender_ip, self.sender_port))

    def add_parameter_listener(
        self,
        listener: Callable[[str, List[Any]], bool],
    ) -> None:
        """Register a non-camera OSC parameter listener."""
        with self._lock:
            if listener not in self._parameter_listeners:
                self._parameter_listeners.append(listener)

    def remove_parameter_listener(
        self,
        listener: Callable[[str, List[Any]], bool],
    ) -> None:
        with self._lock:
            try:
                self._parameter_listeners.remove(listener)
            except ValueError:
                pass

    def send_parameter(self, address: str, value: Any) -> int:
        """Send one avatar parameter through the shared OSC transport."""
        if not address.startswith("/avatar/parameters/"):
            raise ValueError(
                "avatar parameter address must start with /avatar/parameters/"
            )
        if isinstance(value, bool):
            pass
        elif isinstance(value, int):
            pass
        elif isinstance(value, float) and math.isfinite(value):
            pass
        else:
            raise TypeError(
                "OSC parameter value must be a finite bool, int, or float"
            )
        packet = encode_osc_message(address, value)
        self._tx_sock.sendto(packet, (self.sender_ip, self.sender_port))
        return 1

    def send_parameters(
        self,
        messages: Sequence[tuple[str, Any]],
    ) -> int:
        """Send several avatar parameters atomically in one OSC bundle."""
        normalized: list[tuple[str, tuple[Any, ...]]] = []
        for address, value in messages:
            if not str(address).startswith("/avatar/parameters/"):
                raise ValueError(
                    "avatar parameter address must start with "
                    "/avatar/parameters/"
                )
            if isinstance(value, bool):
                pass
            elif isinstance(value, int):
                pass
            elif isinstance(value, float) and math.isfinite(value):
                pass
            else:
                raise TypeError(
                    "OSC parameter value must be a finite bool, int, or float"
                )
            normalized.append((str(address), (value,)))
        if not normalized:
            return 0
        packet = encode_osc_bundle(normalized)
        self._tx_sock.sendto(packet, (self.sender_ip, self.sender_port))
        return len(normalized)

    def enable_vrchat_spout_stream(self, enabled: bool = True) -> None:
        pkt = encode_osc_message("/usercamera/Streaming", bool(enabled))
        self._tx_sock.sendto(pkt, (self.sender_ip, self.sender_port))

    def configure_integral_stream(self, enabled: bool = True) -> None:
        target = (self.sender_ip, self.sender_port)
        self._tx_sock.sendto(
            encode_osc_message("/usercamera/ShowUIInCamera", False),
            target,
        )
        self._tx_sock.sendto(
            encode_osc_message("/usercamera/Streaming", bool(enabled)),
            target,
        )

    def handle_incoming_osc(self, address: str, args: List[Any]) -> bool:
        if not args:
            return False
        val = args[0]
        updated = False
        pose_vector_changed = False

        with self._lock:
            updated = self.camera_adapter.handle_incoming(
                address,
                val,
                self.state,
                self.calibration,
            )
            if not updated and address == "/avatar/parameters/ps_fx":
                self.state.focus_x = clamp(float(val), -1.0, 1.0)
                updated = True
            elif not updated and address == "/avatar/parameters/ps_fy":
                self.state.focus_y = clamp(float(val), -1.0, 1.0)
                updated = True
            elif not updated and address == "/avatar/parameters/ps_x":
                self.state.pos_x = float(val)
                updated = True
            elif not updated and address == "/avatar/parameters/ps_y":
                self.state.pos_y = float(val)
                updated = True
            elif not updated and address == "/avatar/parameters/ps_z":
                self.state.pos_z = float(val)
                updated = True
            elif not updated and address in (
                "/avatar/parameters/ps_rx",
                "/avatar/parameters/ps_ry",
                "/avatar/parameters/ps_rz",
            ):
                idx = {"ps_rx": 0, "ps_ry": 1, "ps_rz": 2}[address.rsplit("/", 1)[-1]]
                self._recv_forward_vec[idx] = float(val)
                pose_vector_changed = True
                updated = True
            elif not updated and address in (
                "/avatar/parameters/ps_ux",
                "/avatar/parameters/ps_uy",
                "/avatar/parameters/ps_uz",
            ):
                idx = {"ps_ux": 0, "ps_uy": 1, "ps_uz": 2}[address.rsplit("/", 1)[-1]]
                self._recv_up_vec[idx] = float(val)
                pose_vector_changed = True
                updated = True

            snapshot = (
                dataclasses.replace(self.state)
                if updated and not pose_vector_changed
                else None
            )

        if not updated:
            with self._lock:
                listeners = tuple(self._parameter_listeners)
            for listener in listeners:
                try:
                    if listener(address, args):
                        updated = True
                except Exception:
                    continue

        if pose_vector_changed:
            self._schedule_pose_vector_sync()
        if updated and snapshot is not None and self.on_state_updated is not None:
            self.on_state_updated(snapshot)
        return updated

    def _schedule_pose_vector_sync(self) -> None:
        with self._lock:
            if time.monotonic() < self._pose_feedback_ignore_until:
                self._pose_sync_pending = False
                if self._pose_sync_timer is not None:
                    self._pose_sync_timer.cancel()
                    self._pose_sync_timer = None
                return
            self._pose_sync_pending = True
            if self._pose_sync_timer is not None:
                self._pose_sync_timer.cancel()
            timer = threading.Timer(
                self.POSE_SYNC_QUIET_SECONDS,
                self._flush_pose_vectors,
            )
            timer.daemon = True
            self._pose_sync_timer = timer
        timer.start()

    def _flush_pose_vectors(self) -> bool:
        with self._lock:
            self._pose_sync_timer = None
            if not self._pose_sync_pending:
                return False
            self._pose_sync_pending = False
            pitch, yaw, roll = vectors_to_euler_unity(
                tuple(self._recv_forward_vec),  # type: ignore[arg-type]
                tuple(self._recv_up_vec),  # type: ignore[arg-type]
                fallback_yaw_deg=self.state.yaw_deg,
            )
            self.state.pitch_deg = pitch
            self.state.yaw_deg = yaw
            self.state.roll_deg = roll
            snapshot = dataclasses.replace(self.state)

        if self.on_state_updated is not None:
            self.on_state_updated(snapshot)
        return True

    def start_listener(self) -> None:
        if self._running:
            return
        self._rx_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._rx_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._rx_sock.bind((self.listen_ip, self.listen_port))
        self._rx_sock.settimeout(0.2)
        self._running = True
        self._rx_thread = threading.Thread(target=self._listen_loop, daemon=True)
        self._rx_thread.start()

    def _listen_loop(self) -> None:
        while self._running and self._rx_sock is not None:
            try:
                data, _ = self._rx_sock.recvfrom(65535)
            except socket.timeout:
                continue
            except OSError:
                break
            try:
                for addr, args in decode_osc_packet(data):
                    self.handle_incoming_osc(addr, args)
            except Exception:
                logger.debug(
                    "Dropping malformed or unhandled OSC packet",
                    exc_info=True,
                )

    def stop(self) -> None:
        self._running = False
        with self._lock:
            self._pose_sync_pending = False
            timer = self._pose_sync_timer
            self._pose_sync_timer = None
        if timer is not None:
            timer.cancel()
        if self._rx_sock is not None:
            try:
                self._rx_sock.close()
            except OSError:
                pass
            self._rx_sock = None
        if self._rx_thread is not None and self._rx_thread.is_alive():
            self._rx_thread.join(timeout=1.0)
        if self._tx_thread is not None and self._tx_thread.is_alive():
            self._tx_running = False
            try:
                self._tx_queue.put_nowait("stop")
            except queue.Full:
                pass
            self._tx_thread.join(timeout=1.0)
        self._tx_thread = None
        try:
            self._tx_sock.close()
        except OSError:
            pass
