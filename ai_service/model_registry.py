"""Relocatable model discovery rooted at the project's models directory."""

from __future__ import annotations

import importlib.util
import json
import os
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional


def _module_available(name: str) -> bool:
    try:
        return importlib.util.find_spec(name) is not None
    except Exception:
        return False


def _has_any(directory: Path, names: tuple[str, ...]) -> bool:
    return directory.is_dir() and any((directory / name).is_file() for name in names)


@dataclass(frozen=True)
class ModelPaths:
    root: Path
    siglip2: Path
    insightface_root: Path
    pickscore: Path
    pickscore_processor: Path
    hpsv2_checkpoint: Path
    hpsv3_nf4: Path
    sac_actor: Path


@dataclass
class BackendDiagnostic:
    name: str
    package_names: tuple[str, ...]
    model_present: bool
    model_path: str
    blockers: List[str] = field(default_factory=list)

    @property
    def installed(self) -> bool:
        return all(_module_available(name) for name in self.package_names)

    @property
    def ready(self) -> bool:
        return self.installed and self.model_present and not self.blockers

    def to_dict(self) -> Dict[str, Any]:
        blockers = list(self.blockers)
        if not self.installed:
            blockers.append("missing_package")
        if not self.model_present:
            blockers.append("missing_model_files")
        return {
            "name": self.name,
            "installed": self.installed,
            "model_present": self.model_present,
            "ready": self.ready,
            "model": self.model_path,
            "blockers": blockers,
        }


