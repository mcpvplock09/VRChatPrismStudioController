from __future__ import annotations

import dataclasses
import socket
import threading
import time
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

from core.camera.calibration import LensCalibrationConfig
from core.camera.osc_codec import decode_osc_packet, encode_osc_message
from core.camera.profiles import CAMERA_PROFILES
from core.camera.types import (
    CameraSettings,
    ClientCameraType,
    FocusMode,
    HotkeyControlConfig,
    PrismCameraState,
    VL2Resolution,
)
from core.math_utils import (
    clamp,
    clamp01,
    euler_unity_basis_vectors,
    euler_unity_to_vectors,
    vectors_to_euler_unity,
    wrap_angle_180,
)

class VRCPrismOSCController:
    """VRCPrismStudio 雙向 OSC 核心控制器。"""

    ZOOM_ADDRESS_MAP: Dict[ClientCameraType, str] = {
        key: value.zoom_address for key, value in CAMERA_PROFILES.items()
    }

    APERTURE_ADDRESS_MAP: Dict[ClientCameraType, str] = {
        key: value.aperture_address for key, value in CAMERA_PROFILES.items()
    }

    FOCUS_ADDRESS_MAP: Dict[ClientCameraType, str] = {
        key: value.focus_address for key, value in CAMERA_PROFILES.items()
    }

    EXPOSURE_ADDRESS_MAP: Dict[ClientCameraType, str] = {
        key: value.exposure_address for key, value in CAMERA_PROFILES.items()
    }

    VL2_AF_MODE_VALUES: Dict[FocusMode, float] = {
        FocusMode.POINT_AF: 0.0,
        FocusMode.FACE_DETECTION: 1.0,
        FocusMode.SELFIE_AF: 2.0,
        FocusMode.MANUAL_FOCUS: 0.0,
    }

    VL2_RESOLUTION_VALUES: Dict[VL2Resolution, int] = {
        VL2Resolution.FHD_1080P: 0,
        VL2Resolution.QHD_1440P: 1,
        VL2Resolution.UHD_4K_2160P: 2,
        VL2Resolution.UHD_8K_4320P: 3,
    }

    VL2_INDEX_TO_RESOLUTION: Dict[int, VL2Resolution] = {
        0: VL2Resolution.FHD_1080P,
        1: VL2Resolution.QHD_1440P,
        2: VL2Resolution.UHD_4K_2160P,
        3: VL2Resolution.UHD_8K_4320P,
    }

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
        self._pose_sync_pending = False
        self._pose_sync_timer: Optional[threading.Timer] = None
        self._pose_feedback_ignore_until = 0.0
        self._recv_forward_vec = [0.0, 0.0, 50.0]
        self._recv_up_vec = [0.0, 1.0, 0.0]

    def snapshot(self) -> PrismCameraState:
        with self._lock:
            return dataclasses.replace(self.state)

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
            if settings.vl2_resolution is not None:
                self.state.vl2_resolution = settings.vl2_resolution
            snapshot = dataclasses.replace(self.state)
        if send_now:
            self.send_all(immediate=True)
        return snapshot

    def set_camera_type(
        self,
        camera_type: ClientCameraType,
        *,
        send_now: bool = True,
    ) -> None:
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
        with self._lock:
            self.state.focus_mode = resolved
            if resolved in (FocusMode.FACE_DETECTION, FocusMode.SELFIE_AF):
                self.state.focus_box_active = False
        if send_now:
            self.send_camera_properties(immediate=True)
        return resolved

    def set_vl2_resolution(self, resolution: VL2Resolution | str | int, send_now: bool = True) -> VL2Resolution:
        if isinstance(resolution, VL2Resolution):
            resolved = resolution
        elif isinstance(resolution, int):
            resolved = self.VL2_INDEX_TO_RESOLUTION.get(int(resolution), VL2Resolution.FHD_1080P)
        else:
            resolved = VL2Resolution(resolution)
        with self._lock:
            self.state.vl2_resolution = resolved
        if send_now:
            self.send_camera_properties(immediate=True)
        return resolved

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

        if send_now and pose_changed:
            self.send_camera_point(immediate=True)

        return (pose_changed, lens_changed)

    def apply_mouse_wheel_zoom(self, wheel_steps: float, send_now: bool = True) -> float:
        step = self.hotkey_config.wheel_zoom_step_radial
        with self._lock:
            self.state.zoom_radial = clamp01(self.state.zoom_radial + float(wheel_steps) * step)
            focal_mm = self.calibration.radial_to_focal_mm(self.state.zoom_radial)
        if send_now:
            self.send_camera_properties(immediate=True)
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

    def _near_vertical_pole(self, pitch_deg: float) -> bool:
        return abs(float(pitch_deg)) >= 90.0 - self.POLE_YAW_LOCK_DEG

    def build_camera_point_messages(self) -> List[Tuple[str, Tuple[Any, ...]]]:
        with self._lock:
            px, py, pz = self.state.pos_x, self.state.pos_y, self.state.pos_z
            pitch, yaw, roll = self.state.pitch_deg, self.state.yaw_deg, self.state.roll_deg
            dist = self.state.point_forward_distance
            cam_type = self.camera_type

        fwd, up = euler_unity_to_vectors(pitch, yaw, roll, forward_distance=dist)
        messages: List[Tuple[str, Tuple[Any, ...]]] = [
            ("/avatar/parameters/ps_x", (float(px),)),
            ("/avatar/parameters/ps_y", (float(py),)),
            ("/avatar/parameters/ps_z", (float(pz),)),
            ("/avatar/parameters/ps_rx", (float(fwd[0]),)),
            ("/avatar/parameters/ps_ry", (float(fwd[1]),)),
            ("/avatar/parameters/ps_rz", (float(fwd[2]),)),
            ("/avatar/parameters/ps_ux", (float(up[0]),)),
            ("/avatar/parameters/ps_uy", (float(up[1]),)),
            ("/avatar/parameters/ps_uz", (float(up[2]),)),
        ]
        if cam_type == ClientCameraType.VRCHAT_NATIVE:
            messages.append(
                ("/usercamera/Pose", (float(px), float(py), float(pz), float(pitch), float(yaw), float(roll)))
            )
        return messages

    def build_camera_property_messages(self) -> List[Tuple[str, Tuple[Any, ...]]]:
        with self._lock:
            s = dataclasses.replace(self.state)
            cam_type = self.camera_type
            cal = dataclasses.replace(self.calibration)

        zoom_addr = self.ZOOM_ADDRESS_MAP[cam_type]
        aperture_addr = self.APERTURE_ADDRESS_MAP[cam_type]
        focus_addr = self.FOCUS_ADDRESS_MAP[cam_type]
        exposure_addr = self.EXPOSURE_ADDRESS_MAP[cam_type]

        effective_focus_radial = clamp01(s.focus_radial) if s.focus_mode == FocusMode.MANUAL_FOCUS else 0.0

        if cam_type == ClientCameraType.VRCHAT_NATIVE:
            zoom_val = cal.radial_to_focal_mm(s.zoom_radial)
            aperture_val = cal.radial_to_aperture_f(s.aperture_radial)
            focus_val = cal.radial_to_focus_m(effective_focus_radial)
            exposure_val = cal.radial_to_exposure_ev(s.exposure_radial)
        else:
            zoom_val = clamp01(s.zoom_radial)
            aperture_val = clamp01(s.aperture_radial)
            focus_val = effective_focus_radial
            exposure_val = clamp01(s.exposure_radial)

        vl2_af_mode_val = self.VL2_AF_MODE_VALUES.get(s.focus_mode, 0.0)
        vl2_res_val = self.VL2_RESOLUTION_VALUES.get(s.vl2_resolution, 0)
        integral_focus_mode_val = 1 if s.focus_mode == FocusMode.MANUAL_FOCUS else 0
        touch_override = 1.0 if (s.focus_box_active and s.focus_mode in (FocusMode.POINT_AF, FocusMode.MANUAL_FOCUS)) else 0.0

        messages: List[Tuple[str, Tuple[Any, ...]]] = [
            (zoom_addr, (float(zoom_val),)),
            (aperture_addr, (float(aperture_val),)),
            (focus_addr, (float(focus_val),)),
            ("/avatar/parameters/VirtualLens2_AFMode", (float(vl2_af_mode_val),)),
            ("/avatar/parameters/VirtualLens2_Resolution", (int(vl2_res_val),)),
            ("/avatar/parameters/Integral_FocusMode", (int(integral_focus_mode_val),)),
            ("/avatar/parameters/ps_fx", (float(s.focus_x),)),
            ("/avatar/parameters/ps_fy", (float(s.focus_y),)),
            ("/avatar/parameters/VirtualLens2_TouchOverride", (float(touch_override),)),
            ("/avatar/parameters/VirtualLens2_TouchOverrideX", (float(s.focus_x),)),
            ("/avatar/parameters/VirtualLens2_TouchOverrideY", (float(s.focus_y),)),
            ("/avatar/parameters/ps_incognito", (bool(s.incognito),)),
            ("/avatar/parameters/ps_rp", (float(s.camera_root_pos_active),)),
            ("/avatar/parameters/ps_rr", (float(s.camera_root_rot_active),)),
            ("/avatar/parameters/ps_l", (float(s.lookat_active),)),
            ("/avatar/parameters/ps_lx", (float(s.lookat_offset_x),)),
            ("/avatar/parameters/ps_ly", (float(s.lookat_offset_y),)),
            ("/avatar/parameters/ps_lz", (float(s.lookat_offset_z),)),
        ]
        if exposure_addr != "/none":
            messages.append((exposure_addr, (float(exposure_val),)))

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
        with self._lock:
            self._pose_feedback_ignore_until = (
                time.monotonic() + self.POSE_FEEDBACK_GRACE_SECONDS
            )
        return self._send_messages(self.build_camera_point_messages(), immediate=immediate)

    def send_camera_properties(self, immediate: bool = True) -> int:
        return self._send_messages(self.build_camera_property_messages(), immediate=immediate)

    def send_all(self, immediate: bool = True) -> int:
        c1 = self.send_camera_point(immediate=immediate)
        c2 = self.send_camera_properties(immediate=immediate)
        return c1 + c2

    def trigger_vrchat_capture(self) -> None:
        pkt_true = encode_osc_message("/usercamera/Capture", True)
        self._tx_sock.sendto(pkt_true, (self.sender_ip, self.sender_port))

    def enable_vrchat_spout_stream(self, enabled: bool = True) -> None:
        pkt = encode_osc_message("/usercamera/Streaming", bool(enabled))
        self._tx_sock.sendto(pkt, (self.sender_ip, self.sender_port))

    def handle_incoming_osc(self, address: str, args: List[Any]) -> bool:
        if not args:
            return False
        val = args[0]
        updated = False
        pose_vector_changed = False

        with self._lock:
            if address in (
                "/avatar/parameters/VRCLZoomRadial",
                "/avatar/parameters/VirtualLens2_Zoom",
                "/avatar/parameters/Integral_Zoom",
                "/avatar/parameters/FishEye_SensorSize",
            ):
                self.state.zoom_radial = clamp01(float(val))
                updated = True
            elif address == "/usercamera/Zoom":
                self.state.zoom_radial = self.calibration.focal_mm_to_radial(float(val))
                updated = True
            elif address in (
                "/avatar/parameters/VRCLApertureRadial",
                "/avatar/parameters/VirtualLens2_Aperture",
                "/avatar/parameters/Integral_Aperture",
                "/avatar/parameters/FishEye_Aperture",
            ):
                self.state.aperture_radial = clamp01(float(val))
                updated = True
            elif address == "/usercamera/Aperture":
                self.state.aperture_radial = self.calibration.aperture_f_to_radial(float(val))
                updated = True
            elif address in (
                "/avatar/parameters/VRCLFocusRadial",
                "/avatar/parameters/VirtualLens2_Distance",
                "/avatar/parameters/Integral_Focus",
                "/avatar/parameters/FishEye_FocusLength",
            ):
                f_val = clamp01(float(val))
                self.state.focus_radial = f_val
                if f_val > 1e-4:
                    self.state.focus_mode = FocusMode.MANUAL_FOCUS
                updated = True
            elif address == "/avatar/parameters/VirtualLens2_AFMode":
                mode_idx = int(round(float(val)))
                if mode_idx == 0 and self.state.focus_mode != FocusMode.MANUAL_FOCUS:
                    self.state.focus_mode = FocusMode.POINT_AF
                elif mode_idx == 1:
                    self.state.focus_mode = FocusMode.FACE_DETECTION
                    self.state.focus_box_active = False
                elif mode_idx == 2:
                    self.state.focus_mode = FocusMode.SELFIE_AF
                    self.state.focus_box_active = False
                updated = True
            elif address == "/avatar/parameters/VirtualLens2_Resolution":
                res_idx = int(round(float(val)))
                if res_idx in self.VL2_INDEX_TO_RESOLUTION:
                    self.state.vl2_resolution = self.VL2_INDEX_TO_RESOLUTION[res_idx]
                    updated = True
            elif address == "/avatar/parameters/ps_fx":
                self.state.focus_x = clamp(float(val), -1.0, 1.0)
                updated = True
            elif address == "/avatar/parameters/ps_fy":
                self.state.focus_y = clamp(float(val), -1.0, 1.0)
                updated = True
            elif address in (
                "/avatar/parameters/VRCLExposureRadial",
                "/avatar/parameters/VirtualLens2_Exposure",
                "/avatar/parameters/Integral_Exposure",
            ):
                self.state.exposure_radial = clamp01(float(val))
                updated = True
            elif address == "/usercamera/Exposure":
                self.state.exposure_radial = self.calibration.exposure_ev_to_radial(float(val))
                updated = True
            elif address == "/avatar/parameters/ps_x":
                self.state.pos_x = float(val)
                updated = True
            elif address == "/avatar/parameters/ps_y":
                self.state.pos_y = float(val)
                updated = True
            elif address == "/avatar/parameters/ps_z":
                self.state.pos_z = float(val)
                updated = True
            elif address in ("/avatar/parameters/ps_rx", "/avatar/parameters/ps_ry", "/avatar/parameters/ps_rz"):
                idx = {"ps_rx": 0, "ps_ry": 1, "ps_rz": 2}[address.rsplit("/", 1)[-1]]
                self._recv_forward_vec[idx] = float(val)
                pose_vector_changed = True
                updated = True
            elif address in ("/avatar/parameters/ps_ux", "/avatar/parameters/ps_uy", "/avatar/parameters/ps_uz"):
                idx = {"ps_ux": 0, "ps_uy": 1, "ps_uz": 2}[address.rsplit("/", 1)[-1]]
                self._recv_up_vec[idx] = float(val)
                pose_vector_changed = True
                updated = True

            snapshot = (
                dataclasses.replace(self.state)
                if updated and not pose_vector_changed
                else None
            )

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
                for addr, args in decode_osc_packet(data):
                    self.handle_incoming_osc(addr, args)
            except socket.timeout:
                continue
            except OSError:
                break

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
        try:
            self._tx_sock.close()
        except OSError:
            pass


CameraController = VRCPrismOSCController
