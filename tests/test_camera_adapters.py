from __future__ import annotations

from pathlib import Path
import unittest
from unittest.mock import patch

from core.camera.adapters.base import SettingKind
from core.camera.adapters.flex_fisheye import FlexFishEyeAdapter
from core.camera.adapters.integral import IntegralAdapter
from core.camera.adapters.vrchat_native import VRChatNativeAdapter
from core.camera.adapters.vrclens import VRCLensAdapter
from core.camera.adapters.virtual_lens2 import (
    VL2Resolution,
    VirtualLens2Adapter,
)
from core.camera.calibration import LensCalibrationConfig
from core.camera.controller import CameraController
from core.camera.registry import (
    ADAPTER_SPECS,
    CAMERA_ADAPTERS,
    AdapterSpec,
    LazyAdapterMapping,
    clear_adapter_cache,
    get_camera_adapter,
)
from core.camera.types import (
    CameraSettings,
    ClientCameraType,
    FocusMode,
    PrismCameraState,
)
from core.i18n import Translator


class CameraAdapterTests(unittest.TestCase):
    def setUp(self) -> None:
        self.calibration = LensCalibrationConfig()
        self.state = PrismCameraState()

    def messages(self, adapter) -> dict[str, tuple]:
        return {
            address: arguments
            for address, arguments in adapter.build_property_messages(
                self.state,
                self.calibration,
            )
        }

    def test_each_camera_type_has_independent_adapter_class(self) -> None:
        self.assertIsInstance(CAMERA_ADAPTERS[ClientCameraType.VRCLENS], VRCLensAdapter)
        self.assertIsInstance(
            CAMERA_ADAPTERS[ClientCameraType.VIRTUALLENS2],
            VirtualLens2Adapter,
        )
        self.assertIsInstance(CAMERA_ADAPTERS[ClientCameraType.INTEGRAL], IntegralAdapter)
        self.assertIsInstance(
            CAMERA_ADAPTERS[ClientCameraType.FLEXFISHEYE],
            FlexFishEyeAdapter,
        )
        self.assertIsInstance(
            CAMERA_ADAPTERS[ClientCameraType.VRCHAT_NATIVE],
            VRChatNativeAdapter,
        )

    def test_vrclens_does_not_send_other_camera_specific_parameters(self) -> None:
        messages = self.messages(CAMERA_ADAPTERS[ClientCameraType.VRCLENS])
        self.assertIn("/avatar/parameters/VRCLZoomRadial", messages)
        self.assertNotIn("/avatar/parameters/VirtualLens2_AFMode", messages)
        self.assertNotIn("/avatar/parameters/Integral_FocusMode", messages)

    def test_virtual_lens2_owns_focus_mode_resolution_and_touch_override(self) -> None:
        self.state.focus_mode = FocusMode.FACE_DETECTION
        self.state.focus_box_active = True
        messages = self.messages(CAMERA_ADAPTERS[ClientCameraType.VIRTUALLENS2])
        self.assertEqual(messages["/avatar/parameters/VirtualLens2_AFMode"], (1.0,))
        self.assertEqual(messages["/avatar/parameters/VirtualLens2_Resolution"], (0,))
        self.assertEqual(messages["/avatar/parameters/VirtualLens2_TouchOverride"], (0.0,))

    def test_integral_owns_its_focus_mode_parameter(self) -> None:
        self.state.focus_mode = FocusMode.MANUAL_FOCUS
        messages = self.messages(CAMERA_ADAPTERS[ClientCameraType.INTEGRAL])
        self.assertEqual(messages["/avatar/parameters/Integral_FocusMode"], (1,))
        self.assertNotIn("/avatar/parameters/VirtualLens2_AFMode", messages)

    def test_flex_fisheye_has_no_exposure_output(self) -> None:
        messages = CAMERA_ADAPTERS[ClientCameraType.FLEXFISHEYE].build_property_messages(
            self.state,
            self.calibration,
        )
        addresses = {address for address, _arguments in messages}
        self.assertNotIn("/none", addresses)
        self.assertNotIn("/usercamera/Exposure", addresses)
        self.assertIn("/avatar/parameters/FishEye_SensorSize", addresses)

    def test_vrchat_native_uses_physical_units_and_pose(self) -> None:
        self.state.zoom_radial = 0.5
        self.state.aperture_radial = 0.4
        adapter = CAMERA_ADAPTERS[ClientCameraType.VRCHAT_NATIVE]
        messages = self.messages(adapter)
        self.assertAlmostEqual(
            messages["/usercamera/Zoom"][0],
            self.calibration.radial_to_focal_mm(0.5),
        )
        controller = CameraController(camera_type=ClientCameraType.VRCHAT_NATIVE)
        try:
            pose_messages = dict(controller.build_camera_point_messages())
            self.assertIn("/usercamera/Pose", pose_messages)
        finally:
            controller.stop()

    def test_controller_routes_incoming_osc_only_to_active_adapter(self) -> None:
        controller = CameraController(camera_type=ClientCameraType.VRCLENS)
        try:
            handled = controller.handle_incoming_osc(
                "/avatar/parameters/VirtualLens2_AFMode",
                [2.0],
            )
            self.assertFalse(handled)
            controller.set_camera_type(ClientCameraType.VIRTUALLENS2, send_now=False)
            handled = controller.handle_incoming_osc(
                "/avatar/parameters/VirtualLens2_AFMode",
                [2.0],
            )
            self.assertTrue(handled)
            self.assertEqual(controller.state.focus_mode, FocusMode.SELFIE_AF)
        finally:
            controller.stop()

    def test_controller_contains_no_brand_specific_parameter_addresses(self) -> None:
        controller_path = Path(__file__).parents[1] / "core" / "camera" / "controller.py"
        text = controller_path.read_text(encoding="utf-8")
        for fragment in (
            "VirtualLens2_",
            "VRCLZoom",
            "VRCLAperture",
            "Integral_",
            "FishEye_",
            "/usercamera/Pose",
        ):
            self.assertNotIn(fragment, text)

    def test_camera_dock_and_adapters_keep_brand_logic_separate(self) -> None:
        root = Path(__file__).parents[1]
        dock_text = (root / "ui" / "docks" / "camera.py").read_text(
            encoding="utf-8"
        )
        for fragment in ("VirtualLens2", "Integral", "VL2Resolution"):
            self.assertNotIn(fragment, dock_text)
        for path in (root / "core" / "camera" / "adapters").glob("*.py"):
            self.assertNotIn(
                "tkinter",
                path.read_text(encoding="utf-8").lower(),
            )

    def test_adapter_setting_format_and_visibility(self) -> None:
        controller = CameraController(
            camera_type=ClientCameraType.VIRTUALLENS2,
        )
        try:
            self.assertFalse(controller.adapter_setting_is_visible(
                next(
                    field
                    for field in controller.current_adapter_schema().fields
                    if field.key == "focus_distance"
                )
            ))
            controller.set_adapter_setting(
                "focus_mode",
                FocusMode.MANUAL_FOCUS.value,
                send_now=False,
            )
            self.assertTrue(controller.adapter_setting_is_visible(
                next(
                    field
                    for field in controller.current_adapter_schema().fields
                    if field.key == "focus_distance"
                )
            ))
            controller.set_adapter_setting(
                "focus_distance",
                0.5,
                send_now=False,
            )
            self.assertEqual(
                controller.format_adapter_setting(
                    "focus_distance",
                    controller.get_adapter_setting("focus_distance"),
                ),
                "50%",
            )
        finally:
            controller.stop()

    def test_resolution_mapping_is_owned_by_virtual_lens2(self) -> None:
        controller = CameraController(camera_type=ClientCameraType.VIRTUALLENS2)
        try:
            resolved = controller.set_vl2_resolution(3, send_now=False)
            self.assertEqual(resolved, VL2Resolution.UHD_8K_4320P.value)
        finally:
            controller.stop()

    def test_adapter_schemas_do_not_leak_vl2_controls(self) -> None:
        vl2 = CAMERA_ADAPTERS[ClientCameraType.VIRTUALLENS2]
        integral = CAMERA_ADAPTERS[ClientCameraType.INTEGRAL]
        vl2_fields = {field.key: field for field in vl2.settings_schema().fields}
        integral_fields = {
            field.key: field for field in integral.settings_schema().fields
        }

        self.assertEqual(
            set(vl2_fields),
            {"resolution", "focus_mode", "exposure", "focus_distance"},
        )
        self.assertEqual(
            set(integral_fields),
            {"focus_mode", "exposure", "focus_distance"},
        )
        self.assertNotIn("resolution", integral_fields)
        self.assertEqual(vl2_fields["resolution"].kind, SettingKind.SELECT)
        self.assertEqual(
            [option.value for option in integral_fields["focus_mode"].options],
            [FocusMode.POINT_AF.value, FocusMode.MANUAL_FOCUS.value],
        )
        focus_distance = vl2_fields["focus_distance"]
        self.assertIsNotNone(focus_distance.visible_when)
        self.assertEqual(
            focus_distance.visible_when.equals,
            FocusMode.MANUAL_FOCUS.value,
        )

    def test_adapters_without_ui_schema_return_clear_fallback(self) -> None:
        for camera_type in (
            ClientCameraType.VRCLENS,
            ClientCameraType.FLEXFISHEYE,
            ClientCameraType.VRCHAT_NATIVE,
        ):
            schema = CAMERA_ADAPTERS[camera_type].settings_schema()
            self.assertEqual(schema.fields, ())

    def test_adapter_schema_labels_exist_in_catalogues(self) -> None:
        translator = Translator("en")
        keys = {"camera.adapter.unsupported"}
        for adapter in CAMERA_ADAPTERS.values():
            schema = adapter.settings_schema()
            keys.add(schema.title_key)
            for field in schema.fields:
                keys.add(field.label_key)
                keys.update(option.label_key for option in field.options)
        for key in keys:
            self.assertNotEqual(translator.translate(key), key)

    def test_registry_lazy_loads_and_caches_only_selected_adapter(self) -> None:
        clear_adapter_cache()
        try:
            self.assertEqual(CAMERA_ADAPTERS.loaded_types(), ())
            with patch(
                "core.camera.registry.importlib.import_module",
                wraps=__import__("importlib").import_module,
            ) as import_module:
                first = get_camera_adapter(ClientCameraType.INTEGRAL)
                second = get_camera_adapter(ClientCameraType.INTEGRAL)
            import_module.assert_called_once_with(
                ADAPTER_SPECS[ClientCameraType.INTEGRAL].module_name
            )
            self.assertIs(first, second)
            self.assertEqual(
                CAMERA_ADAPTERS.loaded_types(),
                (ClientCameraType.INTEGRAL,),
            )
        finally:
            clear_adapter_cache()

    def test_registry_does_not_cache_failed_adapter_load(self) -> None:
        mapping = LazyAdapterMapping(
            {
                ClientCameraType.INTEGRAL: AdapterSpec(
                    "core.camera.adapters.missing",
                    "MissingAdapter",
                )
            }
        )
        with self.assertRaises(ModuleNotFoundError):
            mapping[ClientCameraType.INTEGRAL]
        self.assertEqual(mapping.loaded_types(), ())

    def test_camera_switch_restores_per_adapter_settings_but_keeps_shared_lens(
        self,
    ) -> None:
        controller = CameraController(
            camera_type=ClientCameraType.VIRTUALLENS2,
            adapter_settings={
                ClientCameraType.VIRTUALLENS2.value: {
                    "focus_mode": FocusMode.FACE_DETECTION.value,
                    "focus_distance": 0.35,
                    "exposure": 0.7,
                    "resolution": VL2Resolution.UHD_4K_2160P.value,
                },
                ClientCameraType.INTEGRAL.value: {
                    "focus_mode": FocusMode.MANUAL_FOCUS.value,
                    "focus_distance": 0.6,
                    "exposure": 0.2,
                },
            },
        )
        try:
            controller.set_focal_length_mm(85.0, send_now=False)
            controller.set_aperture_f(5.6, send_now=False)
            controller.apply_settings(
                CameraSettings(
                    focus_x=0.4,
                    focus_y=0.6,
                    focus_box_active=True,
                ),
                send_now=False,
            )
            shared_zoom = controller.state.zoom_radial
            shared_aperture = controller.state.aperture_radial

            self.assertEqual(
                controller.get_adapter_setting("focus_mode"),
                FocusMode.FACE_DETECTION.value,
            )
            self.assertEqual(
                controller.get_adapter_setting("resolution"),
                VL2Resolution.UHD_4K_2160P.value,
            )
            controller.set_camera_type(ClientCameraType.INTEGRAL, send_now=False)
            self.assertEqual(
                controller.get_adapter_setting("focus_mode"),
                FocusMode.MANUAL_FOCUS.value,
            )
            self.assertAlmostEqual(controller.state.exposure_radial, 0.2)
            self.assertFalse(controller.state.focus_box_active)
            self.assertAlmostEqual(controller.state.zoom_radial, shared_zoom)
            self.assertAlmostEqual(
                controller.state.aperture_radial,
                shared_aperture,
            )

            controller.set_camera_type(
                ClientCameraType.VIRTUALLENS2,
                send_now=False,
            )
            self.assertEqual(
                controller.get_adapter_setting("focus_mode"),
                FocusMode.FACE_DETECTION.value,
            )
            self.assertEqual(
                controller.get_adapter_setting("resolution"),
                VL2Resolution.UHD_4K_2160P.value,
            )
            self.assertAlmostEqual(controller.state.exposure_radial, 0.7)
            self.assertTrue(controller.state.focus_box_active)
            self.assertAlmostEqual(controller.state.focus_x, 0.4)
            self.assertAlmostEqual(controller.state.focus_y, 0.6)
        finally:
            controller.stop()

    def test_exported_adapter_settings_restore_after_restart(self) -> None:
        first = CameraController(
            camera_type=ClientCameraType.VIRTUALLENS2,
        )
        try:
            first.set_adapter_setting(
                "focus_mode",
                FocusMode.MANUAL_FOCUS.value,
                send_now=False,
            )
            first.set_adapter_setting("focus_distance", 0.42, send_now=False)
            first.set_adapter_setting("resolution", "4k", send_now=False)
            first.set_camera_type(ClientCameraType.INTEGRAL, send_now=False)
            first.set_adapter_setting("exposure", 0.2, send_now=False)
            profiles = first.export_adapter_settings()
        finally:
            first.stop()

        restored = CameraController(
            camera_type=ClientCameraType.VIRTUALLENS2,
            adapter_settings=profiles,
        )
        try:
            self.assertEqual(
                restored.get_adapter_setting("focus_mode"),
                FocusMode.MANUAL_FOCUS.value,
            )
            self.assertAlmostEqual(
                restored.get_adapter_setting("focus_distance"),
                0.42,
            )
            self.assertEqual(restored.get_adapter_setting("resolution"), "4k")
            restored.set_camera_type(ClientCameraType.INTEGRAL, send_now=False)
            self.assertAlmostEqual(
                restored.get_adapter_setting("exposure"),
                0.2,
            )
        finally:
            restored.stop()

    def test_virtual_lens2_capture_baseline_preserves_raw_exposure(self) -> None:
        controller = CameraController(
            camera_type=ClientCameraType.VIRTUALLENS2,
        )
        try:
            controller.set_adapter_setting("resolution", "1440p", send_now=False)
            controller.set_exposure_radial(0.6173, send_now=False)
            resolution, radial, exposure_ev = (
                controller.snapshot_vl2_capture_baseline()
            )
            self.assertEqual(resolution, VL2Resolution.QHD_1440P)
            self.assertEqual(radial, 0.6173)
            self.assertAlmostEqual(
                exposure_ev,
                controller.calibration.radial_to_exposure_ev(0.6173),
            )
            controller.set_exposure_radial(0.12345, send_now=False)
            controller.set_exposure_radial(radial, send_now=False)
            self.assertEqual(controller.state.exposure_radial, 0.6173)
        finally:
            controller.stop()


if __name__ == "__main__":
    unittest.main()
