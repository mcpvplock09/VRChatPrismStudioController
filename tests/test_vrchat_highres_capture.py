from __future__ import annotations

import os
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace

from core.camera.adapters.virtual_lens2 import VL2Resolution
from core.camera.calibration import LensCalibrationConfig
from core.camera.highres_capture import (
    BRACKET_PRESET_OFFSETS_EV,
    CapturePhase,
    CaptureUpdate,
    HighresCaptureRequest,
    HighresCaptureSession,
    bracket_ev_options,
    bracket_offsets_for_preset,
    capture_offsets_in_order,
    infer_bracket_preset,
    normalize_bracket_offsets,
    photo_matches_resolution,
)
from core.camera.types import ClientCameraType
from ui.docks.vrchat import VrchatDockMixin
from ui.highres_capture import BracketExposurePanel, HighresResolutionMenu


class FakeScheduler:
    def __init__(self) -> None:
        self.callbacks: dict[str, tuple[int, object]] = {}
        self._next_id = 0

    def after(self, delay_ms: int, callback: object) -> str:
        self._next_id += 1
        token = f"after-{self._next_id}"
        self.callbacks[token] = (int(delay_ms), callback)
        return token

    def after_cancel(self, token: str) -> None:
        self.callbacks.pop(token, None)

    def run_delay(self, delay_ms: int) -> None:
        for token, (delay, callback) in list(self.callbacks.items()):
            if delay == delay_ms:
                self.callbacks.pop(token)
                callback()
                return
        raise AssertionError(f"No callback scheduled for {delay_ms} ms")


class FakeCamera:
    def __init__(
        self,
        *,
        resolution: VL2Resolution = VL2Resolution.QHD_1440P,
        radial: float = 0.6173,
    ) -> None:
        self.camera_type = ClientCameraType.VIRTUALLENS2
        self.calibration = LensCalibrationConfig()
        self.resolution = resolution
        self.radial = radial
        self.calls: list[tuple[str, object]] = []
        self.fail_next_radial = False

    def snapshot_vl2_capture_baseline(self) -> tuple[VL2Resolution, float, float]:
        return (
            self.resolution,
            self.radial,
            self.calibration.radial_to_exposure_ev(self.radial),
        )

    def set_vl2_resolution(
        self,
        resolution: object,
        send_now: bool = True,
    ) -> str:
        value = (
            resolution.value
            if isinstance(resolution, VL2Resolution)
            else str(resolution)
        )
        self.calls.append(("resolution", value))
        self.resolution = VL2Resolution(value)
        return value

    def set_exposure_radial(
        self,
        exposure_radial: float,
        send_now: bool = True,
    ) -> float:
        if self.fail_next_radial:
            self.fail_next_radial = False
            self.calls.append(("exposure-failed", exposure_radial))
            raise OSError("OSC unavailable")
        self.calls.append(("exposure", exposure_radial))
        self.radial = exposure_radial
        return exposure_radial

    def trigger_vrchat_capture(self) -> None:
        self.calls.append(("shutter", None))


class HighresCaptureSessionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.camera = FakeCamera()
        self.scheduler = FakeScheduler()
        self.updates = []
        self.session = HighresCaptureSession(
            self.camera,
            self.camera.calibration,
            self.scheduler,
            on_update=self.updates.append,
        )
        self.temp_dir = tempfile.TemporaryDirectory()
        self.photo = Path(self.temp_dir.name) / "photo.png"
        self.photo.touch()

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def _run_until_waiting(self) -> None:
        self.scheduler.run_delay(self.session.settle_ms)
        self.scheduler.run_delay(self.session.settle_ms)
        self.assertEqual(self.session.update.phase, CapturePhase.WAITING)

    def _complete_current(self, width: int = 7680, height: int = 4320) -> bool:
        return self.session.accept_photo(self.photo, width, height)

    def test_request_and_config_normalization_use_third_stop_values(self) -> None:
        self.assertEqual(len(bracket_ev_options()), 19)
        self.assertEqual(
            BRACKET_PRESET_OFFSETS_EV["standard"],
            (-1.0, 0.0, 1.0),
        )
        self.assertEqual(
            BRACKET_PRESET_OFFSETS_EV["high_contrast"],
            (-2.0, 0.0, 2.0),
        )
        self.assertEqual(
            BRACKET_PRESET_OFFSETS_EV["fine"],
            (-2.0, -1.0, 0.0, 1.0, 2.0),
        )
        self.assertEqual(
            bracket_offsets_for_preset(
                "custom",
                (-0.333333, 0.0, 0.333333),
            ),
            (-0.333333, 0.0, 0.333333),
        )
        self.assertEqual(
            infer_bracket_preset((-2.0, 0.0, 2.0)),
            "high_contrast",
        )
        self.assertEqual(
            capture_offsets_in_order((-1.0, 0.0, 1.0)),
            (0.0, -1.0, 1.0),
        )
        self.assertEqual(
            capture_offsets_in_order((-2.0, 2.0)),
            (-2.0, 2.0),
        )
        self.assertTrue(
            photo_matches_resolution(
                2160,
                3840,
                VL2Resolution.UHD_4K_2160P,
            )
        )
        self.assertTrue(
            photo_matches_resolution(
                3840,
                2160,
                VL2Resolution.UHD_4K_2160P,
            )
        )
        self.assertFalse(
            photo_matches_resolution(
                1920,
                1080,
                VL2Resolution.UHD_4K_2160P,
            )
        )
        self.assertEqual(
            normalize_bracket_offsets([1, -1.0, 0, 0.3333]),
            (-1.0, 0.0, 0.333333, 1.0),
        )
        with self.assertRaises(ValueError):
            HighresCaptureRequest(VL2Resolution.UHD_8K_4320P, ())
        with self.assertRaises(ValueError):
            HighresCaptureRequest(VL2Resolution.UHD_8K_4320P, (0.0, 0.0))

    def test_bracket_uses_manual_exposure_as_base_and_restores_raw_value(
        self,
    ) -> None:
        baseline_radial = self.camera.radial
        baseline_ev = self.camera.calibration.radial_to_exposure_ev(
            baseline_radial
        )
        request = HighresCaptureRequest(
            VL2Resolution.UHD_8K_4320P,
            (-1.0, 0.0, 1.0),
        )
        self.assertTrue(self.session.start(request))
        expected_targets = (
            baseline_ev,
            baseline_ev - 1.0,
            baseline_ev + 1.0,
        )
        orientations = (
            (4320, 7680),  # Portrait photos come out with swapped pixels.
            (7680, 4320),
            (4320, 7680),
        )

        for index, target_ev in enumerate(expected_targets):
            self._run_until_waiting()
            self.assertEqual(self.camera.calls[-1], ("shutter", None))
            expected_radial = (
                baseline_radial
                if index == 0
                else self.camera.calibration.exposure_ev_to_radial(target_ev)
            )
            self.assertAlmostEqual(self.camera.radial, expected_radial, places=9)
            width, height = orientations[index]
            self.assertEqual(
                self.session.photo_context_for(width, height).exposure_ev,
                target_ev,
            )
            # Simulate VirtualLens2 resetting itself and another controller
            # changing exposure while the file is being written.
            self.camera.resolution = VL2Resolution.FHD_1080P
            self.camera.radial = 0.125
            self.assertTrue(self._complete_current(width, height))
            if index < 2:
                self.assertTrue(self.session.is_active)
                self.assertNotIn(
                    ("resolution", VL2Resolution.QHD_1440P.value),
                    self.camera.calls,
                )
                self.assertEqual(
                    self.camera.calls[-2],
                    ("resolution", VL2Resolution.UHD_8K_4320P.value),
                )
                next_rv = self.camera.calibration.exposure_ev_to_radial(
                    expected_targets[index + 1]
                )
                self.assertAlmostEqual(self.camera.radial, next_rv, places=9)

        self.assertFalse(self.session.is_active)
        self.assertEqual(self.session.update.completed_count, 3)
        self.assertEqual(self.camera.resolution, VL2Resolution.QHD_1440P)
        self.assertEqual(self.camera.radial, baseline_radial)
        self.assertEqual(
            self.camera.calls[-2:],
            [
                ("exposure", baseline_radial),
                ("resolution", VL2Resolution.QHD_1440P.value),
            ],
        )
        self.assertEqual(
            self.camera.calls.count(
                ("resolution", VL2Resolution.QHD_1440P.value)
            ),
            1,
        )

    def test_second_session_uses_the_new_manual_baseline(self) -> None:
        request = HighresCaptureRequest.single(VL2Resolution.UHD_4K_2160P)
        self.assertTrue(self.session.start(request))
        self._run_until_waiting()
        self.assertTrue(self._complete_current(3840, 2160))
        self.camera.radial = 0.23791
        new_base = self.camera.calibration.radial_to_exposure_ev(self.camera.radial)

        self.assertTrue(self.session.start(request))
        self._run_until_waiting()
        self.assertEqual(self.session.update.shot.exposure_ev, new_base)
        self.assertEqual(self.camera.radial, 0.23791)
        self.assertTrue(self._complete_current(3840, 2160))
        self.assertEqual(self.camera.radial, 0.23791)

    def test_cancel_and_timeout_restore_both_values_and_reject_late_photo(self) -> None:
        request = HighresCaptureRequest.single(VL2Resolution.UHD_8K_4320P)
        self.assertTrue(self.session.start(request))
        self._run_until_waiting()
        self.assertTrue(self.session.cancel())
        self.assertFalse(self.session.is_active)
        self.assertEqual(self.camera.resolution, VL2Resolution.QHD_1440P)
        self.assertEqual(self.camera.radial, 0.6173)
        self.assertFalse(self._complete_current())
        self.assertEqual(self.scheduler.callbacks, {})

        self.assertTrue(self.session.start(request))
        self._run_until_waiting()
        self.scheduler.run_delay(self.session.timeout_ms)
        self.assertEqual(self.session.update.phase, CapturePhase.TIMEOUT)
        self.assertEqual(self.camera.resolution, VL2Resolution.QHD_1440P)
        self.assertEqual(self.camera.radial, 0.6173)
        self.assertFalse(self._complete_current())

    def test_failed_restore_still_attempts_the_other_setting(self) -> None:
        request = HighresCaptureRequest.single(VL2Resolution.UHD_4K_2160P)
        self.assertTrue(self.session.start(request))
        self._run_until_waiting()
        self.camera.fail_next_radial = True
        self.assertTrue(self._complete_current(3840, 2160))
        self.assertEqual(self.session.update.phase, CapturePhase.COMPLETED)
        self.assertEqual(len(self.session.update.restore_errors), 1)
        self.assertIn("exposure", self.session.update.restore_errors[0])
        self.assertEqual(self.camera.resolution, VL2Resolution.QHD_1440P)

    def test_created_file_advances_before_the_image_is_readable(self) -> None:
        baseline_radial = self.camera.radial
        baseline_ev = self.camera.calibration.radial_to_exposure_ev(
            baseline_radial
        )
        request = HighresCaptureRequest(
            VL2Resolution.UHD_8K_4320P,
            (-1.0, 0.0, 1.0),
        )
        self.assertTrue(self.session.start(request))
        self._run_until_waiting()
        path = (
            Path(self.temp_dir.name)
            / "VRChat_2026-12-15_12-00-00.000_7680x4320.png"
        )
        path.touch()  # Zero bytes: VRChat has created it but is still writing.

        context = self.session.photo_context_for_file(path)
        self.assertIsNotNone(context)
        self.assertEqual(context.shot_index, 1)
        self.assertEqual(context.delta_ev, 0.0)
        self.assertEqual(context.exposure_ev, baseline_ev)
        self.assertTrue(self.session.accept_photo_file(path))
        self.assertTrue(self.session.is_active)
        self.assertTrue(self.session.was_accepted(path))
        self.assertEqual(self.session.update.completed_count, 1)
        self.assertEqual(self.session.update.shot.index, 2)
        self.assertEqual(self.session.update.shot.delta_ev, -1.0)
        self.assertAlmostEqual(
            self.camera.radial,
            self.camera.calibration.exposure_ev_to_radial(baseline_ev - 1.0),
            places=9,
        )
        self.assertTrue(self.scheduler.callbacks)

    def test_wrong_size_and_old_photos_are_ignored(self) -> None:
        request = HighresCaptureRequest.single(VL2Resolution.UHD_8K_4320P)
        self.assertTrue(self.session.start(request))
        self._run_until_waiting()
        self.assertFalse(self._complete_current(3840, 2160))
        self.assertTrue(self.session.is_active)
        old = Path(self.temp_dir.name) / "old.png"
        old.touch()
        old_time = time.time() - 10.0
        os.utime(old, (old_time, old_time))
        self.assertFalse(self.session.accept_photo(old, 7680, 4320))
        self.assertTrue(self.session.is_active)


class BracketPanelValidationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.panel = BracketExposurePanel.__new__(BracketExposurePanel)
        self.panel.app = SimpleNamespace(
            camera=SimpleNamespace(calibration=LensCalibrationConfig()),
            tr=lambda key, **values: f"{key}:{values}",
        )

    def test_bracket_requires_two_offsets_and_checks_the_live_base(self) -> None:
        self.assertIn(
            "vrchat.highres_need_two",
            self.panel._validation_message(1.7, (0.0,)),
        )
        self.assertIsNone(self.panel._validation_message(1.7, (-1.0, 0.0)))
        out_of_range = self.panel._validation_message(
            2.9,
            (0.0, 0.333333),
        )
        self.assertIn("vrchat.highres_out_of_range", out_of_range)
        self.assertIn("+0.33 EV", out_of_range)

    def test_custom_draft_is_applied_only_on_complete_and_cancel_discards_it(
        self,
    ) -> None:
        class FakeVar:
            def __init__(self, value: bool) -> None:
                self.value = value

            def get(self) -> bool:
                return self.value

        class FakeFrame:
            removed = False

            def grid_remove(self) -> None:
                self.removed = True

        panel = BracketExposurePanel.__new__(BracketExposurePanel)
        saved = 0
        camera_config = SimpleNamespace(
            exposure_bracket_preset="standard",
            exposure_bracket_offsets_ev=(-1.0, 0.0, 1.0),
        )

        def schedule_save() -> None:
            nonlocal saved
            saved += 1

        panel.app = SimpleNamespace(
            config=SimpleNamespace(camera=camera_config),
            camera=SimpleNamespace(
                calibration=LensCalibrationConfig(),
                current_exposure_ev=0.7,
            ),
            highres_capture_session=SimpleNamespace(
                is_active=False,
                baseline=None,
            ),
            tr=lambda key, **values: key,
            _schedule_save=schedule_save,
        )
        options = bracket_ev_options()
        panel.offset_vars = {
            offset: FakeVar(offset in (-1.0, 0.0)) for offset in options
        }
        panel.custom_editor_frame = FakeFrame()
        panel._editing_custom = True
        panel._mode_before_edit = "high_contrast"
        panel._mode = "high_contrast"
        panel._refresh_values = lambda: None

        panel._finish_custom()
        self.assertEqual(
            camera_config.exposure_bracket_offsets_ev,
            (-1.0, 0.0),
        )
        self.assertEqual(camera_config.exposure_bracket_preset, "custom")
        self.assertFalse(panel._editing_custom)
        self.assertEqual(saved, 1)

        panel.offset_vars[0.333333].value = True
        panel._editing_custom = True
        panel._mode_before_edit = "standard"
        panel._mode = "standard"
        panel._cancel_custom()
        self.assertFalse(panel._editing_custom)
        self.assertEqual(panel._mode, "standard")
        self.assertEqual(
            camera_config.exposure_bracket_offsets_ev,
            (-1.0, 0.0),
        )
        self.assertEqual(saved, 1)


