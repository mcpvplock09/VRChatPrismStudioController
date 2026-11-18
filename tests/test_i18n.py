from __future__ import annotations

import ast
from pathlib import Path
import unittest

from core.i18n import Translator


class I18nTests(unittest.TestCase):
    def test_catalogues_have_identical_keys_and_placeholders(self) -> None:
        errors = Translator.validate_catalogues(Path("lang"))
        self.assertEqual(errors, [])

    def test_runtime_switch_and_fallback(self) -> None:
        translator = Translator("en")
        english = translator.translate("vrchat.world")
        translator.set_language("zh-TW")
        traditional = translator.translate("vrchat.world")
        self.assertNotEqual(english, traditional)
        translator.set_language("not-a-language")
        self.assertEqual(translator.language, "en")

    def test_static_translation_keys_exist(self) -> None:
        def literal_keys(path: Path) -> set[str]:
            found: set[str] = set()
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call) or not node.args:
                    continue
                function = node.func
                name = (
                    function.attr
                    if isinstance(function, ast.Attribute)
                    else function.id
                    if isinstance(function, ast.Name)
                    else ""
                )
                if name not in {"translate", "tr", "t"}:
                    continue
                first = node.args[0]
                if isinstance(first, ast.Constant) and isinstance(first.value, str):
                    found.add(first.value)
            return found

        available = set(Translator("en")._load("en"))
        used: set[str] = set()
        for path in [*Path("core").rglob("*.py"), *Path("ui").rglob("*.py")]:
            used.update(literal_keys(path))
        self.assertEqual(sorted(used - available), [])

        for plugin_id in (
            "decovision",
            "llc_shader_controller",
            "ochikage",
            "umhl_lighting_enhancer",
        ):
            translator = Translator("en")
            translator.register_plugin_locales(
                plugin_id,
                Path("plugins") / plugin_id / "locales",
            )
            scoped = translator.for_plugin(plugin_id)
            prefix = f"plugins.{plugin_id}."
            missing: set[str] = set()
            for path in Path("plugins", plugin_id).rglob("*.py"):
                for key in literal_keys(path):
                    relative = (
                        key[len(prefix):]
                        if key.startswith(prefix)
                        else key
                    )
                    if scoped.translate(relative) == f"{prefix}{relative}":
                        missing.add(relative)
            self.assertEqual(sorted(missing), [])


if __name__ == "__main__":
    unittest.main()
