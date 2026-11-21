from __future__ import annotations

import json
import math
import os
import re
import tarfile
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from core.i18n import Translator
from plugins.shadowfield.manifest import (
    BUILTIN_PRESETS,
    DEFAULT_VALUES,
    PARAMETERS,
    PARAMETERS_BY_KEY,
    PLUGIN_ID,
    nearest_yaw,
    pitch_to_value,
    value_to_pitch,
    value_to_yaw,
    yaw_to_value,
)
from plugins.shadowfield.mapping import (
    OSCConfigEntry,
    detect_capabilities,
    read_latest_avatar_osc_entries,
)
from plugins.shadowfield.plugin import PLUGIN, ShadowFieldPlugin
from plugins.shadowfield.store import (
    FavoritesRepository,
    ProfileStateStore,
    validate_parameter_values,
)
from plugins.shadowfield.view import ShadowFieldView
from plugins.shadowfield.visuals import ShadowFieldDome


class FakeShadowFieldHost:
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
        pending = list(self.callbacks.values())
        self.callbacks.clear()
        for callback in pending:
            callback()


def shadowfield_entries(
    *,
    missing: tuple[str, ...] = (),
    wrong_types: tuple[str, ...] = (),
) -> tuple[OSCConfigEntry, ...]:
    entries = []
    for parameter in PARAMETERS:
        if parameter.key in missing:
            continue
        value_type = "Bool" if parameter.kind == "bool" else "Float"
        if parameter.key in wrong_types:
            value_type = "Float" if parameter.kind == "bool" else "Bool"
        entries.append(
            OSCConfigEntry(
                name=parameter.key,
                address=parameter.address,
                value_type=value_type,
                has_input=True,
            )
        )
    return tuple(entries)


def package_assets() -> dict[str, bytes]:
    package = Path("test_unity-asset/ShadowField122.unitypackage")
    if not package.exists():
        return {}
    assets: dict[str, bytes] = {}
    with tarfile.open(package, "r:gz") as archive:
        members = {member.name: member for member in archive.getmembers()}
        for name in members:
            if not name.endswith("/pathname"):
                continue
            folder = name.rsplit("/", 1)[0]
            path_member = members.get(name)
            asset_member = members.get(f"{folder}/asset")
            if path_member is None or asset_member is None:
                continue
            path = archive.extractfile(path_member)
            asset = archive.extractfile(asset_member)
            if path is None or asset is None:
                continue
            assets[path.read().decode("utf-8")] = asset.read()
    return assets


class ShadowFieldManifestTests(unittest.TestCase):
    def test_plugin_identity_and_catalog(self) -> None:
        self.assertEqual(PLUGIN.plugin_id, PLUGIN_ID)
        self.assertEqual(PLUGIN.order, 50)
        self.assertEqual(PLUGIN.version, "1.0.0")
        self.assertEqual(len(PARAMETERS), 34)
        self.assertNotIn("ShF_DebugBuffer", PARAMETERS_BY_KEY)
        self.assertNotIn("IsLocal", PARAMETERS_BY_KEY)
        self.assertEqual(PLUGIN.self_test(), ())

    def test_direction_conversions_and_nearest_wrap(self) -> None:
        self.assertEqual(value_to_yaw(0.0), -180.0)
        self.assertEqual(value_to_yaw(0.5), 0.0)
        self.assertEqual(value_to_yaw(1.0), 180.0)
        self.assertEqual(yaw_to_value(-180.0), 0.0)
        self.assertEqual(yaw_to_value(180.0), 1.0)
        self.assertAlmostEqual(value_to_pitch(0.0), -89.0)
        self.assertAlmostEqual(value_to_pitch(1.0), 89.0)
        self.assertAlmostEqual(pitch_to_value(-44.5), 0.25)
        self.assertEqual(nearest_yaw(0.0, 179.0), 180.0)

    def test_locales_cover_all_ui_and_parameter_keys(self) -> None:
        keys = {
            "title",
            "redetect",
            "apply_defaults",
            "tab.shadow",
            "tab.effects",
            "tab.presets",
            "preview.direction",
            "shadow.heading",
            "shadow.modes",
            "shadow.direction",
            "shadow.shadow",
            "shadow.ambient",
            "shadow.local",
            "shadow.local_hint",
            "effects.heading",
            "effects.bloom",
            "effects.volume",
            "effects.composition",
            "dome.zenith",
            "dome.horizon",
            "dome.readout",
            "status.missing",
            "status.install",
            "status.partial",
            "status.partial_hint",
            "status.ready",
            "status.ready_hint",
            "status.dome_unavailable",
            "presets.builtin",
            "presets.applied",
            "maintenance.title",
            "maintenance.reset_confirm",
            "maintenance.clear_confirm",
            "favorites.search",
            "favorites.save",
            "favorites.import",
            "favorites.export",
            "favorites.apply",
            "favorites.rename",
            "favorites.duplicate",
            "favorites.delete",
            "favorites.name",
            "favorites.last_used",
            "favorites.never",
            "favorites.hint",
            "favorites.title",
            "favorites.nothing_to_save",
            "favorites.enter_name",
            "favorites.error",
            "favorites.saved",
            "favorites.applied",
            "favorites.delete_confirm",
            "favorites.imported",
            "favorites.import_too_large",
            "favorites.exported",
            "favorites.json",
            "favorites.all_files",
            "favorites.defaults_applied",
        }
        keys.update(preset.label_key for preset in BUILTIN_PRESETS)
        keys.update(parameter.label_key for parameter in PARAMETERS)
        for language in ("en", "ja", "zh-TW", "zh-CN"):
            translator = Translator(
                language,
                plugin_locales={
                    "shadowfield": Path("plugins/shadowfield/locales")
                },
            ).for_plugin("shadowfield")
            for key in keys:
                self.assertNotEqual(
                    translator.translate(key),
                    key,
                    f"{language}: {key}",
                )


class ShadowFieldPackageCompatibilityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.assets = package_assets()

    @unittest.skipUnless(
        Path("test_unity-asset/ShadowField122.unitypackage").exists(),
        "ShadowField122.unitypackage is not available",
    )
    def test_catalog_matches_package_animator_parameters(self) -> None:
        controller = next(
            data
            for path, data in self.assets.items()
            if path.endswith("/ShadowField.controller")
        ).decode("utf-8", errors="replace")
        block = controller.split("  m_AnimatorParameters:", 1)[1].split(
            "  m_AnimatorLayers:",
            1,
        )[0]
        package_names = set(re.findall(r"- m_Name: (ShF_[A-Za-z0-9_]+)", block))
        package_names.discard("ShF_DebugBuffer")
        self.assertEqual(package_names, set(PARAMETERS_BY_KEY))

    @unittest.skipUnless(
        Path("test_unity-asset/ShadowField122.unitypackage").exists(),
        "ShadowField122.unitypackage is not available",
    )
    def test_package_defaults_match_key_catalog_values(self) -> None:
        prefab = next(
            data
            for path, data in self.assets.items()
            if path == "Assets/Oteage/ShadowField/ShadowField.prefab"
        ).decode("utf-8", errors="replace")
        defaults: dict[str, float] = {}
        starts = list(
            re.finditer(r"- nameOrPrefix: (ShF_[A-Za-z0-9_]+)", prefab)
        )
        for index, match in enumerate(starts):
            end = starts[index + 1].start() if index + 1 < len(starts) else len(prefab)
            block = prefab[match.end() : end]
            default = re.search(r"    defaultValue: ([^\n]+)", block)
            if default is None:
                continue
            try:
                defaults[match.group(1)] = float(default.group(1))
            except ValueError:
                continue
        self.assertEqual(defaults["ShF_OffsetYaw"], 0.5)
        self.assertEqual(defaults["ShF_OffsetPitch"], 0.25)
        self.assertEqual(defaults["ShF_Saturation"], 0.4)
        self.assertEqual(defaults["ShF_Shadow"], 0.75)
        self.assertEqual(defaults["ShF_ShadowBlur"], 1.0)


