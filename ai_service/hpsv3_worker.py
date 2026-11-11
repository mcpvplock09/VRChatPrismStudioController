"""Line-delimited JSON worker for HPSv3 NF4 in an isolated Python 3.12 env."""

from __future__ import annotations

import contextlib
import json
import os
import sys
from pathlib import Path
from typing import Any


def _response(**payload: Any) -> None:
    print(json.dumps(payload, ensure_ascii=False), flush=True)


def main() -> int:
    model_path = Path(os.environ.get("VRC_PSC_HPSV3_MODEL", "")).expanduser()
    if not model_path.exists():
        _response(ok=False, error=f"HPSv3 model directory missing: {model_path}")
        return 2
    try:
        with contextlib.redirect_stdout(sys.stderr):
            from hpsv3_4bit import load_model

            session = load_model("hpsv3", str(model_path), device="cuda")
    except Exception as exc:
        _response(ok=False, error=f"{type(exc).__name__}: {exc}")
        return 3

    for raw_line in sys.stdin:
        try:
            request = json.loads(raw_line)
            command = str(request.get("command") or "")
            if command == "exit":
                break
            if command != "score":
                _response(ok=False, error=f"unsupported command: {command}")
                continue
            from PIL import Image

            with contextlib.redirect_stdout(sys.stderr):
                image = Image.open(request["image"]).convert("RGB")
                score = session.score(image, str(request.get("prompt") or ""))
            _response(ok=True, score=float(score), uncertainty=None)
        except Exception as exc:
            _response(ok=False, error=f"{type(exc).__name__}: {exc}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
