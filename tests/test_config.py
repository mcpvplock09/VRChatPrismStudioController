from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest

from core.config.schema import AppConfigV2, CONFIG_SCHEMA_VERSION
from core.config.store import ConfigStore
from core.capture.types import DEFAULT_INTEGRAL_CROP


class ConfigTests(unittest.TestCase):
    def test_v1_migration_drops_credentials_and_runtime(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "config.json"
            path.write_text(
                json.dumps(
                    {
                        "camera_type": "VirtualLens2",
                        "focus_mode": "Face Detection",
                        "vl2_resolution": "4K (2160p, 3840x2160)",
                        "vrchat_username": "private-user",
                        "vrchat_password": "private-password",
                        "vrchat_auth_cookie": "private-cookie",
                        "world_name_cache": {"wrld_x": "Private world"},
                        "pos_x": 12.0,
                        "zoom_radial": 0.9,
                    }
                ),
                encoding="utf-8",
            )
            store = ConfigStore(path)
            config = store.load()
            payload = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(config.camera.profile, "virtual_lens2")
            self.assertEqual(
                config.camera.adapters["virtual_lens2"]["resolution"],
                "4k",
            )
            self.assertEqual(
                config.camera.adapters["virtual_lens2"]["focus_mode"],
                "face_detection",
            )
            self.assertEqual(
                config.camera.adapters["integral"]["focus_mode"],
                "point_af",
            )
            serialized = json.dumps(payload)
            self.assertNotIn("private-password", serialized)
            self.assertNotIn("private-cookie", serialized)
            self.assertNotIn("world_name_cache", serialized)
            self.assertNotIn("pos_x", serialized)
            self.assertNotIn("zoom_radial", serialized)
            self.assertEqual(payload["schema_version"], CONFIG_SCHEMA_VERSION)
            backup = store.last_backup_path.read_text(encoding="utf-8")
            self.assertNotIn("private-user", backup)
            self.assertNotIn("private-password", backup)
            self.assertNotIn("private-cookie", backup)

    def test_v2_migrates_flat_camera_controls_to_adapters(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "config.json"
            path.write_text(
                json.dumps(
                    {
                        "schema_version": 2,
                        "camera": {
                            "profile": "integral",
                            "default_focus_mode": "manual_focus",
                            "vl2_resolution": "1440p",
                        },
                    }
                ),
                encoding="utf-8",
            )
            store = ConfigStore(path)
            config = store.load()

            self.assertEqual(store.last_notice, "config_migrated")
            self.assertEqual(
                config.camera.adapters["virtual_lens2"]["resolution"],
                "1440p",
            )
            self.assertEqual(
                config.camera.adapters["virtual_lens2"]["focus_mode"],
                "manual_focus",
            )
            self.assertEqual(
                config.camera.adapters["integral"]["focus_mode"],
                "manual_focus",
            )
            payload = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(payload["schema_version"], CONFIG_SCHEMA_VERSION)
            self.assertNotIn("default_focus_mode", payload["camera"])
            self.assertNotIn("vl2_resolution", payload["camera"])

    def test_adapter_settings_round_trip(self) -> None:
        raw = {
            "camera": {
                "profile": "integral",
                "adapters": {
                    "virtual_lens2": {
                        "focus_mode": "manual_focus",
                        "resolution": "4k",
                    },
                    "integral": {
                        "focus_mode": "point_af",
                        "exposure": 0.25,
                    },
                },
            }
        }
        config = AppConfigV2.from_dict(raw)
        self.assertEqual(
            config.camera.adapters["virtual_lens2"]["resolution"],
            "4k",
        )
        restored = AppConfigV2.from_dict(config.to_dict())
        self.assertEqual(restored.camera.adapters, config.camera.adapters)

    def test_highres_capture_resolution_round_trip_and_validation(self) -> None:
        config = AppConfigV2.from_dict(
            {
                "camera": {
                    "highres_capture_resolution": "4K",
                }
            }
        )
        self.assertEqual(config.camera.highres_capture_resolution, "4k")
        restored = AppConfigV2.from_dict(config.to_dict())
        self.assertEqual(restored.camera.highres_capture_resolution, "4k")

        invalid = AppConfigV2.from_dict(
            {
                "camera": {
                    "highres_capture_resolution": "1440p",
                }
            }
        )
        self.assertEqual(invalid.camera.highres_capture_resolution, "8k")
        self.assertEqual(
            AppConfigV2().camera.highres_capture_resolution,
            "8k",
        )

    def test_exposure_bracket_offsets_round_trip_and_validation(self) -> None:
        self.assertEqual(
            AppConfigV2().camera.exposure_bracket_offsets_ev,
            (-1.0, 0.0, 1.0),
        )
        self.assertEqual(
            AppConfigV2().camera.exposure_bracket_preset,
            "standard",
        )
        config = AppConfigV2.from_dict(
            {
                "camera": {
                    "exposure_bracket_offsets_ev": [1.0, -2.0, 0.0, 0.3333],
                }
            }
        )
        self.assertEqual(
            config.camera.exposure_bracket_offsets_ev,
            (-2.0, 0.0, 0.333333, 1.0),
        )
        self.assertEqual(config.camera.exposure_bracket_preset, "custom")
        restored = AppConfigV2.from_dict(config.to_dict())
        self.assertEqual(
            restored.camera.exposure_bracket_offsets_ev,
            config.camera.exposure_bracket_offsets_ev,
        )
        self.assertEqual(
            restored.camera.exposure_bracket_preset,
            "custom",
        )
        invalid = AppConfigV2.from_dict(
            {
                "camera": {
                    "exposure_bracket_offsets_ev": [0.0, 0.2],
                }
            }
        )
        self.assertEqual(
            invalid.camera.exposure_bracket_offsets_ev,
            (-1.0, 0.0, 1.0),
        )
        self.assertEqual(invalid.camera.exposure_bracket_preset, "standard")

    def test_exposure_bracket_preset_migration_and_validation(self) -> None:
        high_contrast = AppConfigV2.from_dict(
            {
                "camera": {
                    "exposure_bracket_offsets_ev": [-2.0, 0.0, 2.0],
                }
            }
        )
        self.assertEqual(
            high_contrast.camera.exposure_bracket_preset,
            "high_contrast",
        )
        explicit = AppConfigV2.from_dict(
            {
                "camera": {
                    "exposure_bracket_preset": "FINE",
                    "exposure_bracket_offsets_ev": [-3.0, 3.0],
                }
            }
        )
        self.assertEqual(explicit.camera.exposure_bracket_preset, "fine")
        self.assertEqual(
            explicit.camera.exposure_bracket_offsets_ev,
            (-3.0, 3.0),
        )
        invalid_custom = AppConfigV2.from_dict(
            {
                "camera": {
                    "exposure_bracket_preset": "custom",
                    "exposure_bracket_offsets_ev": [0.25],
                }
            }
        )
        self.assertEqual(
            invalid_custom.camera.exposure_bracket_preset,
            "standard",
        )

    def test_integral_capture_settings_round_trip_and_validate(self) -> None:
        config = AppConfigV2.from_dict(
            {
                "preview": {
                    "integral_capture_enabled": False,
                    "integral_window_process": "",
                    "integral_crop": [0.9, 0.8, 0.2, 0.1],
                    "integral_pip_visible": False,
                }
            }
        )
        self.assertFalse(config.preview.integral_capture_enabled)
        self.assertFalse(config.preview.integral_pip_visible)
        self.assertEqual(
            config.preview.integral_window_process,
            "VRChat.exe",
        )
        left, top, right, bottom = config.preview.integral_crop
        self.assertLess(left, right)
        self.assertLess(top, bottom)

        restored = AppConfigV2.from_dict(config.to_dict())
        self.assertEqual(
            restored.preview.integral_crop,
            config.preview.integral_crop,
        )

        defaults = AppConfigV2()
        self.assertEqual(
            defaults.preview.integral_crop,
            DEFAULT_INTEGRAL_CROP,
        )
        self.assertTrue(defaults.preview.integral_capture_enabled)
        self.assertTrue(defaults.preview.integral_pip_visible)

    def test_invalid_config_is_backed_up(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "config.json"
            path.write_text("{not-json", encoding="utf-8")
            store = ConfigStore(path)
            config = store.load()
            self.assertIsInstance(config, AppConfigV2)
            self.assertIsNotNone(store.last_backup_path)
            self.assertTrue(store.last_backup_path.exists())
            json.loads(path.read_text(encoding="utf-8"))

    def test_newer_schema_is_not_overwritten(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "config.json"
            original = '{"schema_version": 999, "future": {"value": true}}\n'
            path.write_text(original, encoding="utf-8")
            store = ConfigStore(path)
            store.load()
            self.assertEqual(path.read_text(encoding="utf-8"), original)
            self.assertEqual(store.last_notice, "config_newer_than_application")

    def test_nested_payload_contains_no_secrets(self) -> None:
        payload = json.dumps(AppConfigV2().to_dict())
        self.assertNotIn("password", payload)
        self.assertNotIn("cookie", payload)
        self.assertNotIn("world_name_cache", payload)

    def test_dock_height_is_persisted_and_clamped(self) -> None:
        config = AppConfigV2.from_dict(
            {
                "app": {
                    "dock_height": 450,
                }
            }
        )
        self.assertEqual(config.app.dock_height, 450)

        config = AppConfigV2.from_dict(
            {
                "app": {
                    "dock_height": 1,
                }
            }
        )
        self.assertEqual(config.app.dock_height, 96)

    def test_monitor_panel_width_is_persisted_and_clamped(self) -> None:
        config = AppConfigV2.from_dict(
            {"app": {"monitor_panel_width": 880}}
        )
        self.assertEqual(config.app.monitor_panel_width, 880)

        config = AppConfigV2.from_dict(
            {"app": {"monitor_panel_width": 10}}
        )
        self.assertEqual(config.app.monitor_panel_width, 360)

    def test_v3_migration_adds_plugin_preferences(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "config.json"
            path.write_text(
                json.dumps(
                    {
                        "schema_version": 3,
                        "app": {"language": "zh-TW"},
                        "camera": {"profile": "integral"},
                    }
                ),
                encoding="utf-8",
            )
            store = ConfigStore(path)
            config = store.load()
            self.assertEqual(store.last_notice, "config_migrated")
            self.assertEqual(config.app.language, "zh-TW")
            self.assertEqual(config.camera.profile, "integral")
            self.assertEqual(config.plugins.active_workspace, "camera")
            payload = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(payload["schema_version"], CONFIG_SCHEMA_VERSION)
            self.assertEqual(
                payload["plugins"]["plugin_pages"],
                {},
            )

    def test_v4_migration_removes_retired_ai_settings(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "config.json"
            path.write_text(
                json.dumps(
                    {
                        "schema_version": 4,
                        "app": {"language": "ja", "dock_height": 400},
                        "ai": {
                            "enabled": True,
                            "selected_model": "old-model.pth",
                        },
                        "paths": {
                            "photo_dir": "C:\\Photos",
                            "model_dir": "C:\\OldModels",
                        },
                        "plugins": {"active_workspace": "monitor"},
                    }
                ),
                encoding="utf-8",
            )
            store = ConfigStore(path)
            config = store.load()
            self.assertEqual(store.last_notice, "config_migrated")
            self.assertEqual(config.app.language, "ja")
            self.assertEqual(config.app.monitor_panel_width, 760)
            self.assertEqual(config.plugins.active_workspace, "camera")
            self.assertFalse(hasattr(config, "ai"))
            self.assertFalse(hasattr(config.paths, "model_dir"))
            payload = json.loads(path.read_text(encoding="utf-8"))
            self.assertNotIn("ai", payload)
            self.assertNotIn("model_dir", payload["paths"])

    def test_plugin_workspace_preferences_round_trip(self) -> None:
        config = AppConfigV2.from_dict(
            {
                "plugins": {
                    "active_workspace": "plugins",
                    "active_plugin": "decovision",
                    "plugin_pages": {"decovision": "favorites"},
                }
            }
        )
        self.assertEqual(config.plugins.active_workspace, "plugins")
        self.assertEqual(
            config.plugins.plugin_pages["decovision"],
            "favorites",
        )
        restored = AppConfigV2.from_dict(config.to_dict())
        self.assertEqual(restored.plugins, config.plugins)


if __name__ == "__main__":
    unittest.main()
