from __future__ import annotations

from dataclasses import dataclass
import math
from pathlib import Path
import threading
from typing import Any, List, Optional, Tuple
import numpy as np

from core.math_utils import clamp
from core.paths import get_default_model_dir
from core.preview.renderer import _fast_resize_rgb

cv2: Any = None
ort: Any = None
HAS_CV2 = False
HAS_ORT = False


AI_BUILTIN_MODEL_KEY = "__builtin__"
AI_BUILTIN_MODEL_LABEL = "Builtin CV"

@dataclass
class AestheticEvaluationResult:
    """單幀畫面的美學評分與視覺顯著性主體分析結果 (分數範圍 1.0 ~ 10.0)。"""
    total_score: float
    neural_score: Optional[float]
    composition_thirds_score: float
    sharpness_dof_score: float
    exposure_color_score: float
    subject_uv: Tuple[float, float]
    model_name: str


@dataclass
class AICandidateShot:
    """AI 環繞取景過程中的單一候選鏡頭參數與評分記錄。"""
    step_index: int
    pos_x: float
    pos_y: float
    pos_z: float
    pitch_deg: float
    yaw_deg: float
    roll_deg: float
    zoom_radial: float
    focal_mm: float
    aperture_radial: float
    aperture_f: float
    evaluation: AestheticEvaluationResult
    elapsed_sec: float = 0.0


