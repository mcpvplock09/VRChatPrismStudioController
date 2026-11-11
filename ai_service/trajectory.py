"""Append-only local trajectory logging for offline SAC and preference training."""

from __future__ import annotations

import json
import os
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Optional


class TrajectoryLogger:
    def __init__(self, directory: Optional[str | Path] = None) -> None:
        configured = str(directory or os.environ.get("VRC_PSC_AI_DATA_DIR", "")).strip()
        self.directory = (
            Path(configured)
            if configured
            else Path.home() / ".vrc_psc" / "ai_trajectories"
        )
        self.enabled = os.environ.get("VRC_PSC_AI_LOG_TRAJECTORIES", "1").strip().lower() not in {
            "0",
            "false",
            "no",
            "off",
        }
        self.last_error = ""
        self._lock = threading.Lock()

    def _path(self) -> Path:
        day = datetime.now().strftime("%Y-%m-%d")
        return self.directory / f"trajectories-{day}.jsonl"

    def write(self, event: str, **payload: Any) -> bool:
        if not self.enabled:
            return False
        record = {
            "schema": "vrc_psc.ai_trajectory.v1",
            "event": event,
            "recorded_at": time.time(),
            "payload": payload,
        }
        try:
            line = json.dumps(record, ensure_ascii=False, separators=(",", ":"))
            with self._lock:
                self.directory.mkdir(parents=True, exist_ok=True)
                with self._path().open("a", encoding="utf-8", newline="\n") as handle:
                    handle.write(line + "\n")
            self.last_error = ""
            return True
        except Exception as exc:
            self.last_error = f"{type(exc).__name__}: {exc}"
            return False

    def observation(
        self,
        frame: Any,
        observation: Dict[str, Any],
        action: Any = None,
        latency_ms: float = 0.0,
    ) -> bool:
        compact_observation = dict(observation)
        embedding = compact_observation.get("scene_embedding")
        if isinstance(embedding, list) and len(embedding) > 128:
            compact_observation["scene_embedding"] = embedding[:128]
            compact_observation["scene_embedding_truncated"] = True
        return self.write(
            "observation",
            frame=frame.to_dict(),
            observation=compact_observation,
            action=action.to_dict() if action is not None else None,
            latency_ms=round(float(latency_ms), 3),
        )

    def preference(
        self,
        frame_id: int,
        rating: str,
        note: str = "",
    ) -> bool:
        return self.write(
            "preference",
            frame_id=int(frame_id),
            rating=str(rating),
            note=str(note)[:500],
        )

    def error(self, frame_id: int, error: str) -> bool:
        return self.write("error", frame_id=int(frame_id), error=str(error)[:1000])
