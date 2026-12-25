from __future__ import annotations

from pathlib import Path
import unittest

from core.release_policy import (
    RELEASE_EXCLUDED_PLUGIN_IDS,
    filter_release_modules,
    is_release_excluded_plugin,
)


class ReleasePolicyTests(unittest.TestCase):
    def test_private_plugin_is_excluded_without_prefix_collisions(self) -> None:
        modules = [
            "plugins.toneloom",
            "plugins.toneloom.plugin",
            "plugins.lume_optic",
            "plugins.lume_optic.plugin",
            "plugins.lume_optic_extra",
            "core.lume_optic",
        ]
        self.assertIn("lume_optic", RELEASE_EXCLUDED_PLUGIN_IDS)
        self.assertTrue(is_release_excluded_plugin("lume_optic"))
        self.assertFalse(is_release_excluded_plugin("lume_optic_extra"))
        self.assertEqual(
            filter_release_modules(modules),
            [
                "plugins.toneloom",
                "plugins.toneloom.plugin",
                "plugins.lume_optic_extra",
                "core.lume_optic",
            ],
        )

    def test_pyinstaller_spec_filters_release_plugins(self) -> None:
        spec = Path("VRChatPrismStudioController.spec").read_text(
            encoding="utf-8"
        )
        self.assertIn("from core.release_policy import", spec)
        self.assertIn("filter_release_modules(plugin_modules)", spec)
        self.assertIn("is_release_excluded_plugin(plugin_id)", spec)
        self.assertIn("excludes=excluded_modules", spec)

    def test_release_build_verifies_private_plugin_absence(self) -> None:
        script = Path("scripts/build_release.ps1").read_text(
            encoding="utf-8"
        )
        self.assertIn("RELEASE_EXCLUDED_PLUGIN_IDS", script)
        self.assertIn("$PackagedSmoke.plugins -contains $ExcludedPlugin", script)
        self.assertIn("$PackagedSmoke.plugins -notcontains $PluginDir.Name", script)
        self.assertIn("Portable ZIP contains excluded plugin", script)
        self.assertIn("Portable ZIP contains runtime user data", script)

    def test_gitignore_ignores_itself_and_private_plugin(self) -> None:
        lines = Path(".gitignore").read_text(encoding="utf-8").splitlines()
        self.assertIn(".gitignore", lines)
        self.assertIn("plugins/lume_optic/", lines)


if __name__ == "__main__":
    unittest.main()
