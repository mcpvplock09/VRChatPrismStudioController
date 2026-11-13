from __future__ import annotations

from types import SimpleNamespace
import unittest

from ui.main_window import DesktopApplication


class FakeVar:
    def __init__(self, value: object = 0) -> None:
        self.value = value

    def set(self, value: object) -> None:
        self.value = value


class FakeWidget:
    def __init__(self) -> None:
        self.cursor = ""

    def configure(self, **kwargs: object) -> None:
        self.cursor = str(kwargs.get("cursor", self.cursor))


class FakeCamera:
    def __init__(self) -> None:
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

    def test_ai_timeline_width_is_clamped_to_preview_space(self) -> None:
        self.assertEqual(
            DesktopApplication._clamp_timeline_width(420, 1200),
            420,
        )
        self.assertEqual(
            DesktopApplication._clamp_timeline_width(100, 1200),
            220,
        )
        self.assertEqual(
            DesktopApplication._clamp_timeline_width(1000, 1200),
            900,
        )

    def test_ai_is_busy_while_scan_or_model_request_is_active(self) -> None:
        self.app._pending_ai_request = False
        self.app._ai_scan_thread = None
        self.assertFalse(self.app._ai_is_busy())

        self.app._pending_ai_request = True
        self.assertTrue(self.app._ai_is_busy())

        self.app._pending_ai_request = False
        self.app._ai_scan_thread = SimpleNamespace(
            is_alive=lambda: True,
        )
        self.assertTrue(self.app._ai_is_busy())


if __name__ == "__main__":
    unittest.main()
