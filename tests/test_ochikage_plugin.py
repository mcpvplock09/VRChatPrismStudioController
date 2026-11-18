from __future__ import annotations

import json
import os
from pathlib import Path
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from core.plugins.api import PluginManifest
from plugins.ochikage.manifest import (
    AZIMUTH_KEY,
    COLOR_A_KEY,
    COLOR_B_KEY,
    COLOR_G_KEY,
    COLOR_R_KEY,
    DEFAULT_VALUES,
    DIRECTION_TRIGGER_KEY,
    ELEVATION_KEY,
    OFFSET_X_KEY,
    OFFSET_Y_KEY,
    OFFSET_Z_KEY,
    PARAMETERS,
    SCALE_KEY,
    azimuth_to_value,
    centimeters_to_value,
    elevation_to_value,
    scale_to_value,
)
from plugins.ochikage.mapping import (
    OSCConfigEntry,
    detect_capabilities,
    read_latest_avatar_osc_entries,
)
from plugins.ochikage.plugin import OchikagePlugin, PLUGIN
from plugins.ochikage.store import (
    FavoritesRepository,
    ProfileStateStore,
)
from plugins.ochikage.view import OchikageView
from plugins.ochikage.visuals import DirectionDome, HSVField


class FakeOchikageHost:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.sent: list[tuple[str, bool | int | float]] = []
        self.batches: list[list[tuple[str, bool | int | float]]] = []
        self.callbacks: dict[str, object] = {}
        self.delays: list[int] = []
        self._counter = 0

    def send_parameter(self, address: str, value: bool | int | float) -> None:
        self.sent.append((address, value))

    def send_parameters(
        self,
        messages: list[tuple[str, bool | int | float]],
    ) -> None:
        self.batches.append(list(messages))
        self.sent.extend(messages)

    def schedule_ui(self, delay_ms: int, callback) -> str:
        self._counter += 1
        after_id = str(self._counter)
        self.callbacks[after_id] = callback
        self.delays.append(delay_ms)
        return after_id

    def cancel_ui(self, after_id: str | None) -> None:
        if after_id:
            self.callbacks.pop(after_id, None)

    def plugin_data_dir(self, plugin_id: str) -> Path:
        path = self.root / plugin_id
        path.mkdir(parents=True, exist_ok=True)
        return path

    def translate(self, key: str, **values) -> str:
        if values:
            return key.format(**values)
        return key

    def get_plugin_page(self, plugin_id: str, default: str) -> str:
        return default

    def set_plugin_page(self, plugin_id: str, page_id: str) -> None:
        pass

    def run_callbacks(self) -> None:
        callbacks = list(self.callbacks.values())
        self.callbacks.clear()
        for callback in callbacks:
            callback()


def osc_entries(*, bridge: bool = True, solid: bool = True) -> tuple[OSCConfigEntry, ...]:
    entries = []
    for parameter in PARAMETERS:
        if parameter.bridge and not bridge:
            continue
        if parameter.key == "Ochikage/Solid" and not solid:
            continue
        entries.append(
            OSCConfigEntry(
                name=parameter.key,
                address=parameter.address,
                value_type="Bool" if parameter.kind == "bool" else "Float",
                has_input=True,
            )
        )
    return tuple(entries)


