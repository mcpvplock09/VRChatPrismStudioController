from __future__ import annotations

import json
import math
import tempfile
import unittest
from pathlib import Path

from core.plugins.probe import PluginHostProbe
from plugins.toneloom.controls import (
    backlight_hue_rgb,
    palette_to_xy,
    tone_loom_wheel_rgb,
    wrap_unit,
    xy_to_palette,
)
from plugins.toneloom.manifest import (
    AUDIOLINK_INTENSITY,
    BACKLIGHT_COLOR_X,
    BRIGHTNESS,
    COLOR_TEMP,
    ENABLE,
    LIGHT_DIR_ENABLE,
    LIGHT_DIR_HORIZONTAL,
    LIGHT_DIR_VERTICAL,
    PARAMETERS,
    RIM_COLOR_X,
    direction_activation_values,
    direction_vector,
    horizontal_zone,
    self_test,
    vertical_zone,
)
from plugins.toneloom.mapping import (
    OSCEntry,
    detect_capabilities,
    observe_address,
)
from plugins.toneloom.plugin import PLUGIN, ToneLoomPlugin
from plugins.toneloom.view import DIRECTION_CONTROLS


def _entry(name: str, kind: str, *, address: str | None = None) -> OSCEntry:
    return OSCEntry(
        name=name,
        address=address or "/avatar/parameters/" + name,
        value_type=kind,
        has_input=True,
    )


class ToneLoomManifestTests(unittest.TestCase):
    def test_manifest_self_test_and_native_ranges(self) -> None:
        self.assertEqual(self_test(), [])
        self.assertEqual(len(PARAMETERS), len({item.key for item in PARAMETERS}))
        colors = [item for item in PARAMETERS if item.control in {"wheel_x", "wheel_y"}]
        self.assertTrue(colors)
        self.assertTrue(all(item.minimum == -1.0 and item.maximum == 1.0 for item in colors))

    def test_direction_controls_use_explicit_locale_suffixes(self) -> None:
        self.assertEqual(
            [
                (key, label_suffix, guide_suffix)
                for key, _default, label_suffix, guide_suffix in DIRECTION_CONTROLS
            ],
            [
                (LIGHT_DIR_VERTICAL, "v", "vertical"),
                (LIGHT_DIR_HORIZONTAL, "h", "horizontal"),
            ],
        )

    def test_direction_matches_tone_loom_axes(self) -> None:
        front = direction_vector(0.25, 0.5)
        self.assertAlmostEqual(front[0], 0.0)
        self.assertAlmostEqual(front[1], 0.0)
        self.assertAlmostEqual(front[2], 1.0)
        behind = direction_vector(0.25, 0.0)
        self.assertAlmostEqual(behind[2], -1.0)
        top = direction_vector(0.0, 0.83)
        wrapped_top = direction_vector(1.0, 0.12)
        for first, second in zip(top, wrapped_top):
            self.assertAlmostEqual(first, second)
        self.assertEqual(vertical_zone(0.25), "front")
        self.assertEqual(vertical_zone(0.999), "top")
        self.assertEqual(horizontal_zone(0.25), "left")
        self.assertEqual(horizontal_zone(0.999), "behind")

    def test_direction_activation_opens_only_required_native_gates(self) -> None:
        supported = frozenset(
            {
                ENABLE,
                LIGHT_DIR_ENABLE,
                LIGHT_DIR_VERTICAL,
                BACKLIGHT_COLOR_X,
            }
        )
        self.assertEqual(
            direction_activation_values(
                supported,
                {ENABLE: False, LIGHT_DIR_ENABLE: False},
            ),
            {ENABLE: True, LIGHT_DIR_ENABLE: True},
        )
        self.assertEqual(
            direction_activation_values(
                supported,
                {ENABLE: True, LIGHT_DIR_ENABLE: True},
            ),
            {},
        )
        self.assertEqual(
            direction_activation_values(
                frozenset({LIGHT_DIR_ENABLE, LIGHT_DIR_VERTICAL}),
                {LIGHT_DIR_ENABLE: False},
            ),
            {LIGHT_DIR_ENABLE: True},
        )


