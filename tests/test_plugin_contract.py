from __future__ import annotations

import json
import math
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from uuid import uuid4

from core.camera.controller import CameraController
from core.plugin_ids import PLUGIN_ID_RULE_TEXT, is_valid_plugin_id
from core.paths import AppPaths
from core.plugins.api import PluginManifest
from core.plugins.probe import (
    PluginHostProbe,
    check_plugin_manifests,
    check_runtime_contract,
)
from core.plugins.registry import PluginRegistry, _validate_manifest
from core.plugins.validation import validate_osc_value
from plugins.llc_shader_controller.manifest import (
    DEFAULT_VALUES as LLC_DEFAULT_VALUES,
)
from plugins.llc_shader_controller.store import (
    LLCPresetStore,
    PLUGIN_ID as LLC_PLUGIN_ID,
)
from plugins.umhl_lighting_enhancer.manifest import (
    PARAMETERS as UMHL_PARAMETERS,
)
from plugins.umhl_lighting_enhancer.store import (
    FavoritesRepository as UMHLFavoritesRepository,
    PLUGIN_ID as UMHL_PLUGIN_ID,
    PLUGIN_VERSION as UMHL_PLUGIN_VERSION,
)
from ui.plugins import PluginWorkspace


def _factory(_host):
    raise AssertionError("not called")


class RegistryValidationTests(unittest.TestCase):
    def test_invalid_plugin_ids_and_labels_are_rejected(self) -> None:
        for plugin_id in ("", "Upper", "bad-id", "1digit"):
            manifest = PluginManifest(
                plugin_id,
                "title",
                "1",
                1,
                _factory,
            )
            with self.assertRaises(ValueError) as caught:
                _validate_manifest(manifest)
            self.assertIn(PLUGIN_ID_RULE_TEXT, str(caught.exception))
            self.assertNotIn("^[", str(caught.exception))

        qualified = PluginManifest(
            "good",
            "plugins.good",
            "1",
            1,
            _factory,
        )
        with self.assertRaises(ValueError):
            _validate_manifest(qualified)

    def test_plugin_id_rule_names_are_clear_and_consistent(self) -> None:
        for plugin_id in ("decovision", "plugin_2", "a1"):
            self.assertTrue(is_valid_plugin_id(plugin_id))
        for plugin_id in ("", "Plugin", "plugin-name", "1plugin", "plugin id"):
            self.assertFalse(is_valid_plugin_id(plugin_id))
        self.assertIn("lowercase", PLUGIN_ID_RULE_TEXT)
        self.assertNotIn("^[", PLUGIN_ID_RULE_TEXT)

    def test_duplicate_plugin_id_is_isolated_during_discovery(self) -> None:
        package_name = f"contract_dupes_{uuid4().hex}"
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            package = root / package_name
            package.mkdir()
            (package / "__init__.py").write_text("", encoding="utf-8")
            for module_name in ("first", "second"):
                module = package / module_name
                module.mkdir()
                (module / "__init__.py").write_text(
                    "\n".join(
                        (
                            "from core.plugins.api import PluginManifest",
                            "def factory(host):",
                            "    return None",
                            "PLUGIN = PluginManifest(",
                            "    plugin_id='dup',",
                            "    label_key='title',",
                            "    version='1',",
                            "    order=1,",
                            "    factory=factory,",
                            ")",
                        )
                    ),
                    encoding="utf-8",
                )
            sys.path.insert(0, temp_dir)
            try:
                registry = PluginRegistry.discover(package_name)
            finally:
                sys.path.remove(temp_dir)
                for name in tuple(sys.modules):
                    if name == package_name or name.startswith(package_name + "."):
                        sys.modules.pop(name, None)
        self.assertEqual(
            [item.plugin_id for item in registry.manifests],
            ["dup"],
        )
        self.assertEqual(len(registry.errors), 1)
        self.assertIn("duplicate plugin id", registry.errors[0].error)

    def test_broken_module_is_isolated_and_valid_one_kept(self) -> None:
        package_name = f"contract_plugins_{uuid4().hex}"
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            package = root / package_name
            package.mkdir()
            (package / "__init__.py").write_text("", encoding="utf-8")
            good = package / "good"
            good.mkdir()
            (good / "__init__.py").write_text(
                "\n".join(
                    (
                        "from core.plugins.api import PluginManifest",
                        "def factory(host):",
                        "    return None",
                        "PLUGIN = PluginManifest(",
                        "    plugin_id='good',",
                        "    label_key='title',",
                        "    version='1',",
                        "    order=1,",
                        "    factory=factory,",
                        ")",
                    )
                ),
                encoding="utf-8",
            )
            broken = package / "broken"
            broken.mkdir()
            (broken / "__init__.py").write_text(
                "raise RuntimeError('broken plugin')\n",
                encoding="utf-8",
            )
            sys.path.insert(0, temp_dir)
            try:
                registry = PluginRegistry.discover(package_name)
            finally:
                sys.path.remove(temp_dir)
                for name in tuple(sys.modules):
                    if name == package_name or name.startswith(package_name + "."):
                        sys.modules.pop(name, None)
        self.assertEqual(
            [item.plugin_id for item in registry.manifests],
            ["good"],
        )
        self.assertEqual(len(registry.errors), 1)


