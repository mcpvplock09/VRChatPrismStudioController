from __future__ import annotations

import unittest

import vrc_psc


class CameraRestoreTests(unittest.TestCase):
    def test_controller_restores_complete_snapshot(self) -> None:
        controller = vrc_psc.VRCPrismOSCController(
            sender_port=39000,
            listen_port=39001,
            camera_type=vrc_psc.ClientCameraType.VRCLENS,
        )
        try:
            snapshot = vrc_psc.CameraSnapshot(
                x=1.2,
                y=1.8,
                z=-2.4,
                pitch_deg=12.0,
                yaw_deg=-35.0,
                roll_deg=4.0,
                zoom_radial=0.61,
                aperture_radial=0.27,
                exposure_radial=0.43,
                focus_mode=vrc_psc.FocusMode.MANUAL_FOCUS.value,
                focus_radial=0.52,
                focus_x=0.24,
                focus_y=-0.18,
                focus_box_active=True,
                camera_type=vrc_psc.ClientCameraType.VIRTUALLENS2.value,
            )
            controller.apply_camera_snapshot(snapshot, send_now=False)
            state = controller.snapshot_state()
            self.assertAlmostEqual(state.pos_x, 1.2)
            self.assertAlmostEqual(state.yaw_deg, -35.0)
            self.assertAlmostEqual(state.zoom_radial, 0.61)
            self.assertAlmostEqual(state.focus_radial, 0.52)
            self.assertEqual(state.focus_mode, vrc_psc.FocusMode.MANUAL_FOCUS)
            self.assertEqual(controller.camera_type, vrc_psc.ClientCameraType.VIRTUALLENS2)
        finally:
            controller.stop()

    def test_legacy_aesthetic_files_are_not_discovered(self) -> None:
        engine = vrc_psc.AestheticPredictorEngine()
        self.assertEqual(engine.discover_model_files(), [])
        self.assertEqual(engine.selected_model_key, vrc_psc.AI_BUILTIN_MODEL_KEY)


if __name__ == "__main__":
    unittest.main()