class ModelRegistry:
    """Resolve model paths from a relocatable root instead of stale absolute env values."""

    def __init__(self, root: Optional[str | Path] = None) -> None:
        configured = root or os.environ.get("VRC_PSC_MODEL_ROOT", "")
        if configured:
            self.root = Path(configured).expanduser().resolve()
        else:
            self.root = (Path(__file__).resolve().parent.parent / "models").resolve()
        self.paths = ModelPaths(
            root=self.root,
            siglip2=self.root / "siglip2-base-patch16-224",
            insightface_root=self.root / "insightface",
            pickscore=self.root / "pickscore-v1",
            pickscore_processor=self.root / "pickscore-clip-processor",
            hpsv2_checkpoint=self.root / "hpsv2" / "HPS_v2.1_compressed.pt",
            hpsv3_nf4=self.root / "hpsv3-nf4",
            sac_actor=self.root / "sac" / "actor.pt",
        )

    def model_exists(self, name: str) -> bool:
        paths = self.paths
        if name == "siglip2":
            return _has_any(paths.siglip2, ("config.json", "model.safetensors"))
        if name == "insightface":
            return any(
                (paths.insightface_root / "models" / pack).is_dir()
                for pack in ("buffalo_s", "buffalo_l")
            )
        if name == "pickscore":
            return _has_any(paths.pickscore, ("model.safetensors", "config.json"))
        if name == "pickscore_processor":
            return _has_any(
                paths.pickscore_processor,
                ("preprocessor_config.json", "tokenizer.json"),
            )
        if name == "hpsv2":
            return paths.hpsv2_checkpoint.is_file()
        if name == "hpsv3_nf4":
            return _has_any(paths.hpsv3_nf4, ("config.json", "model.safetensors"))
        if name == "sac":
            return paths.sac_actor.is_file()
        return False

    def apply_to_environment(self) -> Dict[str, str]:
        """Set canonical model paths derived from the current root."""
        paths = self.paths
        managed_keys = (
            "VRC_PSC_SIGLIP2_MODEL",
            "VRC_PSC_ENABLE_SIGLIP2",
            "VRC_PSC_INSIGHTFACE_ROOT",
            "VRC_PSC_INSIGHTFACE_MODEL",
            "VRC_PSC_ENABLE_INSIGHTFACE",
            "VRC_PSC_PICKSCORE_MODEL",
            "VRC_PSC_PICKSCORE_PROCESSOR",
            "VRC_PSC_ENABLE_PICKSCORE",
            "VRC_PSC_HPSV2_MODEL",
            "VRC_PSC_HPSV2_VERSION",
            "VRC_PSC_ENABLE_HPSV2",
            "VRC_PSC_HPS_PRIMARY",
            "VRC_PSC_HPS_FALLBACK",
            "VRC_PSC_HPSV3_MODEL",
            "VRC_PSC_HPSV3_UNLOAD_AFTER_SCORE",
            "HPS_ROOT",
            "VRC_PSC_SAC_POLICY",
            "VRC_PSC_ENABLE_SAC",
        )
        for key in managed_keys:
            os.environ.pop(key, None)
        shared_hf_home = paths.root / "hf_home"
        os.environ["HF_HOME"] = os.environ.get("VRC_PSC_HF_HOME", shared_hf_home.as_posix())
        values: Dict[str, str] = {
            "VRC_PSC_MODEL_ROOT": paths.root.as_posix(),
            "HF_HOME": os.environ["HF_HOME"],
        }
        if self.model_exists("siglip2"):
            values["VRC_PSC_SIGLIP2_MODEL"] = paths.siglip2.as_posix()
            values["VRC_PSC_ENABLE_SIGLIP2"] = "1"
        if self.model_exists("insightface"):
            values["VRC_PSC_INSIGHTFACE_ROOT"] = paths.insightface_root.as_posix()
            values["VRC_PSC_INSIGHTFACE_MODEL"] = (
                "buffalo_s"
                if (paths.insightface_root / "models" / "buffalo_s").is_dir()
                else "buffalo_l"
            )
            values["VRC_PSC_ENABLE_INSIGHTFACE"] = "1"
        if self.model_exists("pickscore") and self.model_exists("pickscore_processor"):
            values["VRC_PSC_PICKSCORE_MODEL"] = paths.pickscore.as_posix()
            values["VRC_PSC_PICKSCORE_PROCESSOR"] = paths.pickscore_processor.as_posix()
            values["VRC_PSC_ENABLE_PICKSCORE"] = "1"
        if self.model_exists("hpsv2"):
            values["VRC_PSC_HPSV2_MODEL"] = paths.hpsv2_checkpoint.as_posix()
            values["HPS_ROOT"] = paths.hpsv2_checkpoint.parent.as_posix()
            values["VRC_PSC_HPSV2_VERSION"] = "v2.1"
            values["VRC_PSC_ENABLE_HPSV2"] = "1"
        if self.model_exists("hpsv3_nf4"):
            values["VRC_PSC_HPSV3_MODEL"] = paths.hpsv3_nf4.as_posix()
            values["VRC_PSC_HPS_PRIMARY"] = "hpsv3_nf4"
            values["VRC_PSC_HPS_FALLBACK"] = "hpsv2"
        if self.model_exists("sac"):
            values["VRC_PSC_SAC_POLICY"] = paths.sac_actor.as_posix()
            values["VRC_PSC_ENABLE_SAC"] = "1"
        for key, value in values.items():
            os.environ[key] = value
        return values

    def diagnostics(self) -> Dict[str, BackendDiagnostic]:
        paths = self.paths
        return {
            "siglip2": BackendDiagnostic(
                "siglip2",
                ("torch", "transformers"),
                self.model_exists("siglip2"),
                paths.siglip2.as_posix(),
            ),
            "insightface": BackendDiagnostic(
                "insightface",
                ("insightface", "onnxruntime"),
                self.model_exists("insightface"),
                paths.insightface_root.as_posix(),
            ),
            "pickscore": BackendDiagnostic(
                "pickscore",
                ("torch", "transformers"),
                self.model_exists("pickscore") and self.model_exists("pickscore_processor"),
                paths.pickscore.as_posix(),
            ),
            "hpsv2": BackendDiagnostic(
                "hpsv2",
                ("hpsv2",),
                self.model_exists("hpsv2"),
                paths.hpsv2_checkpoint.as_posix(),
            ),
            "hpsv3_nf4": BackendDiagnostic(
                "hpsv3_nf4",
                (),
                self.model_exists("hpsv3_nf4"),
                paths.hpsv3_nf4.as_posix(),
            ),
            "sac": BackendDiagnostic(
                "sac",
                ("torch",),
                self.model_exists("sac"),
                paths.sac_actor.as_posix(),
            ),
        }

    def blockers(self) -> List[str]:
        result: List[str] = []
        if not self.root.is_dir():
            return [f"missing_model_root:{self.root}"]
        for diagnostic in self.diagnostics().values():
            result.extend(f"{diagnostic.name}:{item}" for item in diagnostic.blockers)
            if not diagnostic.model_present:
                result.append(f"{diagnostic.name}:missing_model_files")
            if not diagnostic.installed:
                result.append(f"{diagnostic.name}:missing_package")
        return result


def main() -> None:
    registry = ModelRegistry()
    registry.apply_to_environment()
    payload = {
        "root": registry.paths.root.as_posix(),
        "models": {
            name: diagnostic.to_dict()
            for name, diagnostic in registry.diagnostics().items()
        },
        "blockers": registry.blockers(),
    }
    if "--pretty" in sys.argv:
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    else:
        print(json.dumps(payload, ensure_ascii=False))


if __name__ == "__main__":
    main()
