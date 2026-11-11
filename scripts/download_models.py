#!/usr/bin/env python3
"""Download all VRC PSC AI model assets with progress and resumable transfers."""

from __future__ import annotations

import argparse
import fnmatch
import json
import os
import shutil
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence

try:
    from huggingface_hub import HfApi, hf_hub_download
except ImportError:
    print(
        "缺少 huggingface_hub。請先執行：\n"
        "  python -m pip install -r scripts/requirements-models.txt",
        file=sys.stderr,
    )
    raise SystemExit(2)

try:
    from tqdm import tqdm
except ImportError:
    tqdm = None  # type: ignore[assignment,misc]


PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_MODEL_ROOT = PROJECT_ROOT / "models"
STATE_FILENAME = "model_manifest.json"

COMMON_TRANSFORMER_PATTERNS = [
    "*.json",
    "*.model",
    "*.safetensors",
    "*.txt",
    "merges.txt",
    "vocab.*",
    "tokenizer*",
    "spiece.model",
]


@dataclass(frozen=True)
class ModelSpec:
    key: str
    group: str
    repo_id: str
    local_subdir: str
    description: str
    allow_patterns: Sequence[str]
    ignore_patterns: Sequence[str] = ()
    revision: Optional[str] = None
    cache_mode: bool = False
    env: Dict[str, str] = field(default_factory=dict)


MODEL_SPECS: tuple[ModelSpec, ...] = (
    ModelSpec(
        key="siglip2-base",
        group="siglip2",
        repo_id="google/siglip2-base-patch16-224",
        local_subdir="siglip2-base-patch16-224",
        description="SigLIP2 Base scene and composition features",
        allow_patterns=COMMON_TRANSFORMER_PATTERNS,
        ignore_patterns=("*.bin", "*.h5", "*.msgpack", "*.onnx", "*.gguf", "*.ot"),
        env={"VRC_PSC_SIGLIP2_MODEL": "{path}"},
    ),
    ModelSpec(
        key="insightface",
        group="insightface",
        repo_id="deepghs/insightface",
        local_subdir="insightface/models",
        description="InsightFace buffalo_s and buffalo_l ONNX model packs",
        allow_patterns=("buffalo_s/*", "buffalo_l/*"),
        env={
            "VRC_PSC_INSIGHTFACE_ROOT": "{root}/insightface",
            "VRC_PSC_INSIGHTFACE_MODEL": "buffalo_s",
        },
    ),
    ModelSpec(
        key="pickscore-v1",
        group="pickscore",
        repo_id="yuvalkirstain/PickScore_v1",
        local_subdir="pickscore-v1",
        description="PickScore v1 human preference model",
        allow_patterns=COMMON_TRANSFORMER_PATTERNS,
        ignore_patterns=("*.bin", "*.h5", "*.msgpack", "*.onnx", "*.gguf", "*.ot"),
        env={"VRC_PSC_PICKSCORE_MODEL": "{path}"},
    ),
    ModelSpec(
        key="pickscore-processor",
        group="pickscore",
        repo_id="laion/CLIP-ViT-H-14-laion2B-s32B-b79K",
        local_subdir="pickscore-clip-processor",
        description="CLIP-H processor/tokenizer config used by PickScore",
        allow_patterns=(
            "config.json",
            "preprocessor_config.json",
            "special_tokens_map.json",
            "tokenizer.json",
            "tokenizer_config.json",
            "merges.txt",
            "vocab.json",
        ),
        env={"VRC_PSC_PICKSCORE_PROCESSOR": "{path}"},
    ),
    ModelSpec(
        key="hpsv2-1",
        group="hpsv2",
        repo_id="xswu/HPSv2",
        local_subdir="hpsv2",
        description="HPS v2.1 compressed preference checkpoint",
        allow_patterns=("HPS_v2.1_compressed.pt",),
        env={"VRC_PSC_HPSV2_MODEL": "{path}/HPS_v2.1_compressed.pt"},
    ),
    ModelSpec(
        key="hpsv3-nf4",
        group="hpsv3",
        repo_id="stella221125/HPSv3-bnb-NF4",
        local_subdir="hpsv3-nf4",
        description="HPS v3 NF4 quantized human preference model",
        revision="a33cc257bf9c72e2d48cafd80318839ff40daceb",
        allow_patterns=(
            "*.json",
            "*.safetensors",
            "*.model",
            "*.txt",
            "tokenizer*",
        ),
        env={"VRC_PSC_HPSV3_MODEL": "{path}"},
    ),
    ModelSpec(
        key="anime-face-detection",
        group="anime_face",
        repo_id="deepghs/anime_face_detection",
        local_subdir="hf_home",
        description="DeepGHS anime face YOLOv8 detector cache",
        allow_patterns=("face_detect_v1.4_s/*",),
        revision="784dc4c0bb692351ddcdbe6131a050b17d3025d5",
        cache_mode=True,
    ),
)


