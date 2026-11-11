"""Optional model adapters and the deterministic phase-one camera planner."""

from __future__ import annotations

import importlib.util
import math
import os
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

from .anime_faces import AnimeFaceDetectorRegistry
from .model_registry import ModelRegistry
from .onnx_runtime import resolve_onnx_providers
from .preferences import PreferenceEvaluator
from .protocol import CameraAction, CameraSnapshot, clamp, finite_float


def _env_flag(name: str, default: bool = False) -> bool:
    raw = os.environ.get(name, "")
    if not raw:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _module_available(name: str) -> bool:
    try:
        return importlib.util.find_spec(name) is not None
    except Exception:
        return False


def _downscale_rgb(
    frame_rgb: np.ndarray,
    max_width: int = 960,
    max_height: int = 720,
) -> np.ndarray:
    rgb = np.asarray(frame_rgb, dtype=np.uint8)
    if rgb.ndim != 3 or rgb.shape[2] < 3:
        raise ValueError("frame must be HxWx3 RGB")
    rgb = np.ascontiguousarray(rgb[:, :, :3])
    height, width = rgb.shape[:2]
    if width <= max_width and height <= max_height:
        return rgb
    scale = min(max_width / float(width), max_height / float(height))
    target = (
        max(1, int(round(width * scale))),
        max(1, int(round(height * scale))),
    )
    try:
        import cv2

        return cv2.resize(rgb, target, interpolation=cv2.INTER_AREA)
    except Exception:
        from PIL import Image

        return np.array(Image.fromarray(rgb).resize(target), dtype=np.uint8, copy=True)


class InsightFaceAdapter:
    """Lazy InsightFace detector. Automatic model download is opt-in only."""

    name = "insightface"

    def __init__(self) -> None:
        self._app: Any = None
        self._attempted = False
        self._error = ""
        self.provider_info: Dict[str, Any] = {}
        self.enabled = _env_flag("VRC_PSC_ENABLE_INSIGHTFACE", False)
        self.model_name = os.environ.get("VRC_PSC_INSIGHTFACE_MODEL", "buffalo_s")
        self.model_root = os.environ.get("VRC_PSC_INSIGHTFACE_ROOT", "")

    @property
    def status(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "enabled": self.enabled,
            "installed": _module_available("insightface"),
            "ready": self._app is not None,
            "error": self._error,
            "model": self.model_name,
            "provider": self.provider_info,
        }

    def _ensure_ready(self) -> bool:
        if not self.enabled:
            return False
        if self._attempted:
            return self._app is not None
        self._attempted = True
        try:
            from insightface.app import FaceAnalysis
            import onnxruntime

            root = self.model_root or str(Path.home() / ".insightface")
            self.provider_info = resolve_onnx_providers()
            providers = list(self.provider_info["providers"])
            app = FaceAnalysis(
                name=self.model_name,
                root=root,
                allowed_modules=["detection", "landmark_2d_106", "landmark_3d_68"],
                providers=providers,
            )
            app.prepare(
                ctx_id=0 if "CUDAExecutionProvider" in providers else -1,
                det_size=(640, 640),
            )
            self._app = app
        except Exception as exc:
            self._error = f"{type(exc).__name__}: {exc}"
        return self._app is not None

    def detect(self, frame_rgb: np.ndarray) -> Tuple[List[Dict[str, Any]], Optional[str]]:
        if not self._ensure_ready():
            return [], self._error or "InsightFace disabled or unavailable"
        try:
            faces = list(self._app.get(frame_rgb[:, :, ::-1]))
        except Exception as exc:
            return [], f"{type(exc).__name__}: {exc}"
        height, width = frame_rgb.shape[:2]
        results: List[Dict[str, Any]] = []
        for face in faces:
            bbox_raw = np.asarray(getattr(face, "bbox", []), dtype=np.float32).reshape(-1)
            if bbox_raw.size < 4:
                continue
            x1, y1, x2, y2 = (float(v) for v in bbox_raw[:4])
            pose = np.asarray(getattr(face, "pose", []), dtype=np.float32).reshape(-1)
            yaw = finite_float(pose[1]) if pose.size >= 2 else 0.0
            pitch = finite_float(pose[0]) if pose.size >= 1 else 0.0
            roll = finite_float(pose[2]) if pose.size >= 3 else 0.0
            confidence = clamp(
                finite_float(getattr(face, "det_score", 0.0), 0.0),
                0.0,
                1.0,
            )
            eye_contact = clamp(
                1.0 - (abs(yaw) / 45.0 + abs(pitch) / 35.0) / 2.0,
                0.0,
                1.0,
            ) * confidence
            bbox = [
                clamp(x1 / max(1.0, width), 0.0, 1.0),
                clamp(y1 / max(1.0, height), 0.0, 1.0),
                clamp(x2 / max(1.0, width), 0.0, 1.0),
                clamp(y2 / max(1.0, height), 0.0, 1.0),
            ]
            area = max(0.0, bbox[2] - bbox[0]) * max(0.0, bbox[3] - bbox[1])
            results.append(
                {
                    "bbox": bbox,
                    "confidence": confidence,
                    "pitch_deg": pitch,
                    "yaw_deg": yaw,
                    "roll_deg": roll,
                    "eye_contact_score": eye_contact,
                    "source": "insightface",
                    "auto_safe": bool(
                        confidence >= 0.50
                        and area >= 0.02
                        and all(value > 0.01 and value < 0.99 for value in bbox)
                    ),
                }
            )
        results.sort(key=lambda item: item["confidence"], reverse=True)
        return results, ""


