from __future__ import annotations

from collections import Counter
import json
from pathlib import Path
import sys
import tempfile
import unittest
from uuid import uuid4

from core.camera.controller import CameraController
from core.i18n import Translator
from core.plugins.api import PluginManifest
from core.plugins.registry import PluginRegistry
from plugins.decovision.manifest import (
    PARAMETERS,
    PARAMETERS_BY_KEY,
    RESET_KEY,
    VISION_MODE_KEYS,
)
from plugins.decovision.plugin import DecoVisionPlugin, PLUGIN
from plugins.decovision.store import (
    FavoritesRepository,
    ParameterStateStore,
    normalize_snapshot,
)


class FakePluginHost:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.sent: list[tuple[str, bool | int | float]] = []
        self.callbacks: dict[str, object] = {}
        self._next_id = 0

    def send_parameter(self, address: str, value: bool | int | float) -> None:
        self.sent.append((address, value))

    def schedule_ui(self, _delay_ms: int, callback) -> str:
        self._next_id += 1
        after_id = str(self._next_id)
        self.callbacks[after_id] = callback
        return after_id

    def cancel_ui(self, after_id: str | None) -> None:
        if after_id:
            self.callbacks.pop(after_id, None)

    def plugin_data_dir(self, plugin_id: str) -> Path:
        return self.root / plugin_id

    def translate(self, key: str, **_values) -> str:
        return key

    def get_plugin_page(self, _plugin_id: str, default: str) -> str:
        return default

    def set_plugin_page(self, _plugin_id: str, _page_id: str) -> None:
        pass

    def run_callbacks(self) -> None:
        callbacks = list(self.callbacks.values())
        self.callbacks.clear()
        for callback in callbacks:
            callback()


def complete_values() -> dict[str, bool | float]:
    return {
        parameter.key: (
            False if parameter.kind == "bool" else 0.5
        )
        for parameter in PARAMETERS
    }


class PluginManifestTests(unittest.TestCase):
    def test_decovision_manifest_matches_verified_contract(self) -> None:
        self.assertEqual(len(PARAMETERS), 65)
        self.assertEqual(len({item.address for item in PARAMETERS}), 65)
        kinds = Counter(item.kind for item in PARAMETERS)
        self.assertEqual(kinds, Counter({"float": 38, "bool": 27}))
        sections = Counter(item.section_id for item in PARAMETERS)
        self.assertEqual(
            sections,
            Counter(
                {
                    "color_exposure": 13,
                    "stylization": 15,
                    "lens_light": 9,
                    "noise_screen": 14,
                    "retro_mosaic": 8,
                    "vision_reset": 6,
                }
            ),
        )
        self.assertTrue(
            all(
                item.address.startswith(
                    "/avatar/parameters/DecoVision/"
                )
                for item in PARAMETERS
            )
        )

    def test_builtin_registry_discovers_decovision(self) -> None:
        registry = PluginRegistry.discover()
        self.assertEqual(
            [item.plugin_id for item in registry.manifests],
            ["decovision"],
        )
        self.assertEqual(registry.errors, ())

    def test_broken_plugin_is_isolated_during_discovery(self) -> None:
        package_name = f"fake_plugins_{uuid4().hex}"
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
                        "    label_key='plugins.good',",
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
        self.assertIn("broken plugin", registry.errors[0].error)

    def test_all_plugin_labels_exist_in_four_catalogues(self) -> None:
        keys = {
            PLUGIN.label_key,
        }
        keys.update(item.label_key for item in PARAMETERS)
        for language in ("en", "ja", "zh-TW", "zh-CN"):
            translator = Translator(language)
            for key in keys:
                self.assertNotEqual(translator.translate(key), key)

    def test_plugin_row_is_ordered_by_manifest_order(self) -> None:
        def factory(_host):
            raise AssertionError("factory is not called by registry")

        later_plugin = PluginManifest(
            "later-plugin",
            "plugins.later_plugin",
            "1",
            20,
            factory,
        )
        earlier_plugin = PluginManifest(
            "earlier-plugin",
            "plugins.earlier_plugin",
            "1",
            10,
            factory,
        )
        self.assertEqual(
            [
                item.plugin_id
                for item in PluginRegistry(
                    [later_plugin, earlier_plugin]
                ).manifests
            ],
            ["earlier-plugin", "later-plugin"],
        )


