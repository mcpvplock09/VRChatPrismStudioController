from __future__ import annotations

import dataclasses
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

from ai_service.camera_control import CameraCommandArbiter
from ai_service.features import FeaturePipeline
from ai_service.model_registry import ModelRegistry
from ai_service.protocol import (
    CameraAction,
    CameraRestorePoint,
    CameraSnapshot,
    FrameMessage,
    decode_message,
    make_message,
)
from ai_service.shared_frame import SharedFrameReader, SharedFrameWriter
from ai_service.trajectory import TrajectoryLogger


@dataclasses.dataclass
class FakeCameraState:
    pos_x: float = 0.0
    pos_y: float = 1.5
    pos_z: float = 2.0
    pitch_deg: float = 0.0
    yaw_deg: float = 180.0
    roll_deg: float = 0.0
    zoom_radial: float = 0.38
    aperture_radial: float = 0.62
    exposure_radial: float = 0.5


class FakeCameraController:
    def __init__(self) -> None:
        self.state = FakeCameraState()
        self.point_sends = 0
        self.property_sends = 0

    def set_pose(self, **values: float) -> None:
        if "pos_x" in values:
            self.state.pos_x = float(values["pos_x"])
        if "pos_y" in values:
            self.state.pos_y = float(values["pos_y"])
        if "pos_z" in values:
            self.state.pos_z = float(values["pos_z"])
        if "pitch_deg" in values:
            self.state.pitch_deg = float(values["pitch_deg"])
        if "yaw_deg" in values:
            self.state.yaw_deg = float(values["yaw_deg"])
        if "roll_deg" in values:
            self.state.roll_deg = float(values["roll_deg"])

    def set_normalized_properties(
        self,
        zoom_radial: float | None = None,
        aperture_radial: float | None = None,
        exposure_radial: float | None = None,
        send_now: bool = True,
    ) -> None:
        if zoom_radial is not None:
            self.state.zoom_radial = float(zoom_radial)
        if aperture_radial is not None:
            self.state.aperture_radial = float(aperture_radial)
        if exposure_radial is not None:
            self.state.exposure_radial = float(exposure_radial)

    def send_camera_point(self, immediate: bool = True) -> int:
        self.point_sends += 1
        return 1

    def send_camera_properties(self, immediate: bool = True) -> int:
        self.property_sends += 1
        return 1


class ProtocolTests(unittest.TestCase):
    def test_round_trip_frame_message(self) -> None:
        frame = FrameMessage(
            frame_id=42,
            capture_ts=time.time(),
            camera_state_seq=7,
            slot_name="slot",
            slot_index=1,
            width=320,
            height=180,
            channels=3,
            original_width=1920,
            original_height=1080,
            sender="VRCSender1",
            camera=CameraSnapshot(x=1.0, yaw_deg=90.0),
            mode="auto",
        )
        restored = FrameMessage.from_dict(frame.to_dict())
        self.assertEqual(restored.frame_id, 42)
        self.assertEqual(restored.camera.x, 1.0)
        self.assertEqual(restored.mode, "auto")
        self.assertEqual(restored.camera.focus_mode, "Point AF")

    def test_restore_point_round_trip(self) -> None:
        restore = CameraRestorePoint.create(
            source="ai_server",
            score=8.2,
            model_name="insightface",
            camera=CameraSnapshot(
                focus_mode="Manual Focus",
                focus_radial=0.42,
                focus_x=0.2,
                focus_y=-0.1,
                focus_box_active=True,
            ),
            frame_id=9,
        )
        restored = CameraRestorePoint.from_dict(restore.to_dict())
        self.assertEqual(restored.source, "ai_server")
        self.assertEqual(restored.camera.focus_mode, "Manual Focus")
        self.assertEqual(restored.camera.focus_radial, 0.42)
        self.assertTrue(restored.camera.focus_box_active)

    def test_message_envelope(self) -> None:
        message = make_message("set_mode", mode="assist")
        message_type, payload = decode_message(message)
        self.assertEqual(message_type, "set_mode")
        self.assertEqual(payload["mode"], "assist")


class SharedFrameTests(unittest.TestCase):
    def test_acknowledgement_ring_round_trip(self) -> None:
        writer = SharedFrameWriter(slot_bytes=64 * 48 * 3, slot_count=3)
        reader = SharedFrameReader()
        try:
            frame = np.arange(64 * 48 * 3, dtype=np.uint8).reshape((48, 64, 3))
            slot = writer.acquire_slot()
            self.assertIsNotNone(slot)
            width, height, channels = writer.write(slot, 99, frame)
            restored = reader.read_rgb(slot.name, width, height, channels)
            self.assertTrue(np.array_equal(frame, restored))
            self.assertTrue(writer.acknowledge(99))
            self.assertFalse(writer.acknowledge(99))
        finally:
            reader.close()
            writer.close()