class OpenCVFaceAdapter:
    """Dependency-light fallback used when InsightFace is unavailable."""

    name = "opencv_haar"

    def __init__(self) -> None:
        self._detector: Any = None
        self._attempted = False
        self._error = ""

    @property
    def status(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "enabled": _module_available("cv2"),
            "installed": _module_available("cv2"),
            "ready": self._detector is not None,
            "error": self._error,
            "model": "haarcascade_frontalface_default.xml",
        }

    def _ensure_ready(self) -> bool:
        if self._attempted:
            return self._detector is not None
        self._attempted = True
        try:
            import cv2

            cascade_path = Path(cv2.data.haarcascades) / "haarcascade_frontalface_default.xml"
            detector = cv2.CascadeClassifier(str(cascade_path))
            if detector.empty():
                raise RuntimeError(f"cannot load cascade: {cascade_path}")
            self._detector = detector
        except Exception as exc:
            self._error = f"{type(exc).__name__}: {exc}"
        return self._detector is not None

    def detect(self, frame_rgb: np.ndarray) -> Tuple[List[Dict[str, Any]], Optional[str]]:
        if not self._ensure_ready():
            return [], self._error or "OpenCV face detector unavailable"
        import cv2

        gray = cv2.cvtColor(frame_rgb, cv2.COLOR_RGB2GRAY)
        boxes = self._detector.detectMultiScale(
            gray,
            scaleFactor=1.12,
            minNeighbors=5,
            minSize=(36, 36),
        )
        height, width = frame_rgb.shape[:2]
        results: List[Dict[str, Any]] = []
        for x, y, w, h in boxes:
            results.append(
                {
                    "bbox": [
                        clamp(float(x) / width, 0.0, 1.0),
                        clamp(float(y) / height, 0.0, 1.0),
                        clamp(float(x + w) / width, 0.0, 1.0),
                        clamp(float(y + h) / height, 0.0, 1.0),
                    ],
                    "confidence": 0.65,
                    "pitch_deg": 0.0,
                    "yaw_deg": 0.0,
                    "roll_deg": 0.0,
                    "eye_contact_score": 0.5,
                    "source": self.name,
                }
            )
        results.sort(key=lambda item: item["confidence"], reverse=True)
        return results, ""


