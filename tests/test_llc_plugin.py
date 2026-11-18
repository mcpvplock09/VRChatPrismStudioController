from __future__ import annotations

import json
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
import tempfile
import unittest

from core.i18n import Translator
from plugins.llc_shader_controller.dome import LLCDirectionDome
from plugins.llc_shader_controller.manifest import (
    CONTROLS,
    CONTROLS_BY_KEY,
    DEFAULT_VALUES,
    TEMPERATURE_MAX_KELVIN,
    TEMPERATURE_MIN_KELVIN,
    kelvin_to_value,
    value_to_horizontal,
    value_to_kelvin,
    value_to_vertical,
)
from plugins.llc_shader_controller.mapping import (
    auto_detect_mapping,
    normalize_parameter_address,
    parameter_name,
    read_osc_config,
    validate_mapping,
)
from plugins.llc_shader_controller.plugin import (
    PLUGIN,
    LLCPlugin,
)
from plugins.llc_shader_controller.store import (
    LLCPresetStore,
    LLCProfile,
    LLCProfileStore,
    LLCStateStore,
    normalize_values,
)


class FakeLLCHost:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.sent: list[tuple[str, bool | int | float]] = []
        self.callbacks: dict[str, object] = {}
        self._next_id = 0

    def send_parameter(
        self,
        address: str,
        value: bool | int | float,
    ) -> None:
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


def custom_mapping() -> dict[str, str]:
    mapping = {control.key: "" for control in CONTROLS}
    mapping.update(
        {
            "enabled": "/avatar/parameters/LightLimitEnable",
            "brightness_min": "/avatar/parameters/LightLimitMin",
            "color_temperature": "/avatar/parameters/LightLimitColorTemp",
            "direction_horizontal": "/avatar/parameters/LLC_LightH",
            "backlight_enabled": "/avatar/parameters/LLC_Backlight",
        }
    )
    return mapping


class LLCManifestTests(unittest.TestCase):
    def test_headless_self_test_includes_llc_plugin(self) -> None:
        from core.app import headless_self_test

        output = StringIO()
        with redirect_stdout(output):
            result = headless_self_test()
        self.assertEqual(result, 0, output.getvalue())
        self.assertIn("plugins=ok", output.getvalue())

    def test_control_contract_and_units_round_trip(self) -> None:
        self.assertEqual(len(CONTROLS), 13)
        self.assertEqual(len(CONTROLS_BY_KEY), 13)
        aliases = [
            alias.casefold()
            for control in CONTROLS
            for alias in control.aliases
        ]
        self.assertEqual(len(aliases), len(set(aliases)))
        self.assertAlmostEqual(
            value_to_kelvin(kelvin_to_value(3200.0)),
            3200.0,
        )
        self.assertAlmostEqual(
            value_to_kelvin(kelvin_to_value(9000.0)),
            9000.0,
        )
        self.assertEqual(kelvin_to_value(TEMPERATURE_MIN_KELVIN), -1.0)
        self.assertEqual(kelvin_to_value(TEMPERATURE_MAX_KELVIN), 1.0)
        self.assertAlmostEqual(value_to_horizontal(0.5), 0.0)
        self.assertAlmostEqual(value_to_vertical(0.5), 0.0)

    def test_all_llc_labels_exist_in_four_catalogues(self) -> None:
        keys = {
            PLUGIN.label_key,
            "plugins.llc_shader_controller.tab.light",
            "plugins.llc_shader_controller.tab.backlight",
            "plugins.llc_shader_controller.tab.presets",
            "plugins.llc_shader_controller.mapping.title",
            "plugins.llc_shader_controller.mapping.hint",
            "plugins.llc_shader_controller.status.default",
            "plugins.llc_shader_controller.temperature.readout",
            "plugins.llc_shader_controller.direction.readout",
            "plugins.llc_shader_controller.presets.hint",
        }
        keys.update(control.label_key for control in CONTROLS)
        keys.update(
            f"plugins.llc_shader_controller.temperature.name.{name}"
            for name in ("warm", "neutral", "cool")
        )
        for language in ("en", "ja", "zh-TW", "zh-CN"):
            translator = Translator(language)
            for key in keys:
                self.assertNotEqual(translator.translate(key), key)

    def test_dome_pointer_mapping(self) -> None:
        horizontal, vertical = LLCDirectionDome.pointer_to_direction(
            50,
            25,
            100,
            100,
        )
        self.assertAlmostEqual(horizontal, 0.0)
        self.assertGreater(vertical, 0.0)
        self.assertAlmostEqual(
            LLCDirectionDome.vertical_to_y(
                vertical,
                100.0,
                100.0,
            ),
            25.0,
        )
        _, horizon = LLCDirectionDome.pointer_to_direction(
            50,
            63,
            100,
            100,
        )
        self.assertAlmostEqual(horizon, 0.0)
        self.assertAlmostEqual(
            LLCDirectionDome.vertical_to_y(
                horizon,
                100.0,
                100.0,
            ),
            63.0,
        )
        horizontal, vertical = LLCDirectionDome.pointer_to_direction(
            50,
            25,
            100,
            100,
            vertical_enabled=False,
        )
        self.assertAlmostEqual(horizontal, 0.0)
        self.assertAlmostEqual(vertical, 0.0)
        wrapped_right, _ = LLCDirectionDome.pointer_to_direction(
            101,
            25,
            100,
            100,
        )
        wrapped_left, _ = LLCDirectionDome.pointer_to_direction(
            -1,
            25,
            100,
            100,
        )
        self.assertAlmostEqual(wrapped_right, -176.4)
        self.assertAlmostEqual(wrapped_left, 176.4)


