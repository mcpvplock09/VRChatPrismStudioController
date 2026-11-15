from __future__ import annotations

import unittest

import numpy as np

from ai.aesthetic import AestheticPredictorEngine
from core.camera.types import FocusMode
from core.i18n import Translator
from core.preview.renderer import (
    render_camera_overlays,
    render_integral_dual_preview,
)
from core.preview.types import GuideLineType, OverlaySettings
from ui.theme import ThemeMode, resolve_obs_palette


class PreviewTests(unittest.TestCase):
    @staticmethod
    def _has_green_focus_box(frame: np.ndarray) -> bool:
        return bool(
            np.any(
                np.all(
                    frame == np.array((40, 255, 120), dtype=np.uint8),
                    axis=2,
                )
            )
        )

    def test_builtin_aesthetic_evaluator_does_not_require_model(self) -> None:
        frame = np.full((90, 160, 3), 120, dtype=np.uint8)
        engine = AestheticPredictorEngine()
        result = engine.evaluate_frame(frame)
        self.assertGreaterEqual(result.total_score, 1.0)
        self.assertIsNone(result.neural_score)

    def test_overlay_renderer_returns_writable_rgb_canvas(self) -> None:
        frame = np.full((360, 640, 3), 80, dtype=np.uint8)
        translator = Translator("zh-TW")
        result = render_camera_overlays(
            frame,
            OverlaySettings(),
            focal_mm=50.0,
            aperture_f=2.8,
            focus_mode_str=translator.translate("camera.focus.point_af"),
            world_name="Test World",
            world_id="wrld_11111111-2222-3333-4444-555555555555",
            target_width=860,
            target_height=440,
            palette=resolve_obs_palette(ThemeMode.OBS_YAMI_DARK),
            language=translator.language,
            translate=translator.translate,
        )
        self.assertEqual(result.shape, (440, 860, 3))
        self.assertTrue(result.flags.writeable)
        self.assertGreater(int(result.sum()), 0)

    def test_localized_point_af_draws_persistent_focus_box(self) -> None:
        frame = np.full((360, 640, 3), 80, dtype=np.uint8)
        translator = Translator("zh-TW")
        settings = OverlaySettings(
            show_histogram=False,
            guide_type=GuideLineType.NONE,
            dual_view_0_and_90=False,
            show_hud_info=False,
        )

        result = render_camera_overlays(
            frame,
            settings,
            focus_mode_str=translator.translate("camera.focus.point_af"),
            focus_mode=FocusMode.POINT_AF,
            focus_point_xy=(0.4, -0.3),
            focus_box_active=True,
            target_width=640,
            target_height=360,
            language=translator.language,
            translate=translator.translate,
        )

        self.assertTrue(self._has_green_focus_box(result))

    def test_automatic_focus_modes_do_not_draw_focus_box(self) -> None:
        frame = np.full((360, 640, 3), 80, dtype=np.uint8)
        settings = OverlaySettings(
            show_histogram=False,
            guide_type=GuideLineType.NONE,
            dual_view_0_and_90=False,
            show_hud_info=False,
        )

        result = render_camera_overlays(
            frame,
            settings,
            focus_mode=FocusMode.FACE_DETECTION,
            focus_point_xy=(0.4, -0.3),
            focus_box_active=True,
            target_width=640,
            target_height=360,
        )

        self.assertFalse(self._has_green_focus_box(result))

    def test_integral_dual_preview_keeps_sources_distinct(self) -> None:
        viewfinder = np.full((90, 160, 3), (20, 160, 220), dtype=np.uint8)
        captured = np.full((90, 160, 3), (230, 60, 40), dtype=np.uint8)
        settings = OverlaySettings(
            show_histogram=False,
            guide_type=GuideLineType.NONE,
            show_hud_info=False,
            dual_view_0_and_90=False,
        )
        result = render_integral_dual_preview(
            viewfinder,
            captured,
            settings,
            main_is_viewfinder=True,
            pip_visible=True,
            target_width=640,
            target_height=360,
        )
        self.assertEqual(result.shape, (360, 640, 3))
        self.assertEqual(tuple(result[180, 160]), (20, 160, 220))
        from core.preview.types import LAST_VIEWPORT_RECTS

        self.assertTrue(LAST_VIEWPORT_RECTS.integral_mode)
        x, y, width, height = LAST_VIEWPORT_RECTS.pip_rect
        self.assertGreater(width, 0)
        self.assertGreater(height, 0)
        pixel = result[
            y + min(height - 8, 24 + max(1, (height - 24) // 2)),
            x + width // 2,
        ]
        self.assertGreater(int(pixel[0]), int(pixel[2]))


if __name__ == "__main__":
    unittest.main()