class ShadowFieldMappingTests(unittest.TestCase):
    def test_complete_partial_missing_and_wrong_types(self) -> None:
        complete = detect_capabilities(shadowfield_entries())
        self.assertTrue(complete.detected)
        self.assertEqual(complete.status, "ready")
        self.assertEqual(complete.supported_keys, frozenset(PARAMETERS_BY_KEY))

        partial = detect_capabilities(
            shadowfield_entries(missing=("ShF_Hatching",))
        )
        self.assertTrue(partial.detected)
        self.assertEqual(partial.status, "partial")
        self.assertIn("ShF_Hatching", partial.missing_optional)

        missing = detect_capabilities(
            shadowfield_entries(missing=("ShF_OffsetYaw",))
        )
        self.assertFalse(missing.detected)
        self.assertEqual(missing.status, "missing")

        wrong = detect_capabilities(
            shadowfield_entries(wrong_types=("ShF_Shadow",))
        )
        self.assertFalse(wrong.detected)
        self.assertIn("ShF_Shadow", wrong.missing_required)

    def test_latest_avatar_config_uses_mtime(self) -> None:
        payload = {
            "parameters": [
                {
                    "name": parameter.key,
                    "input": {
                        "address": parameter.address,
                        "type": (
                            "Bool" if parameter.kind == "bool" else "Float"
                        ),
                    },
                }
                for parameter in PARAMETERS
            ]
        }
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            older = root / "usr_a" / "Avatars" / "avtr_old.json"
            newer = root / "usr_b" / "Avatars" / "avtr_new.json"
            older.parent.mkdir(parents=True)
            newer.parent.mkdir(parents=True)
            older.write_text(json.dumps(payload), encoding="utf-8")
            newer.write_text(json.dumps(payload), encoding="utf-8")
            os.utime(older, ns=(1_000_000_000, 1_000_000_000))
            os.utime(newer, ns=(2_000_000_000, 2_000_000_000))
            latest = read_latest_avatar_osc_entries(root=root)
            self.assertIsNotNone(latest)
            assert latest is not None
            self.assertEqual(latest[0], "avtr_new")