class ToneLoomMappingTests(unittest.TestCase):
    def test_uncompressed_parameters_use_logical_names(self) -> None:
        capabilities = detect_capabilities(
            (
                _entry(ENABLE, "Bool"),
                _entry(BRIGHTNESS, "Float"),
                _entry(LIGHT_DIR_VERTICAL, "Float"),
            )
        )
        self.assertTrue(capabilities.detected)
        self.assertFalse(capabilities.uses_raw)
        slot = capabilities.slot_for(BRIGHTNESS)
        self.assertIsNotNone(slot)
        assert slot is not None
        self.assertEqual(slot.address, "/avatar/parameters/ToneLoom/Brightness")

    def test_quantized_and_tdm_raw_inputs_are_selected_automatically(self) -> None:
        capabilities = detect_capabilities(
            (
                _entry(BRIGHTNESS + "/Raw", "Float"),
                _entry(BACKLIGHT_COLOR_X + "/Raw", "Float"),
                _entry(LIGHT_DIR_VERTICAL + "/Raw", "Float"),
                _entry("ToneLoom/TDM/Val", "Int"),
                _entry("ToneLoom/TDM/Ch0", "Bool"),
            )
        )
        self.assertTrue(capabilities.uses_raw)
        self.assertEqual(capabilities.compressed_count, 3)
        for key in (BRIGHTNESS, BACKLIGHT_COLOR_X, LIGHT_DIR_VERTICAL):
            slot = capabilities.slot_for(key)
            assert slot is not None
            self.assertTrue(slot.compressed)
            self.assertEqual(slot.address, "/avatar/parameters/" + key + "/Raw")
        self.assertIsNone(capabilities.slot_for("ToneLoom/TDM/Val"))

    def test_live_feedback_can_detect_raw_without_a_config_file(self) -> None:
        capabilities = observe_address(
            detect_capabilities(()),
            "/avatar/parameters/ToneLoom/Brightness/Raw",
            "float",
        )
        self.assertTrue(capabilities.detected)
        slot = capabilities.slot_for(BRIGHTNESS)
        assert slot is not None
        self.assertTrue(slot.compressed)


class ToneLoomRuntimeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.host = PluginHostProbe(Path(self.temp_dir.name))
        self.plugin = ToneLoomPlugin(self.host, PLUGIN)

    def test_no_defaults_are_sent_before_detection(self) -> None:
        self.plugin.restore_state()
        self.assertEqual(self.host.sent, [])

    def test_raw_write_keeps_original_range_and_never_targets_internal_output(self) -> None:
        raw = "/avatar/parameters/ToneLoom/Brightness/Raw"
        self.assertTrue(self.plugin.on_osc(raw, [0.8]))
        self.assertTrue(self.plugin.update_values({BRIGHTNESS: 0.125}))
        self.assertEqual(self.host.sent, [(raw, 0.125)])
        self.assertFalse(self.plugin.on_osc(raw[:-4] + "/Out", [0.2]))
        self.assertFalse(self.plugin.on_osc("/avatar/parameters/ToneLoom/Build", [1]))

    def test_signed_color_and_atomic_direction_pairs(self) -> None:
        self.assertTrue(self.plugin.on_osc("/avatar/parameters/ToneLoom/Rim/ColorX/Raw", [-0.75]))
        self.assertTrue(self.plugin.on_osc("/avatar/parameters/ToneLoom/Rim/ColorY/Raw", [1.0]))
        self.assertFalse(self.plugin.update_values({RIM_COLOR_X: 1.01}))
        self.assertTrue(
            self.plugin.on_osc("/avatar/parameters/ToneLoom/LightDir/Vertical/Raw", [0.25])
        )
        self.assertTrue(
            self.plugin.on_osc("/avatar/parameters/ToneLoom/LightDir/Horizontal/Raw", [0.5])
        )
        self.host.sent.clear()
        self.assertTrue(
            self.plugin.update_values({LIGHT_DIR_VERTICAL: 0.75, LIGHT_DIR_HORIZONTAL: 0.25})
        )
        self.assertEqual(
            self.host.sent,
            [
                ("/avatar/parameters/ToneLoom/LightDir/Vertical/Raw", 0.75),
                ("/avatar/parameters/ToneLoom/LightDir/Horizontal/Raw", 0.25),
            ],
        )

    def test_invalid_and_internal_values_do_not_modify_state(self) -> None:
        self.assertFalse(self.plugin.on_osc("/avatar/parameters/ToneLoom/Brightness/Raw", [True]))
        self.assertFalse(
            self.plugin.on_osc("/avatar/parameters/ToneLoom/Brightness/Raw", [math.nan])
        )
        self.assertFalse(self.plugin.on_osc("/avatar/parameters/ToneLoom/Brightness/B0", [True]))
        self.assertEqual(
            self.plugin.current_snapshot()[BRIGHTNESS],
            0.5,
        )

    def test_feedback_is_applied_on_ui_thread_and_persistence_has_identity(self) -> None:
        address = "/avatar/parameters/ToneLoom/AudioLink/Intensity/Raw"
        self.assertTrue(self.plugin.on_osc(address, [0.875]))
        self.plugin.on_ui_event(address, 0.875)
        self.assertTrue(self.host.scheduled)
        self.plugin.shutdown()
        state_path = self.host.plugin_data_dir("toneloom") / "state.json"
        payload = json.loads(state_path.read_text(encoding="utf-8"))
        self.assertEqual(payload["plugin_id"], "toneloom")
        self.assertEqual(payload["schema_version"], 1)
        self.assertEqual(
            payload["profiles"]["default"][AUDIOLINK_INTENSITY],
            0.875,
        )

    def test_reset_and_favorites_use_supported_snapshots(self) -> None:
        capabilities = detect_capabilities(
            tuple(
                _entry(parameter.key, "Bool" if parameter.kind == "bool" else "Float")
                for parameter in PARAMETERS
            )
        )
        self.plugin._capabilities = capabilities
        self.assertTrue(
            self.plugin.update_values(
                {
                    BRIGHTNESS: 0.82,
                    COLOR_TEMP: 0.3,
                    ENABLE: True,
                    LIGHT_DIR_ENABLE: True,
                    LIGHT_DIR_VERTICAL: 0.25,
                }
            )
        )
        favorite = self.plugin.add_favorite("Warm portrait")
        self.assertEqual(favorite.values[BRIGHTNESS], 0.82)
        self.assertEqual(favorite.values[LIGHT_DIR_VERTICAL], 0.25)
        self.assertTrue(self.plugin.update_values({BRIGHTNESS: 0.1}))
        self.host.sent.clear()
        applied, skipped = self.plugin.apply_favorite(favorite.favorite_id)
        self.assertEqual(skipped, 0)
        self.assertEqual(applied, len(favorite.values))
        self.assertEqual(self.plugin.current_snapshot()[BRIGHTNESS], 0.82)
        self.assertIn(
            favorite.favorite_id, {item.favorite_id for item in self.plugin.favorites.favorites}
        )
        self.assertIsNotNone(self.plugin.favorites.get(favorite.favorite_id).last_used_at)

        reset_count = self.plugin.apply_defaults()
        self.assertEqual(reset_count, len(PARAMETERS))
        snapshot = self.plugin.current_snapshot()
        self.assertEqual(snapshot[BRIGHTNESS], 0.5)
        self.assertEqual(snapshot[COLOR_TEMP], 0.5)
        self.assertIs(snapshot[ENABLE], False)
        self.assertIs(snapshot[LIGHT_DIR_ENABLE], False)

    def test_favorite_apply_skips_controls_unsupported_by_current_avatar(self) -> None:
        capabilities = detect_capabilities((_entry(BRIGHTNESS, "Float"),))
        self.plugin._capabilities = capabilities
        self.plugin.favorites.import_payload(
            {
                "schema_version": 1,
                "plugin_id": "toneloom",
                "favorites": [
                    {
                        "id": "partial",
                        "name": "Partial",
                        "values": {BRIGHTNESS: 0.7, RIM_COLOR_X: 0.4},
                    }
                ],
            }
        )
        favorite_id = self.plugin.favorites.favorites[0].favorite_id
        applied, skipped = self.plugin.apply_favorite(favorite_id)
        self.assertEqual((applied, skipped), (1, 1))
        self.assertEqual(self.plugin.current_snapshot()[BRIGHTNESS], 0.7)
        self.assertEqual(self.plugin.current_snapshot()[RIM_COLOR_X], 0.0)

    def test_favorites_round_trip_on_disk(self) -> None:
        capabilities = detect_capabilities((_entry(BRIGHTNESS, "Float"),))
        self.plugin._capabilities = capabilities
        self.plugin.update_values({BRIGHTNESS: 0.65})
        original = self.plugin.add_favorite("Look")
        reloaded = ToneLoomPlugin(self.host, PLUGIN)
        self.assertEqual(len(reloaded.favorites.favorites), 1)
        self.assertEqual(reloaded.favorites.favorites[0].name, "Look")
        self.assertEqual(
            reloaded.favorites.favorites[0].values[BRIGHTNESS],
            0.65,
        )
        self.assertEqual(reloaded.favorites.favorites[0].favorite_id, original.favorite_id)


