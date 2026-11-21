from __future__ import annotations

import json
from pathlib import Path
import re
import unittest


MA_BONE_PROXY_GUID = "42581d8044b64899834d3d515ab3a144"


def unity_documents(source: str) -> dict[int, tuple[int, str]]:
    matches = list(
        re.finditer(
            r"^--- !u!(\d+) &(\d+).*?\n"
            r"(.*?)(?=^--- !u!|\Z)",
            source,
            flags=re.MULTILINE | re.DOTALL,
        )
    )
    return {
        int(match.group(2)): (int(match.group(1)), match.group(3))
        for match in matches
    }


class UnityBridgeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.repo = Path(__file__).parents[1]
        self.root = self.repo / "unity" / "IntegralCaptureBridge"

    def test_package_metadata_and_assembly_contracts(self) -> None:
        package = json.loads(
            (self.root / "package.json").read_text(encoding="utf-8")
        )
        editor_assembly = json.loads(
            (
                self.root
                / "Editor"
                / "IntegralCaptureBridge.Editor.asmdef"
            ).read_text(encoding="utf-8")
        )
        runtime_assembly = json.loads(
            (
                self.root
                / "Runtime"
                / "PSC.IntegralCaptureBridge.Runtime.asmdef"
            ).read_text(encoding="utf-8")
        )
        self.assertEqual(package["version"], "1.1.0")
        self.assertEqual(package["unity"], "2022.3")
        self.assertEqual(package["author"]["name"], "mcpvplock09")
        self.assertEqual(package["license"], "MPL-2.0")
        self.assertEqual(
            package["vpmDependencies"]["nadena.dev.ndmf"],
            ">=1.14.1 <2.0.0-a",
        )
        self.assertEqual(
            package["vpmDependencies"]["nadena.dev.modular-avatar"],
            ">=1.17.1 <2.0.0-a",
        )
        self.assertEqual(editor_assembly["includePlatforms"], ["Editor"])
        self.assertIn("nadena.dev.ndmf", editor_assembly["references"])
        self.assertIn(
            "nadena.dev.modular-avatar.core",
            editor_assembly["references"],
        )
        self.assertIn(
            "PSC.IntegralCaptureBridge.Runtime",
            editor_assembly["references"],
        )
        self.assertEqual(
            runtime_assembly["name"],
            "PSC.IntegralCaptureBridge.Runtime",
        )
        self.assertEqual(runtime_assembly["includePlatforms"], [])

    def test_plugin_uses_ma_prefab_and_ndmf_lifecycle(self) -> None:
        source = (
            self.root / "Editor" / "IntegralCaptureBridgePlugin.cs"
        ).read_text(encoding="utf-8")
        self.assertIn("#if UNITY_EDITOR", source)
        self.assertIn(
            '"harunadev.UniversalAutoPatcher"',
            source,
        )
        self.assertIn('"nadena.dev.modular-avatar"', source)
        self.assertIn("BuildPhase.Transforming", source)
        self.assertIn("BuildPhase.Optimizing", source)
        self.assertIn("AfterPlugin(ModularAvatarPluginName)", source)
        self.assertIn("AfterPlugin(UniversalPatcherPluginName)", source)
        self.assertIn(
            "CameraSpecific/Integral/DisplayHead/ViewPosition/Display",
            source,
        )
        self.assertIn("VrcUiLayer = 5", source)
        self.assertIn("enabledMarkers.Length == 0", source)
        self.assertIn("ErrorReport.ReportError", source)
        self.assertIn("ObjectRegistry.GetReference", source)
        self.assertIn("DestroyImmediate(marker.gameObject)", source)
        self.assertIn("!TryConvertScale", source)
        self.assertNotIn("IEditorOnly", source)
        self.assertNotIn("AssetDatabase.SaveAssets", source)
        self.assertNotIn("AssetDatabase.Refresh", source)

    def test_prefab_is_an_ma_head_anchor_with_removable_marker(self) -> None:
        runtime_meta = (
            self.root
            / "Runtime"
            / "PscIntegralCaptureBridge.cs.meta"
        ).read_text(encoding="utf-8")
        marker_guid = re.search(
            r"(?m)^guid:\s*([0-9a-f]+)$",
            runtime_meta,
        )
        self.assertIsNotNone(marker_guid)
        prefab = (
            self.root
            / "Runtime"
            / "Prefabs"
            / "PSC Integral Capture Bridge.prefab"
        ).read_text(encoding="utf-8")
        self.assertIn(f"guid: {marker_guid.group(1)}", prefab)
        self.assertIn(f"guid: {MA_BONE_PROXY_GUID}", prefab)
        self.assertIn("m_Name: PSC Integral Capture Bridge", prefab)
        self.assertIn("m_Name: Display Anchor", prefab)
        self.assertIn("boneReference: 10", prefab)
        self.assertIn("attachmentMode: 1", prefab)
        self.assertIn("matchScale: 0", prefab)
        self.assertIn("installBridge: 1", prefab)
        self.assertIn(
            "m_LocalPosition: {x: 0.2316, y: 0.1344, z: 0.3525}",
            prefab,
        )
        self.assertIn(
            "m_LocalScale: {x: 0.2172, y: 0.1221, z: 0.1221}",
            prefab,
        )

    def test_package_builders_include_runtime_prefab_and_editor_assets(
        self,
    ) -> None:
        builder = (
            self.repo / "scripts" / "build_unitypackage.ps1"
        ).read_text(encoding="utf-8")
        release = (
            self.repo / "scripts" / "build_release.ps1"
        ).read_text(encoding="utf-8")
        for path in (
            "Runtime/PscIntegralCaptureBridge.cs",
            "Runtime/PSC.IntegralCaptureBridge.Runtime.asmdef",
            "Runtime/Prefabs/PSC Integral Capture Bridge.prefab",
            "Editor/IntegralCaptureBridgePlugin.cs",
            "Editor/IntegralCaptureBridge.Editor.asmdef",
            "README.md",
            "package.json",
        ):
            self.assertIn(path, builder)
        self.assertIn("IntegralCaptureBridge-1.1.0.unitypackage", builder)
        self.assertIn("IntegralCaptureBridge-1.1.0.zip", release)
        self.assertIn("IntegralCaptureBridge-1.1.0.unitypackage", release)

    def test_local_integral_asset_still_exposes_ma_tracker_dependencies(
        self,
    ) -> None:
        prefab = (
            self.repo
            / "test_unity-asset"
            / "Integral"
            / "Integral.prefab"
        )
        if not prefab.exists():
            self.skipTest("local Integral test asset is not available")
        documents = unity_documents(prefab.read_text(encoding="utf-8"))
        object_names = {
            re.search(r"(?m)^  m_Name:\s*(.*)$", body).group(1).strip()
            for class_id, body in documents.values()
            if class_id == 1
            and re.search(r"(?m)^  m_Name:\s*(.*)$", body)
        }
        self.assertIn("Hand", object_names)
        self.assertIn("Finger", object_names)
        bone_proxy_count = sum(
            1
            for _, body in documents.values()
            if f"guid: {MA_BONE_PROXY_GUID}" in body
        )
        self.assertGreaterEqual(bone_proxy_count, 2)


if __name__ == "__main__":
    unittest.main()
