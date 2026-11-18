from __future__ import annotations

from types import SimpleNamespace
import unittest

from core.camera.types import ClientCameraType
from core.i18n import Translator
from core.preview.types import ViewportSubRects
from ui.main_window import DesktopApplication
from ui.widgets import (
    AdaptivePreviewWorkspace,
    CyclicPositionScale,
    PositionScale,
)


class FakeVar:
    def __init__(self, value: object = 0) -> None:
        self.value = value

    def get(self) -> object:
        return self.value

    def set(self, value: object) -> None:
        self.value = value


class FakeWidget:
    def __init__(self) -> None:
        self.cursor = ""

    def configure(self, **kwargs: object) -> None:
        self.cursor = str(kwargs.get("cursor", self.cursor))

    def focus_set(self) -> None:
        pass


class FakeScale:
    def __init__(
        self,
        *,
        region: str,
        mapped: float = 0.5,
        orient: str = "horizontal",
    ) -> None:
        self.region = region
        self.mapped = mapped
        self.orient = orient

    def identify(self, _x: float, _y: float) -> str:
        return self.region

    def get(self, _x: float | None = None, _y: float | None = None) -> float:
        return self.mapped

    def cget(self, key: str):
        if key == "from":
            return 0.0
        if key == "to":
            return 1.0
        if key == "orient":
            return self.orient
        raise KeyError(key)

    def winfo_width(self) -> int:
        return 101

    def winfo_height(self) -> int:
        return 101


class FakeCamera:
    def __init__(self) -> None:
        self.camera_type = ClientCameraType.INTEGRAL
        self.state = SimpleNamespace(zoom_radial=0.25, focus_mode=None)
        self.zoom_calls = 0
        self.sensitivity_calls = 0
        self.sensitivity = 1.0

    def apply_mouse_wheel_zoom(self, steps: float, _send_now: bool) -> float:
        self.zoom_calls += 1
        self.state.zoom_radial += steps * 0.04
        return 50.0

    def apply_ctrl_wheel_sensitivity(self, steps: float) -> float:
        self.sensitivity_calls += 1
        self.sensitivity += steps * 0.05
        return self.sensitivity


