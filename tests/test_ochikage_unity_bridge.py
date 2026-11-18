from __future__ import annotations

import json
from pathlib import Path
import re
import unittest


class OchikageUnityBridgeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(__file__).parents[1]
        self.bridge = self.root / "unity" / "OchikageOscBridge"

    def test_package_metadata_and_editor_references(self) -> None:
        package = json.loads(
            (self.bridge / "package.json").read_text(encoding="utf-8")
        )
        assembly = json.loads(
            (
                self.bridge
                / "Editor"
                / "PSC.OchikageOscBridge.Editor.asmdef"
            ).read_text(encoding="utf-8")
        )
        self.assertEqual(
            package["name"],
            "dev.mcpvplock09.psc.ochikage-osc-bridge",
        )
        self.assertEqual(package["version"], "1.0.0")
        self.assertEqual(package["unity"], "2022.3")
        self.assertEqual(
            package["vpmDependencies"]["nadena.dev.ndmf"],
            ">=1.14.1 <2.0.0-a",
        )
        self.assertEqual(
            package["vpmDependencies"]["nadena.dev.modular-avatar"],
            ">=1.17.1 <2.0.0-a",
        )
        self.assertIn("nadena.dev.ndmf", assembly["references"])
        self.assertIn(
            "nadena.dev.modular-avatar.core",
            assembly["references"],
        )
        self.assertIn(
            "PSC.OchikageOscBridge.Runtime",
            assembly["references"],
        )
        self.assertEqual(assembly["includePlatforms"], ["Editor"])

    def test_ndmf_pass_is_optional_and_runs_before_ma(self) -> None:
        source = (
            self.bridge / "Editor" / "OchikageOscBridgePlugin.cs"
        ).read_text(encoding="utf-8")
        self.assertIn("BuildPhase.Transforming", source)
        self.assertIn("BeforePlugin(ModularAvatarPluginName)", source)
        self.assertIn("BuildPhase.Optimizing", source)
        self.assertIn("installBridge", source)
        self.assertIn("localOnly = true", source)
        self.assertIn("ParameterSyncType.Float", source)
        self.assertIn("layerPriority = LayerPriority", source)
        self.assertIn("const int LayerPriority = 100", source)
        self.assertIn("LookAtConstraint", source)
        self.assertIn("RotationConstraint", source)
        self.assertIn("PSC Rotation Constraint Template", source)
        self.assertIn("DestroyImmediate(marker.gameObject)", source)
        self.assertNotIn("HttpClient", source)
        self.assertNotIn("OSCReceiver", source)

    def test_six_bridge_parameters_and_curve_targets_are_present(self) -> None:
        source = (
            self.bridge / "Editor" / "OchikageOscBridgePlugin.cs"
        ).read_text(encoding="utf-8")
        for parameter in (
            "PSC/Ochikage/Azimuth",
            "PSC/Ochikage/Elevation",
            "PSC/Ochikage/OffsetX",
            "PSC/Ochikage/OffsetY",
            "PSC/Ochikage/OffsetZ",
            "PSC/Ochikage/Scale",
        ):
            self.assertIn(parameter, source)
        self.assertIn("localRotation.x", source)
        self.assertIn("localRotation.y", source)
        self.assertIn("localRotation.z", source)
        self.assertIn("localRotation.w", source)
        self.assertIn("m_TranslationOffset.x", source)
        self.assertIn("m_TranslationOffset.y", source)
        self.assertIn("m_TranslationOffset.z", source)
        self.assertIn("material._Size", source)
        self.assertIn("orthographicSize", source)
        self.assertIn("LocalCamera", source)
        self.assertIn("WorldCamera", source)

    def test_prefab_links_to_runtime_marker_guid(self) -> None:
        prefab = (
            self.bridge
            / "Runtime"
            / "Prefabs"
            / "PSC Ochikage OSC Bridge.prefab"
        ).read_text(encoding="utf-8")
        runtime_meta = (
            self.bridge / "Runtime" / "PscOchikageOscBridge.cs.meta"
        ).read_text(encoding="utf-8")
        guid = re.search(r"(?m)^guid:\s*([0-9a-f]+)$", runtime_meta)
        self.assertIsNotNone(guid)
        self.assertIn(f"guid: {guid.group(1)}", prefab)
        self.assertIn("installBridge: 1", prefab)

    def test_release_includes_bridge_artifacts_without_vendor_assets(self) -> None:
        release = (
            self.root / "scripts" / "build_release.ps1"
        ).read_text(encoding="utf-8")
        builder = (
            self.root
            / "scripts"
            / "build_ochikage_bridge_unitypackage.ps1"
        ).read_text(encoding="utf-8")
        self.assertIn("OchikageOscBridge-1.0.0.unitypackage", release)
        self.assertIn("OchikageOscBridge-1.0.0.zip", release)
        self.assertIn("OchikageOscBridge-1.0.0.unitypackage", builder)
        self.assertIn(
            "Runtime/Prefabs/PSC Rotation Constraint Template.prefab",
            builder,
        )
        for object_name in (
            "OchikageMA.prefab",
            "OchikageFX.controller",
            "OchikageMaterial.mat",
        ):
            self.assertNotIn(object_name, builder)


if __name__ == "__main__":
    unittest.main()
