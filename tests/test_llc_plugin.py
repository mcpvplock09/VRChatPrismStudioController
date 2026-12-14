from __future__ import annotations

from contextlib import redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

from core.i18n import Translator
from plugins.llc_shader_controller.catalog import (
    CATALOG,
    CATALOG_BY_ID,
    COLOR_UI_GROUPS,
    COLOR_UI_GROUPS_BY_ID,
    CONTROL_IDS,
    DEFAULT_VALUES,
    SHADER_CAPABILITIES,
    LLC_VERSION,
    PARAMETER_PREFIX,
    SYSTEM_INDEX_ADDRESS,
    SYSTEM_OVERRIDE_ADDRESS,
    SYSTEM_VALUE_ADDRESS,
)
from plugins.llc_shader_controller.dome import LLCDirectionDome
from plugins.llc_shader_controller.manifest import (
    DIRECTION_AZIMUTH_KEY,
    DIRECTION_ELEVATION_KEY,
    DIRECTION_ENABLED_KEY,
    STANDARD_LIGHT_DIRECTION_KEY,
    display_to_value,
    validate_manifest,
)
from plugins.llc_shader_controller.mapping import (
    LLCConfigCapabilities,
    OSCConfigEntry,
    detect_capabilities,
    migrate_legacy_mapping,
    parse_osc_entries,
    read_avatar_osc_entries,
    read_latest_avatar_osc_config,
    read_osc_config_entries,
    validate_mapping,
)
from plugins.llc_shader_controller.plugin import LLCPlugin, PLUGIN
from plugins.llc_shader_controller.store import (
    LLCPresetStore,
    LLCProfile,
    LLCProfileStore,
    LLCStateStore,
    normalize_values,
)
from plugins.llc_shader_controller.view import effective_control_ids
from ui.color_picker import hsv_to_rgb, rgb_to_hsv


class FakeLLCHost:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.sent: list[tuple[str, bool | int | float]] = []
        self.batches: list[list[tuple[str, bool | int | float]]] = []
        self.callbacks: dict[str, object] = {}
        self.delays: list[int] = []
        self._next_id = 0

    def send_parameter(
        self,
        address: str,
        value: bool | int | float,
    ) -> None:
        self.sent.append((address, value))

    def send_parameters(
        self,
        messages: list[tuple[str, bool | int | float]],
    ) -> None:
        self.batches.append(list(messages))
        self.sent.extend(messages)

    def schedule_ui(self, delay_ms: int, callback) -> str:
        self._next_id += 1
        after_id = str(self._next_id)
        self.callbacks[after_id] = callback
        self.delays.append(int(delay_ms))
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


def entries(*addresses: str) -> tuple[OSCConfigEntry, ...]:
    return tuple(
        OSCConfigEntry(name=address.rsplit("/", 1)[-1], address=address)
        for address in addresses
    )


def expanded_standard_entries() -> tuple[OSCConfigEntry, ...]:
    return entries(
        SYSTEM_INDEX_ADDRESS,
        SYSTEM_VALUE_ADDRESS,
        SYSTEM_OVERRIDE_ADDRESS,
        f"{PARAMETER_PREFIX}Light/MinLight",
        f"{PARAMETER_PREFIX}Light/MaxLight",
        f"{PARAMETER_PREFIX}Color/ColorTemperature",
        f"{PARAMETER_PREFIX}Light/LightDirection",
        f"{PARAMETER_PREFIX}LilToon/Backlight/UseBacklight",
    )


def expanded_advanced_entries() -> tuple[OSCConfigEntry, ...]:
    return entries(
        f"{PARAMETER_PREFIX}Light/MinLight",
        f"{PARAMETER_PREFIX}Light/LightDirection.Enable",
        f"{PARAMETER_PREFIX}Light/LightDirection.X",
        f"{PARAMETER_PREFIX}Light/LightDirection.Y",
    )


