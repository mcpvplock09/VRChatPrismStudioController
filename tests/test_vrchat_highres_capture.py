from __future__ import annotations

import unittest
from pathlib import Path
from types import SimpleNamespace

from core.camera.adapters.virtual_lens2 import VL2Resolution
from core.camera.types import ClientCameraType
from ui.docks.vrchat import (
    HIGHRES_CAPTURE_SETTLE_MS,
    HIGHRES_CAPTURE_TIMEOUT_MS,
    VrchatDockMixin,
)


class FakeStatus:
    def __init__(self) -> None:
        self.value = ""

    def set(self, value: str) -> None:
        self.value = value


class FakeButton:
    def __init__(self) -> None:
        self.state: tuple[str, ...] | None = None
        self.pack_calls: list[dict[str, object]] = []
        self.pack_forget_calls = 0

    def configure(self, **kwargs: object) -> None:
        state = kwargs.get("state")
        self.state = tuple(state) if state is not None else None

    def pack(self, **kwargs: object) -> None:
        self.pack_calls.append(kwargs)

    def pack_forget(self) -> None:
        self.pack_forget_calls += 1


class FakeMenu:
    def __init__(self) -> None:
        self.labels: dict[int, str] = {}

    def entryconfigure(self, index: int, **kwargs: object) -> None:
        self.labels[index] = str(kwargs.get("label", ""))


class FakeRoot:
    def __init__(self) -> None:
        self.callbacks: dict[str, tuple[int, object]] = {}
        self._next_id = 0

    def after(self, delay_ms: int, callback: object) -> str:
        self._next_id += 1
        after_id = f"after-{self._next_id}"
        self.callbacks[after_id] = (int(delay_ms), callback)
        return after_id

    def after_cancel(self, after_id: str) -> None:
        self.callbacks.pop(after_id, None)

    def run_delay(self, delay_ms: int) -> None:
        for after_id, (delay, callback) in list(self.callbacks.items()):
            if delay == delay_ms:
                self.callbacks.pop(after_id)
                callback()
                return
        raise AssertionError(f"No callback scheduled for {delay_ms}ms")


class FakeCamera:
    def __init__(self) -> None:
        self.camera_type = ClientCameraType.VIRTUALLENS2
        self.resolution_calls: list[VL2Resolution] = []
        self.capture_calls = 0

    def set_vl2_resolution(
        self,
        resolution: VL2Resolution,
        send_now: bool = True,
    ) -> str:
        self.resolution_calls.append(resolution)
        return resolution.value

    def trigger_vrchat_capture(self) -> None:
        self.capture_calls += 1


class FakeBuilder:
    def __init__(self) -> None:
        self.sync_calls = 0

    def sync_from_controller(self) -> None:
        self.sync_calls += 1


class HighresHarness(VrchatDockMixin):
    def tr(self, key: str, **values: object) -> str:
        rendered = ",".join(f"{name}={value}" for name, value in values.items())
        return f"{key}:{rendered}"


class VrchatHighresCaptureTests(unittest.TestCase):
    def setUp(self) -> None:
        self.app = HighresHarness()
        self.app.camera = FakeCamera()
        self.app.root = FakeRoot()
        self.app.status_var = FakeStatus()
        self.app.config = SimpleNamespace(
            camera=SimpleNamespace(highres_capture_resolution="8k")
        )
        self.app.normal_capture_button = FakeButton()
        self.app.highres_capture_button = FakeButton()
        self.app.tag_latest_photo_button = FakeButton()
        self.app.highres_capture_menu = FakeMenu()
        self.app.adapter_settings_builder = FakeBuilder()
        self.app._save_count = 0
        self.app._schedule_save = self._schedule_save
        self.app._init_highres_capture_state()

    def _schedule_save(self) -> None:
        self.app._save_count += 1

    def test_control_is_visible_only_for_virtual_lens2(self) -> None:
        self.app._highres_capture_button_visible = True
        self.app.camera.camera_type = ClientCameraType.INTEGRAL
        self.app._refresh_highres_capture_control()
        self.assertFalse(self.app._highres_capture_button_visible)
        self.assertEqual(
            self.app.highres_capture_button.pack_forget_calls,
            1,
        )

        self.app.camera.camera_type = ClientCameraType.VIRTUALLENS2
        self.app._refresh_highres_capture_control()
        self.assertTrue(self.app._highres_capture_button_visible)
        self.assertIs(
            self.app.highres_capture_button.pack_calls[-1]["before"],
            self.app.tag_latest_photo_button,
        )
        self.assertTrue(self.app.highres_capture_menu.labels[1].startswith("✓ "))

    def test_capture_waits_for_resolution_then_photo_completion(self) -> None:
        self.app._highres_capture_button_visible = True
        self.app._start_highres_capture(VL2Resolution.UHD_8K_4320P)

        self.assertEqual(
            self.app.camera.resolution_calls,
            [VL2Resolution.UHD_8K_4320P],
        )
        self.assertEqual(self.app.camera.capture_calls, 0)
        self.assertEqual(self.app.normal_capture_button.state, ("disabled",))
        self.assertEqual(self.app.config.camera.highres_capture_resolution, "8k")

        self.app.root.run_delay(HIGHRES_CAPTURE_SETTLE_MS)
        self.assertEqual(self.app.camera.capture_calls, 1)
        self.assertEqual(
            self.app.camera.resolution_calls,
            [VL2Resolution.UHD_8K_4320P],
        )

        self.assertTrue(self.app._on_highres_photo_ready(Path("new-photo.png")))
        self.assertEqual(
            self.app.camera.resolution_calls[-1],
            VL2Resolution.FHD_1080P,
        )
        self.assertFalse(self.app._highres_capture_active)
        self.assertEqual(self.app.normal_capture_button.state, ("!disabled",))
        self.assertEqual(self.app.root.callbacks, {})

    def test_timeout_restores_1080p_and_unlocks_controls(self) -> None:
        self.app._highres_capture_button_visible = True
        self.app._start_highres_capture(VL2Resolution.UHD_4K_2160P)
        self.app.root.run_delay(HIGHRES_CAPTURE_SETTLE_MS)

        self.assertEqual(
            self.app.camera.resolution_calls,
            [VL2Resolution.UHD_4K_2160P],
        )
        self.app.root.run_delay(HIGHRES_CAPTURE_TIMEOUT_MS)
        self.assertEqual(
            self.app.camera.resolution_calls,
            [
                VL2Resolution.UHD_4K_2160P,
                VL2Resolution.FHD_1080P,
            ],
        )
        self.assertIn("vrchat.highres_timeout", self.app.status_var.value)
        self.assertEqual(self.app.highres_capture_button.state, ("!disabled",))

    def test_cancel_during_settle_restores_resolution(self) -> None:
        self.app._highres_capture_button_visible = True
        self.app._start_highres_capture(VL2Resolution.UHD_8K_4320P)
        self.assertTrue(
            self.app._cancel_highres_capture(announce=False)
        )
        self.assertEqual(
            self.app.camera.resolution_calls,
            [
                VL2Resolution.UHD_8K_4320P,
                VL2Resolution.FHD_1080P,
            ],
        )
        self.assertEqual(self.app.root.callbacks, {})

    def test_non_virtual_lens_cannot_start_highres_capture(self) -> None:
        self.app.camera.camera_type = ClientCameraType.VRCLENS
        self.app._start_highres_capture(VL2Resolution.UHD_8K_4320P)
        self.assertEqual(self.app.camera.resolution_calls, [])
        self.assertEqual(self.app.camera.capture_calls, 0)


if __name__ == "__main__":
    unittest.main()