class LLCMappingTests(unittest.TestCase):
    def test_address_normalization_and_duplicate_rejection(self) -> None:
        self.assertEqual(
            normalize_parameter_address("LightLimitColorTemp"),
            "/avatar/parameters/LightLimitColorTemp",
        )
        self.assertEqual(
            parameter_name("/avatar/parameters/LLC/Nested"),
            "LLC/Nested",
        )
        with self.assertRaises(ValueError):
            validate_mapping(
                {
                    "enabled": "/avatar/parameters/Same",
                    "brightness_min": "Same",
                }
            )
        with self.assertRaises(ValueError):
            normalize_parameter_address("/avatar/parameters/")
        with self.assertRaises(ValueError):
            normalize_parameter_address("Broken\x00Name")

    def test_auto_detection_and_osc_json_import(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "osc.json"
            path.write_text(
                json.dumps(
                    {
                        "parameters": [
                            {
                                "name": "LightLimitColorTemp",
                                "input": {
                                    "address": (
                                        "/avatar/parameters/"
                                        "LightLimitColorTemp"
                                    )
                                },
                            },
                            {
                                "name": "LightLimitMin",
                                "output": {
                                    "address": (
                                        "/avatar/parameters/LightLimitMin"
                                    )
                                },
                            },
                        ]
                    }
                ),
                encoding="utf-8",
            )
            addresses = read_osc_config(path)
            detected = auto_detect_mapping(addresses)
            self.assertEqual(
                detected["color_temperature"],
                "/avatar/parameters/LightLimitColorTemp",
            )
            self.assertEqual(
                detected["brightness_min"],
                "/avatar/parameters/LightLimitMin",
            )
            self.assertEqual(detected["enabled"], "")

    def test_profile_store_round_trip(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "profiles.json"
            store = LLCProfileStore(path)
            store.save(
                LLCProfile(
                    avatar_id="avtr-test",
                    avatar_name="Test Avatar",
                    mapping=custom_mapping(),
                    updated_at="",
                )
            )
            restored = LLCProfileStore(path).load()
            profile = restored["avtr-test"]
            self.assertEqual(profile.avatar_name, "Test Avatar")
            self.assertEqual(
                profile.mapping["color_temperature"],
                "/avatar/parameters/LightLimitColorTemp",
            )

    def test_invalid_profile_and_preset_files_are_backed_up(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            profile_path = Path(temp_dir) / "profiles.json"
            profile_path.write_text("{invalid", encoding="utf-8")
            profiles = LLCProfileStore(profile_path)
            profiles.load()
            self.assertEqual(profiles.profiles, {})
            self.assertIsNotNone(profiles.last_backup_path)
            self.assertTrue(profiles.last_backup_path.exists())

            preset_path = Path(temp_dir) / "presets.json"
            preset_path.write_text(
                json.dumps(
                    {
                        "schema_version": 99,
                        "plugin_id": "llc_shader_controller",
                        "presets": [],
                    }
                ),
                encoding="utf-8",
            )
            presets = LLCPresetStore(preset_path)
            presets.load()
            self.assertEqual(presets.presets, [])
            self.assertIsNotNone(presets.last_backup_path)
            self.assertTrue(presets.last_backup_path.exists())

    def test_auto_detection_preserves_manual_mapping_and_uniqueness(
        self,
    ) -> None:
        existing = {control.key: "" for control in CONTROLS}
        existing["enabled"] = "/avatar/parameters/CustomEnable"
        detected = auto_detect_mapping(
            (
                "/avatar/parameters/CustomEnable",
                "/avatar/parameters/LightLimitColorTemp",
                "/avatar/parameters/LightLimitMax",
            ),
            existing,
        )
        self.assertEqual(
            detected["enabled"],
            "/avatar/parameters/CustomEnable",
        )
        self.assertEqual(
            detected["color_temperature"],
            "/avatar/parameters/LightLimitColorTemp",
        )
        self.assertEqual(
            detected["brightness_max"],
            "/avatar/parameters/LightLimitMax",
        )

    def test_osc_import_rejects_malformed_oversized_and_empty_configs(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            malformed = root / "malformed.json"
            malformed.write_text("{", encoding="utf-8")
            with self.assertRaises(ValueError):
                read_osc_config(malformed)

            empty = root / "empty.json"
            empty.write_text('{"parameters": []}', encoding="utf-8")
            with self.assertRaises(ValueError):
                read_osc_config(empty)

            oversized = root / "oversized.json"
            oversized.write_bytes(b"x" * (4 * 1024 * 1024 + 1))
            with self.assertRaises(ValueError):
                read_osc_config(oversized)


class LLCRuntimeTests(unittest.TestCase):
    def test_unconfirmed_default_names_are_not_sent_during_restore(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            host = FakeLLCHost(Path(temp_dir))
            plugin = LLCPlugin(host, PLUGIN)
            plugin.restore_state()
            self.assertEqual(host.sent, [])
            plugin.set_bool("enabled", True)
            self.assertEqual(
                host.sent,
                [("/avatar/parameters/LightLimitEnable", True)],
            )
            plugin.shutdown()

    def test_runtime_only_sends_bound_parameters_and_restores_avatar(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            host = FakeLLCHost(Path(temp_dir))
            plugin = LLCPlugin(host, PLUGIN)
            plugin.on_avatar_change("avtr-test")
            self.assertFalse(plugin.has_saved_profile())
            plugin.set_mapping(custom_mapping())
            self.assertTrue(plugin.has_saved_profile())
            host.sent.clear()
            plugin.set_bool("enabled", True)
            plugin.set_float("color_temperature", 0.0)
            plugin.set_float("brightness_max", 0.8)
            host.run_callbacks()
            addresses = {address for address, _value in host.sent}
            self.assertEqual(
                addresses,
                {
                    "/avatar/parameters/LightLimitEnable",
                    "/avatar/parameters/LightLimitColorTemp",
                },
            )
            self.assertFalse(
                plugin.on_osc(
                    "/avatar/parameters/Unmapped",
                    [0.5],
                )
            )
            self.assertTrue(
                plugin.on_osc(
                    "/avatar/parameters/LightLimitColorTemp",
                    [0.25],
                )
            )
            plugin.shutdown()

            restored_host = FakeLLCHost(Path(temp_dir))
            restored = LLCPlugin(restored_host, PLUGIN)
            restored.on_avatar_change("avtr-test")
            self.assertTrue(restored.has_saved_profile())
            restored_addresses = {
                address for address, _value in restored_host.sent
            }
            self.assertEqual(
                restored_addresses,
                {
                    "/avatar/parameters/LightLimitEnable",
                    "/avatar/parameters/LightLimitMin",
                    "/avatar/parameters/LightLimitColorTemp",
                    "/avatar/parameters/LLC_LightH",
                    "/avatar/parameters/LLC_Backlight",
                },
            )
            restored.shutdown()

    def test_missing_vertical_direction_keeps_other_controls(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            host = FakeLLCHost(Path(temp_dir))
            plugin = LLCPlugin(host, PLUGIN)
            plugin.set_mapping(custom_mapping())
            self.assertIn("direction_horizontal", plugin.mapped_keys())
            self.assertNotIn("direction_vertical", plugin.mapped_keys())
            plugin.set_direction(0.5, 0.75)
            host.run_callbacks()
            addresses = {address for address, _value in host.sent}
            self.assertIn("/avatar/parameters/LLC_LightH", addresses)
            self.assertNotIn(
                "/avatar/parameters/LLC_LightV",
                addresses,
            )
            plugin.shutdown()

    def test_float_updates_are_coalesced_to_latest_value(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            host = FakeLLCHost(Path(temp_dir))
            plugin = LLCPlugin(host, PLUGIN)
            plugin.set_mapping(custom_mapping())
            host.sent.clear()
            plugin.set_float("brightness_min", 0.1)
            plugin.set_float("brightness_min", 0.2)
            plugin.set_float("brightness_min", 0.3)
            host.run_callbacks()
            sends = [
                item
                for item in host.sent
                if item[0] == "/avatar/parameters/LightLimitMin"
            ]
            self.assertEqual(sends, [("/avatar/parameters/LightLimitMin", 0.3)])
            plugin.shutdown()

    def test_avatar_change_loads_only_its_saved_mapping(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            host = FakeLLCHost(Path(temp_dir))
            plugin = LLCPlugin(host, PLUGIN)
            plugin.on_avatar_change("avatar-a")
            plugin.set_mapping(custom_mapping())
            plugin.shutdown()

            restored_host = FakeLLCHost(Path(temp_dir))
            restored = LLCPlugin(restored_host, PLUGIN)
            restored.on_avatar_change("avatar-a")
            self.assertTrue(restored.has_saved_profile())
            self.assertIn(
                "/avatar/parameters/LightLimitEnable",
                {address for address, _value in restored_host.sent},
            )
            restored_host.sent.clear()
            restored.on_avatar_change("avatar-b")
            self.assertFalse(restored.has_saved_profile())
            self.assertEqual(restored_host.sent, [])
            restored.shutdown()

    def test_invalid_osc_types_are_ignored_and_float_is_clamped(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            plugin = LLCPlugin(
                FakeLLCHost(Path(temp_dir)),
                PLUGIN,
            )
            plugin.set_mapping(custom_mapping())
            self.assertFalse(
                plugin.on_osc(
                    "/avatar/parameters/LightLimitEnable",
                    [2],
                )
            )
            self.assertFalse(
                plugin.on_osc(
                    "/avatar/parameters/LightLimitColorTemp",
                    ["bad"],
                )
            )
            self.assertTrue(
                plugin.on_osc(
                    "/avatar/parameters/LightLimitColorTemp",
                    [5.0],
                )
            )
            self.assertEqual(
                plugin.current_values()["color_temperature"],
                1.0,
            )
            plugin.shutdown()

    def test_presets_store_values_and_mark_last_used(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "presets.json"
            store = LLCPresetStore(path)
            preset = store.add("Warm Rim", DEFAULT_VALUES)
            store.mark_used(preset.preset_id)
            restored = LLCPresetStore(path)
            restored.load()
            self.assertEqual(restored.presets[0].name, "Warm Rim")
            self.assertIsNotNone(restored.presets[0].last_used_at)

    def test_preset_values_and_state_validate_ranges_and_types(self) -> None:
        partial = normalize_values({"brightness_min": 0.25})
        self.assertEqual(partial["brightness_min"], 0.25)
        self.assertEqual(partial["brightness_max"], 1.0)
        with self.assertRaises(ValueError):
            normalize_values({"enabled": 1})
        with self.assertRaises(ValueError):
            normalize_values({"brightness_min": True})
        with self.assertRaises(ValueError):
            normalize_values({"color_temperature": 1.1})
        with self.assertRaises(ValueError):
            normalize_values({"unknown": 0.5})

        with tempfile.TemporaryDirectory() as temp_dir:
            state_path = Path(temp_dir) / "state.json"
            state = LLCStateStore(state_path)
            state.save(partial)
            self.assertEqual(
                LLCStateStore(state_path).load()["brightness_min"],
                0.25,
            )
            state_path.write_text("{invalid", encoding="utf-8")
            invalid = LLCStateStore(state_path)
            self.assertEqual(invalid.load(), {})
            self.assertIsNotNone(invalid.last_backup_path)


if __name__ == "__main__":
    unittest.main()