class LLCCatalogTests(unittest.TestCase):
    def test_color_ui_groups_are_limited_to_backlight_and_rimlight(
        self,
    ) -> None:
        self.assertEqual(
            {group.group_id for group in COLOR_UI_GROUPS},
            {
                "lil_backlight_color",
                "lil_rim_color",
                "lil_distance_fade_rim_color",
                "poi_backlight_color",
            },
        )
        self.assertNotIn(
            "lil_distance_fade_color",
            COLOR_UI_GROUPS_BY_ID,
        )
        for group in COLOR_UI_GROUPS:
            self.assertEqual(len(group.rgb_keys), 3)
            self.assertIn(group.intensity_key, CATALOG_BY_ID)
            if group.alpha_key:
                self.assertIn(group.alpha_key, CATALOG_BY_ID)
        rim = COLOR_UI_GROUPS_BY_ID["lil_rim_color"]
        self.assertTrue(rim.has_complete_rgb(set(rim.rgb_keys)))
        self.assertFalse(rim.has_complete_rgb(set(rim.rgb_keys[:2])))

    def test_hsv_rgb_round_trip(self) -> None:
        for expected in (
            (0.1, 0.4, 0.8),
            (0.5, 1.0, 0.35),
            (0.83, 0.2, 1.0),
        ):
            actual = rgb_to_hsv(*hsv_to_rgb(*expected))
            for left, right in zip(actual, expected):
                self.assertAlmostEqual(left, right)

    def test_static_catalog_matches_llc_2122_surface(self) -> None:
        self.assertEqual(LLC_VERSION, "2.12.2")
        self.assertEqual(len(CATALOG), 79)
        self.assertEqual(validate_manifest(), [])
        self.assertEqual(
            CATALOG_BY_ID["brightness_min"].address,
            f"{PARAMETER_PREFIX}Light/MinLight",
        )
        self.assertEqual(
            CATALOG_BY_ID["color_temperature"].address,
            f"{PARAMETER_PREFIX}Color/ColorTemperature",
        )
        self.assertEqual(
            CATALOG_BY_ID["backlight_strength"].address,
            f"{PARAMETER_PREFIX}LilToon/Backlight/"
            "BacklightColor.intensity",
        )
        self.assertEqual(
            CATALOG_BY_ID["pp_lighting_multiplier"].address,
            f"{PARAMETER_PREFIX}Poiyomi/PPAnimations/"
            "LightingMultiplier",
        )
        self.assertEqual(
            CATALOG_BY_ID["lil_vrc_lv_rim_border"].address,
            f"{PARAMETER_PREFIX}LilToon/VRCLV/RimBorder",
        )
        self.assertIn("rimlight_border", CONTROL_IDS)
        self.assertIn("distance_fade_strength", CONTROL_IDS)
        self.assertIn("ssao_quality", CONTROL_IDS)
        self.assertEqual(
            CATALOG_BY_ID["rimlight_color_a"].address,
            f"{PARAMETER_PREFIX}LilToon/Rimlight/Color.a",
        )
        self.assertEqual(
            CATALOG_BY_ID["distance_fade_rim_color_r"].address,
            f"{PARAMETER_PREFIX}LilToon/DistanceFade/RimColor.r",
        )
        self.assertEqual(
            CATALOG_BY_ID["distance_fade_rim_fresnel_power"].address,
            f"{PARAMETER_PREFIX}LilToon/DistanceFade/RimFresnelPower",
        )
        self.assertEqual(
            CATALOG_BY_ID["poi_backlight_color_a"].address,
            f"{PARAMETER_PREFIX}Poiyomi/Backlight/BacklightColor.a",
        )

    def test_shader_capability_markers_include_empty_unlitwf(self) -> None:
        by_id = {
            capability.shader_id: capability
            for capability in SHADER_CAPABILITIES
        }
        self.assertTrue(by_id["lilToon"].has_controllable_parameters)
        self.assertTrue(by_id["poiyomi"].has_controllable_parameters)
        self.assertFalse(by_id["unlitWF"].has_controllable_parameters)
        self.assertIn("no controllable", by_id["unlitWF"].note)

    def test_all_labels_and_ui_keys_exist(self) -> None:
        keys = {
            PLUGIN.label_key,
            "capabilities.open",
            "capabilities.title",
            "status.expanded",
            "status.compressed",
            "status.mixed",
            "status.unverified",
            "status.unavailable",
            "direction.partial",
            "presets.skipped",
            "capabilities.unlitwf",
            "capabilities.animation_disabled",
            "capabilities.not_generated",
        }
        keys.update(
            f"capabilities.transport.{transport}"
            for transport in (
                "expanded",
                "compressed",
                "mixed",
                "unverified",
                "unavailable",
            )
        )
        keys.update(
            f"capabilities.direction.{direction}"
            for direction in (
                "standard",
                "advanced",
                "partial",
                "unavailable",
            )
        )
        keys.update(
            spec.label_key.removeprefix("plugins.llc_shader_controller.")
            for spec in CATALOG
        )
        for language in ("en", "ja", "zh-TW", "zh-CN"):
            translator = Translator(
                language,
                plugin_locales={
                    "llc_shader_controller": (
                        Path("plugins/llc_shader_controller/locales")
                    )
                },
            ).for_plugin("llc_shader_controller")
            for key in keys:
                self.assertNotEqual(translator.translate(key), key)

    def test_headless_self_test_includes_llc_plugin(self) -> None:
        from core.app import headless_self_test

        output = StringIO()
        with redirect_stdout(output):
            result = headless_self_test()
        self.assertEqual(result, 0, output.getvalue())
        self.assertIn("plugins=ok", output.getvalue())

    def test_development_asset_is_ignored_and_not_in_build_spec(self) -> None:
        gitignore = Path(".gitignore").read_text(encoding="utf-8")
        spec = Path("VRChatPrismStudioController.spec").read_text(
            encoding="utf-8"
        )
        self.assertIn("test_unity-asset/", gitignore.splitlines())
        self.assertNotIn("test_unity-asset", spec)

    def test_control_display_round_trip(self) -> None:
        max_light = CATALOG_BY_ID["brightness_max"]
        self.assertAlmostEqual(
            display_to_value(max_light, 5.0),
            0.5,
        )
        gamma = CATALOG_BY_ID["gamma"]
        normalized = display_to_value(gamma, 1.0)
        self.assertAlmostEqual(
            gamma.raw_min
            + normalized * (gamma.raw_max - gamma.raw_min),
            1.0,
        )

    def test_dome_height_follows_rendered_arc(self) -> None:
        horizontal, vertical = LLCDirectionDome.pointer_to_direction(
            50,
            25,
            100,
            100,
        )
        self.assertAlmostEqual(horizontal, 0.0)
        self.assertAlmostEqual(
            LLCDirectionDome.vertical_to_y(
                vertical,
                100,
                100,
            ),
            25.0,
        )


