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
        available = set(Translator("en")._load("en"))
        used: set[str] = set()
        for path in [
            *Path("ai").rglob("*.py"),
            *Path("core").rglob("*.py"),
            *Path("ui").rglob("*.py"),
            *Path("plugins").rglob("*.py"),
        ]:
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
                    used.add(first.value)
        self.assertEqual(sorted(used - available), [])


if __name__ == "__main__":
    unittest.main()
