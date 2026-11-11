from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from scripts.download_models import (
    MODEL_SPECS,
    build_env_values,
    matches_patterns,
    select_specs,
    write_env_files,
)


class DownloadModelSelectionTests(unittest.TestCase):
    def test_safe_weight_filtering(self) -> None:
        allow = ("*.json", "*.safetensors")
        ignore = ("*.bin",)
        self.assertTrue(matches_patterns("model.safetensors", allow, ignore))
        self.assertTrue(matches_patterns("config.json", allow, ignore))
        self.assertFalse(matches_patterns("pytorch_model.bin", allow, ignore))
        self.assertFalse(matches_patterns("README.md", allow, ignore))

    def test_group_and_key_selection(self) -> None:
        groups = select_specs(only="hpsv2,siglip2")
        self.assertEqual({spec.group for spec in groups}, {"hpsv2", "siglip2"})
        keys = select_specs(only="pickscore-processor")
        self.assertEqual([spec.key for spec in keys], ["pickscore-processor"])
        self.assertFalse(any(spec.group == "aesthetic-v25" for spec in MODEL_SPECS))
        hpsv3 = select_specs(only="hpsv3")
        self.assertEqual([spec.key for spec in hpsv3], ["hpsv3-nf4"])
        self.assertIsNotNone(hpsv3[0].revision)
        anime = select_specs(only="anime_face")
        self.assertTrue(anime[0].cache_mode)

    def test_generated_environment_only_enables_downloaded_models(self) -> None:
        model_root = Path("/tmp/models")
        siglip = next(spec for spec in MODEL_SPECS if spec.key == "siglip2-base")
        values = build_env_values(model_root, {siglip.key: siglip}, None)
        self.assertEqual(values["VRC_PSC_ENABLE_SIGLIP2"], "1")
        self.assertNotIn("VRC_PSC_ENABLE_HPSV2", values)
        self.assertIn("siglip2-base-patch16-224", values["VRC_PSC_SIGLIP2_MODEL"])

    def test_env_files_are_written(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            write_env_files(root, {"EXAMPLE_MODEL": root.as_posix()})
            self.assertIn("EXAMPLE_MODEL=", (root / "model_paths.env").read_text("utf-8"))
            self.assertIn(
                "$env:EXAMPLE_MODEL",
                (root / "activate_models.ps1").read_text("utf-8"),
            )


if __name__ == "__main__":
    unittest.main()
