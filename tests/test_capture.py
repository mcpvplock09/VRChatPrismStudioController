from __future__ import annotations

import os
import time
import unittest

import numpy as np

from core.capture.types import DEFAULT_INTEGRAL_CROP, NormalizedCrop
from core.capture.window import crop_bgra_to_rgb, find_process_window
from core.spout2.receiver import Spout2FrameReceiver
from core.preview.types import ViewportSubRects


class CaptureTests(unittest.TestCase):
    def test_normalized_crop_clamps_and_orders_values(self) -> None:
        crop = NormalizedCrop.from_values((-1.0, 1.2, 2.0, -0.2))
        self.assertEqual(crop.as_tuple(), (0.0, 0.0, 1.0, 1.0))

        reversed_crop = NormalizedCrop.from_values((0.8, 0.7, 0.2, 0.1))
        self.assertLess(reversed_crop.left, reversed_crop.right)
        self.assertLess(reversed_crop.top, reversed_crop.bottom)

    def test_default_crop_maps_to_pixels_without_empty_rect(self) -> None:
        crop = NormalizedCrop.from_values(DEFAULT_INTEGRAL_CROP)
        x0, y0, x1, y1 = crop.pixel_rect(3840, 2160)
        self.assertEqual(x0, 2515)
        self.assertEqual(y0, 32)
        self.assertGreater(x1, x0)
        self.assertGreater(y1, y0)

    def test_bgra_crop_converts_to_rgb(self) -> None:
        bgra = np.zeros((10, 20, 4), dtype=np.uint8)
        bgra[:, :, 0] = 10
        bgra[:, :, 1] = 20
        bgra[:, :, 2] = 30
        bgra[:, :, 3] = 255
        rgb = crop_bgra_to_rgb(
            bgra,
            NormalizedCrop(0.25, 0.25, 0.75, 0.75),
        )
        self.assertEqual(rgb.shape, (6, 10, 3))
        self.assertEqual(tuple(rgb[0, 0]), (30, 20, 10))

    def test_integral_viewport_maps_focus_and_detects_inset(self) -> None:
        rects = ViewportSubRects(
            integral_mode=True,
            main_rect=(10, 20, 400, 200),
            pip_rect=(320, 30, 80, 50),
            main_is_viewfinder=True,
            pip_visible=True,
            main_valid=True,
        )
        self.assertEqual(rects.map_main_click_to_uv(210, 120), (0.5, 0.5))
        self.assertTrue(rects.pip_contains(350, 40))
        self.assertFalse(rects.pip_contains(100, 40))
        rects.main_is_viewfinder = False
        self.assertIsNone(rects.map_main_click_to_uv(210, 120))

    @unittest.skipUnless(os.name == "nt", "Windows-only window discovery")
    def test_missing_process_window_returns_none(self) -> None:
        self.assertIsNone(
            find_process_window("psc-definitely-missing-process.exe")
        )

    def test_disconnected_sender_dimensions_are_ignored(self) -> None:
        class FakeSpout:
            def receiveImage(self, *_args: object) -> bool:
                return True

            def isConnected(self) -> bool:
                return False

            def getSenderWidth(self) -> int:
                return 1920

            def getSenderHeight(self) -> int:
                return 1080

        receiver = Spout2FrameReceiver("Auto")
        receiver._spout = FakeSpout()
        receiver._last_sender_scan_ts = time.monotonic() + 60.0
        receiver.is_receiving_live = False

        receiver.receive_frame(
            focal_mm=50.0,
            aperture_f=2.8,
            camera_pose=(0.0, 1.5, 2.0, 0.0, 180.0, 0.0),
        )

        self.assertEqual((receiver.width, receiver.height), (640, 360))

    def test_successful_receive_is_accepted_even_if_is_connected_is_false(self) -> None:
        import numpy as np

        class FakeSpout:
            def receiveImage(self, buffer: object, *_args: object) -> bool:
                view = np.frombuffer(buffer, dtype=np.uint8)
                view[:] = 64
                return True

            def isConnected(self) -> bool:
                return False

            def isUpdated(self) -> bool:
                return False

            def getSenderWidth(self) -> int:
                return 640

            def getSenderHeight(self) -> int:
                return 360

        receiver = Spout2FrameReceiver("Auto")
        receiver._spout = FakeSpout()
        receiver._last_sender_scan_ts = time.monotonic() + 60.0
        receiver.is_receiving_live = False

        frame = receiver.receive_frame(
            focal_mm=50.0,
            aperture_f=2.8,
            camera_pose=(0.0, 1.5, 2.0, 0.0, 180.0, 0.0),
        )

        self.assertTrue(receiver.is_receiving_live)
        self.assertEqual(frame.shape[:2], (360, 640))
        self.assertEqual(int(frame[0, 0, 0]), 64)


if __name__ == "__main__":
    unittest.main()
