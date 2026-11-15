from __future__ import annotations

import unittest

import numpy as np

from ai.auto_framing import AIAutoFramingController
from ai.aesthetic import AestheticPredictorEngine
from core.camera.controller import CameraController
from core.camera.types import ClientCameraType


class AutoFramingTests(unittest.TestCase):
    def test_integral_frame_provider_replaces_spout_source(self) -> None:
        controller = CameraController(
            sender_port=0,
            listen_port=0,
            camera_type=ClientCameraType.INTEGRAL,
        )
        frames = [
            np.full((90, 160, 3), (30, 120, 210), dtype=np.uint8)
        ]
        calls = 0

        def provider():
            nonlocal calls
            calls += 1
            return frames[-1]

        try:
            framer = AIAutoFramingController(
                osc_controller=controller,
                frame_provider=provider,
                aesthetic_engine=AestheticPredictorEngine(),
                duration_sec=1.0,
            )
            result = framer.execute_auto_framing_capture(
                num_steps=1,
                step_dwell_sec=0.0,
                shutter_settle_sec=0.0,
            )
            self.assertIsNotNone(result)
            self.assertEqual(calls, 1)
        finally:
            controller.stop()

    def test_missing_viewfinder_frame_stops_ai(self) -> None:
        controller = CameraController(
            sender_port=0,
            listen_port=0,
            camera_type=ClientCameraType.INTEGRAL,
        )
        try:
            framer = AIAutoFramingController(
                osc_controller=controller,
                frame_provider=lambda: None,
                aesthetic_engine=AestheticPredictorEngine(),
                duration_sec=1.0,
            )
            result = framer.execute_auto_framing_capture(
                num_steps=1,
                step_dwell_sec=0.0,
                shutter_settle_sec=0.0,
            )
            self.assertIsNone(result)
            self.assertEqual(
                framer.status_overlay_text,
                "ai.viewfinder_unavailable",
            )
        finally:
            controller.stop()


if __name__ == "__main__":
    unittest.main()
