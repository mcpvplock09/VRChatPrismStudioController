from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

from ai_service.anime_faces import FaceObservation, _bbox_auto_safe
from ai_service.model_registry import ModelRegistry
from ai_service.onnx_runtime import resolve_onnx_providers
from ai_service.preferences import (
    HPSv2Scorer,
    HPSv3NF4Scorer,
    PreferenceEvaluation,
    PreferenceEvaluator,
)


class PreferenceBackendTests(unittest.TestCase):
    def test_v3_failure_falls_back_to_v2(self) -> None:
        registry = ModelRegistry(Path(tempfile.gettempdir()) / "vrcpsc-empty-models")
        evaluator = PreferenceEvaluator(registry)
        failed = PreferenceEvaluation("hpsv3_nf4", None, None, 1.0, "unavailable")
        succeeded = PreferenceEvaluation("hpsv2", 0.25, None, 2.0)
        with mock.patch.object(evaluator.hpsv3, "score", return_value=failed), mock.patch.object(
            evaluator.hpsv2,
            "score",
            return_value=succeeded,
        ):
            result = evaluator.score_deep(np.zeros((16, 16, 3), dtype=np.uint8), "prompt")
        self.assertTrue(result.ok)
        self.assertTrue(result.fallback_used)
        self.assertEqual(result.provider, "hpsv2")

    def test_cpu_provider_does_not_require_cuda(self) -> None:
        result = resolve_onnx_providers("cpu")
        self.assertEqual(result["providers"], ["CPUExecutionProvider"])
        self.assertFalse(result["cuda_active"])


class AnimeFaceTests(unittest.TestCase):
    def test_safe_bbox_requires_confidence_area_and_margin(self) -> None:
        self.assertTrue(_bbox_auto_safe((0.3, 0.2, 0.7, 0.7), 0.8))
        self.assertFalse(_bbox_auto_safe((0.0, 0.2, 0.2, 0.7), 0.8))
        self.assertFalse(_bbox_auto_safe((0.3, 0.2, 0.4, 0.3), 0.8))

    def test_face_observation_contract(self) -> None:
        face = FaceObservation(
            detector="deepghs_anime_face",
            bbox=(0.3, 0.2, 0.7, 0.7),
            confidence=0.8,
            keypoints=None,
            head_pose=None,
            eye_contact_score=None,
            auto_safe=True,
        )
        payload = face.to_dict()
        self.assertEqual(payload["detector"], "deepghs_anime_face")
        self.assertTrue(payload["auto_safe"])


if __name__ == "__main__":
    unittest.main()
