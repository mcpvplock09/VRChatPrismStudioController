from __future__ import annotations

import queue
from types import SimpleNamespace
import unittest

from ui.preview_presenter import PreviewPresenter


class CountingVar:
    def __init__(self) -> None:
        self.sets = 0
        self.value = ""

    def set(self, value: str) -> None:
        self.sets += 1
        self.value = value


class FakeCamera:
    current_focal_length_mm = 50.0
    current_aperture_f = 2.8
    current_sensitivity = 1.0

    @staticmethod
    def snapshot() -> SimpleNamespace:
        return SimpleNamespace(
            pos_x=0.0,
            pos_y=1.5,
            pos_z=2.0,
            pitch_deg=0.0,
            yaw_deg=180.0,
            roll_deg=0.0,
        )


class FakeWorld:
    vrchat_running = True
    world_id = "wrld_abc"
    world_name = "World"


class FakeAdapterBuilder:
    def __init__(self) -> None:
        self.syncs = 0

    def sync_from_controller(self) -> None:
        self.syncs += 1


class PresenterTests(unittest.TestCase):
    def _app(self) -> SimpleNamespace:
        camera = FakeCamera()
        app = SimpleNamespace(
            camera=camera,
            world_tracker=SimpleNamespace(current=lambda: FakeWorld()),
            world_ready_ms=None,
            started_at=0.0,
            _last_adapter_ui_sync=0.0,
            adapter_settings_builder=FakeAdapterBuilder(),
            focal_value_var=CountingVar(),
            aperture_value_var=CountingVar(),
            sensitivity_value_var=CountingVar(),
            pose_var=CountingVar(),
            world_display_var=CountingVar(),
            _frame_queue=queue.Queue(maxsize=1),
            _displayed_seq=0,
            _viewport_rects=None,
            _photo_image=None,
            video_label=SimpleNamespace(configure=lambda **_: None),
            tr=lambda key, **values: f"{key}:{values}",
        )
        return app

    def test_labels_are_only_set_when_changed(self) -> None:
        app = self._app()
        presenter = PreviewPresenter(app)
        presenter.tick(10.0)
        presenter.tick(10.01)
        self.assertEqual(app.focal_value_var.sets, 1)
        self.assertEqual(app.pose_var.sets, 1)
        self.assertEqual(app.world_display_var.sets, 1)

        app.camera.current_focal_length_mm = 85.0
        presenter.tick(10.2)
        self.assertEqual(app.focal_value_var.sets, 2)
        self.assertEqual(app.pose_var.sets, 1)

    def test_adapter_sync_is_rate_limited(self) -> None:
        app = self._app()
        presenter = PreviewPresenter(app)
        presenter.tick(10.0)
        presenter.tick(10.05)
        self.assertEqual(app.adapter_settings_builder.syncs, 1)
        presenter.tick(10.2)
        self.assertEqual(app.adapter_settings_builder.syncs, 2)


if __name__ == "__main__":
    unittest.main()