def human_bytes(size: float) -> str:
    value = float(max(0.0, size))
    for unit in ("B", "KiB", "MiB", "GiB", "TiB"):
        if value < 1024.0 or unit == "TiB":
            return f"{value:.1f} {unit}"
        value /= 1024.0
    return f"{value:.1f} TiB"


def load_state(path: Path) -> Dict[str, Any]:
    if not path.exists():
        return {"schema": "vrc_psc.model_manifest.v1", "models": {}}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(payload, dict) and isinstance(payload.get("models"), dict):
            return payload
    except Exception:
        pass
    return {"schema": "vrc_psc.model_manifest.v1", "models": {}}


def save_state(path: Path, state: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = path.with_suffix(path.suffix + ".tmp")
    temp_path.write_text(
        json.dumps(state, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    temp_path.replace(path)


def matches_patterns(
    filename: str,
    allow_patterns: Sequence[str],
    ignore_patterns: Sequence[str],
) -> bool:
    if ignore_patterns and any(fnmatch.fnmatch(filename, p) for p in ignore_patterns):
        return False
    return any(fnmatch.fnmatch(filename, p) for p in allow_patterns)


def select_specs(only: str = "", exclude: str = "") -> List[ModelSpec]:
    only_groups = {part.strip() for part in only.split(",") if part.strip()}
    exclude_groups = {part.strip() for part in exclude.split(",") if part.strip()}
    selected = [
        spec
        for spec in MODEL_SPECS
        if (not only_groups or spec.group in only_groups or spec.key in only_groups)
        and spec.group not in exclude_groups
        and spec.key not in exclude_groups
    ]
    unknown = (only_groups - {s.group for s in MODEL_SPECS} - {s.key for s in MODEL_SPECS})
    if unknown:
        raise ValueError(f"unknown model group/key: {', '.join(sorted(unknown))}")
    return selected


def file_records(
    siblings: Iterable[Any],
    allow_patterns: Sequence[str],
    ignore_patterns: Sequence[str],
) -> List[Dict[str, Any]]:
    records: List[Dict[str, Any]] = []
    for sibling in siblings:
        filename = str(getattr(sibling, "rfilename", "") or "")
        if not filename or not matches_patterns(filename, allow_patterns, ignore_patterns):
            continue
        records.append(
            {
                "filename": filename,
                "size": int(getattr(sibling, "size", 0) or 0),
            }
        )
    records.sort(key=lambda item: item["filename"])
    return records


def build_env_values(
    model_root: Path,
    downloaded: Dict[str, ModelSpec],
    sac_policy: Optional[Path],
) -> Dict[str, str]:
    values: Dict[str, str] = {}
    for spec in downloaded.values():
        path = model_root / spec.local_subdir
        for key, template in spec.env.items():
            values[key] = template.format(
                path=path.as_posix(),
                root=model_root.as_posix(),
            )
    keys = set(downloaded)
    if "siglip2-base" in keys:
        values["VRC_PSC_ENABLE_SIGLIP2"] = "1"
    if "insightface" in keys:
        values["VRC_PSC_ENABLE_INSIGHTFACE"] = "1"
    if "pickscore-v1" in keys:
        values["VRC_PSC_ENABLE_PICKSCORE"] = "1"
    if "hpsv2-1" in keys:
        values["VRC_PSC_ENABLE_HPSV2"] = "1"
        values["HPS_ROOT"] = (model_root / "hpsv2").as_posix()
        values["VRC_PSC_HPSV2_VERSION"] = "v2.1"
    if "hpsv3-nf4" in keys:
        values["VRC_PSC_HPS_PRIMARY"] = "hpsv3_nf4"
        values["VRC_PSC_HPS_FALLBACK"] = "hpsv2"
    if sac_policy is not None:
        values["VRC_PSC_ENABLE_SAC"] = "1"
        values["VRC_PSC_SAC_POLICY"] = sac_policy.resolve().as_posix()
    return values


def write_env_files(model_root: Path, values: Dict[str, str]) -> None:
    env_text = "\n".join(f"{key}={value}" for key, value in sorted(values.items())) + "\n"
    (model_root / "model_paths.env").write_text(env_text, encoding="utf-8")
    ps_lines = ["# Generated by scripts/download_models.py"]
    for key, value in sorted(values.items()):
        escaped = value.replace("'", "''")
        ps_lines.append(f"$env:{key} = '{escaped}'")
    (model_root / "activate_models.ps1").write_text(
        "\n".join(ps_lines) + "\n",
        encoding="utf-8",
    )


def copy_sac_policy(model_root: Path, source: Path) -> Path:
    if not source.exists() or not source.is_file():
        raise FileNotFoundError(f"SAC policy not found: {source}")
    target = model_root / "sac" / "actor.pt"
    target.parent.mkdir(parents=True, exist_ok=True)
    if source.resolve() != target.resolve():
        shutil.copy2(source, target)
    return target


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Download all local VRC PSC AI models through the Hugging Face Hub API."
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=DEFAULT_MODEL_ROOT,
        help=f"Model destination root (default: {DEFAULT_MODEL_ROOT})",
    )
    parser.add_argument(
        "--only",
        default="",
        help="Comma-separated model groups or keys to download",
    )
    parser.add_argument(
        "--exclude",
        default="",
        help="Comma-separated model groups or keys to skip",
    )
    parser.add_argument(
        "--token",
        default=None,
        help="Hugging Face token; defaults to HF_TOKEN/HUGGING_FACE_HUB_TOKEN",
    )
    parser.add_argument(
        "--refresh",
        action="store_true",
        help="Resolve the current repository revision instead of the pinned manifest revision",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Resolve metadata, show size/path, and do not download files",
    )
    parser.add_argument(
        "--sac-policy",
        type=Path,
        default=None,
        help="Optional local TorchScript SAC actor to include in models/sac/actor.pt",
    )
    parser.add_argument(
        "--skip-disk-check",
        action="store_true",
        help="Continue even when free disk space appears insufficient",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    model_root = args.root.expanduser().resolve()
    model_root.mkdir(parents=True, exist_ok=True)
    state_path = model_root / STATE_FILENAME
    state = load_state(state_path)
    for model_spec in MODEL_SPECS:
        model_entry = state.get("models", {}).get(model_spec.key)
        if isinstance(model_entry, dict):
            model_entry["local_subdir"] = model_spec.local_subdir
            model_entry["relative_path"] = model_spec.local_subdir

    try:
        specs = select_specs(args.only, args.exclude)
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    if not specs:
        print("No model groups selected.", file=sys.stderr)
        return 2

    token = (
        args.token
        or os.environ.get("HF_TOKEN")
        or os.environ.get("HUGGING_FACE_HUB_TOKEN")
        or None
    )
    api = HfApi(token=token)
    resolved: Dict[str, Dict[str, Any]] = {}
    total_bytes = 0
    total_files = 0

    print(f"Model root: {model_root}")
    print("Resolving Hugging Face metadata...")
    for spec in specs:
        previous = state.get("models", {}).get(spec.key, {})
        pinned_revision = spec.revision or (None if args.refresh else previous.get("revision"))
        try:
            info = api.model_info(
                spec.repo_id,
                revision=pinned_revision,
                files_metadata=True,
                token=token,
            )
        except Exception as exc:
            print(f"[ERROR] {spec.repo_id}: {type(exc).__name__}: {exc}", file=sys.stderr)
            return 1
        files = file_records(info.siblings or [], spec.allow_patterns, spec.ignore_patterns)
        if not files:
            print(f"[ERROR] No matching files in {spec.repo_id}", file=sys.stderr)
            return 1
        size = sum(item["size"] for item in files)
        total_bytes += size
        total_files += len(files)
        resolved[spec.key] = {
            "repo_id": spec.repo_id,
            "description": spec.description,
            "group": spec.group,
            "revision": info.sha,
            "requested_revision": pinned_revision or "main",
            "path": str(model_root / spec.local_subdir),
            "local_subdir": spec.local_subdir,
            "relative_path": spec.local_subdir,
            "cache_mode": spec.cache_mode,
            "files": files,
            "total_bytes": size,
        }
        print(
            f"  {spec.key:24s} {len(files):3d} files  {human_bytes(size):>10s}  "
            f"{spec.repo_id}@{info.sha[:12]}"
        )

    print(f"Total: {total_files} selected files, {human_bytes(total_bytes)}")
    if args.dry_run:
        print("Dry run enabled; no files were downloaded.")
        return 0

    free_bytes = shutil.disk_usage(model_root).free
    existing_bytes = 0
    for key, entry in resolved.items():
        destination = Path(entry["path"])
        for record in entry["files"]:
            local_path = destination / Path(record["filename"])
            if local_path.exists():
                existing_bytes += min(local_path.stat().st_size, int(record["size"]))
    needed_bytes = max(0, total_bytes - existing_bytes)
    if free_bytes < needed_bytes and not args.skip_disk_check:
        print(
            f"Insufficient free disk space: need about {human_bytes(needed_bytes)}, "
            f"available {human_bytes(free_bytes)}. Use --skip-disk-check to override.",
            file=sys.stderr,
        )
        return 1

    state.setdefault("models", {})
    download_order = list(resolved.items())
    overall = None
    if tqdm is not None:
        overall = tqdm(
            total=total_bytes,
            unit="B",
            unit_scale=True,
            unit_divisor=1024,
            desc="all models",
            position=0,
        )

    started_at = time.time()
    try:
        for spec_index, (key, entry) in enumerate(download_order, start=1):
            spec = next(item for item in specs if item.key == key)
            destination = Path(entry["path"])
            destination.mkdir(parents=True, exist_ok=True)
            spec_state = state["models"].setdefault(key, {})
            previous_revision = spec_state.get("revision")
            spec_state.update(
                {
                    "repo_id": entry["repo_id"],
                    "revision": entry["revision"],
                    "path": entry["path"],
                    "local_subdir": entry["local_subdir"],
                    "relative_path": entry["relative_path"],
                    "cache_mode": entry["cache_mode"],
                    "total_bytes": entry["total_bytes"],
                    "file_count": len(entry["files"]),
                    "status": "in_progress",
                }
            )
            save_state(state_path, state)
            print(
                f"\n[{spec_index}/{len(download_order)}] {key}: "
                f"{spec.description}"
            )
            file_bar = (
                tqdm(
                    total=len(entry["files"]),
                    unit="file",
                    desc=key,
                    position=1,
                    leave=False,
                )
                if tqdm is not None
                else None
            )
            completed_bytes = 0
            try:
                for record in entry["files"]:
                    filename = record["filename"]
                    expected_size = int(record["size"])
                    local_path = destination / Path(filename)
                    current_size = local_path.stat().st_size if local_path.exists() else 0
                    if file_bar is not None:
                        file_bar.set_postfix_str(filename[-48:], refresh=False)
                    if (
                        not spec.cache_mode
                        and
                        current_size == expected_size
                        and expected_size > 0
                        and previous_revision == entry["revision"]
                    ):
                        completed_bytes += expected_size
                        if overall is not None:
                            overall.update(expected_size)
                        if file_bar is not None:
                            file_bar.update(1)
                        continue
                    try:
                        download_kwargs = {
                            "repo_id": entry["repo_id"],
                            "filename": filename,
                            "repo_type": "model",
                            "revision": entry["revision"],
                            "token": token,
                        }
                        if spec.cache_mode:
                            download_kwargs["cache_dir"] = str(destination)
                        else:
                            download_kwargs["local_dir"] = str(destination)
                        downloaded_path = Path(hf_hub_download(**download_kwargs))
                    except Exception as exc:
                        raise RuntimeError(
                            f"{entry['repo_id']}::{filename}: {type(exc).__name__}: {exc}"
                        ) from exc
                    actual_size = downloaded_path.stat().st_size if downloaded_path.exists() else 0
                    if expected_size > 0 and actual_size != expected_size:
                        raise RuntimeError(
                            f"size mismatch for {filename}: expected {expected_size}, "
                            f"got {actual_size}"
                        )
                    completed_bytes += expected_size
                    if overall is not None:
                        overall.update(expected_size)
                    if file_bar is not None:
                        file_bar.update(1)
            finally:
                if file_bar is not None:
                    file_bar.close()
            spec_state["status"] = "complete"
            spec_state["completed_at"] = time.time()
            spec_state["completed_bytes"] = completed_bytes
            save_state(state_path, state)
    except KeyboardInterrupt:
        print("\nInterrupted. Re-run the same command to resume partial files.", file=sys.stderr)
        return 130
    except Exception as exc:
        print(f"\n[FAILED] {exc}", file=sys.stderr)
        print("Re-run the same command to resume from completed/partial files.", file=sys.stderr)
        return 1
    finally:
        if overall is not None:
            overall.close()

    sac_target: Optional[Path] = None
    if args.sac_policy is not None:
        try:
            sac_target = copy_sac_policy(model_root, args.sac_policy)
            print(f"SAC actor copied to {sac_target}")
        except Exception as exc:
            print(f"[WARN] SAC policy not copied: {exc}", file=sys.stderr)

    completed_specs = {
        spec.key: spec
        for spec in MODEL_SPECS
        if state.get("models", {}).get(spec.key, {}).get("status") == "complete"
    }
    env_values = build_env_values(model_root, completed_specs, sac_target)
    write_env_files(model_root, env_values)
    state["updated_at"] = time.time()
    state["duration_sec"] = round(time.time() - started_at, 3)
    state["environment"] = env_values
    state["sac_note"] = (
        "No official pretrained SAC actor is available from Hugging Face. "
        "Provide a local TorchScript actor with --sac-policy."
    )
    save_state(state_path, state)

    print(f"\nCompleted in {time.time() - started_at:.1f}s")
    print(f"Manifest: {state_path}")
    print(f"Environment: {model_root / 'model_paths.env'}")
    print(f"PowerShell activation: {model_root / 'activate_models.ps1'}")
    print("SAC: no pretrained actor was downloaded; use --sac-policy <TorchScript.pt>.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
