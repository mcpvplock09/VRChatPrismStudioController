from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from core.i18n import Translator


class PluginLocaleTests(unittest.TestCase):
    PLUGIN_IDS = (
        "decovision",
        "llc_shader_controller",
        "ochikage",
        "shadowfield",
        "toneloom",
        "umhl_lighting_enhancer",
    )

    def test_builtin_plugins_ship_four_languages_and_validate(self) -> None:
        for plugin_id in self.PLUGIN_IDS:
            locales_dir = Path("plugins") / plugin_id / "locales"
            for language in ("en", "ja", "zh-TW", "zh-CN"):
                self.assertTrue(
                    (locales_dir / f"{language}.json").exists(),
                    f"{plugin_id}/{language}.json missing",
                )
            self.assertEqual(
                Translator.validate_plugin_locales(plugin_id, locales_dir),
                [],
            )

    def test_shared_catalogues_keep_no_plugin_keys(self) -> None:
        errors = Translator.validate_catalogues(
            Path("lang"),
            plugin_ids=self.PLUGIN_IDS,
        )
        self.assertEqual(errors, [])

    def test_missing_non_en_language_falls_back_to_english(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            locales_dir = Path(temp_dir)
            (locales_dir / "en.json").write_text(
                json.dumps({"title": "Hello"}),
                encoding="utf-8",
            )
            translator = Translator("en")
            errors = translator.register_plugin_locales("sample", locales_dir)
            self.assertEqual(errors, [])
            scoped = translator.for_plugin("sample")
            self.assertEqual(scoped.translate("title"), "Hello")
            translator.set_language("ja")
            self.assertEqual(scoped.translate("title"), "Hello")

    def test_missing_en_records_error_but_stays_usable(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            translator = Translator("en")
            errors = translator.register_plugin_locales(
                "sample",
                Path(temp_dir),
            )
            self.assertTrue(any("en.json is missing" in item for item in errors))
            scoped = translator.for_plugin("sample")
            self.assertEqual(
                scoped.translate("title"),
                "plugins.sample.title",
            )

    def test_corrupt_en_records_error_without_raising(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            locales_dir = Path(temp_dir)
            (locales_dir / "en.json").write_text("{not-json", encoding="utf-8")
            translator = Translator("en")
            errors = translator.register_plugin_locales("sample", locales_dir)
            self.assertTrue(errors)

    def test_key_and_placeholder_mismatch_are_reported(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            locales_dir = Path(temp_dir)
            (locales_dir / "en.json").write_text(
                json.dumps({"title": "Hi {name}", "only_en": "x"}),
                encoding="utf-8",
            )
            (locales_dir / "ja.json").write_text(
                json.dumps({"title": "やあ", "extra": "y"}),
                encoding="utf-8",
            )
            translator = Translator("en")
            errors = translator.register_plugin_locales("sample", locales_dir)
            self.assertTrue(
                any("missing keys" in item for item in errors),
                errors,
            )
            self.assertTrue(
                any("extra keys" in item for item in errors),
                errors,
            )
            self.assertTrue(
                any("placeholder mismatch" in item for item in errors),
                errors,
            )

    def test_same_relative_key_is_isolated_between_plugins(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            for plugin_id, value in (("one", "Uno"), ("two", "Dos")):
                locales = root / plugin_id
                locales.mkdir()
                (locales / "en.json").write_text(
                    json.dumps({"title": value}),
                    encoding="utf-8",
                )
            translator = Translator("en")
            translator.register_plugin_locales("one", root / "one")
            translator.register_plugin_locales("two", root / "two")
            self.assertEqual(translator.for_plugin("one").translate("title"), "Uno")
            self.assertEqual(translator.for_plugin("two").translate("title"), "Dos")

    def test_legacy_full_key_is_stripped_with_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            locales_dir = Path(temp_dir)
            (locales_dir / "en.json").write_text(
                json.dumps({"title": "Hello"}),
                encoding="utf-8",
            )
            translator = Translator("en")
            translator.register_plugin_locales("sample", locales_dir)
            scoped = translator.for_plugin("sample")
            with self.assertLogs("core.i18n", level="WARNING"):
                self.assertEqual(
                    scoped.translate("plugins.sample.title"),
                    "Hello",
                )


if __name__ == "__main__":
    unittest.main()