class DecoVisionRuntimeTests(unittest.TestCase):
    def test_runtime_tracks_all_parameters_and_restores_saved_state(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            host = FakePluginHost(Path(temp_dir))
            plugin = DecoVisionPlugin(host, PLUGIN)
            for parameter in PARAMETERS:
                value = False if parameter.kind == "bool" else 0.5
                self.assertTrue(
                    plugin.on_osc(parameter.address, [value])
                )
                plugin.on_ui_event(parameter.address, value)
            snapshot = plugin.snapshot_values()
            self.assertIsNotNone(snapshot)
            self.assertFalse(snapshot[RESET_KEY])
            plugin.shutdown()

            restored_host = FakePluginHost(Path(temp_dir))
            restored = DecoVisionPlugin(restored_host, PLUGIN)
            restored.restore_state()
            restored_addresses = {
                address for address, _value in restored_host.sent
            }
            self.assertEqual(
                restored_addresses,
                {parameter.address for parameter in PARAMETERS},
            )
            reset_values = [
                value
                for address, value in restored_host.sent
                if address == PARAMETERS_BY_KEY[RESET_KEY].address
            ]
            self.assertEqual(reset_values, [False])
            restored.shutdown()

    def test_vision_mode_is_sent_as_one_mutually_exclusive_group(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            host = FakePluginHost(Path(temp_dir))
            plugin = DecoVisionPlugin(host, PLUGIN)
            target = VISION_MODE_KEYS[2]
            plugin.set_bool(target, True)
            mode_values = {
                address.rsplit("/", 1)[-1]: value
                for address, value in host.sent
                if any(key.endswith(address.rsplit("/", 1)[-1]) for key in VISION_MODE_KEYS)
            }
            self.assertEqual(
                [key for key, value in mode_values.items() if value],
                [target.rsplit("/", 1)[-1]],
            )
            plugin.shutdown()

    def test_reset_sends_true_then_false(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            host = FakePluginHost(Path(temp_dir))
            plugin = DecoVisionPlugin(host, PLUGIN)
            plugin.trigger_reset()
            self.assertEqual(host.sent[-1][1], True)
            host.run_callbacks()
            self.assertEqual(host.sent[-1][0], PARAMETERS_BY_KEY[RESET_KEY].address)
            self.assertEqual(host.sent[-1][1], False)
            plugin.shutdown()

    def test_snapshot_rejects_incomplete_and_normalizes_values(self) -> None:
        values = complete_values()
        values[VISION_MODE_KEYS[0]] = True
        values[VISION_MODE_KEYS[1]] = True
        normalized = normalize_snapshot(values)
        self.assertTrue(normalized[VISION_MODE_KEYS[0]])
        self.assertFalse(normalized[VISION_MODE_KEYS[1]])
        self.assertFalse(normalized[RESET_KEY])
        incomplete = dict(values)
        incomplete.pop(next(iter(incomplete)))
        with self.assertRaises(ValueError):
            normalize_snapshot(incomplete)


class FavoriteRepositoryTests(unittest.TestCase):
    def test_crud_rename_duplicate_reorder_and_last_used(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            repository = FavoritesRepository(Path(temp_dir) / "favorites.json")
            first = repository.add("Cinematic", complete_values())
            second = repository.add("Cinematic", complete_values())
            self.assertEqual(first.name, "Cinematic")
            self.assertEqual(second.name, "Cinematic (2)")
            renamed = repository.rename(second.favorite_id, "Neon")
            self.assertEqual(renamed.name, "Neon")
            duplicate = repository.duplicate(first.favorite_id)
            self.assertEqual(duplicate.name, "Cinematic (2)")
            repository.reorder(
                [duplicate.favorite_id, renamed.favorite_id, first.favorite_id]
            )
            self.assertEqual(
                [item.name for item in repository.favorites],
                ["Cinematic (2)", "Neon", "Cinematic"],
            )
            used = repository.mark_used(renamed.favorite_id)
            self.assertIsNotNone(used.last_used_at)
            repository.delete(first.favorite_id)
            self.assertEqual(len(repository.favorites), 2)
            reloaded = FavoritesRepository(repository.path)
            reloaded.load()
            self.assertEqual(
                [item.name for item in reloaded.favorites],
                ["Cinematic (2)", "Neon"],
            )

    def test_import_merges_without_overwriting(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            repository = FavoritesRepository(Path(temp_dir) / "favorites.json")
            existing = repository.add("Look", complete_values())
            payload = repository.to_export_payload()
            count = repository.import_payload(payload)
            self.assertEqual(count, 1)
            self.assertEqual(len(repository.favorites), 2)
            self.assertEqual(repository.favorites[0].favorite_id, existing.favorite_id)
            self.assertEqual(repository.favorites[1].name, "Look (2)")
            self.assertNotEqual(
                repository.favorites[0].favorite_id,
                repository.favorites[1].favorite_id,
            )

    def test_invalid_files_are_backed_up_and_state_round_trips(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            favorites_path = root / "favorites.json"
            favorites_path.write_text("{invalid", encoding="utf-8")
            repository = FavoritesRepository(favorites_path)
            repository.load()
            self.assertEqual(repository.favorites, [])
            self.assertIsNotNone(repository.last_backup_path)
            self.assertTrue(repository.last_backup_path.exists())

            state_path = root / "state.json"
            state = ParameterStateStore(state_path)
            state.save({"DecoMode/HueShift": 0.25})
            restored = ParameterStateStore(state_path)
            self.assertEqual(
                restored.load(),
                {"DecoMode/HueShift": 0.25, RESET_KEY: False},
            )

    def test_export_payload_has_expected_contract(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            repository = FavoritesRepository(Path(temp_dir) / "favorites.json")
            repository.add("Look", complete_values())
            payload = repository.to_export_payload()
            self.assertEqual(payload["plugin_id"], "decovision")
            self.assertEqual(payload["plugin_version"], "1.3.5b")
            self.assertEqual(len(payload["favorites"][0]["values"]), 65)
            json.loads(json.dumps(payload))


class OscRoutingTests(unittest.TestCase):
    def test_non_camera_avatar_parameter_is_forwarded_to_plugin_listener(self) -> None:
        controller = CameraController(sender_port=0, listen_port=0)
        received: list[tuple[str, list[object]]] = []

        def listener(address, args):
            received.append((address, list(args)))
            return address.startswith("/avatar/parameters/DecoVision/")

        controller.add_parameter_listener(listener)
        try:
            handled = controller.handle_incoming_osc(
                "/avatar/parameters/DecoVision/DecoMode/HueShift",
                [0.25],
            )
            self.assertTrue(handled)
            self.assertEqual(
                received,
                [
                    (
                        "/avatar/parameters/DecoVision/DecoMode/HueShift",
                        [0.25],
                    )
                ],
            )
        finally:
            controller.stop()

    def test_send_parameter_validates_and_uses_avatar_address(self) -> None:
        controller = CameraController(sender_port=0, listen_port=0)
        try:
            with self.assertRaises(ValueError):
                controller.send_parameter("/usercamera/Capture", True)
            with self.assertRaises(TypeError):
                controller.send_parameter("/avatar/parameters/test", "bad")
            self.assertEqual(
                controller.send_parameter("/avatar/parameters/test", 0.5),
                1,
            )
        finally:
            controller.stop()


if __name__ == "__main__":
    unittest.main()