class ContractProbeTests(unittest.TestCase):
    def test_missing_runtime_methods_are_reported(self) -> None:
        manifest = PluginManifest("sample", "title", "1", 1, lambda host: object())
        with tempfile.TemporaryDirectory() as temp_dir:
            errors = check_runtime_contract(
                manifest,
                PluginHostProbe(Path(temp_dir)),
            )
        self.assertTrue(
            any("runtime is missing build_view()" in item for item in errors)
        )

    def test_failing_factory_is_reported(self) -> None:
        def broken_factory(_host):
            raise RuntimeError("boom")

        manifest = PluginManifest(
            "sample",
            "title",
            "1",
            1,
            broken_factory,
        )
        with tempfile.TemporaryDirectory() as temp_dir:
            errors = check_runtime_contract(
                manifest,
                PluginHostProbe(Path(temp_dir)),
            )
        self.assertTrue(any("factory failed" in item for item in errors))

    def test_builtin_plugins_pass_contract_and_self_test(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            errors = check_plugin_manifests(
                PluginRegistry.discover().manifests,
                Path(temp_dir),
            )
        self.assertEqual(errors, [])


class OscValueValidationTests(unittest.TestCase):
    def test_bool_only_accepts_bool_or_numeric_zero_one(self) -> None:
        self.assertIs(validate_osc_value("bool", True), True)
        self.assertIs(validate_osc_value("bool", 1), True)
        self.assertIs(validate_osc_value("bool", 0), False)
        self.assertIsNone(validate_osc_value("bool", 2))
        self.assertIsNone(validate_osc_value("bool", "true"))
        self.assertIsNone(validate_osc_value("bool", 1.5))
        self.assertIsNone(validate_osc_value("bool", None))

    def test_float_rejects_non_numbers_and_out_of_range(self) -> None:
        self.assertAlmostEqual(
            validate_osc_value("float", 0.5, 0.0, 1.0),
            0.5,
        )
        self.assertIsNone(validate_osc_value("float", True, 0.0, 1.0))
        self.assertIsNone(validate_osc_value("float", "0.5", 0.0, 1.0))
        self.assertIsNone(validate_osc_value("float", None, 0.0, 1.0))
        self.assertIsNone(validate_osc_value("float", -0.1, 0.0, 1.0))
        self.assertIsNone(validate_osc_value("float", 1.1, 0.0, 1.0))
        self.assertIsNone(validate_osc_value("float", math.nan, 0.0, 1.0))
        self.assertIsNone(validate_osc_value("float", math.inf, 0.0, 1.0))

    def test_send_parameter_restricts_address_and_value(self) -> None:
        controller = CameraController(sender_port=0, listen_port=0)
        controller._tx_sock.close()
        controller._tx_sock = _NullSocket()
        try:
            with self.assertRaises(ValueError):
                controller.send_parameter("/avatar/ps_x", 1.0)
            with self.assertRaises(TypeError):
                controller.send_parameter("/avatar/parameters/ps_x", "x")
            with self.assertRaises(TypeError):
                controller.send_parameter("/avatar/parameters/ps_x", math.nan)
            self.assertEqual(
                controller.send_parameter("/avatar/parameters/ps_x", 1.0),
                1,
            )
        finally:
            controller.stop()


class _NullSocket:
    def sendto(self, _payload: bytes, _target: object) -> int:
        return 0

    def close(self) -> None:
        pass


class HostThreadSeparationTests(unittest.TestCase):
    def test_schedule_ui_from_foreign_thread_is_rejected(self) -> None:
        workspace = PluginWorkspace.__new__(PluginWorkspace)
        workspace._ui_thread_id = threading.get_ident() + 1
        with self.assertLogs("ui.plugins", level="ERROR"):
            self.assertEqual(
                workspace.schedule_ui(1, lambda: None),
                "",
            )

    def test_plugin_locales_dir_rejects_traversal(self) -> None:
        paths = AppPaths.discover()
        with self.assertRaises(ValueError) as caught:
            paths.plugin_locales_dir("..")
        self.assertIn(PLUGIN_ID_RULE_TEXT, str(caught.exception))
        with self.assertRaises(ValueError):
            paths.plugin_locales_dir("a/b")


class StorageGuardTests(unittest.TestCase):
    def test_llc_preset_load_with_duplicate_ids_degrades(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "presets.json"
            item = {
                "id": "dup",
                "name": "Preset",
                "values": dict(LLC_DEFAULT_VALUES),
                "created_at": "2026-01-01T00:00:00Z",
                "updated_at": "2026-01-01T00:00:00Z",
            }
            path.write_text(
                json.dumps(
                    {
                        "schema_version": 1,
                        "plugin_id": LLC_PLUGIN_ID,
                        "plugin_version": "1.0.0",
                        "presets": [item, item],
                    }
                ),
                encoding="utf-8",
            )
            store = LLCPresetStore(path)
            store.load()
            self.assertEqual(store.presets, [])
            self.assertIsNotNone(store.last_backup_path)
            self.assertTrue(store.last_backup_path.exists())

    def test_umhl_favorite_import_over_limit_is_rejected(self) -> None:
        sample = {
            parameter.key: (
                False if parameter.kind == "bool" else 0.5
            )
            for parameter in UMHL_PARAMETERS
        }
        items = [
            {
                "id": f"favorite-{index}",
                "name": f"Favorite {index}",
                "values": dict(sample),
                "created_at": "2026-01-01T00:00:00Z",
                "updated_at": "2026-01-01T00:00:00Z",
            }
            for index in range(501)
        ]
        with tempfile.TemporaryDirectory() as temp_dir:
            repository = UMHLFavoritesRepository(
                Path(temp_dir) / "favorites.json"
            )
            with self.assertRaises(ValueError):
                repository.import_payload(
                    {
                        "schema_version": 1,
                        "plugin_id": UMHL_PLUGIN_ID,
                        "plugin_version": UMHL_PLUGIN_VERSION,
                        "favorites": items,
                    }
                )


if __name__ == "__main__":
    unittest.main()
