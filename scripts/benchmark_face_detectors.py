#!/usr/bin/env python3
"""Benchmark face detectors on local VRChat screenshots with optional labels."""

from __future__ import annotations

import argparse
import json
import os
import statistics
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Tuple

import numpy as np
from PIL import Image

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))
VENV_PYTHON = PROJECT_ROOT / ".venv-ai" / "Scripts" / "python.exe"
if VENV_PYTHON.is_file() and Path(sys.executable).resolve() != VENV_PYTHON.resolve():
    os.execv(str(VENV_PYTHON), [str(VENV_PYTHON), str(Path(__file__).resolve()), *sys.argv[1:]])

from ai_service.anime_faces import (
    DeepGHSAnimeFaceDetector,
    HystsAnimeFaceDetector,
    LbpAnimeFaceDetector,
)
from ai_service.features import InsightFaceAdapter
from ai_service.model_registry import ModelRegistry


def iou(a: List[float], b: List[float]) -> float:
    x1, y1 = max(a[0], b[0]), max(a[1], b[1])
    x2, y2 = min(a[2], b[2]), min(a[3], b[3])
    intersection = max(0.0, x2 - x1) * max(0.0, y2 - y1)
    area_a = max(0.0, a[2] - a[0]) * max(0.0, a[3] - a[1])
    area_b = max(0.0, b[2] - b[0]) * max(0.0, b[3] - b[1])
    return intersection / max(1e-9, area_a + area_b - intersection)


def evaluate_labels(
    predicted: List[List[float]],
    truth: List[List[float]],
) -> Tuple[int, int, int]:
    matched_truth: set[int] = set()
    tp = 0
    for box in predicted:
        candidates = [
            (iou(box, target), index)
            for index, target in enumerate(truth)
            if index not in matched_truth
        ]
        best_iou, best_index = max(candidates, default=(0.0, -1))
        if best_iou >= 0.5:
            tp += 1
            matched_truth.add(best_index)
    fp = len(predicted) - tp
    fn = len(truth) - tp
    return tp, fp, fn


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("images", type=Path)
    parser.add_argument("--labels", type=Path, default=None)
    parser.add_argument("--output", type=Path, default=Path("face-detector-benchmark.json"))
    parser.add_argument(
        "--detectors",
        default="insightface,hysts,deepghs,lbpcascade",
    )
    args = parser.parse_args()

    registry = ModelRegistry()
    registry.apply_to_environment()
    detector_map: Dict[str, Any] = {
        "insightface": InsightFaceAdapter(),
        "hysts": HystsAnimeFaceDetector(registry.root.parent, registry.root),
        "deepghs": DeepGHSAnimeFaceDetector(registry),
        "lbpcascade": LbpAnimeFaceDetector(registry),
    }
    selected = [name.strip() for name in args.detectors.split(",") if name.strip()]
    labels = json.loads(args.labels.read_text("utf-8")) if args.labels else {}
    images = sorted(
        path
        for path in args.images.iterdir()
        if path.is_file() and path.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}
    )
    results: Dict[str, Any] = {}
    for name in selected:
        detector = detector_map[name]
        latencies: List[float] = []
        total_tp = total_fp = total_fn = 0
        detections_total = 0
        errors = []
        for path in images:
            with Image.open(path) as image:
                rgb = np.array(image.convert("RGB"), dtype=np.uint8)
            started = time.perf_counter()
            try:
                if name == "insightface":
                    faces, error = detector.detect(rgb)
                    boxes = [face["bbox"] for face in faces]
                    if error:
                        errors.append(f"{path.name}: {error}")
                else:
                    faces = detector.detect(rgb)
                    boxes = [list(face.bbox) for face in faces]
                latencies.append((time.perf_counter() - started) * 1000.0)
                detections_total += len(boxes)
                truth = labels.get(path.name)
                if isinstance(truth, list):
                    tp, fp, fn = evaluate_labels(boxes, truth)
                    total_tp += tp
                    total_fp += fp
                    total_fn += fn
            except Exception as exc:
                errors.append(f"{path.name}: {type(exc).__name__}: {exc}")
        ordered = sorted(latencies)
        p95 = ordered[min(len(ordered) - 1, int(len(ordered) * 0.95))] if ordered else None
        recall = total_tp / max(1, total_tp + total_fn) if labels else None
        precision = total_tp / max(1, total_tp + total_fp) if labels else None
        f1 = (
            2 * precision * recall / max(1e-9, precision + recall)
            if precision is not None and recall is not None
            else None
        )
        results[name] = {
            "status": detector.status() if callable(detector.status) else detector.status,
            "images": len(images),
            "detections": detections_total,
            "latency_p50_ms": statistics.median(latencies) if latencies else None,
            "latency_p95_ms": p95,
            "recall": recall,
            "precision": precision,
            "f1": f1,
            "errors": errors[:20],
        }

    recommendation = None
    scored = [
        item
        for item in results.items()
        if item[1].get("recall") is not None and not item[1].get("errors")
    ]
    if scored:
        recommendation = max(
            scored,
            key=lambda item: (
                item[1]["recall"],
                item[1]["f1"] or 0.0,
                -(item[1]["latency_p95_ms"] or float("inf")),
            ),
        )[0]
    for detector in detector_map.values():
        close = getattr(detector, "close", None)
        if callable(close):
            try:
                close()
            except Exception:
                pass
    payload = {
        "images": len(images),
        "labels_provided": bool(labels),
        "recommended_detector": recommendation,
        "results": results,
    }
    args.output.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(payload, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
