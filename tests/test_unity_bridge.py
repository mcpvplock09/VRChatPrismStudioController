from __future__ import annotations

import json
from pathlib import Path
import unittest


class UnityBridgeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(__file__).parents[1] / "unity" / "IntegralCaptureBridge"

    def test_provider_and_assembly_metadata_are_valid(self) -> None:
        package = json.loads(
            (self.root / "package.json").read_text(encoding="utf-8")
        )
        assembly = json.loads(
            (
                self.root
                / "Editor"
                / "IntegralCaptureBridge.Editor.asmdef"
            ).read_text(encoding="utf-8")
        )
        self.assertIn("nadena.dev.ndmf", package["vpmDependencies"])
        self.assertIn("nadena.dev.modular-avatar", package["vpmDependencies"])
        self.assertEqual(assembly["includePlatforms"], ["Editor"])
        self.assertIn("nadena.dev.ndmf", assembly["references"])

    def test_bridge_is_editor_only_and_uses_existing_display(self) -> None:
        source = (
            self.root / "Editor" / "IntegralCaptureBridgePlugin.cs"
        ).read_text(encoding="utf-8")
        self.assertIn("#if UNITY_EDITOR", source)
        self.assertIn("BuildPhase.Transforming", source)
        self.assertIn("DisplayHead/ViewPosition/Display", source)
        self.assertIn("VrcUiLayer = 5", source)
        self.assertNotIn(": MonoBehaviour", source)
        self.assertNotIn("AddComponent", source)


if __name__ == "__main__":
    unittest.main()
