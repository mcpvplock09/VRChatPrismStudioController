"""Human-preference scorer abstraction for HPS v2.1 and optional HPS v3 NF4."""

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
from typing import Any, Dict, Optional

import numpy as np

from .model_registry import ModelRegistry, _module_available


@dataclass(frozen=True)
class PreferenceEvaluation:
    provider: str
    raw_score: Optional[float]
    uncertainty: Optional[float]
    latency_ms: float
    error: str = ""
    fallback_used: bool = False

    @property
    def ok(self) -> bool:
        return self.raw_score is not None and not self.error

    def to_dict(self) -> Dict[str, Any]:
        return {
            "provider": self.provider,
            "raw_score": self.raw_score,
            "uncertainty": self.uncertainty,
            "latency_ms": round(float(self.latency_ms), 3),
            "error": self.error,
            "fallback_used": bool(self.fallback_used),
        }


class HPSv2Scorer:
    name = "hpsv2"

    def __init__(self, model_path: Optional[Path] = None) -> None:
        self.model_path = Path(model_path) if model_path else None
        self.version = os.environ.get("VRC_PSC_HPSV2_VERSION", "v2.1")
        self._module: Any = None
        self._error = ""
        self._attempted = False

    def status(self) -> Dict[str, Any]:
        return {
            "provider": self.name,
            "installed": _module_available("hpsv2"),
            "model_present": bool(self.model_path and self.model_path.is_file()),
            "ready": self._module is not None and not self._error,
            "error": self._error,
        }

    def _ensure_ready(self) -> bool:
        if self._attempted:
            return self._module is not None
        self._attempted = True
        try:
            if self.model_path is not None and self.model_path.is_file():
                os.environ.setdefault("HPS_ROOT", str(self.model_path.parent))
                os.environ["HF_HUB_OFFLINE"] = "1"
            import hpsv2

            if self.model_path is not None:
                os.environ.setdefault("HPS_ROOT", str(self.model_path.parent))
            from hpsv2 import img_score

            desired_device = os.environ.get("VRC_PSC_HPSV2_DEVICE", "cpu").lower()
            if desired_device == "auto":
                try:
                    import torch

                    free_bytes, _total = torch.cuda.mem_get_info()
                    desired_device = "cuda" if free_bytes >= 4 * 1024**3 else "cpu"
                except Exception:
                    desired_device = "cpu"
            img_score.device = "cuda" if desired_device == "cuda" else "cpu"
            self._module = hpsv2
        except Exception as exc:
            self._error = f"{type(exc).__name__}: {exc}"
        return self._module is not None

    def score(self, frame_rgb: np.ndarray, prompt: str) -> PreferenceEvaluation:
        started = time.perf_counter()
        if not self._ensure_ready():
            return PreferenceEvaluation(
                self.name,
                None,
                None,
                (time.perf_counter() - started) * 1000.0,
                self._error or "HPS v2 unavailable",
            )
        try:
            from PIL import Image

            image = Image.fromarray(np.asarray(frame_rgb, dtype=np.uint8))
            from hpsv2 import img_score

            result = img_score.score(
                image,
                prompt,
                cp=str(self.model_path) if self.model_path is not None else None,
                hps_version=self.version,
            )
            if isinstance(result, (list, tuple)):
                result = result[0]
            raw_score = float(result)
            self._error = ""
            return PreferenceEvaluation(
                self.name,
                raw_score,
                None,
                (time.perf_counter() - started) * 1000.0,
            )
        except Exception as exc:
            self._error = f"{type(exc).__name__}: {exc}"
            return PreferenceEvaluation(
                self.name,
                None,
                None,
                (time.perf_counter() - started) * 1000.0,
                self._error,
            )