class VirtualLens2FeatureCategoryTests(unittest.TestCase):
    class FakeFeatures:
        def __init__(self) -> None:
            self.visible = False
            self.text = ""

        def grid(self) -> None:
            self.visible = True

        def grid_remove(self) -> None:
            self.visible = False

        def configure(self, **values: object) -> None:
            self.text = str(values.get("text", self.text))

    class FakeMenu:
        def __init__(self) -> None:
            self.enabled = True
            self.refresh_calls = 0

        def set_enabled(self, enabled: bool) -> None:
            self.enabled = enabled

        def refresh(self) -> None:
            self.refresh_calls += 1

    class FakeButton:
        def __init__(self) -> None:
            self.text = ""

        def configure(self, **values: object) -> None:
            self.text = str(values.get("text", self.text))

    def _dock(self, camera_type: ClientCameraType) -> VrchatDockMixin:
        dock = VrchatDockMixin.__new__(VrchatDockMixin)
        dock.camera = SimpleNamespace(camera_type=camera_type)
        dock.vl2_features_frame = self.FakeFeatures()
        dock.highres_resolution_menu = self.FakeMenu()
        dock.bracket_capture_button = self.FakeButton()
        dock.highres_capture_session = SimpleNamespace(
            is_active=False,
            update=CaptureUpdate(),
        )
        dock._highres_capture_button_visible = False
        dock._highres_capture_busy = False
        dock.tr = lambda key, **values: key.format(**values)
        return dock

    def test_category_is_hidden_outside_virtual_lens2_and_restored_inside(self) -> None:
        dock = self._dock(ClientCameraType.VRCLENS)
        dock._refresh_highres_capture_control()
        self.assertFalse(dock.vl2_features_frame.visible)
        self.assertFalse(dock.highres_resolution_menu.enabled)

        dock.camera.camera_type = ClientCameraType.VIRTUALLENS2
        dock._refresh_highres_capture_control()
        self.assertTrue(dock.vl2_features_frame.visible)
        self.assertTrue(dock.highres_resolution_menu.enabled)
        self.assertEqual(
            dock.vl2_features_frame.text,
            "vrchat.vl2_features",
        )
        self.assertEqual(
            dock.bracket_capture_button.text,
            "vrchat.exposure_bracket",
        )


class HighresResolutionMenuTests(unittest.TestCase):
    class FakeButton:
        def __init__(self) -> None:
            self.values: dict[str, object] = {}

        def winfo_exists(self) -> bool:
            return True

        def configure(self, **values: object) -> None:
            self.values.update(values)

    def test_checked_item_uses_accent_while_other_item_uses_theme_hover(self) -> None:
        menu = HighresResolutionMenu.__new__(HighresResolutionMenu)
        buttons = {
            "4k": self.FakeButton(),
            "8k": self.FakeButton(),
        }
        menu.item_buttons = buttons
        menu.app = SimpleNamespace(
            config=SimpleNamespace(
                camera=SimpleNamespace(highres_capture_resolution="8k")
            ),
            tr=lambda key: key,
        )

        menu._refresh_items()

        self.assertEqual(buttons["8k"].values["style"], "Accent.TButton")
        self.assertTrue(
            str(buttons["8k"].values["text"]).startswith("✓")
        )
        self.assertEqual(buttons["4k"].values["style"], "TButton")
        self.assertFalse(
            str(buttons["4k"].values["text"]).startswith("✓")
        )


if __name__ == "__main__":
    unittest.main()