class OchikageManifestTests(unittest.TestCase):
    def test_contract_and_conversions(self) -> None:
        self.assertEqual(PLUGIN.plugin_id, "ochikage")
        self.assertEqual(PLUGIN.order, 40)
        self.assertEqual(PLUGIN.self_test(), [])
        self.assertEqual(len(PARAMETERS), 16)
        self.assertAlmostEqual(azimuth_to_value(-180.0), 0.0)
        self.assertAlmostEqual(azimuth_to_value(180.0), 1.0)
        self.assertAlmostEqual(elevation_to_value(0.0), 0.5)
        self.assertAlmostEqual(centimeters_to_value(-100.0), 0.0)
        self.assertAlmostEqual(centimeters_to_value(100.0), 1.0)
        self.assertAlmostEqual(scale_to_value(5.0), 3.0 / 48.0)

    def test_capabilities_distinguish_native_partial_and_ready(self) -> None:
        native = detect_capabilities(osc_entries(bridge=False))
        self.assertTrue(native.native_detected)
        self.assertEqual(native.bridge_status, "not_installed")

        partial_entries = tuple(
            entry
            for entry in osc_entries()
            if not entry.address.endswith("/Scale")
        )
        partial = detect_capabilities(partial_entries)
        self.assertEqual(partial.bridge_status, "partial")
        self.assertFalse(partial.bridge_ready)

        ready = detect_capabilities(osc_entries())
        self.assertEqual(ready.bridge_status, "ready")
        self.assertTrue(ready.bridge_ready)
        self.assertIn(SCALE_KEY, ready.supported_keys)

    def test_130_without_solid_degrades_optional_control(self) -> None:
        capabilities = detect_capabilities(
            osc_entries(bridge=False, solid=False)
        )
        self.assertTrue(capabilities.native_detected)
        self.assertNotIn("Ochikage/Solid", capabilities.supported_keys)

    def test_view_page_mapping(self) -> None:
        self.assertEqual(OchikageView.page_index("color"), 1)
        self.assertEqual(OchikageView.page_id_at(2), "presets")
        self.assertEqual(OchikageView.page_index("unknown"), 0)