class ShadowFieldRuntimeTests(unittest.TestCase):
    def _plugin(self, temp_dir: str) -> tuple[ShadowFieldPlugin, FakeShadowFieldHost]:
        host = FakeShadowFieldHost(Path(temp_dir))
        return ShadowFieldPlugin(host, PLUGIN), host

    def _connect(
        self,
        plugin: ShadowFieldPlugin,
        host: FakeShadowFieldHost,
        avatar_id: str = "avtr_test",
        entries: tuple[OSCConfigEntry, ...] | None = None,
    ) -> None:
        with patch(
            "plugins.shadowfield.plugin.read_avatar_osc_entries",
            return_value=entries or shadowfield_entries(),
        ):
            plugin.on_avatar_change(avatar_id)
        host.run_callbacks()
        host.sent.clear()
        host.batches.clear()
        host.delays.clear()

    def test_direction_batches_and_rounds_to_parameters(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            plugin, host = self._plugin(temp_dir)
            self._connect(plugin, host)
            plugin.set_direction(90.0, -44.5)
            host.run_callbacks()
            self.assertEqual(
                host.batches,
                [
                    [
                        ("/avatar/parameters/ShF_OffsetYaw", 0.75),
                        ("/avatar/parameters/ShF_OffsetPitch", 0.25),
                    ]
                ],
            )
            plugin.shutdown()

    def test_invalid_values_are_rejected_without_sending(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            plugin, host = self._plugin(temp_dir)
            self._connect(plugin, host)
            for value in (math.nan, math.inf, -0.1, 1.1, "0.5", True):
                self.assertFalse(
                    plugin.on_osc(
                        "/avatar/parameters/ShF_Shadow",
                        [value],
                    )
                )
            self.assertFalse(
                plugin.on_osc(
                    "/avatar/parameters/ShF_EnableSync",
                    ["true"],
                )
            )
            plugin._flush_pending_values()
            self.assertEqual(host.sent, [])
            plugin.shutdown()

    def test_thirty_hz_updates_merge_latest_value(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            plugin, host = self._plugin(temp_dir)
            self._connect(plugin, host)
            plugin.set_float("ShF_Shadow", 0.1)
            plugin.set_float("ShF_Shadow", 0.6)
            plugin.set_float("ShF_ShadowBlur", 0.4)
            self.assertEqual(host.delays[:1], [33])
            host.run_callbacks()
            shadow_messages = [
                item
                for item in host.sent
                if item[0].endswith("/ShF_Shadow")
            ]
            self.assertEqual(shadow_messages, [("/avatar/parameters/ShF_Shadow", 0.6)])
            plugin.shutdown()

    def test_stale_echo_does_not_rollback_ui_value(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            plugin, host = self._plugin(temp_dir)
            self._connect(plugin, host)
            with patch(
                "plugins.shadowfield.plugin.time.monotonic",
                return_value=100.0,
            ):
                plugin.set_float("ShF_Shadow", 0.8)
                host.run_callbacks()
            with patch(
                "plugins.shadowfield.plugin.time.monotonic",
                return_value=100.1,
            ):
                self.assertTrue(
                    plugin.on_osc(
                        "/avatar/parameters/ShF_Shadow",
                        [0.2],
                    )
                )
            self.assertEqual(plugin.current_values()["ShF_Shadow"], 0.8)
            plugin.shutdown()

    def test_startup_fallback_and_real_avatar_event(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            plugin, host = self._plugin(temp_dir)
            with patch(
                "plugins.shadowfield.plugin.read_latest_avatar_osc_entries",
                return_value=("avtr_guess", shadowfield_entries()),
            ):
                plugin.restore_state()
            self.assertEqual(plugin.capabilities.status, "ready")
            with patch(
                "plugins.shadowfield.plugin.read_avatar_osc_entries",
                return_value=shadowfield_entries(
                    missing=("ShF_Hatching",)
                ),
            ):
                plugin.on_avatar_change("avtr_real")
            self.assertEqual(plugin.capabilities.status, "partial")
            with plugin._lock:
                self.assertEqual(plugin._active_avatar_id, "avtr_real")
            plugin.shutdown()

    def test_force_detection_after_config_appears(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            plugin, host = self._plugin(temp_dir)
            with patch(
                "plugins.shadowfield.plugin.read_latest_avatar_osc_entries",
                return_value=None,
            ):
                plugin.restore_state()
            self.assertFalse(plugin.capabilities.detected)
            with patch(
                "plugins.shadowfield.plugin.read_latest_avatar_osc_entries",
                return_value=("avtr_late", shadowfield_entries()),
            ):
                self.assertTrue(
                    plugin.ensure_current_avatar_detected(force=True)
                )
            self.assertTrue(plugin.capabilities.detected)
            plugin.shutdown()

    def test_trigger_pulses_true_then_false(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            plugin, host = self._plugin(temp_dir)
            self._connect(plugin, host)
            plugin.trigger("ShF_ParamReset")
            self.assertEqual(
                host.sent,
                [("/avatar/parameters/ShF_ParamReset", True)],
            )
            host.run_callbacks()
            self.assertIn(
                ("/avatar/parameters/ShF_ParamReset", False),
                host.sent,
            )
            plugin.shutdown()

    def test_builtin_preset_preserves_modes(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            plugin, host = self._plugin(temp_dir)
            self._connect(plugin, host)
            plugin.set_bool("ShF_EnableSync", True)
            plugin.set_bool("ShF_LocalOnly", True)
            host.run_callbacks()
            host.sent.clear()
            plugin.apply_builtin_preset("clean")
            self.assertTrue(plugin.current_values()["ShF_EnableSync"])
            self.assertTrue(plugin.current_values()["ShF_LocalOnly"])
            sent_keys = {address.rsplit("/", 1)[-1] for address, _ in host.sent}
            self.assertFalse(
                {"ShF_EnableSync", "ShF_EnableLocal", "ShF_LocalOnly"}
                & sent_keys
            )
            self.assertIn("ShF_Shadow", sent_keys)
            plugin.shutdown()

    def test_favorite_round_trip_and_profile_by_avatar(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            plugin, host = self._plugin(temp_dir)
            self._connect(plugin, host, "avtr_a")
            plugin.set_bool("ShF_EnableLocal", True)
            plugin.set_float("ShF_Shadow", 0.33)
            host.run_callbacks()
            favorite = plugin.favorites.add(
                "Look",
                plugin.snapshot_values(),
            )
            plugin.set_bool("ShF_EnableLocal", False)
            plugin.set_float("ShF_Shadow", 0.9)
            host.run_callbacks()
            plugin.apply_favorite(favorite)
            self.assertTrue(plugin.current_values()["ShF_EnableLocal"])
            self.assertAlmostEqual(plugin.current_values()["ShF_Shadow"], 0.33)

            host.run_callbacks()
            self._connect(plugin, host, "avtr_b")
            self.assertEqual(
                plugin.current_values()["ShF_Shadow"],
                DEFAULT_VALUES["ShF_Shadow"],
            )
            self._connect(plugin, host, "avtr_a")
            self.assertAlmostEqual(plugin.current_values()["ShF_Shadow"], 0.33)
            plugin.shutdown()

    def test_missing_support_never_sends_parameter(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            plugin, host = self._plugin(temp_dir)
            self._connect(
                plugin,
                host,
                entries=shadowfield_entries(missing=("ShF_Hatching",)),
            )
            plugin.set_bool("ShF_Hatching", True)
            host.run_callbacks()
            self.assertFalse(
                any(address.endswith("/ShF_Hatching") for address, _ in host.sent)
            )
            plugin.shutdown()

    def test_shutdown_is_idempotent_and_cancels_trigger(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            plugin, host = self._plugin(temp_dir)
            self._connect(plugin, host)
            plugin.trigger("ShF_ParamClear")
            plugin.shutdown()
            plugin.shutdown()
            self.assertFalse(host.callbacks)


class ShadowFieldStoreTests(unittest.TestCase):
    def test_validation_rejects_triggers_debug_and_bad_values(self) -> None:
        with self.assertRaises(ValueError):
            validate_parameter_values({"ShF_ParamReset": True})
        with self.assertRaises(ValueError):
            validate_parameter_values({"ShF_DebugBuffer": 1})
        with self.assertRaises(ValueError):
            validate_parameter_values({"ShF_Shadow": math.nan})
        with self.assertRaises(ValueError):
            validate_parameter_values({"ShF_EnableSync": 1})

    def test_favorites_round_trip_and_bad_file_backup(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "favorites.json"
            repository = FavoritesRepository(path)
            favorite = repository.add(
                "Look",
                {
                    "ShF_Shadow": 0.4,
                    "ShF_Vignette": True,
                },
            )
            restored = FavoritesRepository(path)
            restored.load()
            self.assertEqual(restored.favorites[0].favorite_id, favorite.favorite_id)
            payload = restored.to_export_payload()
            self.assertEqual(payload["schema_version"], 1)
            self.assertEqual(payload["plugin_id"], "shadowfield")

            path.write_text("{broken", encoding="utf-8")
            broken = FavoritesRepository(path)
            broken.load()
            self.assertEqual(broken.favorites, [])
            self.assertIsNotNone(broken.last_backup_path)

    def test_profile_round_trip(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "state.json"
            store = ProfileStateStore(path)
            store.save("avtr_a", {"ShF_Shadow": 0.2, "ShF_EnableSync": True})
            restored = ProfileStateStore(path)
            values = restored.load("avtr_a")
            self.assertAlmostEqual(values["ShF_Shadow"], 0.2)
            self.assertTrue(values["ShF_EnableSync"])


class ShadowFieldViewTests(unittest.TestCase):
    def test_page_mapping(self) -> None:
        self.assertEqual(ShadowFieldView.page_index("effects"), 1)
        self.assertEqual(ShadowFieldView.page_id_at(2), "presets")

    def test_echo_updates_are_coalesced(self) -> None:
        host = FakeShadowFieldHost(Path(tempfile.gettempdir()))
        view = SimpleNamespace(
            host=host,
            _pending_echo_values={},
            _echo_flush_after_id=None,
            ECHO_COALESCE_MS=16,
            _flush_echo_updates=lambda: None,
        )
        ShadowFieldView.update_parameter(
            view,
            "ShF_Shadow",
            0.2,
            set(),
        )
        ShadowFieldView.update_parameter(
            view,
            "ShF_Shadow",
            0.5,
            set(),
        )
        ShadowFieldView.update_parameter(
            view,
            "ShF_ShadowBlur",
            0.7,
            set(),
        )
        self.assertEqual(host.delays, [16])
        self.assertEqual(
            view._pending_echo_values,
            {"ShF_Shadow": 0.5, "ShF_ShadowBlur": 0.7},
        )

    def test_preview_remains_visible_on_every_page(self) -> None:
        notebook = Mock()
        notebook.index.return_value = 2
        host = Mock()
        workspace = Mock()
        view = SimpleNamespace(
            notebook=notebook,
            host=host,
            plugin=SimpleNamespace(
                manifest=SimpleNamespace(plugin_id="shadowfield")
            ),
            _controls_workspace=workspace,
            page_id_at=ShadowFieldView.page_id_at,
        )
        ShadowFieldView._on_page_changed(view)
        workspace.set_preview_visible.assert_called_once_with(True)
        host.set_plugin_page.assert_called_once_with(
            "shadowfield",
            "presets",
        )

    def test_dome_moves_marker_without_full_redraw(self) -> None:
        dome = SimpleNamespace(
            _yaw=10.0,
            _pitch=20.0,
            _enabled=True,
        )
        dome._update_marker = Mock()
        dome._redraw = Mock()
        ShadowFieldDome.set_direction(dome, 10.0, 20.0)
        dome._update_marker.assert_not_called()
        ShadowFieldDome.set_direction(dome, 15.0, 20.0)
        dome._update_marker.assert_called_once_with()
        dome._redraw.assert_not_called()
        ShadowFieldDome.set_enabled(dome, True)
        dome._redraw.assert_not_called()


if __name__ == "__main__":
    unittest.main()
