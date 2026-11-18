from __future__ import annotations

import socket
import unittest

from core.camera.calibration import LensCalibrationConfig
from core.camera.controller import CameraController
from core.camera.osc_codec import decode_osc_packet, encode_osc_message
from core.camera.registry import CAMERA_ADAPTERS
from core.camera.types import (
    CameraSettings,
    ClientCameraType,
    FocusMode,
)
from core.math_utils import euler_unity_to_vectors


class NullSocket:
    def sendto(self, _payload: bytes, _target: tuple[str, int]) -> int:
        return 0

    def close(self) -> None:
        pass


class RecordingSocket(NullSocket):
    def __init__(self) -> None:
        self.payloads: list[bytes] = []

    def sendto(self, payload: bytes, _target: tuple[str, int]) -> int:
        self.payloads.append(payload)
        return len(payload)


class CameraTests(unittest.TestCase):
    def test_send_parameters_uses_one_ordered_bundle(self) -> None:
        controller = CameraController(sender_port=0, listen_port=0)
        controller._tx_sock.close()
        recorder = RecordingSocket()
        controller._tx_sock = recorder  # type: ignore[assignment]
        count = controller.send_parameters(
            [
                (
                    "/avatar/parameters/LightLimitChanger/"
                    "System/ParameterSyncerValue",
                    0.5,
                ),
                (
                    "/avatar/parameters/LightLimitChanger/"
                    "System/ParameterSyncerIndex",
                    7,
                ),
            ]
        )
        self.assertEqual(count, 2)
        decoded = decode_osc_packet(recorder.payloads[0])
        self.assertEqual(
            [address for address, _args in decoded],
            [
                "/avatar/parameters/LightLimitChanger/"
                "System/ParameterSyncerValue",
                "/avatar/parameters/LightLimitChanger/"
                "System/ParameterSyncerIndex",
            ],
        )
        controller.stop()

    def test_osc_round_trip(self) -> None:
        packet = encode_osc_message("/avatar/parameters/test", 1.25, 7, True)
        address, arguments = decode_osc_packet(packet)[0]
        self.assertEqual(address, "/avatar/parameters/test")
        self.assertAlmostEqual(arguments[0], 1.25)
        self.assertEqual(arguments[1:], [7, True])

    def test_stable_enum_values(self) -> None:
        self.assertEqual(ClientCameraType.VIRTUALLENS2.value, "virtual_lens2")
        self.assertEqual(FocusMode.POINT_AF.value, "point_af")

    def test_point_af_focus_point_stays_active_until_other_mode(self) -> None:
        controller = CameraController(sender_port=0, listen_port=0)
        controller._tx_sock.close()
        controller._tx_sock = NullSocket()  # type: ignore[assignment]
        controller.set_focus_mode(FocusMode.POINT_AF, send_now=False)
        result = controller.set_focus_point_uv(0.75, 0.25, send_now=False)

        self.assertEqual(result, (0.5, 0.5))
        self.assertTrue(controller.state.focus_box_active)
        controller.set_focus_mode(FocusMode.FACE_DETECTION, send_now=False)
        self.assertFalse(controller.state.focus_box_active)
        self.assertIsNone(
            controller.set_focus_point_uv(0.2, 0.8, send_now=False)
        )
        controller.stop()

    def test_vertical_osc_round_trip_then_up_preserves_horizontal_pose(self) -> None:
        controller = CameraController(sender_port=0, listen_port=0)
        controller._tx_sock.close()
        controller._tx_sock = NullSocket()  # type: ignore[assignment]
        forward, up = euler_unity_to_vectors(90.0, 180.0, -8.0)
        incoming = (
            ("/avatar/parameters/ps_rx", forward[0]),
            ("/avatar/parameters/ps_ry", forward[1]),
            ("/avatar/parameters/ps_rz", forward[2]),
            ("/avatar/parameters/ps_ux", up[0]),
            ("/avatar/parameters/ps_uy", up[1]),
            ("/avatar/parameters/ps_uz", up[2]),
        )
        for address, value in incoming:
            controller.handle_incoming_osc(address, [value])
        controller._flush_pose_vectors()

        state = controller.snapshot()
        self.assertAlmostEqual(state.pitch_deg, 90.0, places=5)
        self.assertAlmostEqual(state.yaw_deg, 180.0, places=5)
        self.assertAlmostEqual(state.roll_deg, -8.0, places=5)

        sensitivity = (
            controller.hotkey_config.mouse_sensitivity
            * controller.current_sensitivity
        )
        controller.apply_mouse_look(360.0 / sensitivity, 0.0, send_now=False)
        controller.apply_mouse_look(0.0, -10.0 / sensitivity, send_now=False)

        state = controller.snapshot()
        self.assertAlmostEqual(state.pitch_deg, 80.0, places=5)
        self.assertAlmostEqual(state.yaw_deg, 180.0, places=5)
        self.assertAlmostEqual(state.roll_deg, -8.0, places=5)
        controller.stop()

    def test_vertical_mouse_control_does_not_change_roll_or_yaw(self) -> None:
        controller = CameraController(sender_port=0, listen_port=0)
        controller._tx_sock.close()
        controller._tx_sock = NullSocket()  # type: ignore[assignment]
        controller.state.pitch_deg = 90.0
        controller.state.yaw_deg = 180.0
        controller.state.roll_deg = 0.0

        controller.apply_mouse_look(500.0, 0.0, send_now=True)
        controller.apply_mouse_look(-700.0, 0.0, send_now=True)
        echo_forward, echo_up = euler_unity_to_vectors(89.9, 250.0, 30.0)
        incoming = (
            ("/avatar/parameters/ps_rx", echo_forward[0]),
            ("/avatar/parameters/ps_ry", echo_forward[1]),
            ("/avatar/parameters/ps_rz", echo_forward[2]),
            ("/avatar/parameters/ps_ux", echo_up[0]),
            ("/avatar/parameters/ps_uy", echo_up[1]),
            ("/avatar/parameters/ps_uz", echo_up[2]),
        )
        for address, value in incoming:
            controller.handle_incoming_osc(address, [value])
        self.assertFalse(controller._flush_pose_vectors())
        state = controller.snapshot()

        self.assertAlmostEqual(state.pitch_deg, 90.0, places=6)
        self.assertAlmostEqual(state.yaw_deg, 180.0, places=6)
        self.assertAlmostEqual(state.roll_deg, 0.0, places=6)
        controller.stop()

    def test_profiles_cover_all_camera_types(self) -> None:
        self.assertEqual(set(CAMERA_ADAPTERS), set(ClientCameraType))

    def test_snapshot_and_atomic_settings(self) -> None:
        controller = CameraController(sender_port=0, listen_port=0)
        controller._tx_sock.close()
        controller._tx_sock = NullSocket()  # type: ignore[assignment]
        result = controller.apply_settings(
            CameraSettings(
                pos_x=1.0,
                yaw_deg=30.0,
                zoom_radial=0.5,
                aperture_radial=0.4,
                focus_mode=FocusMode.MANUAL_FOCUS,
            ),
            send_now=False,
        )
        self.assertEqual(result.pos_x, 1.0)
        self.assertEqual(result.yaw_deg, 30.0)
        self.assertEqual(result.focus_mode, FocusMode.MANUAL_FOCUS)
        snapshot = controller.snapshot()
        snapshot.pos_x = -100.0
        self.assertEqual(controller.snapshot().pos_x, 1.0)
        controller.stop()

    def test_calibration_is_monotonic(self) -> None:
        calibration = LensCalibrationConfig()
        focal_values = [
            calibration.radial_to_focal_mm(value / 10.0) for value in range(11)
        ]
        self.assertEqual(focal_values, sorted(focal_values))
        radial = calibration.focal_mm_to_radial(85.0)
        self.assertAlmostEqual(calibration.radial_to_focal_mm(radial), 85.0)

    def test_integral_stream_hides_ui_and_enables_spout(self) -> None:
        controller = CameraController(sender_port=0, listen_port=0)
        controller._tx_sock.close()
        recorder = RecordingSocket()
        controller._tx_sock = recorder  # type: ignore[assignment]
        try:
            controller.configure_integral_stream(True)
            messages = {
                address: arguments
                for payload in recorder.payloads
                for address, arguments in decode_osc_packet(payload)
            }
            self.assertEqual(
                messages["/usercamera/ShowUIInCamera"],
                [False],
            )
            self.assertEqual(messages["/usercamera/Streaming"], [True])
        finally:
            controller.stop()


if __name__ == "__main__":
    unittest.main()
