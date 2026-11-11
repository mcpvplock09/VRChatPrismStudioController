"""Anime/VRChat face detector adapters and selection policy."""

from __future__ import annotations

import json
import os
import queue
import subprocess
import sys
import tempfile
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional

import numpy as np

from .model_registry import ModelRegistry, _module_available
from .protocol import clamp


@dataclass(frozen=True)
class FaceObservation:
    detector: str
    bbox: tuple[float, float, float, float]
    confidence: float
    keypoints: Optional[list[list[float]]] = None
    head_pose: Optional[tuple[float, float, float]] = None
    eye_contact_score: Optional[float] = None
    auto_safe: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "detector": self.detector,
            "bbox": list(self.bbox),
            "confidence": self.confidence,
            "keypoints": self.keypoints,
            "head_pose": None if self.head_pose is None else list(self.head_pose),
            "eye_contact_score": self.eye_contact_score,
            "auto_safe": self.auto_safe,
        }


def _bbox_auto_safe(bbox: tuple[float, float, float, float], confidence: float) -> bool:
    x1, y1, x2, y2 = bbox
    area = max(0.0, x2 - x1) * max(0.0, y2 - y1)
    margin_ok = x1 >= 0.01 and y1 >= 0.01 and x2 <= 0.99 and y2 <= 0.99
    return confidence >= 0.50 and area >= 0.02 and margin_ok


class DeepGHSAnimeFaceDetector:
    name = "deepghs_anime_face"

    def __init__(self, registry: ModelRegistry) -> None:
        self.registry = registry
        self.model_root = registry.paths.root / "anime_face_detection"
        self.hf_home = registry.paths.root / "hf_home"
        self.level = os.environ.get("VRC_PSC_ANIME_FACE_LEVEL", "s")
        self.version = os.environ.get("VRC_PSC_ANIME_FACE_VERSION", "v1.4")
        self._error = ""
        self._attempted = False

    def status(self) -> Dict[str, Any]:
        model_present = self._cache_present()
        return {
            "name": self.name,
            "installed": _module_available("imgutils"),
            "model_present": model_present,
            "ready": _module_available("imgutils") and not self._error,
            "error": self._error,
        }

    def _cache_present(self) -> bool:
        cache_root = self.hf_home / "hub" / "models--deepghs--anime_face_detection"
        try:
            return cache_root.is_dir() and any(cache_root.iterdir())
        except OSError:
            return False

    def detect(self, frame_rgb: np.ndarray) -> List[FaceObservation]:
        self._attempted = True
        try:
            self.model_root.mkdir(parents=True, exist_ok=True)
            os.environ["HF_HOME"] = os.environ.get(
                "VRC_PSC_HF_HOME",
                str(self.hf_home),
            )
            offline_requested = os.environ.get(
                "VRC_PSC_ANIME_FACE_OFFLINE", "0"
            ).strip().lower() in {
                "1",
                "true",
                "yes",
                "on",
            }
            if offline_requested or self._cache_present():
                os.environ["HF_HUB_OFFLINE"] = "1"
            from PIL import Image
            from imgutils.detect import detect_faces

            detections = detect_faces(
                Image.fromarray(np.asarray(frame_rgb, dtype=np.uint8)),
                level=self.level,
                version=self.version,
                conf_threshold=0.25,
            )
            height, width = frame_rgb.shape[:2]
            faces: List[FaceObservation] = []
            for (x0, y0, x1, y1), _label, score in detections:
                bbox = (
                    clamp(float(x0) / width, 0.0, 1.0),
                    clamp(float(y0) / height, 0.0, 1.0),
                    clamp(float(x1) / width, 0.0, 1.0),
                    clamp(float(y1) / height, 0.0, 1.0),
                )
                confidence = clamp(float(score), 0.0, 1.0)
                faces.append(
                    FaceObservation(
                        self.name,
                        bbox,
                        confidence,
                        auto_safe=_bbox_auto_safe(bbox, confidence),
                    )
                )
            self._error = ""
            return faces
        except Exception as exc:
            self._error = f"{type(exc).__name__}: {exc}"
            return []