class SigLIP2Adapter:
    """Optional local-only SigLIP2 image embedding adapter."""

    name = "siglip2"

    def __init__(self) -> None:
        self.model_path = os.environ.get("VRC_PSC_SIGLIP2_MODEL", "").strip()
        self.enabled = _env_flag("VRC_PSC_ENABLE_SIGLIP2", bool(self.model_path))
        self._model: Any = None
        self._processor: Any = None
        self._torch: Any = None
        self._attempted = False
        self._error = ""
        self._lock = threading.Lock()

    @property
    def status(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "enabled": self.enabled,
            "installed": _module_available("transformers") and _module_available("torch"),
            "ready": self._model is not None,
            "error": self._error,
            "model": self.model_path,
        }

    def _ensure_ready(self) -> bool:
        if not self.enabled:
            return False
        if self._attempted:
            return self._model is not None
        self._attempted = True
        if not self.model_path:
            self._error = "VRC_PSC_SIGLIP2_MODEL is not configured"
            return False
        try:
            import torch
            from transformers import AutoModel, AutoProcessor

            model = AutoModel.from_pretrained(self.model_path, local_files_only=True)
            processor = AutoProcessor.from_pretrained(self.model_path, local_files_only=True)
            model.eval()
            if torch.cuda.is_available():
                model = model.to("cuda")
            self._torch = torch
            self._model = model
            self._processor = processor
        except Exception as exc:
            self._error = f"{type(exc).__name__}: {exc}"
        return self._model is not None

    def embed(self, frame_rgb: np.ndarray) -> Optional[List[float]]:
        if not self._ensure_ready():
            return None
        try:
            from PIL import Image

            image = Image.fromarray(np.asarray(frame_rgb, dtype=np.uint8))
            inputs = self._processor(images=image, return_tensors="pt")
            if self._torch.cuda.is_available():
                inputs = {key: value.to("cuda") for key, value in inputs.items()}
            with self._torch.inference_mode():
                output = self._model.get_image_features(**inputs)
                vector = output[0].detach().float().cpu().numpy()
            norm = float(np.linalg.norm(vector))
            if norm > 1e-8:
                vector = vector / norm
            return [round(float(v), 6) for v in vector[:512]]
        except Exception as exc:
            self._error = f"{type(exc).__name__}: {exc}"
            return None


class PickScoreAdapter:
    """Optional local PickScore text-image preference adapter."""

    name = "pickscore"

    def __init__(self) -> None:
        self.model_path = os.environ.get("VRC_PSC_PICKSCORE_MODEL", "").strip()
        self.processor_path = os.environ.get(
            "VRC_PSC_PICKSCORE_PROCESSOR",
            self.model_path,
        ).strip()
        self.enabled = _env_flag("VRC_PSC_ENABLE_PICKSCORE", bool(self.model_path))
        self._model: Any = None
        self._processor: Any = None
        self._torch: Any = None
        self._attempted = False
        self._error = ""

    @property
    def status(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "enabled": self.enabled,
            "installed": _module_available("transformers") and _module_available("torch"),
            "ready": self._model is not None,
            "error": self._error,
            "model": self.model_path,
        }

    def _ensure_ready(self) -> bool:
        if not self.enabled:
            return False
        if self._attempted:
            return self._model is not None
        self._attempted = True
        if not self.model_path:
            self._error = "VRC_PSC_PICKSCORE_MODEL is not configured"
            return False
        try:
            import torch
            from transformers import AutoModel, AutoProcessor

            model = AutoModel.from_pretrained(self.model_path, local_files_only=True)
            processor = AutoProcessor.from_pretrained(
                self.processor_path or self.model_path,
                local_files_only=True,
            )
            model.eval()
            if torch.cuda.is_available():
                model = model.to("cuda")
            self._torch = torch
            self._model = model
            self._processor = processor
        except Exception as exc:
            self._error = f"{type(exc).__name__}: {exc}"
        return self._model is not None

    def score(self, frame_rgb: np.ndarray, prompt: str) -> Optional[float]:
        if not self._ensure_ready():
            return None
        try:
            from PIL import Image

            image = Image.fromarray(np.asarray(frame_rgb, dtype=np.uint8))
            image_inputs = self._processor(images=image, return_tensors="pt")
            text_inputs = self._processor(
                text=[prompt],
                padding=True,
                truncation=True,
                max_length=77,
                return_tensors="pt",
            )
            if self._torch.cuda.is_available():
                image_inputs = {key: value.to("cuda") for key, value in image_inputs.items()}
                text_inputs = {key: value.to("cuda") for key, value in text_inputs.items()}
            with self._torch.inference_mode():
                image_features = self._model.get_image_features(**image_inputs)
                text_features = self._model.get_text_features(**text_inputs)
                image_features = image_features / image_features.norm(dim=-1, keepdim=True)
                text_features = text_features / text_features.norm(dim=-1, keepdim=True)
                score = float(
                    (self._model.logit_scale.exp() * (text_features @ image_features.T))
                    .squeeze()
                    .float()
                    .cpu()
                    .item()
                )
            return score
        except Exception as exc:
            self._error = f"{type(exc).__name__}: {exc}"
            return None