class OchikageMappingTests(unittest.TestCase):
    def test_latest_avatar_config_uses_newest_file(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            old_path = root / "user-a" / "Avatars" / "avtr_old.json"
            new_path = root / "user-b" / "Avatars" / "avtr_current.json"
            for path, entries in (
                (old_path, osc_entries(bridge=False)),
                (new_path, osc_entries()),
            ):
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(
                    json.dumps(
                        {
                            "parameters": [
                                {
                                    "name": entry.name,
                                    "input": {
                                        "address": entry.address,
                                        "type": entry.value_type,
                                    },
                                }
                                for entry in entries
                            ]
                        }
                    ),
                    encoding="utf-8",
                )
            os.utime(old_path, (100.0, 100.0))
            os.utime(new_path, (200.0, 200.0))

            latest = read_latest_avatar_osc_entries(root=root)
            self.assertIsNotNone(latest)
            avatar_id, entries = latest
            self.assertEqual(avatar_id, "avtr_current")
            self.assertTrue(detect_capabilities(entries).bridge_ready)

    def test_invalid_newest_avatar_config_returns_none(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            path = root / "user" / "Avatars" / "avtr_invalid.json"
            path.parent.mkdir(parents=True)
            path.write_text("{invalid", encoding="utf-8")
            self.assertIsNone(read_latest_avatar_osc_entries(root=root))


class OchikageRuntimeTests(unittest.TestCase):
    def test_invalid_osc_values_are_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            plugin = OchikagePlugin(
                FakeOchikageHost(Path(temp_dir)),
                PLUGIN,
            )
            self.assertFalse(
                plugin.on_osc("/avatar/parameters/Ochikage/BluarScale", [2.0])
            )
            self.assertFalse(
                plugin.on_osc("/avatar/parameters/Ochikage/Enable", [2])
            )
            self.assertFalse(
                plugin.on_osc("/avatar/parameters/Ochikage/Enable", ["true"])
            )
            plugin.shutdown()

    def test_restore_bootstraps_avatar_loaded_before_psc(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            host = FakeOchikageHost(Path(temp_dir))
            plugin = OchikagePlugin(host, PLUGIN)
            plugin.state_store.save(
                "avtr_preexisting",
                {
                    AZIMUTH_KEY: 0.75,
                    ELEVATION_KEY: 0.25,
                },
            )
            with patch(
                "plugins.ochikage.plugin.read_latest_avatar_osc_entries",
                return_value=("avtr_preexisting", osc_entries()),
            ):
                plugin.restore_state()
            self.assertTrue(plugin.capabilities.bridge_ready)
            host.run_callbacks()
            sent = dict(host.sent)
            self.assertAlmostEqual(
                sent[f"/avatar/parameters/{AZIMUTH_KEY}"],
                0.75,
            )
            self.assertAlmostEqual(
                sent[f"/avatar/parameters/{ELEVATION_KEY}"],
                0.25,
            )
            plugin.shutdown()

    def test_redetect_uses_latest_when_avatar_id_is_unknown(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            host = FakeOchikageHost(Path(temp_dir))
            plugin = OchikagePlugin(host, PLUGIN)
            with patch(
                "plugins.ochikage.plugin.read_latest_avatar_osc_entries",
                return_value=("avtr_redetect", osc_entries()),
            ) as latest:
                capabilities = plugin.redetect_current_avatar()
            latest.assert_called_once_with()
            self.assertTrue(capabilities.bridge_ready)
            plugin.shutdown()

    def test_missing_latest_config_keeps_plugin_unavailable(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            host = FakeOchikageHost(Path(temp_dir))
            plugin = OchikagePlugin(host, PLUGIN)
            with patch(
                "plugins.ochikage.plugin.read_latest_avatar_osc_entries",
                return_value=None,
            ):
                plugin.restore_state()
            self.assertFalse(plugin.capabilities.native_detected)
            host.run_callbacks()
            self.assertEqual(host.sent, [])
            plugin.shutdown()

    def test_forced_bootstrap_retries_after_initial_config_miss(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            host = FakeOchikageHost(Path(temp_dir))
            plugin = OchikagePlugin(host, PLUGIN)
            with patch(
                "plugins.ochikage.plugin.read_latest_avatar_osc_entries",
                side_effect=(
                    None,
                    ("avtr_late", osc_entries()),
                ),
            ):
                plugin.restore_state()
                self.assertFalse(plugin.capabilities.native_detected)
                self.assertTrue(
                    plugin.ensure_current_avatar_detected(force=True)
                )
            self.assertTrue(plugin.capabilities.bridge_ready)
            plugin.shutdown()

    def test_real_avatar_change_overrides_startup_detection(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            host = FakeOchikageHost(Path(temp_dir))
            plugin = OchikagePlugin(host, PLUGIN)
            with patch(
                "plugins.ochikage.plugin.read_latest_avatar_osc_entries",
                return_value=("avtr_latest", osc_entries()),
            ):
                plugin.restore_state()
            self.assertTrue(plugin.capabilities.bridge_ready)
            with patch(
                "plugins.ochikage.plugin.read_avatar_osc_entries",
                return_value=osc_entries(bridge=False),
            ) as exact, patch(
                "plugins.ochikage.plugin.read_latest_avatar_osc_entries",
            ) as latest:
                plugin.on_avatar_change("avtr_exact")
            exact.assert_called_once_with("avtr_exact")
            latest.assert_not_called()
            self.assertFalse(plugin.capabilities.bridge_ready)
            plugin.shutdown()

    def test_avatar_detection_batches_bridge_controls(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            host = FakeOchikageHost(Path(temp_dir))
            plugin = OchikagePlugin(host, PLUGIN)
            with patch(
                "plugins.ochikage.plugin.read_avatar_osc_entries",
                return_value=osc_entries(),
            ):
                plugin.on_avatar_change("avtr_test")
            self.assertTrue(plugin.capabilities.bridge_ready)
            host.run_callbacks()
            host.batches.clear()
            host.sent.clear()

            plugin.set_direction(45.0, 20.0)
            plugin.set_position(10.0, -20.0, 30.0)
            plugin.set_scale(10.0)
            host.run_callbacks()
            combined = dict(item for batch in host.batches for item in batch)
            self.assertAlmostEqual(combined[f"/avatar/parameters/{AZIMUTH_KEY}"], 0.625)
            self.assertAlmostEqual(
                combined[f"/avatar/parameters/{ELEVATION_KEY}"],
                (20.0 + 90.0) / 180.0,
            )
            self.assertAlmostEqual(
                combined[f"/avatar/parameters/{OFFSET_X_KEY}"],
                0.55,
            )
            self.assertAlmostEqual(
                combined[f"/avatar/parameters/{OFFSET_Y_KEY}"],
                0.4,
            )
            self.assertAlmostEqual(
                combined[f"/avatar/parameters/{OFFSET_Z_KEY}"],
                0.65,
            )
            plugin.shutdown()

    def test_native_only_avatar_does_not_send_bridge_values(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            host = FakeOchikageHost(Path(temp_dir))
            plugin = OchikagePlugin(host, PLUGIN)
            with patch(
                "plugins.ochikage.plugin.read_avatar_osc_entries",
                return_value=osc_entries(bridge=False),
            ):
                plugin.on_avatar_change("avtr_native")
            host.run_callbacks()
            host.sent.clear()
            plugin.set_direction(90.0, 45.0)
            plugin.set_scale(20.0)
            host.run_callbacks()
            self.assertEqual(host.sent, [])
            plugin.shutdown()

    def test_native_direction_trigger_releases(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            host = FakeOchikageHost(Path(temp_dir))
            plugin = OchikagePlugin(host, PLUGIN)
            with patch(
                "plugins.ochikage.plugin.read_avatar_osc_entries",
                return_value=osc_entries(bridge=False),
            ):
                plugin.on_avatar_change("avtr_native")
            host.run_callbacks()
            host.sent.clear()
            plugin.trigger_native_direction()
            self.assertEqual(
                host.sent[-1],
                (
                    f"/avatar/parameters/{DIRECTION_TRIGGER_KEY}",
                    True,
                ),
            )
            host.run_callbacks()
            self.assertEqual(
                host.sent[-1],
                (
                    f"/avatar/parameters/{DIRECTION_TRIGGER_KEY}",
                    False,
                ),
            )
            plugin.shutdown()

    def test_stale_direction_echo_does_not_overwrite_ui_state(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            host = FakeOchikageHost(Path(temp_dir))
            plugin = OchikagePlugin(host, PLUGIN)
            plugin._values[AZIMUTH_KEY] = 0.75
            plugin._last_sent_values[AZIMUTH_KEY] = (0.75, 100.0)
            with patch(
                "plugins.ochikage.plugin.time.monotonic",
                return_value=100.1,
            ):
                self.assertTrue(
                    plugin.on_osc(
                        f"/avatar/parameters/{AZIMUTH_KEY}",
                        [0.2],
                    )
                )
                plugin.on_ui_event(
                    f"/avatar/parameters/{AZIMUTH_KEY}",
                    0.2,
                )
            self.assertAlmostEqual(plugin.current_values()[AZIMUTH_KEY], 0.75)
            self.assertEqual(host.delays, [])

            with patch(
                "plugins.ochikage.plugin.time.monotonic",
                return_value=100.5,
            ):
                self.assertTrue(
                    plugin.on_osc(
                        f"/avatar/parameters/{AZIMUTH_KEY}",
                        [0.2],
                    )
                )
                plugin.on_ui_event(
                    f"/avatar/parameters/{AZIMUTH_KEY}",
                    0.2,
                )
            self.assertAlmostEqual(plugin.current_values()[AZIMUTH_KEY], 0.2)
            plugin.shutdown()

    def test_same_direction_value_does_not_schedule_send_or_save(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            host = FakeOchikageHost(Path(temp_dir))
            plugin = OchikagePlugin(host, PLUGIN)
            with patch(
                "plugins.ochikage.plugin.read_avatar_osc_entries",
                return_value=osc_entries(),
            ):
                plugin.on_avatar_change("avtr_test")
            host.run_callbacks()
            host.delays.clear()
            plugin.set_direction(0.0, 0.0)
            self.assertEqual(host.delays, [])
            plugin.shutdown()

    def test_view_echo_updates_are_coalesced_to_one_callback(self) -> None:
        host = FakeOchikageHost(Path(tempfile.gettempdir()))
        view = SimpleNamespace(
            host=host,
            _pending_echo_values={},
            _echo_flush_after_id=None,
            ECHO_COALESCE_MS=16,
            _flush_echo_updates=Mock(),
        )
        OchikageView.update_parameter(view, AZIMUTH_KEY, 0.2, set())
        OchikageView.update_parameter(view, AZIMUTH_KEY, 0.3, set())
        OchikageView.update_parameter(view, ELEVATION_KEY, 0.6, set())
        self.assertEqual(host.delays, [16])
        self.assertEqual(
            view._pending_echo_values,
            {AZIMUTH_KEY: 0.3, ELEVATION_KEY: 0.6},
        )

    def test_echo_flush_refreshes_direction_only_once(self) -> None:
        apply_value = Mock(return_value=True)
        refresh_direction = Mock()
        view = SimpleNamespace(
            _echo_flush_after_id="1",
            _pending_echo_values={
                AZIMUTH_KEY: 0.3,
                ELEVATION_KEY: 0.6,
            },
            _syncing=False,
            _set_parameter_value=apply_value,
            _refresh_direction_readout=refresh_direction,
            _refresh_framing_readout=Mock(),
            _refresh_float_readout=Mock(),
            _refresh_color_from_rgb=Mock(),
        )
        OchikageView._flush_echo_updates(view)
        self.assertEqual(apply_value.call_count, 2)
        refresh_direction.assert_called_once_with()
        self.assertEqual(view._pending_echo_values, {})

    def test_color_and_favorite_round_trip(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            host = FakeOchikageHost(Path(temp_dir))
            plugin = OchikagePlugin(host, PLUGIN)
            with patch(
                "plugins.ochikage.plugin.read_avatar_osc_entries",
                return_value=osc_entries(),
            ):
                plugin.on_avatar_change("avtr_test")
            plugin.set_color(0.2, 0.3, 0.4, 0.6)
            values = plugin.snapshot_values()
            favorite = plugin.favorites.add("Look", values)
            self.assertAlmostEqual(favorite.values[COLOR_R_KEY], 0.2)
            self.assertAlmostEqual(favorite.values[COLOR_G_KEY], 0.3)
            self.assertAlmostEqual(favorite.values[COLOR_B_KEY], 0.4)
            self.assertAlmostEqual(favorite.values[COLOR_A_KEY], 0.6)
            plugin.shutdown()

            restored = OchikagePlugin(
                FakeOchikageHost(Path(temp_dir)),
                PLUGIN,
            )
            restored.favorites.load()
            self.assertEqual(restored.favorites.favorites[0].name, "Look")
            restored.shutdown()

    def test_profile_state_round_trip_and_bad_file_backup(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "state.json"
            store = ProfileStateStore(path)
            store.save("avtr_a", {COLOR_A_KEY: 0.25})
            self.assertEqual(
                ProfileStateStore(path).load("avtr_a"),
                {COLOR_A_KEY: 0.25},
            )
            path.write_text("{invalid", encoding="utf-8")
            broken = ProfileStateStore(path)
            self.assertEqual(broken.load("avtr_a"), {})
            self.assertIsNotNone(broken.last_backup_path)
            self.assertTrue(broken.last_backup_path.exists())

    def test_shutdown_is_idempotent_and_osc_thread_schedules_no_ui(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            host = FakeOchikageHost(Path(temp_dir))
            plugin = OchikagePlugin(host, PLUGIN)
            errors: list[BaseException] = []

            def receive() -> None:
                try:
                    self.assertTrue(
                        plugin.on_osc(
                            "/avatar/parameters/Ochikage/BluarScale",
                            [0.4],
                        )
                    )
                except BaseException as exc:
                    errors.append(exc)

            with patch.object(host, "schedule_ui", wraps=host.schedule_ui) as schedule:
                worker = threading.Thread(target=receive)
                worker.start()
                worker.join()
                self.assertEqual(errors, [])
                schedule.assert_not_called()
            plugin.shutdown()
            plugin.shutdown()


class OchikageStoreTests(unittest.TestCase):
    def test_favorites_reject_duplicate_and_large_payload(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            repository = FavoritesRepository(
                Path(temp_dir) / "favorites.json"
            )
            first = repository.add("Look", {COLOR_A_KEY: 0.5})
            duplicate = repository.duplicate(first.favorite_id)
            self.assertEqual(duplicate.name, "Look (2)")
            payload = repository.to_export_payload()
            payload["favorites"].append(payload["favorites"][0])
            with self.assertRaises(ValueError):
                repository.import_payload(payload)

    def test_favorites_payload_has_stable_contract(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            repository = FavoritesRepository(
                Path(temp_dir) / "favorites.json"
            )
            repository.add("Look", {COLOR_A_KEY: 0.5})
            payload = repository.to_export_payload()
            self.assertEqual(payload["plugin_id"], "ochikage")
            self.assertEqual(payload["plugin_version"], "1.0.2")
            json.dumps(payload)


class OchikageManifestGuards(unittest.TestCase):
    def test_host_runtime_and_manifest_ids_match(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            host = FakeOchikageHost(Path(temp_dir))
            runtime = PLUGIN.factory(host)
            self.assertIsInstance(runtime.manifest, PluginManifest)
            self.assertEqual(runtime.manifest.plugin_id, PLUGIN.plugin_id)
            runtime.shutdown()


class OchikageVisualPerformanceTests(unittest.TestCase):
    def test_umhl_preview_visibility_follows_page(self) -> None:
        workspace = Mock()
        view = SimpleNamespace(_controls_workspace=workspace)

        OchikageView._apply_page_visibility(view, 0)
        workspace.set_preview_visible.assert_called_with(True)

        OchikageView._apply_page_visibility(view, 1)
        workspace.set_preview_visible.assert_called_with(True)

        OchikageView._apply_page_visibility(view, 2)
        workspace.set_preview_visible.assert_called_with(False)

    def test_direction_dome_only_moves_marker_for_direction_changes(self) -> None:
        dome = SimpleNamespace(
            _azimuth=10.0,
            _elevation=20.0,
            _enabled=True,
        )
        dome._update_marker = Mock()
        dome._redraw = Mock()
        DirectionDome.set_direction(dome, 10.0, 20.0)
        dome._update_marker.assert_not_called()
        DirectionDome.set_direction(dome, 15.0, 20.0)
        dome._update_marker.assert_called_once_with()
        dome._redraw.assert_not_called()

    def test_canvas_enabled_setters_are_idempotent(self) -> None:
        dome = SimpleNamespace(_enabled=True, _redraw=Mock())
        DirectionDome.set_enabled(dome, True)
        dome._redraw.assert_not_called()

        field = SimpleNamespace(_enabled=True, _draw=Mock())
        HSVField.set_enabled(field, True)
        field._draw.assert_not_called()

    def test_hsv_saturation_redraws_only_when_background_changes(self) -> None:
        field = SimpleNamespace(
            _hue=0.1,
            _saturation=0.5,
            _value=0.4,
            _draw=Mock(),
            _draw_marker=Mock(),
        )
        HSVField.set_hsv(field, 0.1, 0.5, 0.4)
        field._draw_marker.assert_not_called()
        HSVField.set_hsv(field, 0.2, 0.5, 0.4)
        field._draw_marker.assert_called_once_with()
        field._draw.assert_not_called()
        HSVField.set_hsv(field, 0.2, 0.6, 0.4)
        field._draw.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