class CameraArbiterTests(unittest.TestCase):
    def test_manual_mode_never_applies_model_action(self) -> None:
        controller = FakeCameraController()
        arbiter = CameraCommandArbiter(controller)
        action = CameraAction(
            delta_rotation_deg=(1.0, 2.0, 0.0),
            confidence=0.9,
        )
        self.assertFalse(arbiter.propose(action))
        self.assertEqual(controller.point_sends, 0)

    def test_assist_requires_confirmation(self) -> None:
        controller = FakeCameraController()
        arbiter = CameraCommandArbiter(controller, min_command_interval_sec=0.0)
        arbiter.set_mode("assist")
        action = CameraAction(
            delta_position_m=(0.1, 0.0, 0.0),
            delta_rotation_deg=(1.0, 2.0, 0.0),
            zoom_delta=0.02,
            exposure_delta=0.01,
            confidence=0.9,
        )
        self.assertTrue(arbiter.propose(action))
        self.assertEqual(controller.point_sends, 0)
        self.assertTrue(arbiter.confirm_pending())
        self.assertEqual(controller.point_sends, 1)
        self.assertEqual(controller.property_sends, 1)
        self.assertGreater(controller.state.pos_x, 0.0)

    def test_manual_input_reclaims_auto_lease(self) -> None:
        controller = FakeCameraController()
        events: list[str] = []
        arbiter = CameraCommandArbiter(
            controller,
            on_event=lambda event: events.append(event.event_type),
        )
        arbiter.set_mode("auto")
        self.assertTrue(arbiter.lease_id)
        self.assertTrue(arbiter.note_manual_input())
        self.assertEqual(arbiter.mode, "manual")
        self.assertEqual(arbiter.lease_id, "")
        self.assertIn("manual_preempt", events)

    def test_manual_recommendation_is_visible_but_not_applied(self) -> None:
        controller = FakeCameraController()
        arbiter = CameraCommandArbiter(controller)
        action = CameraAction(
            delta_rotation_deg=(2.0, 0.0, 0.0),
            confidence=0.8,
        )
        self.assertTrue(arbiter.present_recommendation(action))
        self.assertEqual(controller.point_sends, 0)
        self.assertTrue(arbiter.snapshot()["has_recommendation"])

    def test_auto_action_is_rate_limited_and_stale_actions_are_rejected(self) -> None:
        controller = FakeCameraController()
        arbiter = CameraCommandArbiter(controller, min_command_interval_sec=0.0)
        arbiter.set_mode("auto")
        stale = CameraAction(
            delta_rotation_deg=(1.0, 0.0, 0.0),
            confidence=0.9,
            created_ts=0.0,
        )
        self.assertFalse(arbiter.propose(stale))
        action = CameraAction(
            delta_rotation_deg=(100.0, 0.0, 0.0),
            confidence=0.9,
        )
        self.assertTrue(arbiter.propose(action))
        self.assertLessEqual(controller.state.pitch_deg, 5.2 + 1e-6)

    def test_low_confidence_recommendation_is_blocked_in_auto(self) -> None:
        controller = FakeCameraController()
        arbiter = CameraCommandArbiter(controller, min_command_interval_sec=0.0)
        arbiter.set_mode("auto")
        action = CameraAction(
            delta_rotation_deg=(1.0, 0.0, 0.0),
            confidence=0.22,
            auto_safe=False,
        )
        self.assertFalse(arbiter.propose(action))
        self.assertEqual(controller.point_sends, 0)


class FeaturePipelineTests(unittest.TestCase):
    def test_synthetic_frame_produces_observation(self) -> None:
        pipeline = FeaturePipeline()
        y = np.linspace(0, 255, 240, dtype=np.float32)[:, None]
        x = np.linspace(0, 255, 320, dtype=np.float32)[None, :]
        frame = np.stack(
            [
                np.broadcast_to(x, (240, 320)),
                np.broadcast_to(y, (240, 320)),
                np.full((240, 320), 96.0),
            ],
            axis=-1,
        ).astype(np.uint8)
        observation, action = pipeline.analyze(frame, CameraSnapshot())
        self.assertIn("composition_score", observation)
        self.assertIn("backend_status", observation)
        self.assertIn("faces", observation)
        self.assertIsNotNone(action)
        assert action is not None
        self.assertFalse(action.auto_safe)
        self.assertIn("no_face", observation["suggestion_blockers"])


class TrajectoryTests(unittest.TestCase):
    def test_jsonl_preference_record(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            logger = TrajectoryLogger(temp_dir)
            self.assertTrue(logger.preference(12, "positive", "good composition"))
            files = list(Path(temp_dir).glob("trajectories-*.jsonl"))
            self.assertEqual(len(files), 1)
            text = files[0].read_text(encoding="utf-8")
            self.assertIn('"event":"preference"', text)
            self.assertIn('"frame_id":12', text)


class ModelRegistryTests(unittest.TestCase):
    def test_relocatable_model_root(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            (root / "siglip2-base-patch16-224").mkdir()
            (root / "siglip2-base-patch16-224" / "config.json").write_text("{}", "utf-8")
            (root / "insightface" / "models" / "buffalo_s").mkdir(parents=True)
            (root / "insightface" / "models" / "buffalo_s" / "det.onnx").write_bytes(b"x")
            (root / "pickscore-v1").mkdir()
            (root / "pickscore-v1" / "config.json").write_text("{}", "utf-8")
            (root / "pickscore-clip-processor").mkdir()
            (root / "pickscore-clip-processor" / "preprocessor_config.json").write_text(
                "{}",
                "utf-8",
            )
            (root / "hpsv2").mkdir()
            (root / "hpsv2" / "HPS_v2.1_compressed.pt").write_bytes(b"x")
            registry = ModelRegistry(root)
            with mock.patch.dict(
                "os.environ",
                {
                    **os.environ.copy(),
                    "VRC_PSC_SIGLIP2_MODEL": "D:/stale/models/siglip2",
                },
            ):
                values = registry.apply_to_environment()
            self.assertEqual(values["VRC_PSC_MODEL_ROOT"], root.as_posix())
            self.assertEqual(values["VRC_PSC_SIGLIP2_MODEL"], (root / "siglip2-base-patch16-224").as_posix())
            self.assertTrue(registry.model_exists("siglip2"))
            self.assertTrue(registry.model_exists("insightface"))
            self.assertTrue(registry.model_exists("hpsv2"))


if __name__ == "__main__":
    unittest.main()