class HpsV2Adapter:
    """Optional HPS v2 adapter using its official Python package."""

    name = "hpsv2"

    def __init__(self) -> None:
        self.enabled = _env_flag("VRC_PSC_ENABLE_HPSV2", False)
        self._module: Any = None
        self._attempted = False
        self._error = ""
        self.version = os.environ.get("VRC_PSC_HPSV2_VERSION", "v2.1")
        self.model_path = os.environ.get("VRC_PSC_HPSV2_MODEL", "").strip()

    @property
    def status(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "enabled": self.enabled,
            "installed": _module_available("hpsv2"),
            "ready": self._module is not None,
            "error": self._error,
            "model": self.model_path or self.version,
        }

    def _ensure_ready(self) -> bool:
        if not self.enabled:
            return False
        if self._attempted:
            return self._module is not None
        self._attempted = True
        try:
            import hpsv2

            if self.model_path:
                configured_path = Path(self.model_path).expanduser()
                cache_root = configured_path.parent if configured_path.is_file() else configured_path
                os.environ.setdefault("HPS_ROOT", str(cache_root))
            self._module = hpsv2
        except Exception as exc:
            self._error = f"{type(exc).__name__}: {exc}"
        return self._module is not None

    def score(self, frame_rgb: np.ndarray, prompt: str) -> Optional[float]:
        if not self._ensure_ready():
            return None
        try:
            from PIL import Image

            image = Image.fromarray(np.asarray(frame_rgb, dtype=np.uint8))
            result = self._module.score(image, prompt, hps_version=self.version)
            if isinstance(result, (list, tuple)):
                result = result[0]
            return float(result)
        except Exception as exc:
            self._error = f"{type(exc).__name__}: {exc}"
            return None


class SACPolicyAdapter:
    """Optional TorchScript SAC actor loaded from a local policy path."""

    name = "sac_actor"

    def __init__(self) -> None:
        self.path = os.environ.get("VRC_PSC_SAC_POLICY", "").strip()
        self.enabled = _env_flag("VRC_PSC_ENABLE_SAC", bool(self.path))
        self._model: Any = None
        self._torch: Any = None
        self._attempted = False
        self._error = ""

    @property
    def status(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "enabled": self.enabled,
            "installed": _module_available("torch"),
            "ready": self._model is not None,
            "error": self._error,
            "model": self.path,
        }

    def _ensure_ready(self) -> bool:
        if not self.enabled:
            return False
        if self._attempted:
            return self._model is not None
        self._attempted = True
        if not self.path:
            self._error = "VRC_PSC_SAC_POLICY is not configured"
            return False
        try:
            import torch

            model = torch.jit.load(self.path, map_location="cpu")
            model.eval()
            self._torch = torch
            self._model = model
        except Exception as exc:
            self._error = f"{type(exc).__name__}: {exc}"
        return self._model is not None

    def predict(self, state_vector: Sequence[float]) -> Optional[Sequence[float]]:
        if not self._ensure_ready():
            return None
        try:
            tensor = self._torch.tensor([list(state_vector)], dtype=self._torch.float32)
            with self._torch.inference_mode():
                output = self._model(tensor)
            if isinstance(output, tuple):
                output = output[0]
            values = output.detach().cpu().reshape(-1).tolist()
            if len(values) < 9:
                return None
            return values[:9]
        except Exception as exc:
            self._error = f"{type(exc).__name__}: {exc}"
            return None


