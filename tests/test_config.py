from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest

from core.config.schema import AppConfigV2, CONFIG_SCHEMA_VERSION
from core.config.store import ConfigStore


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
            self.assertEqual(config.camera.vl2_resolution, "4k")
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

    def test_ai_visibility_and_timeline_width_are_persisted(self) -> None:
        config = AppConfigV2.from_dict(
            {
                "ai": {
                    "enabled": False,
                    "timeline_width": 480,
                }
            }
        )
        self.assertFalse(config.ai.enabled)
        self.assertEqual(config.ai.timeline_width, 480)

        config = AppConfigV2.from_dict(
            {
                "ai": {
                    "timeline_width": 10,
                }
            }
        )
        self.assertTrue(config.ai.enabled)
        self.assertEqual(config.ai.timeline_width, 220)


if __name__ == "__main__":
    unittest.main()