class AestheticPredictorEngine:
    """
    輕量級美學評分模型推論與構圖評估引擎：
      - 自動搜尋 `model/` 資料夾下的模型檔案：
        1. `.onnx` 模型 (如 `nima.onnx`, `nima_mobilenetv2.onnx`, `aesthetic_predictor.onnx`, `clip_aesthetic.onnx`)：
           優先使用 `onnxruntime` (支援 DirectML / CUDA / CPU)，若未安裝 `onnxruntime` 則自動使用 OpenCV `cv2.dnn.readNetFromONNX`。
           自動識別 10 維 AVA 分佈輸出 (`sum(i * p_i)`, i=1..10) 或單一純量美學分數輸出。
        2. `.pt` / `.pth` / `.ts` TorchScript 或 PyTorch 權重檔 (若系統已安裝 `torch`)。
      - 結合構圖美學特徵 (三分法顯著性主體落點、主體清晰度與景深分離度、動態範圍曝光平衡、色彩和諧度)，
        同時計算出畫面中主體的正規化座標 `subject_uv = (u, v)` 供自動對焦使用。
    """

    SUPPORTED_EXTENSIONS = (".onnx", ".pt", ".pth", ".ts")
    _BACKENDS_PROBED = False

    def __init__(self, model_dir: Optional[str | Path] = None) -> None:
        self.model_dir = Path(model_dir).resolve() if model_dir else get_default_model_dir()
        try:
            self.model_dir.mkdir(parents=True, exist_ok=True)
        except OSError:
            pass

        self.loaded_model_path: Optional[Path] = None
        self.selected_model_key: str = AI_BUILTIN_MODEL_KEY
        self.last_load_error: str = ""
        self.backend_type: str = "builtin_cv"
        self._ort_session: Any = None
        self._ort_input_name: str = ""
        self._ort_input_size: Tuple[int, int] = (224, 224)
        self._cv_net: Any = None
        self._torch_model: Any = None
        self._lock = threading.Lock()

        # Model loading is deferred until the AI feature is first requested.

    @property
    def model_display_name(self) -> str:
        if self.loaded_model_path is not None:
            return f"{self.backend_type.upper()}:{self.loaded_model_path.name}"
        return "Builtin CV"

    @classmethod
    def _ensure_optional_backends(cls) -> None:
        global HAS_CV2, HAS_ORT, cv2, ort
        if cls._BACKENDS_PROBED:
            return
        cls._BACKENDS_PROBED = True
        try:
            import cv2 as cv2_module  # type: ignore

            cv2 = cv2_module
            HAS_CV2 = True
        except ImportError:
            HAS_CV2 = False
        try:
            import onnxruntime as ort_module  # type: ignore

            ort = ort_module
            HAS_ORT = True
        except ImportError:
            HAS_ORT = False

    def discover_model_files(self) -> List[Path]:
        if not self.model_dir.exists() or not self.model_dir.is_dir():
            return []
        found: List[Path] = []
        for ext in self.SUPPORTED_EXTENSIONS:
            found.extend(sorted(self.model_dir.glob(f"*{ext}")))
        # 優先排列名稱含有 nima 或 aesthetic 的模型
        found.sort(
            key=lambda p: (
                0 if ("nima" in p.name.lower() or "aesthetic" in p.name.lower()) else 1,
                p.name.lower(),
            )
        )
        return found

    def model_choices(self) -> List[str]:
        """回傳 UI 可選模型鍵；內建評估器固定排第一，其餘為 `model/` 中的支援權重。"""
        return [AI_BUILTIN_MODEL_KEY] + [p.name for p in self.discover_model_files()]

    def _clear_loaded_model_locked(self) -> None:
        self._ort_session = None
        self._cv_net = None
        self._torch_model = None
        self.loaded_model_path = None
        self.backend_type = "builtin_cv"

    def _load_candidate_locked(self, cand: Path) -> Tuple[bool, str]:
        """載入單一候選模型；呼叫端必須持有 `_lock`。"""
        ext = cand.suffix.lower()
        errors: List[str] = []

        if ext == ".onnx":
            if HAS_ORT:
                try:
                    providers = ["CPUExecutionProvider"]
                    avail = ort.get_available_providers()
                    for pref in ("DmlExecutionProvider", "CUDAExecutionProvider"):
                        if pref in avail:
                            providers.insert(0, pref)
                    sess = ort.InferenceSession(str(cand), providers=providers)
                    inp = sess.get_inputs()[0]
                    self._ort_input_name = inp.name
                    shape = inp.shape
                    if len(shape) == 4 and isinstance(shape[2], int) and isinstance(shape[3], int):
                        self._ort_input_size = (int(shape[3]), int(shape[2]))
                    else:
                        self._ort_input_size = (224, 224)
                    self._ort_session = sess
                    self.loaded_model_path = cand
                    self.backend_type = "onnxruntime"
                    return True, ""
                except Exception as exc:
                    errors.append(f"ONNX Runtime: {exc}")

            if HAS_CV2 and hasattr(cv2, "dnn"):
                try:
                    net = cv2.dnn.readNetFromONNX(str(cand))
                    self._cv_net = net
                    self._ort_input_size = (224, 224)
                    self.loaded_model_path = cand
                    self.backend_type = "opencv_dnn"
                    return True, ""
                except Exception as exc:
                    errors.append(f"OpenCV DNN: {exc}")
            else:
                errors.append("onnxruntime or OpenCV DNN backend is unavailable")

        elif ext in (".pt", ".pth", ".ts"):
            try:
                import torch  # type: ignore
            except ImportError:
                return False, "PyTorch is not installed; TorchScript weights cannot be loaded"
            except Exception as exc:
                return False, f"PyTorch initialization failed: {exc}"

            try:
                jit_m = torch.jit.load(str(cand), map_location="cpu")
                jit_m.eval()
                self._torch_model = jit_m
                self.loaded_model_path = cand
                self.backend_type = "torchscript"
                return True, ""
            except Exception as exc:
                errors.append(f"TorchScript: {exc}")

        return False, " | ".join(errors) if errors else "Unsupported model format"

    def reload_model(self) -> bool:
        """重新掃描 `model/` 並自動載入第一個可用模型；全部失敗時回退內建評估器。"""
        self._ensure_optional_backends()
        with self._lock:
            self._clear_loaded_model_locked()
            self.selected_model_key = AI_BUILTIN_MODEL_KEY
            errors: List[str] = []
            for cand in self.discover_model_files():
                ok, err = self._load_candidate_locked(cand)
                if ok:
                    self.selected_model_key = cand.name
                    self.last_load_error = ""
                    return True
                if err:
                    errors.append(f"{cand.name}: {err}")
            self.last_load_error = " | ".join(errors)
            return False

    def select_model(self, model_key: str) -> bool:
        """明確選擇內建評估器或 `model/` 中的指定模型，並保留失敗原因供 UI 顯示。"""
        key = model_key.strip()
        self._ensure_optional_backends()
        with self._lock:
            self._clear_loaded_model_locked()
            self.last_load_error = ""
            if key in ("", AI_BUILTIN_MODEL_KEY, AI_BUILTIN_MODEL_LABEL):
                self.selected_model_key = AI_BUILTIN_MODEL_KEY
                return True

            candidate = next(
                (p for p in self.discover_model_files() if p.name == key or str(p) == key),
                None,
            )
            if candidate is None:
                self.selected_model_key = AI_BUILTIN_MODEL_KEY
                self.last_load_error = f"Model file not found: {key}"
                return False

            ok, err = self._load_candidate_locked(candidate)
            if ok:
                self.selected_model_key = candidate.name
                return True

            self._clear_loaded_model_locked()
            self.selected_model_key = AI_BUILTIN_MODEL_KEY
            self.last_load_error = err or f"Could not load model: {candidate.name}"
            return False

    @staticmethod
    def _parse_neural_output_to_score(raw_out: np.ndarray) -> float:
        """
        將 NIMA 或 Aesthetic-Predictor 的輸出張量轉換為 `1.0 ~ 10.0` 美學分數：
          - 若輸出元素數為 10 (NIMA AVA 1~10 分機率或 Logits)：計算期望值 `sum(i * p_i, i=1..10)`
          - 若輸出為純量 (Aesthetic-Predictor 直接預測分數)：直接限制於 `[1.0, 10.0]`
        """
        arr = np.asarray(raw_out, dtype=np.float64).ravel()
        if arr.size == 0:
            return 5.0
        if arr.size == 10:
            # 判斷是否已經是總和為 1 的機率分佈，否則套用 Softmax
            if np.any(arr < 0.0) or not (0.95 <= float(np.sum(arr)) <= 1.05):
                shifted = arr - np.max(arr)
                exp_v = np.exp(shifted)
                probs = exp_v / max(1e-9, float(np.sum(exp_v)))
            else:
                probs = arr / max(1e-9, float(np.sum(arr)))
            weights = np.arange(1.0, 11.0, dtype=np.float64)
            score = float(np.sum(probs * weights))
            return clamp(score, 1.0, 10.0)
        if arr.size == 1:
            val = float(arr[0])
            # 若模型輸出為 0.0~1.0 歸一化值，映射至 1.0~10.0
            if 0.0 <= val <= 1.0:
                return clamp(1.0 + val * 9.0, 1.0, 10.0)
            return clamp(val, 1.0, 10.0)
        # 多維度特徵輸出時取加權期望
        probs = np.exp(arr - np.max(arr))
        probs /= max(1e-9, float(np.sum(probs)))
        grid = np.linspace(1.0, 10.0, arr.size, dtype=np.float64)
        return clamp(float(np.sum(probs * grid)), 1.0, 10.0)

    def _infer_neural_model(self, frame_rgb: np.ndarray) -> Optional[float]:
        """若 `model/` 資料夾已載入神經網路模型，執行前向推論回傳 `1.0 ~ 10.0` 分數。"""
        with self._lock:
            if self.backend_type == "builtin_cv":
                return None
            tw, th = self._ort_input_size
            resized = _fast_resize_rgb(frame_rgb, tw, th).astype(np.float32) / 255.0
            # ImageNet / CLIP 標準化
            mean = np.array([0.485, 0.456, 0.406], dtype=np.float32)
            std = np.array([0.229, 0.224, 0.225], dtype=np.float32)
            norm = (resized - mean) / std
            chw = np.transpose(norm, (2, 0, 1))[None, :, :, :]  # (1, 3, H, W)

            try:
                if self.backend_type == "onnxruntime" and self._ort_session is not None:
                    outputs = self._ort_session.run(None, {self._ort_input_name: chw})
                    return self._parse_neural_output_to_score(outputs[0])
                if self.backend_type == "opencv_dnn" and self._cv_net is not None:
                    self._cv_net.setInput(chw)
                    out = self._cv_net.forward()
                    return self._parse_neural_output_to_score(out)
                if self.backend_type == "torchscript" and self._torch_model is not None:
                    import torch  # type: ignore
                    with torch.no_grad():
                        t_in = torch.from_numpy(chw)
                        out = self._torch_model(t_in).cpu().numpy()
                        return self._parse_neural_output_to_score(out)
            except Exception:
                return None
        return None

    def evaluate_frame(self, frame_rgb: np.ndarray) -> AestheticEvaluationResult:
        """
        評估單幀畫面的美學品質與主體位置：
          1. 計算視覺顯著性圖 (Visual Saliency Map) 與主體重心 `subject_uv = (u, v)`
          2. 評估三分法構圖得分 (`composition_thirds_score`)、主體清晰度與景深分離度 (`sharpness_dof_score`)、曝光與色彩平衡 (`exposure_color_score`)
          3. 若 `model/` 中載入了 NIMA / Aesthetic-Predictor 模型，將神經網路美學得分 (權重 75%) 與構圖評估 (權重 25%) 融合。
        """
        small = _fast_resize_rgb(frame_rgb, 160, 90).astype(np.float32)
        h, w, _ = small.shape

        r = small[:, :, 0]
        g = small[:, :, 1]
        b = small[:, :, 2]
        luma = 0.299 * r + 0.587 * g + 0.114 * b

        # 1. 計算邊緣梯度與局部對比度顯著性 (Saliency Map)
        gx = np.abs(np.diff(luma, axis=1, prepend=luma[:, :1]))
        gy = np.abs(np.diff(luma, axis=0, prepend=luma[:1, :]))
        grad_mag = np.sqrt(gx * gx + gy * gy)

        max_ch = np.maximum(np.maximum(r, g), b)
        min_ch = np.minimum(np.minimum(r, g), b)
        sat = (max_ch - min_ch) / np.maximum(1.0, max_ch)

        # 中央與三分點先驗權重 (避免背景邊緣雜訊搶走主體中心)
        yy = np.linspace(0.0, 1.0, h, dtype=np.float32)[:, None]
        xx = np.linspace(0.0, 1.0, w, dtype=np.float32)[None, :]
        center_prior = np.exp(-((xx - 0.5) ** 2 + (yy - 0.5) ** 2) / 0.28)
        saliency = (grad_mag * 0.7 + sat * 45.0 * 0.3) * (0.35 + 0.65 * center_prior)

        total_sal = float(np.sum(saliency))
        if total_sal > 1e-5:
            u_sal = float(np.sum(xx * saliency) / total_sal)
            v_sal = float(np.sum(yy * saliency) / total_sal)
        else:
            u_sal, v_sal = 0.5, 0.5
        u_sal = clamp(u_sal, 0.12, 0.88)
        v_sal = clamp(v_sal, 0.12, 0.88)

        # 2. 三分法與黃金構圖得分 (檢查顯著性峰值與 4 個三分交點的距離，以及三分線上能量集中度)
        thirds_pts = ((1.0 / 3.0, 1.0 / 3.0), (2.0 / 3.0, 1.0 / 3.0), (1.0 / 3.0, 2.0 / 3.0), (2.0 / 3.0, 2.0 / 3.0))
        min_dist_thirds = min(math.hypot(u_sal - tx, v_sal - ty) for tx, ty in thirds_pts)
        # 距離三分點越近 (理想 <= 0.18) 得分越高
        thirds_align = math.exp(-(min_dist_thirds ** 2) / 0.045)

        # 檢查主體區域能量佔比 (Subject Prominence)
        rx0 = max(0, int((u_sal - 0.18) * w))
        rx1 = min(w, int((u_sal + 0.18) * w))
        ry0 = max(0, int((v_sal - 0.22) * h))
        ry1 = min(h, int((v_sal + 0.22) * h))
        subj_sal_mean = float(np.mean(saliency[ry0:ry1, rx0:rx1])) if (rx1 > rx0 and ry1 > ry0) else 1.0
        global_sal_mean = max(1e-4, float(np.mean(saliency)))
        prominence = clamp((subj_sal_mean / global_sal_mean - 0.8) / 1.4, 0.0, 1.0)
        comp_score = clamp(1.0 + 9.0 * (0.55 * thirds_align + 0.45 * prominence), 1.0, 10.0)

        # 3. 主體清晰度與景深分離度得分 (Subject Sharpness vs Border Bokeh Separation)
        subj_grad = float(np.mean(grad_mag[ry0:ry1, rx0:rx1])) if (rx1 > rx0 and ry1 > ry0) else float(np.mean(grad_mag))
        border_mask = np.ones((h, w), dtype=bool)
        border_mask[int(h * 0.15):int(h * 0.85), int(w * 0.15):int(w * 0.85)] = False
        border_grad = max(0.5, float(np.mean(grad_mag[border_mask])))
        dof_ratio = clamp((subj_grad / border_grad - 0.7) / 1.8, 0.0, 1.0)
        sharp_norm = clamp(subj_grad / 18.0, 0.0, 1.0)
        sharp_dof_score = clamp(1.0 + 9.0 * (0.55 * sharp_norm + 0.45 * dof_ratio), 1.0, 10.0)

        # 4. 曝光平衡、動態範圍與色彩豐富度得分
        mean_luma = float(np.mean(luma))
        std_luma = float(np.std(luma))
        over_exposed = float(np.mean(luma > 248.0))
        under_exposed = float(np.mean(luma < 7.0))
        # 理想平均亮度約在 105 ~ 140 之間
        luma_balance = math.exp(-((mean_luma - 122.0) ** 2) / (2.0 * (48.0 ** 2)))
        contrast_norm = clamp(std_luma / 58.0, 0.0, 1.0)
        sat_mean = float(np.mean(sat))
        color_harmony = math.exp(-((sat_mean - 0.42) ** 2) / (2.0 * (0.25 ** 2)))
        clip_penalty = clamp(1.0 - 2.5 * (over_exposed + under_exposed), 0.1, 1.0)
        exp_color_score = clamp(
            1.0 + 9.0 * clip_penalty * (0.45 * luma_balance + 0.30 * contrast_norm + 0.25 * color_harmony),
            1.0,
            10.0,
        )

        cv_total = clamp(
            0.40 * comp_score + 0.32 * sharp_dof_score + 0.28 * exp_color_score,
            1.0,
            10.0,
        )

        neural_val = self._infer_neural_model(frame_rgb)
        if neural_val is not None:
            final_score = clamp(0.75 * neural_val + 0.25 * cv_total, 1.0, 10.0)
        else:
            final_score = cv_total

        return AestheticEvaluationResult(
            total_score=round(final_score, 3),
            neural_score=round(neural_val, 3) if neural_val is not None else None,
            composition_thirds_score=round(comp_score, 3),
            sharpness_dof_score=round(sharp_dof_score, 3),
            exposure_color_score=round(exp_color_score, 3),
            subject_uv=(round(u_sal, 4), round(v_sal, 4)),
            model_name=self.model_display_name,
        )