class HPSv3NF4Scorer:
    name = "hpsv3_nf4"

    def __init__(self, project_root: Path, model_path: Optional[Path] = None) -> None:
        self.project_root = project_root
        self.model_path = model_path
        self.python_path = Path(
            os.environ.get(
                "VRC_PSC_HPSV3_PYTHON",
                project_root / ".venv-hpsv3" / "Scripts" / "python.exe",
            )
        )
        self.worker_path = project_root / "ai_service" / "hpsv3_worker.py"
        self.timeout_sec = float(os.environ.get("VRC_PSC_HPSV3_TIMEOUT", "180"))
        self._process: Optional[subprocess.Popen[str]] = None
        self._lines: Optional[queue.Queue[str]] = None
        self._reader: Optional[threading.Thread] = None
        self._error = ""
        self._ready = False

    def status(self) -> Dict[str, Any]:
        return {
            "provider": self.name,
            "installed": self.python_path.is_file(),
            "model_present": bool(self.model_path and self.model_path.exists()),
            "ready": self._ready and not self._error,
            "error": self._error,
            "model": self.model_path.as_posix() if self.model_path else "",
        }

    def _start(self) -> bool:
        if self._process is not None and self._process.poll() is None:
            return True
        if not self.python_path.is_file():
            self._error = f"HPSv3 Python environment missing: {self.python_path}"
            return False
        if self.model_path is None or not self.model_path.exists():
            self._error = f"HPSv3 model directory missing: {self.model_path}"
            return False
        try:
            env = os.environ.copy()
            env["VRC_PSC_HPSV3_MODEL"] = str(self.model_path)
            flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform == "win32" else 0
            self._process = subprocess.Popen(
                [str(self.python_path), str(self.worker_path)],
                cwd=str(self.project_root),
                env=env,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
                encoding="utf-8",
                bufsize=1,
                creationflags=flags,
            )
            self._lines = queue.Queue()

            def _read_lines() -> None:
                assert self._process is not None and self._process.stdout is not None
                for line in self._process.stdout:
                    if self._lines is not None:
                        self._lines.put(line)

            self._reader = threading.Thread(target=_read_lines, daemon=True)
            self._reader.start()
            self._ready = False
            self._error = ""
            return True
        except Exception as exc:
            self._error = f"{type(exc).__name__}: {exc}"
            self.close()
            return False

    def score(self, frame_rgb: np.ndarray, prompt: str) -> PreferenceEvaluation:
        started = time.perf_counter()
        if not self._start():
            return PreferenceEvaluation(
                self.name,
                None,
                None,
                (time.perf_counter() - started) * 1000.0,
                self._error,
            )
        assert self._process is not None and self._process.stdin is not None
        temp_path: Optional[Path] = None
        try:
            from PIL import Image

            with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as handle:
                temp_path = Path(handle.name)
            Image.fromarray(np.asarray(frame_rgb, dtype=np.uint8)).save(temp_path, format="PNG")
            request = {"command": "score", "image": str(temp_path), "prompt": prompt}
            self._process.stdin.write(json.dumps(request, ensure_ascii=False) + "\n")
            self._process.stdin.flush()
            line = self._wait_for_response()
            response = json.loads(line)
            if not response.get("ok"):
                raise RuntimeError(str(response.get("error") or "HPSv3 worker failed"))
            raw_score = response.get("score")
            uncertainty = response.get("uncertainty")
            self._error = ""
            self._ready = raw_score is not None
            unload_after = os.environ.get(
                "VRC_PSC_HPSV3_UNLOAD_AFTER_SCORE", "0"
            ).strip().lower() in {"1", "true", "yes", "on"}
            if unload_after:
                self.close()
            return PreferenceEvaluation(
                self.name,
                None if raw_score is None else float(raw_score),
                None if uncertainty is None else float(uncertainty),
                (time.perf_counter() - started) * 1000.0,
            )
        except Exception as exc:
            self._error = f"{type(exc).__name__}: {exc}"
            self.close()
            return PreferenceEvaluation(
                self.name,
                None,
                None,
                (time.perf_counter() - started) * 1000.0,
                self._error,
            )
        finally:
            if temp_path is not None:
                try:
                    temp_path.unlink(missing_ok=True)
                except OSError:
                    pass

    def _wait_for_response(self) -> str:
        deadline = time.monotonic() + self.timeout_sec
        while time.monotonic() < deadline:
            assert self._lines is not None
            try:
                return self._lines.get(timeout=0.25)
            except queue.Empty:
                if self._process is None or self._process.poll() is not None:
                    raise RuntimeError("HPSv3 worker exited unexpectedly")
        raise TimeoutError(f"HPSv3 inference exceeded {self.timeout_sec:.0f}s")

    def close(self) -> None:
        process = self._process
        self._process = None
        self._ready = False
        if process is not None and process.poll() is None:
            try:
                if process.stdin is not None:
                    process.stdin.write('{"command":"exit"}\n')
                    process.stdin.flush()
                process.wait(timeout=5.0)
            except Exception:
                try:
                    process.terminate()
                    process.wait(timeout=3.0)
                except Exception:
                    try:
                        process.kill()
                    except Exception:
                        pass


class PreferenceEvaluator:
    def __init__(self, model_registry: Optional[ModelRegistry] = None) -> None:
        self.registry = model_registry or ModelRegistry()
        self.registry.apply_to_environment()
        self.primary = os.environ.get("VRC_PSC_HPS_PRIMARY", "hpsv3_nf4").lower()
        self.fallback = os.environ.get("VRC_PSC_HPS_FALLBACK", "hpsv2").lower()
        self.hpsv2 = HPSv2Scorer(self.registry.paths.hpsv2_checkpoint)
        self.hpsv3 = HPSv3NF4Scorer(
            Path(__file__).resolve().parent.parent,
            self.registry.paths.hpsv3_nf4,
        )

    def status(self) -> Dict[str, Any]:
        return {
            "primary": self.primary,
            "fallback": self.fallback,
            "hpsv2": self.hpsv2.status(),
            "hpsv3_nf4": self.hpsv3.status(),
        }

    def score_deep(self, frame_rgb: np.ndarray, prompt: str) -> PreferenceEvaluation:
        primary_result: Optional[PreferenceEvaluation] = None
        if self.primary == "hpsv3_nf4":
            primary_result = self.hpsv3.score(frame_rgb, prompt)
            if primary_result.ok:
                return primary_result
        if self.fallback == "hpsv2":
            fallback_result = self.hpsv2.score(frame_rgb, prompt)
            if primary_result is not None:
                return PreferenceEvaluation(
                    fallback_result.provider,
                    fallback_result.raw_score,
                    fallback_result.uncertainty,
                    fallback_result.latency_ms,
                    fallback_result.error,
                    fallback_used=True,
                )
            return fallback_result
        if primary_result is not None:
            return primary_result
        return PreferenceEvaluation(
            "none",
            None,
            None,
            0.0,
            "no HPS scorer enabled",
        )

    def close(self) -> None:
        self.hpsv3.close()
