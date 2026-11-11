"""ONNX Runtime provider selection with a real session smoke test."""

from __future__ import annotations

import os
import threading
from typing import Any, Dict, List

_CACHE: Dict[str, Any] = {}
_LOCK = threading.Lock()


def resolve_onnx_providers(mode: str | None = None) -> Dict[str, Any]:
    requested = (mode or os.environ.get("VRC_PSC_ONNX_PROVIDER", "auto")).strip().lower()
    with _LOCK:
        if requested in _CACHE:
            return _CACHE[requested]
    result: Dict[str, Any]
    try:
        import onnx
        import onnxruntime
        from onnx import TensorProto, helper

        available = list(onnxruntime.get_available_providers())
        if requested == "cpu":
            providers = ["CPUExecutionProvider"]
            error = ""
        elif "CUDAExecutionProvider" in available:
            model = helper.make_model(
                helper.make_graph(
                    [helper.make_node("MatMul", ["x", "w"], ["y"])],
                    "provider_probe",
                    [helper.make_tensor_value_info("x", TensorProto.FLOAT, [1])],
                    [helper.make_tensor_value_info("y", TensorProto.FLOAT, [1])],
                    [helper.make_tensor("w", TensorProto.FLOAT, [1, 1], [1.0])],
                ),
                opset_imports=[helper.make_opsetid("", 13)],
            )
            try:
                probe_session = onnxruntime.InferenceSession(
                    model.SerializeToString(),
                    providers=["CUDAExecutionProvider"],
                )
                active = list(probe_session.get_providers())
                if "CUDAExecutionProvider" in active:
                    providers = ["CUDAExecutionProvider", "CPUExecutionProvider"]
                    error = ""
                else:
                    providers = ["CPUExecutionProvider"]
                    error = f"CUDA session fell back to {active}"
            except Exception as exc:
                providers = ["CPUExecutionProvider"]
                error = f"{type(exc).__name__}: {exc}"
        else:
            providers = ["CPUExecutionProvider"]
            error = "CUDAExecutionProvider unavailable"
        result = {
            "requested": requested,
            "providers": providers,
            "available": available,
            "cuda_active": providers[0] == "CUDAExecutionProvider",
            "error": error,
        }
    except Exception as exc:
        result = {
            "requested": requested,
            "providers": ["CPUExecutionProvider"],
            "available": [],
            "cuda_active": False,
            "error": f"{type(exc).__name__}: {exc}",
        }
    with _LOCK:
        _CACHE[requested] = result
    return result