class FeaturePipeline:
    """Combines optional models with a deterministic, conservative planner."""

    def __init__(self) -> None:
        self.model_registry = ModelRegistry()
        self.model_registry.apply_to_environment()
        self.insightface = InsightFaceAdapter()
        self.opencv_faces = OpenCVFaceAdapter()
        self.anime_faces = AnimeFaceDetectorRegistry(self.model_registry)
        self.siglip2 = SigLIP2Adapter()
        self.pickscore = PickScoreAdapter()
        self.sac = SACPolicyAdapter()
        self.preference_evaluator = PreferenceEvaluator(self.model_registry)
        self.prompt = os.environ.get(
            "VRC_PSC_AI_PROMPT",
            "a well-composed VRChat portrait photograph",
        )
        self._counter = 0
        self._lock = threading.Lock()
        self._analysis_lock = threading.Lock()

    def backend_status(self) -> Dict[str, Dict[str, Any]]:
        status = {
            item.name: item.status
            for item in (
                self.insightface,
                self.opencv_faces,
                self.siglip2,
                self.pickscore,
                self.sac,
            )
        }
        preference_status = self.preference_evaluator.status()
        status["hpsv2"] = {
            **preference_status["hpsv2"],
            "name": "hpsv2",
            "enabled": _env_flag("VRC_PSC_ENABLE_HPSV2", False),
        }
        status["hpsv3_nf4"] = {
            **preference_status["hpsv3_nf4"],
            "name": "hpsv3_nf4",
        }
        status.update(self.anime_faces.status())
        registry = {
            name: diagnostic.to_dict()
            for name, diagnostic in self.model_registry.diagnostics().items()
        }
        for name, diagnostic in registry.items():
            adapter_key = "sac_actor" if name == "sac" else name
            adapter = status.get(adapter_key, {})
            adapter_error = str(adapter.get("error") or "")
            status[adapter_key] = {
                **adapter,
                "installed": bool(adapter.get("installed") and diagnostic["installed"]),
                "model_present": diagnostic["model_present"],
                "model": diagnostic["model"],
                "ready": bool(
                    adapter.get("ready")
                    and diagnostic["ready"]
                    and not adapter_error
                ),
                "blockers": [
                    *list(diagnostic.get("blockers") or []),
                    *(["inference_error"] if adapter_error else []),
                ],
            }
        return status

    def _analyze_geometry(self, frame_rgb: np.ndarray) -> Dict[str, Any]:
        rgb = _downscale_rgb(frame_rgb, max_width=320, max_height=180)
        gray = (
            0.299 * rgb[:, :, 0].astype(np.float32)
            + 0.587 * rgb[:, :, 1].astype(np.float32)
            + 0.114 * rgb[:, :, 2].astype(np.float32)
        )
        mean_luma = float(np.mean(gray))
        std_luma = float(np.std(gray))
        clipped_high = float(np.mean(gray >= 248.0))
        clipped_low = float(np.mean(gray <= 7.0))
        gx = np.abs(np.diff(gray, axis=1, prepend=gray[:, :1]))
        gy = np.abs(np.diff(gray, axis=0, prepend=gray[:1, :]))
        gradient = np.sqrt(gx * gx + gy * gy)
        sharpness = float(np.var(gradient))
        saliency = gradient
        total = float(np.sum(saliency))
        if total > 1e-6:
            height, width = gray.shape
            xx = np.linspace(0.0, 1.0, width, dtype=np.float32)[None, :]
            yy = np.linspace(0.0, 1.0, height, dtype=np.float32)[:, None]
            subject_u = clamp(float(np.sum(xx * saliency) / total), 0.0, 1.0)
            subject_v = clamp(float(np.sum(yy * saliency) / total), 0.0, 1.0)
        else:
            subject_u, subject_v = 0.5, 0.5
        exposure_score = clamp(
            10.0
            - abs(mean_luma - 122.0) / 12.8
            - (clipped_high + clipped_low) * 20.0,
            1.0,
            10.0,
        )
        sharpness_score = clamp(math.log1p(sharpness) * 1.5, 1.0, 10.0)
        thirds = (
            (1.0 / 3.0, 1.0 / 3.0),
            (2.0 / 3.0, 1.0 / 3.0),
            (1.0 / 3.0, 2.0 / 3.0),
            (2.0 / 3.0, 2.0 / 3.0),
        )
        distance = min(math.hypot(subject_u - x, subject_v - y) for x, y in thirds)
        composition_score = clamp(10.0 - distance * 12.0, 1.0, 10.0)
        return {
            "mean_luma": mean_luma,
            "std_luma": std_luma,
            "clipped_high": clipped_high,
            "clipped_low": clipped_low,
            "sharpness": sharpness,
            "sharpness_score": sharpness_score,
            "exposure_score": exposure_score,
            "composition_score": composition_score,
            "subject_uv": [subject_u, subject_v],
        }

    @staticmethod
    def _face_metrics(faces: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
        if not faces:
            return None
        face = max(
            faces,
            key=lambda item: (
                (item["bbox"][2] - item["bbox"][0]) * (item["bbox"][3] - item["bbox"][1])
                * max(0.1, item["confidence"])
            ),
        )
        x1, y1, x2, y2 = face["bbox"]
        return {
            "subject_uv": [(x1 + x2) * 0.5, (y1 + y2) * 0.5],
            "face_width": max(0.0, x2 - x1),
            "face_height": max(0.0, y2 - y1),
            "confidence": face["confidence"],
            "eye_contact_score": face.get("eye_contact_score"),
            "auto_safe": bool(face.get("auto_safe", False)),
        }

    def _deterministic_action(
        self,
        geometry: Dict[str, Any],
        face_metrics: Optional[Dict[str, Any]],
        camera: CameraSnapshot,
    ) -> Optional[CameraAction]:
        fallback = face_metrics is None
        if fallback:
            u, v = geometry["subject_uv"]
            face_height = 0.20
            auto_safe = False
        else:
            u, v = face_metrics["subject_uv"]
            face_height = face_metrics["face_height"]
            auto_safe = bool(
                face_metrics.get("auto_safe")
                and face_metrics["confidence"] >= 0.35
            )
        horizontal_error = u - 0.5
        vertical_error = v - 0.46
        desired_face_height = 0.30
        yaw_delta = (
            0.0
            if abs(horizontal_error) < 0.02
            else clamp(horizontal_error * 20.0, -4.5, 4.5)
        )
        pitch_delta = (
            0.0
            if abs(vertical_error) < 0.02
            else clamp(vertical_error * 12.0, -2.5, 2.5)
        )
        zoom_error = desired_face_height - face_height if not fallback else 0.0
        zoom_delta = (
            0.0
            if abs(zoom_error) < 0.015
            else clamp(zoom_error * 0.35, -0.05, 0.05)
        )
        luma_error = 122.0 - geometry["mean_luma"]
        exposure_delta = (
            0.0
            if abs(luma_error) < 8.0
            else clamp(luma_error / 255.0, -0.05, 0.05)
        )
        if all(
            abs(value) < 1e-6
            for value in (yaw_delta, pitch_delta, zoom_delta, exposure_delta)
        ):
            return None
        confidence = (
            0.22
            if fallback
            else clamp(
                face_metrics["confidence"] * 0.7
                + float(face_metrics.get("eye_contact_score") or 0.0) * 0.3,
                0.0,
                1.0,
            )
        )
        return CameraAction(
            delta_rotation_deg=(pitch_delta, yaw_delta, 0.0),
            zoom_delta=zoom_delta,
            exposure_delta=exposure_delta,
            focus_uv=(u, v),
            auto_safe=auto_safe,
            confidence=confidence,
            reason=(
                f"{'saliency' if fallback else 'face'} u={u:.2f}, v={v:.2f}, "
                f"height={face_height:.2f}, "
                f"luma={geometry['mean_luma']:.1f}"
            ),
            source=(
                "saliency_visual_servo"
                if fallback
                else "deterministic_visual_servo"
            ),
        )

    def _policy_action(
        self,
        geometry: Dict[str, Any],
        face_metrics: Optional[Dict[str, Any]],
        camera: CameraSnapshot,
    ) -> Optional[CameraAction]:
        if face_metrics is None:
            return None
        observation = [
            *face_metrics["subject_uv"],
            face_metrics["face_width"],
            face_metrics["face_height"],
            face_metrics["confidence"],
            face_metrics["eye_contact_score"],
            geometry["composition_score"] / 10.0,
            geometry["sharpness_score"] / 10.0,
            geometry["exposure_score"] / 10.0,
            camera.pitch_deg / 90.0,
            camera.yaw_deg / 180.0,
            camera.roll_deg / 90.0,
            camera.zoom_radial,
            camera.aperture_radial,
            camera.exposure_radial,
        ]
        output = self.sac.predict(observation)
        if output is None:
            return None
        return CameraAction(
            delta_position_m=(output[0], output[1], output[2]),
            delta_rotation_deg=(output[3], output[4], output[5]),
            zoom_delta=output[6],
            aperture_delta=output[7],
            exposure_delta=output[8],
            focus_uv=(face_metrics["subject_uv"][0], face_metrics["subject_uv"][1]),
            auto_safe=bool(
                face_metrics.get("auto_safe")
                and face_metrics["confidence"] >= 0.35
            ),
            confidence=clamp(face_metrics["confidence"], 0.0, 1.0),
            reason="TorchScript SAC actor proposal",
            source=self.sac.name,
        )

    def analyze(
        self,
        frame_rgb: np.ndarray,
        camera: CameraSnapshot,
    ) -> Tuple[Dict[str, Any], Optional[CameraAction]]:
        with self._analysis_lock:
            return self._analyze_locked(frame_rgb, camera)

    def _analyze_locked(
        self,
        frame_rgb: np.ndarray,
        camera: CameraSnapshot,
    ) -> Tuple[Dict[str, Any], Optional[CameraAction]]:
        with self._lock:
            self._counter += 1
            counter = self._counter
        frame_rgb = _downscale_rgb(frame_rgb, max_width=960, max_height=720)
        geometry = self._analyze_geometry(frame_rgb)
        faces, insight_error = self.insightface.detect(frame_rgb)
        if not faces:
            anime_faces = self.anime_faces.detect(frame_rgb)
            if anime_faces:
                faces = [
                    {
                        "bbox": list(face.bbox),
                        "confidence": face.confidence,
                        "pitch_deg": 0.0,
                        "yaw_deg": 0.0,
                        "roll_deg": 0.0,
                        "eye_contact_score": face.eye_contact_score,
                        "source": face.detector,
                        "detector": face.detector,
                        "keypoints": face.keypoints,
                        "head_pose": None if face.head_pose is None else list(face.head_pose),
                        "auto_safe": face.auto_safe,
                    }
                    for face in anime_faces
                ]
        if not faces:
            fallback_faces, fallback_error = self.opencv_faces.detect(frame_rgb)
            if fallback_faces:
                faces = fallback_faces
            elif not insight_error:
                insight_error = fallback_error or ""
        face_metrics = self._face_metrics(faces)

        scene_embedding: Optional[List[float]] = None
        if counter % 4 == 1:
            scene_embedding = self.siglip2.embed(frame_rgb)

        preferences: Dict[str, float] = {}
        if counter % 8 == 1:
            pick = self.pickscore.score(frame_rgb, self.prompt)
            if pick is not None:
                preferences["pickscore"] = pick

        subject_uv = (
            face_metrics["subject_uv"]
            if face_metrics is not None
            else geometry["subject_uv"]
        )
        scene_tags: List[str] = []
        if face_metrics is not None:
            scene_tags.append("portrait" if face_metrics["face_height"] >= 0.20 else "person")
        if geometry["mean_luma"] < 65.0:
            scene_tags.append("low_light")
        if geometry["clipped_high"] > 0.08:
            scene_tags.append("highlight_clipped")
        if geometry["clipped_low"] > 0.10:
            scene_tags.append("shadow_clipped")
        if face_metrics is not None and (
            subject_uv[0] < 0.08
            or subject_uv[0] > 0.92
            or subject_uv[1] < 0.08
            or subject_uv[1] > 0.92
        ):
            scene_tags.append("subject_near_edge")

        action = self._policy_action(geometry, face_metrics, camera)
        if action is None:
            action = self._deterministic_action(geometry, face_metrics, camera)

        suggestion_blockers: List[str] = []
        if not faces:
            suggestion_blockers.append("no_face")
            if not self.insightface.enabled or self.insightface.status.get("error"):
                suggestion_blockers.append("insightface_unavailable")
            elif not self.model_registry.model_exists("insightface"):
                suggestion_blockers.append("insightface_model_missing")
        if action is None:
            suggestion_blockers.append("at_target")
        elif not action.auto_safe:
            suggestion_blockers.append("low_confidence_subject_fallback")

        aesthetic_candidates = [
            geometry["composition_score"],
            geometry["sharpness_score"],
            geometry["exposure_score"],
        ]
        overall = float(sum(aesthetic_candidates) / len(aesthetic_candidates))

        observation = {
            "faces": faces,
            "subject_uv": subject_uv,
            "composition_score": geometry["composition_score"],
            "sharpness_score": geometry["sharpness_score"],
            "exposure_score": geometry["exposure_score"],
            "aesthetic_score": overall,
            "scene_tags": scene_tags,
            "scene_embedding": scene_embedding,
            "preference_scores": preferences,
            "preference_backend": self.preference_evaluator.status(),
            "backend_status": self.backend_status(),
            "warnings": [insight_error] if insight_error else [],
            "suggestion_blockers": sorted(set(suggestion_blockers)),
            "prompt": self.prompt,
            "action_source": action.source if action is not None else "",
            "model_name": action.source if action is not None else "builtin-cv",
        }
        return observation, action

    def score_deep_preference(
        self,
        frame_rgb: np.ndarray,
        prompt: Optional[str] = None,
    ) -> Dict[str, Any]:
        return self.preference_evaluator.score_deep(
            frame_rgb,
            prompt or self.prompt,
        ).to_dict()

    def close(self) -> None:
        self.preference_evaluator.close()
        self.anime_faces.close()