class UiInteractionTests(unittest.TestCase):
    def setUp(self) -> None:
        app = DesktopApplication.__new__(DesktopApplication)
        app.camera = FakeCamera()
        app._pressed_keys = {"w"}
        app._rmb_active = False
        app.zoom_var = FakeVar()
        app.focal_value_var = FakeVar()
        app.sensitivity_var = FakeVar()
        app.sensitivity_value_var = FakeVar()
        app.status_var = FakeVar()
        app.translator = SimpleNamespace(
            translate=lambda key, **values: f"{key}:{values.get('value', '')}"
        )
        app._schedule_save = lambda: None
        app._typing_in_entry = lambda: False
        app.video_label = FakeWidget()
        self.app = app

    @staticmethod
    def _event(*, ctrl: bool, num: int | None = None) -> SimpleNamespace:
        return SimpleNamespace(
            delta=0 if num else 120,
            num=num,
            state=0x0004 if ctrl else 0,
            widget=None,
        )

    def test_camera_controls_require_active_right_button(self) -> None:
        self.assertFalse(self.app._camera_controls_enabled())
        self.app._rmb_active = True
        self.assertTrue(self.app._camera_controls_enabled())
        self.app._end_camera_control()
        self.assertFalse(self.app._camera_controls_enabled())
        self.assertEqual(self.app._pressed_keys, set())
        self.assertEqual(self.app.video_label.cursor, "crosshair")

    def test_preview_wheel_focal_requires_right_button(self) -> None:
        self.app._on_preview_wheel(self._event(ctrl=False))
        self.assertEqual(self.app.camera.zoom_calls, 0)

        self.app._rmb_active = True
        self.app._on_preview_wheel(self._event(ctrl=False))
        self.assertEqual(self.app.camera.zoom_calls, 1)

    def test_ctrl_wheel_changes_sensitivity_anywhere_without_zoom(self) -> None:
        event = self._event(ctrl=True)
        self.app._on_preview_wheel(event)
        self.app._on_global_mouse_wheel(event)

        self.assertEqual(self.app.camera.zoom_calls, 0)
        self.assertEqual(self.app.camera.sensitivity_calls, 2)
        self.assertAlmostEqual(self.app.sensitivity_var.value, 1.1)
        self.assertEqual(self.app.sensitivity_value_var.value, "1.10x")

    def test_linux_wheel_button_numbers_are_supported(self) -> None:
        self.app._on_global_mouse_wheel(self._event(ctrl=True, num=4))
        self.assertEqual(self.app.camera.sensitivity_calls, 1)

    def test_dock_height_is_clamped_to_window_space(self) -> None:
        self.assertEqual(
            DesktopApplication._clamp_dock_height(300, 900),
            300,
        )
        self.assertEqual(
            DesktopApplication._clamp_dock_height(50, 900),
            96,
        )
        self.assertEqual(
            DesktopApplication._clamp_dock_height(800, 900),
            720,
        )

    def test_monitor_panel_width_is_clamped_to_window_space(self) -> None:
        self.assertEqual(
            DesktopApplication._clamp_monitor_panel_width(760, 1200),
            760,
        )
        self.assertEqual(
            DesktopApplication._clamp_monitor_panel_width(100, 1200),
            360,
        )
        self.assertEqual(
            DesktopApplication._clamp_monitor_panel_width(1000, 1200),
            780,
        )

    def test_monitor_cards_switch_horizontally_when_height_is_tight(self) -> None:
        self.assertTrue(
            DesktopApplication._monitor_controls_side_by_side(760, 310)
        )
        self.assertFalse(
            DesktopApplication._monitor_controls_side_by_side(760, 520)
        )
        self.assertFalse(
            DesktopApplication._monitor_controls_side_by_side(620, 310)
        )

    def test_language_selector_updates_translator_and_config(self) -> None:
        self.app.translator = Translator("zh-TW")
        self.app.language_var = FakeVar(
            self.app.translator.language_label("en")
        )
        self.app.config = SimpleNamespace(
            app=SimpleNamespace(language="auto")
        )
        refreshed: list[bool] = []
        self.app._refresh_texts = lambda: refreshed.append(True)
        self.app._on_language_change()
        self.assertEqual(self.app.config.app.language, "en")
        self.assertEqual(self.app.translator.language, "en")
        self.assertEqual(refreshed, [True])

    def test_clicking_integral_inset_swaps_and_does_not_set_focus(self) -> None:
        self.app._integral_main_is_viewfinder = True
        self.app._viewport_rects = ViewportSubRects(
            integral_mode=True,
            main_rect=(0, 0, 320, 180),
            pip_rect=(220, 10, 90, 60),
            pip_visible=True,
            main_is_viewfinder=True,
        )
        self.app._on_left_click_focus(SimpleNamespace(x=250, y=20))
        self.assertFalse(self.app._integral_main_is_viewfinder)
        self.assertEqual(self.app.status_var.value, "preview.integral.swapped:")

    def test_position_scale_uses_clicked_track_value(self) -> None:
        scale = FakeScale(region="trough", mapped=0.42)
        value = PositionScale._pointer_value(
            scale,  # type: ignore[arg-type]
            SimpleNamespace(x=50, y=10),
        )
        self.assertAlmostEqual(value, 0.42)

    def test_position_scale_interpolates_when_outside_track(self) -> None:
        horizontal = FakeScale(region="")
        horizontal_value = PositionScale._pointer_value(
            horizontal,  # type: ignore[arg-type]
            SimpleNamespace(x=25, y=10),
        )
        self.assertAlmostEqual(horizontal_value, 0.25)
        vertical = FakeScale(region="", orient="vertical")
        vertical_value = PositionScale._pointer_value(
            vertical,  # type: ignore[arg-type]
            SimpleNamespace(x=10, y=75),
        )
        self.assertAlmostEqual(vertical_value, 0.75)

    def test_cyclic_scale_wraps_only_after_crossing_an_edge(self) -> None:
        scale = FakeScale(region="")
        at_right = CyclicPositionScale._pointer_value(
            scale,  # type: ignore[arg-type]
            SimpleNamespace(x=100, y=10),
        )
        wrapped_right = CyclicPositionScale._pointer_value(
            scale,  # type: ignore[arg-type]
            SimpleNamespace(x=102, y=10),
        )
        wrapped_left = CyclicPositionScale._pointer_value(
            scale,  # type: ignore[arg-type]
            SimpleNamespace(x=-2, y=10),
        )
        self.assertAlmostEqual(at_right, 1.0)
        self.assertAlmostEqual(wrapped_right, 2.0 / 100.0)
        self.assertAlmostEqual(wrapped_left, 98.0 / 100.0)

    def test_adaptive_preview_breakpoints(self) -> None:
        self.assertEqual(AdaptivePreviewWorkspace.preview_width(900), 220)
        self.assertEqual(AdaptivePreviewWorkspace.preview_width(500), 180)
        self.assertEqual(AdaptivePreviewWorkspace.preview_width(387), 150)
        self.assertEqual(AdaptivePreviewWorkspace.BREAKPOINT, 360)


if __name__ == "__main__":
    unittest.main()