class LLCCapabilityTests(unittest.TestCase):
    def test_five_osc_json_capability_cases(self) -> None:
        fixture_root = Path("tests/fixtures/llc")
        cases = (
            ("expanded_standard.json", "expanded", "standard"),
            ("compressed_standard.json", "compressed", "unavailable"),
            ("mixed_standard.json", "expanded", "standard"),
            ("advanced_direction.json", "expanded", "advanced"),
            ("partial_direction.json", "expanded", "partial"),
        )
        for filename, transport, direction in cases:
            with self.subTest(filename=filename):
                capabilities = detect_capabilities(
                    read_osc_config_entries(fixture_root / filename)
                )
                self.assertEqual(capabilities.transport, transport)
                self.assertEqual(capabilities.direction_mode, direction)
        compressed = detect_capabilities(
            read_osc_config_entries(
                fixture_root / "compressed_standard.json"
            )
        )
        self.assertFalse(compressed.is_connected)
        self.assertEqual(compressed.available_controls, frozenset())
        self.assertEqual(compressed.compressed_indices, {})
        self.assertIn("Disable it", compressed.note)

    def test_standard_expanded_capabilities(self) -> None:
        capabilities = detect_capabilities(expanded_standard_entries())
        self.assertEqual(capabilities.transport, "expanded")
        self.assertEqual(capabilities.direction_mode, "standard")
        self.assertTrue(capabilities.supports("brightness_min"))
        self.assertTrue(capabilities.supports("light_direction"))
        self.assertFalse(capabilities.supports("direction_vertical"))

    def test_advanced_direction_capabilities(self) -> None:
        capabilities = detect_capabilities(expanded_advanced_entries())
        self.assertEqual(capabilities.direction_mode, "advanced")
        self.assertEqual(
            capabilities.controls[DIRECTION_AZIMUTH_KEY],
            f"{PARAMETER_PREFIX}Light/LightDirection.X",
        )
        self.assertEqual(
            capabilities.controls[DIRECTION_ELEVATION_KEY],
            f"{PARAMETER_PREFIX}Light/LightDirection.Y",
        )
        self.assertTrue(capabilities.supports(DIRECTION_ENABLED_KEY))

    def test_partial_direction_disables_vertical(self) -> None:
        capabilities = detect_capabilities(
            entries(
                f"{PARAMETER_PREFIX}Light/LightDirection.X",
                f"{PARAMETER_PREFIX}Light/LightDirection.Enable",
            )
        )
        self.assertEqual(capabilities.direction_mode, "partial")
        self.assertFalse(capabilities.supports("direction_horizontal"))
        self.assertFalse(capabilities.supports("direction_vertical"))
        self.assertIn("Detailed Light Direction", capabilities.note)

    def test_declared_osc_type_must_match_control_kind(self) -> None:
        capabilities = detect_capabilities(
            (
                OSCConfigEntry(
                    "MinLight",
                    f"{PARAMETER_PREFIX}Light/MinLight",
                    "Bool",
                ),
                OSCConfigEntry(
                    "ReceiveShadow",
                    f"{PARAMETER_PREFIX}LilToon/Backlight/"
                    "ReceiveShadow",
                    "Bool",
                ),
            )
        )
        self.assertFalse(capabilities.supports("brightness_min"))
        self.assertTrue(capabilities.supports("backlight_receive_shadow"))

    def test_compressed_config_without_order_explains_reimport(self) -> None:
        capabilities = detect_capabilities(
            entries(
                SYSTEM_INDEX_ADDRESS,
                SYSTEM_VALUE_ADDRESS,
                SYSTEM_OVERRIDE_ADDRESS,
                f"{PARAMETER_PREFIX}Light/UnknownControl",
            )
        )
        self.assertEqual(capabilities.transport, "unavailable")
        self.assertIn("Disable it", capabilities.note)

    def test_cached_capabilities_normalize_direction_surface(self) -> None:
        capabilities = LLCConfigCapabilities(
            transport="expanded",
            direction_mode="standard",
            controls={
                key: CATALOG_BY_ID[key].address
                for key in (
                    "light_direction",
                    "direction_enabled",
                    "direction_horizontal",
                    "direction_vertical",
                )
            },
            available_controls=frozenset(
                {
                    "light_direction",
                    "direction_enabled",
                    "direction_horizontal",
                    "direction_vertical",
                }
            ),
        )
        restored = LLCConfigCapabilities.from_dict(capabilities.to_dict())
        self.assertTrue(restored.supports("light_direction"))
        self.assertFalse(restored.supports("direction_vertical"))
        self.assertEqual(set(restored.controls), {"light_direction"})

    def test_duplicate_control_addresses_are_rejected(self) -> None:
        address = f"{PARAMETER_PREFIX}Light/MinLight"
        with self.assertRaises(ValueError):
            validate_mapping(
                {
                    "brightness_min": address,
                    "brightness_max": address,
                }
            )

    def test_ui_effective_controls_expose_only_active_direction(self) -> None:
        fixture_root = Path("tests/fixtures/llc")
        standard = detect_capabilities(
            read_osc_config_entries(fixture_root / "expanded_standard.json")
        )
        advanced = detect_capabilities(
            read_osc_config_entries(fixture_root / "advanced_direction.json")
        )
        standard_ids = effective_control_ids(standard)
        advanced_ids = effective_control_ids(advanced)
        self.assertIn("light_direction", standard_ids)
        self.assertNotIn("direction_vertical", standard_ids)
        self.assertIn("direction_enabled", advanced_ids)
        self.assertIn("direction_vertical", advanced_ids)
        self.assertNotIn("light_direction", advanced_ids)

    def test_compressed_parameter_sequence_is_not_usable(self) -> None:
        ordered = (
            "LilToon/Backlight/BacklightBlur",
            "Light/MinLight",
            "Light/LightDirection",
            "Color/Hue",
        )
        items = (
            OSCConfigEntry("Index", LEGACY_INDEX := "/avatar/parameters/Index"),
            OSCConfigEntry(
                "Value",
                LEGACY_VALUE := "/avatar/parameters/Value",
            ),
            OSCConfigEntry("", SYSTEM_OVERRIDE_ADDRESS),
            *(
                OSCConfigEntry(
                    "",
                    f"{PARAMETER_PREFIX}{path}",
                    has_input=False,
                )
                for path in ordered
            ),
        )
        capabilities = detect_capabilities(items)
        self.assertEqual(capabilities.compressed_indices, {})
        self.assertFalse(capabilities.is_connected)
        self.assertEqual(capabilities.available_controls, frozenset())
        self.assertEqual(capabilities.index_address, LEGACY_INDEX)
        self.assertEqual(capabilities.value_address, LEGACY_VALUE)

    def test_config_parser_and_avatar_file(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            avatar_dir = root / "usr" / "Avatars"
            avatar_dir.mkdir(parents=True)
            path = avatar_dir / "avtr_test.json"
            path.write_text(
                json.dumps(
                    {
                        "parameters": [
                            {
                                "name": "Min",
                                "input": {
                                    "address": (
                                        f"{PARAMETER_PREFIX}Light/MinLight"
                                    ),
                                    "type": "Float",
                                },
                            }
                        ]
                    }
                ),
                encoding="utf-8",
            )
            parsed = read_osc_config_entries(path)
            self.assertEqual(len(parsed), 1)
            avatar_entries = read_avatar_osc_entries(
                "avtr_test",
                root=root,
            )
            self.assertEqual(avatar_entries, parsed)
            self.assertEqual(
                parse_osc_entries({"parameters": []}),
                (),
            )

    def test_latest_avatar_config_uses_newest_and_rejects_bad_latest(
        self,
    ) -> None:
        payload = {
            "parameters": [
                {
                    "name": "Min",
                    "input": {
                        "address": f"{PARAMETER_PREFIX}Light/MinLight",
                        "type": "Float",
                    },
                }
            ]
        }
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            older = root / "usr_a" / "Avatars" / "avtr_older.json"
            newer = root / "usr_b" / "Avatars" / "avtr_newer.json"
            older.parent.mkdir(parents=True)
            newer.parent.mkdir(parents=True)
            older.write_text(json.dumps(payload), encoding="utf-8")
            newer.write_text(json.dumps(payload), encoding="utf-8")
            os.utime(older, ns=(1_000_000_000, 1_000_000_000))
            os.utime(newer, ns=(2_000_000_000, 2_000_000_000))

            latest = read_latest_avatar_osc_config(root=root)
            self.assertIsNotNone(latest)
            assert latest is not None
            self.assertEqual(latest[0], "avtr_newer")
            self.assertEqual(len(latest[1]), 1)

            newer.write_text("{broken", encoding="utf-8")
            os.utime(newer, ns=(3_000_000_000, 3_000_000_000))
            self.assertIsNone(read_latest_avatar_osc_config(root=root))

            newer.write_text(json.dumps(payload), encoding="utf-8")
            with patch(
                "plugins.llc_shader_controller.mapping."
                "FAVORITES_IMPORT_MAX_BYTES",
                8,
            ):
                self.assertIsNone(read_latest_avatar_osc_config(root=root))


class LLCDataMigrationTests(unittest.TestCase):
    def test_profile_v1_migrates_to_capabilities(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "profiles.json"
            path.write_text(
                json.dumps(
                    {
                        "schema_version": 1,
                        "plugin_id": "llc_shader_controller",
                        "profiles": [
                            {
                                "avatar_id": "avtr_test",
                                "avatar_name": "Test",
                                "mapping": {
                                    "enabled": (
                                        "/avatar/parameters/LightLimitEnable"
                                    ),
                                    "brightness_min": (
                                        "/avatar/parameters/LightLimitMin"
                                    ),
                                    "color_temperature": (
                                        "/avatar/parameters/"
                                        "LightLimitColorTemp"
                                    ),
                                    "direction_horizontal": (
                                        "/avatar/parameters/"
                                        "LightLimitDirectionHorizontal"
                                    ),
                                    "direction_vertical": (
                                        "/avatar/parameters/"
                                        "LightLimitDirectionVertical"
                                    ),
                                },
                                "updated_at": "2026-01-01T00:00:00Z",
                            }
                        ],
                    }
                ),
                encoding="utf-8",
            )
            profiles = LLCProfileStore(path)
            profiles.load()
            capabilities = profiles.get("avtr_test").capabilities
            self.assertEqual(capabilities.transport, "expanded")
            self.assertTrue(capabilities.supports("brightness_min"))
            self.assertTrue(capabilities.supports("color_temperature"))
            self.assertEqual(capabilities.direction_mode, "standard")
            self.assertTrue(capabilities.supports("light_direction"))

    def test_preset_v1_is_normalized_to_dynamic_catalog(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "presets.json"
            path.write_text(
                json.dumps(
                    {
                        "schema_version": 1,
                        "plugin_id": "llc_shader_controller",
                        "presets": [
                            {
                                "id": "one",
                                "name": "Old",
                                "values": {
                                    "enabled": True,
                                    "brightness_min": 0.2,
                                    "direction_horizontal": 0.8,
                                    "direction_vertical": 0.3,
                                },
                                "created_at": "2026-01-01T00:00:00Z",
                                "updated_at": "2026-01-01T00:00:00Z",
                            }
                        ],
                    }
                ),
                encoding="utf-8",
            )
            presets = LLCPresetStore(path)
            presets.load()
            self.assertEqual(presets.presets[0].values["brightness_min"], 0.2)
            self.assertEqual(
                presets.presets[0].values["light_direction"],
                0.8,
            )
            self.assertNotIn("enabled", presets.presets[0].values)
            self.assertEqual(
                presets.presets[0].values["direction_horizontal"],
                DEFAULT_VALUES["direction_horizontal"],
            )
            self.assertEqual(
                presets.presets[0].values["direction_vertical"],
                DEFAULT_VALUES["direction_vertical"],
            )
            self.assertEqual(
                set(presets.presets[0].values),
                set(DEFAULT_VALUES),
            )

    def test_state_v1_migrates_single_axis_direction(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "state.json"
            path.write_text(
                json.dumps(
                    {
                        "schema_version": 1,
                        "plugin_id": "llc_shader_controller",
                        "values": {
                            "enabled": True,
                            "direction_horizontal": 0.7,
                            "direction_vertical": 0.4,
                        },
                    }
                ),
                encoding="utf-8",
            )
            values = LLCStateStore(path).load()
            self.assertEqual(values["light_direction"], 0.7)
            self.assertEqual(
                values["direction_horizontal"],
                DEFAULT_VALUES["direction_horizontal"],
            )

    def test_state_rejects_unknown_and_keeps_dynamic_controls(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "state.json"
            state = LLCStateStore(path)
            state.save({"hue": 0.25, "rimlight_border": 0.6})
            restored = LLCStateStore(path).load()
            self.assertEqual(restored["hue"], 0.25)
            self.assertEqual(restored["rimlight_border"], 0.6)
            with self.assertRaises(ValueError):
                normalize_values({"unknown": 0.5})


class LLCRuntimeTests(unittest.TestCase):
    def test_color_group_updates_share_one_direct_bundle(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            host = FakeLLCHost(Path(temp_dir))
            plugin = LLCPlugin(host, PLUGIN)
            group = COLOR_UI_GROUPS_BY_ID["lil_rim_color"]
            controls = {
                key: CATALOG_BY_ID[key].address
                for key in group.controlled_keys
            }
            plugin._set_capabilities(
                LLCConfigCapabilities(
                    transport="expanded",
                    direction_mode="standard",
                    controls=controls,
                    available_controls=frozenset(controls),
                )
            )
            plugin.set_group_values(
                {
                    group.rgb_keys[0]: 0.2,
                    group.rgb_keys[1]: 0.4,
                    group.rgb_keys[2]: 0.6,
                    group.alpha_key: 0.8,
                    group.intensity_key: 0.5,
                }
            )
            host.run_callbacks()
            self.assertEqual(len(host.batches), 1)
            self.assertEqual(
                host.batches[0],
                [
                    (controls[group.rgb_keys[0]], 0.2),
                    (controls[group.rgb_keys[1]], 0.4),
                    (controls[group.rgb_keys[2]], 0.6),
                    (controls[group.alpha_key], 0.8),
                    (controls[group.intensity_key], 0.5),
                ],
            )
            plugin.shutdown()
    def test_direct_control_sends_exact_address(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            host = FakeLLCHost(Path(temp_dir))
            plugin = LLCPlugin(host, PLUGIN)
            capabilities = detect_capabilities(expanded_standard_entries())
            plugin._set_capabilities(capabilities)
            plugin.set_float("brightness_min", 0.2)
            host.run_callbacks()
            self.assertIn(
                (
                    f"{PARAMETER_PREFIX}Light/MinLight",
                    0.2,
                ),
                host.sent,
            )
            plugin.shutdown()

    def test_direct_updates_share_one_ordered_bundle(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            host = FakeLLCHost(Path(temp_dir))
            plugin = LLCPlugin(host, PLUGIN)
            controls = {
                "brightness_min": (
                    f"{PARAMETER_PREFIX}Light/MinLight"
                ),
                "brightness_max": (
                    f"{PARAMETER_PREFIX}Light/MaxLight"
                ),
            }
            plugin._set_capabilities(
                LLCConfigCapabilities(
                    transport="expanded",
                    direction_mode="standard",
                    controls=controls,
                    available_controls=frozenset(controls),
                )
            )
            plugin.set_float("brightness_min", 0.2)
            plugin.set_float("brightness_max", 0.8)
            host.run_callbacks()
            self.assertEqual(len(host.batches), 1)
            self.assertEqual(
                host.batches[0],
                [
                    (controls["brightness_max"], 0.8),
                    (controls["brightness_min"], 0.2),
                ],
            )
            plugin.shutdown()

    def test_large_direct_preset_is_chunked_safely(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            host = FakeLLCHost(Path(temp_dir))
            plugin = LLCPlugin(host, PLUGIN)
            specs = tuple(
                spec
                for spec in CATALOG
                if spec.kind == "float"
            )[:13]
            controls = {
                spec.control_id: spec.address
                for spec in specs
            }
            plugin._set_capabilities(
                LLCConfigCapabilities(
                    transport="expanded",
                    direction_mode="standard",
                    controls=controls,
                    available_controls=frozenset(controls),
                )
            )
            plugin.set_values(
                {
                    spec.control_id: 0.5
                    for spec in specs
                }
            )
            self.assertEqual(
                [len(batch) for batch in host.batches],
                [12, 1],
            )
            plugin.shutdown()

    def test_stale_direct_echo_does_not_roll_back_slider(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            host = FakeLLCHost(Path(temp_dir))
            plugin = LLCPlugin(host, PLUGIN)
            address = f"{PARAMETER_PREFIX}Light/MinLight"
            plugin._set_capabilities(
                LLCConfigCapabilities(
                    transport="expanded",
                    direction_mode="standard",
                    controls={"brightness_min": address},
                    available_controls=frozenset({"brightness_min"}),
                )
            )
            with patch(
                "plugins.llc_shader_controller.plugin.time.monotonic",
                side_effect=(100.0, 100.01),
            ):
                plugin.set_float("brightness_min", 0.8)
                host.run_callbacks()
                self.assertTrue(plugin.on_osc(address, [0.2]))
            self.assertAlmostEqual(
                plugin.current_values()["brightness_min"],
                0.8,
            )
            plugin.shutdown()

    def test_osc_thread_defers_state_save_to_ui_event(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            host = FakeLLCHost(Path(temp_dir))
            plugin = LLCPlugin(host, PLUGIN)
            address = f"{PARAMETER_PREFIX}Light/MinLight"
            plugin._set_capabilities(
                LLCConfigCapabilities(
                    transport="expanded",
                    direction_mode="standard",
                    controls={"brightness_min": address},
                    available_controls=frozenset({"brightness_min"}),
                )
            )
            errors: list[BaseException] = []

            def receive() -> None:
                try:
                    self.assertTrue(plugin.on_osc(address, [0.25]))
                except BaseException as exc:
                    errors.append(exc)

            with patch.object(
                host,
                "schedule_ui",
                wraps=host.schedule_ui,
            ) as schedule:
                worker = threading.Thread(target=receive)
                worker.start()
                worker.join()
                self.assertEqual(errors, [])
                schedule.assert_not_called()
                plugin.on_ui_event(address, 0.25)
                schedule.assert_called_once()
            self.assertEqual(plugin.current_values()["brightness_min"], 0.25)
            plugin.shutdown()

    def test_compressed_osc_input_is_ignored(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            host = FakeLLCHost(Path(temp_dir))
            plugin = LLCPlugin(host, PLUGIN)
            plugin._set_capabilities(
                LLCConfigCapabilities(
                    transport="compressed",
                    direction_mode="standard",
                    compressed_indices={"brightness_min": 3},
                    available_controls=frozenset({"brightness_min"}),
                )
            )
            self.assertFalse(
                plugin.on_osc(SYSTEM_INDEX_ADDRESS, [3])
            )
            self.assertFalse(
                plugin.on_osc(SYSTEM_VALUE_ADDRESS, [0.4])
            )
            plugin.on_ui_event(SYSTEM_VALUE_ADDRESS, 0.4)
            self.assertEqual(
                plugin.current_values()["brightness_min"],
                DEFAULT_VALUES["brightness_min"],
            )
            plugin.shutdown()

    def test_float_updates_are_merged_at_thirty_hz(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            host = FakeLLCHost(Path(temp_dir))
            plugin = LLCPlugin(host, PLUGIN)
            address = f"{PARAMETER_PREFIX}Light/MinLight"
            plugin._set_capabilities(
                LLCConfigCapabilities(
                    transport="expanded",
                    direction_mode="standard",
                    controls={"brightness_min": address},
                    available_controls=frozenset({"brightness_min"}),
                )
            )
            plugin.set_float("brightness_min", 0.1)
            plugin.set_float("brightness_min", 0.2)
            plugin.set_float("brightness_min", 0.3)
            self.assertIn(33, host.delays)
            self.assertEqual(host.sent, [])
            host.run_callbacks()
            self.assertEqual(
                [
                    value
                    for sent_address, value in host.sent
                    if sent_address == address
                ],
                [0.3],
            )
            plugin.shutdown()

    def test_color_components_and_bool_remain_distinct(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            host = FakeLLCHost(Path(temp_dir))
            plugin = LLCPlugin(host, PLUGIN)
            controls = {
                key: CATALOG_BY_ID[key].address
                for key in (
                    "poi_backlight_color_r",
                    "poi_backlight_color_g",
                    "poi_backlight_color_b",
                    "poi_backlight_color_a",
                    "poi_backlight_receive_shadow",
                )
            }
            plugin._set_capabilities(
                LLCConfigCapabilities(
                    transport="expanded",
                    direction_mode="standard",
                    controls=controls,
                    available_controls=frozenset(controls),
                )
            )
            for key, value in (
                ("poi_backlight_color_r", 0.25),
                ("poi_backlight_color_g", 0.5),
                ("poi_backlight_color_b", 0.75),
                ("poi_backlight_color_a", 1.0),
            ):
                plugin.set_float(key, value)
            plugin.set_bool("poi_backlight_receive_shadow", False)
            host.run_callbacks()
            self.assertEqual(
                host.sent,
                [
                    (controls["poi_backlight_color_r"], 0.25),
                    (controls["poi_backlight_color_g"], 0.5),
                    (controls["poi_backlight_color_b"], 0.75),
                    (controls["poi_backlight_color_a"], 1.0),
                    (controls["poi_backlight_receive_shadow"], False),
                ],
            )
            plugin.shutdown()

    def test_compressed_control_never_sends_index_value(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            host = FakeLLCHost(Path(temp_dir))
            plugin = LLCPlugin(host, PLUGIN)
            plugin._set_capabilities(
                LLCConfigCapabilities(
                    transport="compressed",
                    direction_mode="standard",
                    compressed_indices={"brightness_min": 3},
                    available_controls=frozenset({"brightness_min"}),
                    index_address=SYSTEM_INDEX_ADDRESS,
                    value_address=SYSTEM_VALUE_ADDRESS,
                    override_address=SYSTEM_OVERRIDE_ADDRESS,
                )
            )
            plugin.set_float("brightness_min", 0.4)
            host.run_callbacks()
            self.assertEqual(host.sent, [])
            self.assertEqual(host.batches, [])
            plugin.shutdown()

    def test_avatar_cache_avoids_repeated_file_detection(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            host = FakeLLCHost(root)
            plugin = LLCPlugin(host, PLUGIN)
            capabilities = detect_capabilities(expanded_standard_entries())
            plugin.profiles.save(
                LLCProfile(
                    avatar_id="avtr_cached",
                    avatar_name="Cached",
                    capabilities=capabilities,
                    updated_at="",
                )
            )
            with patch(
                "plugins.llc_shader_controller.plugin."
                "read_avatar_osc_entries",
                return_value=(),
            ) as reader:
                plugin.on_avatar_change("avtr_cached")
            reader.assert_not_called()
            plugin.shutdown()

    def test_avatar_miss_detects_once_and_saves_profile(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            host = FakeLLCHost(Path(temp_dir))
            plugin = LLCPlugin(host, PLUGIN)
            with patch(
                "plugins.llc_shader_controller.plugin."
                "read_avatar_osc_entries",
                return_value=expanded_advanced_entries(),
            ) as reader:
                plugin.on_avatar_change("avtr_new")
            reader.assert_called_once_with("avtr_new")
            self.assertTrue(plugin.has_saved_profile())
            self.assertEqual(
                plugin.capabilities.direction_mode,
                "advanced",
            )
            plugin.shutdown()

    def test_unavailable_profile_is_retried_until_direct_config(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            host = FakeLLCHost(Path(temp_dir))
            plugin = LLCPlugin(host, PLUGIN)
            with patch(
                "plugins.llc_shader_controller.plugin."
                "read_avatar_osc_entries",
                return_value=(),
            ):
                plugin.on_avatar_change("avtr_missing")
            self.assertEqual(plugin.capabilities.transport, "unavailable")
            self.assertTrue(plugin.has_saved_profile())
            with patch(
                "plugins.llc_shader_controller.plugin."
                "read_avatar_osc_entries",
                return_value=expanded_standard_entries(),
            ) as reader:
                plugin.on_avatar_change("avtr_missing")
            reader.assert_called_once_with("avtr_missing")
            self.assertTrue(plugin.capabilities.is_connected)
            plugin.shutdown()

    def test_restore_state_detects_avatar_loaded_before_psc(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            host = FakeLLCHost(Path(temp_dir))
            plugin = LLCPlugin(host, PLUGIN)
            with patch(
                "plugins.llc_shader_controller.plugin."
                "read_latest_avatar_osc_config",
                return_value=(
                    "avtr_startup",
                    expanded_standard_entries(),
                ),
            ):
                plugin.restore_state()
            with plugin._lock:
                avatar_id = plugin._active_avatar_id
            self.assertEqual(avatar_id, "avtr_startup")
            self.assertTrue(plugin.capabilities.is_connected)
            self.assertIsNotNone(plugin.profiles.get("avtr_startup"))
            self.assertTrue(host.batches)
            plugin.shutdown()

    def test_force_detection_retries_after_config_appears(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            host = FakeLLCHost(Path(temp_dir))
            plugin = LLCPlugin(host, PLUGIN)
            with patch(
                "plugins.llc_shader_controller.plugin."
                "read_latest_avatar_osc_config",
                return_value=None,
            ):
                plugin.restore_state()
            self.assertFalse(plugin.capabilities.is_connected)
            with patch(
                "plugins.llc_shader_controller.plugin."
                "read_latest_avatar_osc_config",
                return_value=(
                    "avtr_late",
                    expanded_advanced_entries(),
                ),
            ):
                detected = plugin.ensure_current_avatar_detected(force=True)
            self.assertTrue(detected)
            self.assertEqual(
                plugin.capabilities.direction_mode,
                "advanced",
            )
            with plugin._lock:
                self.assertEqual(plugin._active_avatar_id, "avtr_late")
            plugin.shutdown()

    def test_build_view_forces_startup_detection(self) -> None:
        class FakeView:
            def __init__(self, parent, _plugin, _host) -> None:
                self.widget = parent

        with tempfile.TemporaryDirectory() as temp_dir:
            host = FakeLLCHost(Path(temp_dir))
            plugin = LLCPlugin(host, PLUGIN)
            parent = object()
            with patch(
                "plugins.llc_shader_controller.plugin."
                "read_latest_avatar_osc_config",
                return_value=(
                    "avtr_page_open",
                    expanded_standard_entries(),
                ),
            ), patch(
                "plugins.llc_shader_controller.view.LLCControlView",
                FakeView,
            ):
                widget = plugin.build_view(parent)
            self.assertIs(widget, parent)
            self.assertTrue(plugin.capabilities.is_connected)
            with plugin._lock:
                self.assertEqual(
                    plugin._active_avatar_id,
                    "avtr_page_open",
                )
            plugin.shutdown()

    def test_failed_startup_detection_preserves_profile(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            host = FakeLLCHost(Path(temp_dir))
            plugin = LLCPlugin(host, PLUGIN)
            capabilities = detect_capabilities(expanded_standard_entries())
            plugin.profiles.save(
                LLCProfile(
                    avatar_id="avtr_existing",
                    avatar_name="Existing",
                    capabilities=capabilities,
                    updated_at="",
                )
            )
            before = plugin.profiles.get("avtr_existing")
            assert before is not None
            with plugin._lock:
                plugin._active_avatar_id = "avtr_existing"
            with patch(
                "plugins.llc_shader_controller.plugin."
                "read_latest_avatar_osc_config",
                return_value=None,
            ):
                detected = plugin.ensure_current_avatar_detected(force=True)
            self.assertFalse(detected)
            self.assertFalse(plugin.capabilities.is_connected)
            after = plugin.profiles.get("avtr_existing")
            assert after is not None
            self.assertEqual(before.to_dict(), after.to_dict())
            plugin.shutdown()

    def test_real_avatar_change_overrides_startup_guess(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            host = FakeLLCHost(Path(temp_dir))
            plugin = LLCPlugin(host, PLUGIN)
            with patch(
                "plugins.llc_shader_controller.plugin."
                "read_latest_avatar_osc_config",
                return_value=("avtr_guess", expanded_standard_entries()),
            ):
                plugin.ensure_current_avatar_detected(force=True)
            with patch(
                "plugins.llc_shader_controller.plugin."
                "read_latest_avatar_osc_config",
            ) as latest_reader, patch(
                "plugins.llc_shader_controller.plugin."
                "read_avatar_osc_entries",
                return_value=expanded_advanced_entries(),
            ) as avatar_reader:
                plugin.on_avatar_change("avtr_real")
            latest_reader.assert_not_called()
            avatar_reader.assert_called_once_with("avtr_real")
            with plugin._lock:
                self.assertEqual(plugin._active_avatar_id, "avtr_real")
            self.assertEqual(
                plugin.capabilities.direction_mode,
                "advanced",
            )
            plugin.shutdown()

    def test_shutdown_is_idempotent(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            host = FakeLLCHost(Path(temp_dir))
            plugin = LLCPlugin(host, PLUGIN)
            plugin.shutdown()
            plugin.shutdown()

    def test_direction_advanced_enables_override_then_coordinates(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            host = FakeLLCHost(Path(temp_dir))
            plugin = LLCPlugin(host, PLUGIN)
            plugin._set_capabilities(
                detect_capabilities(expanded_advanced_entries())
            )
            plugin.set_direction(0.75, 0.25)
            host.run_callbacks()
            addresses = [address for address, _value in host.sent]
            self.assertIn(
                f"{PARAMETER_PREFIX}Light/LightDirection.Enable",
                addresses,
            )
            self.assertIn(
                f"{PARAMETER_PREFIX}Light/LightDirection.X",
                addresses,
            )
            self.assertIn(
                f"{PARAMETER_PREFIX}Light/LightDirection.Y",
                addresses,
            )
            self.assertLess(
                addresses.index(
                    f"{PARAMETER_PREFIX}Light/LightDirection.Enable"
                ),
                addresses.index(
                    f"{PARAMETER_PREFIX}Light/LightDirection.X"
                ),
            )
            self.assertLess(
                addresses.index(
                    f"{PARAMETER_PREFIX}Light/LightDirection.X"
                ),
                addresses.index(
                    f"{PARAMETER_PREFIX}Light/LightDirection.Y"
                ),
            )
            plugin.shutdown()

    def test_preset_apply_skips_unsupported_controls(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            host = FakeLLCHost(Path(temp_dir))
            plugin = LLCPlugin(host, PLUGIN)
            plugin._set_capabilities(
                LLCConfigCapabilities(
                    transport="expanded",
                    direction_mode="standard",
                    controls={
                        "brightness_min": (
                            f"{PARAMETER_PREFIX}Light/MinLight"
                        )
                    },
                    available_controls=frozenset({"brightness_min"}),
                )
            )
            values = dict(DEFAULT_VALUES)
            values["brightness_min"] = 0.3
            preset = plugin.presets.add("Only Min", values)
            skipped = plugin.apply_preset(preset)
            self.assertGreater(skipped, 50)
            plugin.shutdown()


if __name__ == "__main__":
    unittest.main()