class HystsAnimeFaceDetector:
    name = "hysts_anime_face"

    def __init__(self, project_root: Path, model_root: Optional[Path] = None) -> None:
        self.project_root = project_root
        self.model_root = model_root or (project_root / "models")
        self.python = Path(
            os.environ.get(
                "VRC_PSC_ANIME_PYTHON",
                project_root / ".venv-anime" / "Scripts" / "python.exe",
            )
        )
        self.worker = project_root / "ai_service" / "hysts_worker.py"
        self._process: Optional[subprocess.Popen[str]] = None
        self._lines: Optional[queue.Queue[str]] = None
        self._error = ""

    def status(self) -> Dict[str, Any]:
        model_root = self.model_root / "hf_home" / "hub"
        model_present = (
            (model_root / "models--hysts--anime-face-detector-yolov3").is_dir()
            and (model_root / "models--hysts--anime-face-detector-hrnetv2").is_dir()
        )
        return {
            "name": self.name,
            "installed": self.python.is_file(),
            "model_present": model_present,
            "ready": self.python.is_file() and model_present and not self._error,
            "error": self._error,
        }

    def _start(self) -> bool:
        if self._process is not None and self._process.poll() is None:
            return True
        if not self.python.is_file():
            self._error = f"hysts runtime missing: {self.python}"
            return False
        try:
            flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform == "win32" else 0
            self._process = subprocess.Popen(
                [str(self.python), str(self.worker)],
                cwd=str(self.project_root),
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
                encoding="utf-8",
                bufsize=1,
                creationflags=flags,
            )
            self._lines = queue.Queue()
            def _reader() -> None:
                assert self._process is not None and self._process.stdout is not None
                for line in self._process.stdout:
                    if self._lines is not None:
                        self._lines.put(line)

            threading.Thread(target=_reader, daemon=True).start()
            first = json.loads(self._lines.get(timeout=60))
            if not first.get("ok"):
                raise RuntimeError(first.get("error") or "hysts worker initialization failed")
            return True
        except Exception as exc:
            self._error = f"{type(exc).__name__}: {exc}"
            self.close()
            return False

    def detect(self, frame_rgb: np.ndarray) -> List[FaceObservation]:
        if not self._start():
            return []
        assert self._process is not None and self._process.stdin is not None and self._lines is not None
        temp_path: Optional[Path] = None
        try:
            from PIL import Image

            with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as handle:
                temp_path = Path(handle.name)
            Image.fromarray(np.asarray(frame_rgb, dtype=np.uint8)).save(temp_path, format="PNG")
            self._process.stdin.write(json.dumps({"command": "detect", "image": str(temp_path)}) + "\n")
            self._process.stdin.flush()
            response = json.loads(self._lines.get(timeout=60))
            if not response.get("ok"):
                raise RuntimeError(response.get("error") or "hysts detection failed")
            faces = []
            for item in response.get("faces") or []:
                bbox = tuple(float(v) for v in item["bbox"])
                confidence = clamp(float(item.get("confidence") or 0.0), 0.0, 1.0)
                faces.append(
                    FaceObservation(
                        self.name,
                        bbox,
                        confidence,
                        keypoints=item.get("keypoints"),
                        auto_safe=_bbox_auto_safe(bbox, confidence),
                    )
                )
            self._error = ""
            return faces
        except Exception as exc:
            self._error = f"{type(exc).__name__}: {exc}"
            self.close()
            return []
        finally:
            if temp_path is not None:
                try:
                    temp_path.unlink(missing_ok=True)
                except OSError:
                    pass

    def close(self) -> None:
        process = self._process
        self._process = None
        if process is not None and process.poll() is None:
            try:
                if process.stdin is not None:
                    process.stdin.write('{"command":"exit"}\n')
                    process.stdin.flush()
                process.wait(timeout=3)
            except Exception:
                try:
                    process.kill()
                except Exception:
                    pass


class LbpAnimeFaceDetector:
    name = "lbpcascade_animeface"

    def __init__(self, registry: ModelRegistry) -> None:
        self.model_path = registry.paths.root / "lbpcascade_animeface" / "lbpcascade_animeface.xml"
        self._classifier: Any = None
        self._error = ""

    def status(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "installed": _module_available("cv2"),
            "model_present": self.model_path.is_file(),
            "ready": self.model_path.is_file() and _module_available("cv2") and not self._error,
            "error": self._error,
        }

    def detect(self, frame_rgb: np.ndarray) -> List[FaceObservation]:
        if not self.model_path.is_file():
            return []
        try:
            import cv2

            if self._classifier is None:
                self._classifier = cv2.CascadeClassifier(str(self.model_path))
            gray = cv2.cvtColor(np.asarray(frame_rgb, dtype=np.uint8), cv2.COLOR_RGB2GRAY)
            boxes = self._classifier.detectMultiScale(gray, 1.1, 5, minSize=(36, 36))
            height, width = gray.shape[:2]
            faces = []
            for x, y, w, h in boxes:
                bbox = (
                    clamp(float(x) / width, 0.0, 1.0),
                    clamp(float(y) / height, 0.0, 1.0),
                    clamp(float(x + w) / width, 0.0, 1.0),
                    clamp(float(y + h) / height, 0.0, 1.0),
                )
                faces.append(
                    FaceObservation(
                        self.name,
                        bbox,
                        0.55,
                        auto_safe=_bbox_auto_safe(bbox, 0.55),
                    )
                )
            self._error = ""
            return faces
        except Exception as exc:
            self._error = f"{type(exc).__name__}: {exc}"
            return []


class AnimeFaceDetectorRegistry:
    def __init__(self, model_registry: ModelRegistry) -> None:
        project_root = model_registry.root.parent
        self.backend = os.environ.get("VRC_PSC_ANIME_FACE_BACKEND", "auto").lower()
        self.hysts = HystsAnimeFaceDetector(project_root, model_registry.root)
        self.deepghs = DeepGHSAnimeFaceDetector(model_registry)
        self.lbp = LbpAnimeFaceDetector(model_registry)

    def status(self) -> Dict[str, Dict[str, Any]]:
        return {
            item.name: item.status()
            for item in (self.hysts, self.deepghs, self.lbp)
        }

    def _ordered(self) -> List[Any]:
        if self.backend == "none":
            return []
        preferred = {
            "hysts": [self.hysts, self.deepghs, self.lbp],
            "deepghs": [self.deepghs, self.hysts, self.lbp],
            "lbpcascade": [self.lbp, self.deepghs, self.hysts],
        }
        return preferred.get(self.backend, [self.hysts, self.deepghs, self.lbp])

    def detect(self, frame_rgb: np.ndarray) -> List[FaceObservation]:
        for detector in self._ordered():
            faces = detector.detect(frame_rgb)
            if faces:
                return faces
        return []

    def close(self) -> None:
        self.hysts.close()