class ToneLoomControlMathTests(unittest.TestCase):
    def test_cycle_boundaries(self) -> None:
        self.assertEqual(wrap_unit(1.0), 0.0)
        self.assertAlmostEqual(wrap_unit(-0.01), 0.99)

    def test_color_palette_uses_tone_loom_fixed_value_and_max_saturation(self) -> None:
        center = tone_loom_wheel_rgb(0.0, 0.0)
        for channel in center:
            self.assertAlmostEqual(channel, 0.95)
        edge = tone_loom_wheel_rgb(1.0, 0.0)
        self.assertEqual(len(edge), 3)
        self.assertAlmostEqual(max(edge), 0.95)
        self.assertAlmostEqual(min(edge), 0.95 * 0.5)

    def test_palette_and_native_xy_round_trip(self) -> None:
        for hue, strength in ((0.125, 0.4), (0.5, 0.28), (0.875, 0.9)):
            x, y = palette_to_xy(hue, strength)
            self.assertLessEqual(math.hypot(x, y), 1.0)
            restored_hue, restored_strength = xy_to_palette(x, y)
            self.assertIsNotNone(restored_hue)
            assert restored_hue is not None
            self.assertAlmostEqual(restored_hue, hue, places=5)
            self.assertAlmostEqual(restored_strength, strength, places=5)
        self.assertEqual(palette_to_xy(0.37, 0.0), (0.0, 0.0))
        self.assertEqual(xy_to_palette(0.0, 0.0), (None, 0.0))

    def test_hue_wheel_orientation_and_backlight_base_color(self) -> None:
        hue, _strength = xy_to_palette(0.0, 1.0)
        self.assertEqual(hue, 0.0)
        hue, _strength = xy_to_palette(1.0, 0.0)
        self.assertAlmostEqual(hue, 0.25)
        base = backlight_hue_rgb(0.0)
        self.assertAlmostEqual(base[0], 217.0 / 255.0, places=5)
        self.assertAlmostEqual(base[1], 204.0 / 255.0, places=5)
        self.assertAlmostEqual(base[2], 178.0 / 255.0, places=5)


if __name__ == "__main__":
    unittest.main()
