"""Optional hidden-process lifecycle management for the local AI sidecar."""

from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Optional


class AIServiceProcessManager:
    def __init__(self, port: int = 8765) -> None:
        self.port = int(port)
        self._process: Optional[subprocess.Popen[bytes]] = None
        self.last_error = ""
        self.project_root = Path(__file__).resolve().parent.parent
        configured_python = os.environ.get("VRC_PSC_AI_PYTHON", "").strip()
        venv_python = self.project_root / ".venv-ai" / "Scripts" / "python.exe"
        self.python_executable = (
            Path(configured_python)
            if configured_python
            else (venv_python if venv_python.is_file() else Path(sys.executable))
        )

    @property
    def is_running(self) -> bool:
        return self._process is not None and self._process.poll() is None

    def start(self) -> bool:
        if self.is_running:
            return True
        if getattr(sys, "frozen", False):
            self.last_error = "sidecar auto-start is unavailable in the packaged executable"
            return False
        try:
            env = os.environ.copy()
            env.setdefault("PYTHONPATH", str(self.project_root))
            env["VRC_PSC_MODEL_ROOT"] = str(self.project_root / "models")
            flags = 0
            if sys.platform == "win32":
                flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            self._process = subprocess.Popen(
                [
                    str(self.python_executable),
                    "-m",
                    "ai_service.service",
                    "--host",
                    "127.0.0.1",
                    "--port",
                    str(self.port),
                ],
                cwd=str(self.project_root),
                env=env,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=flags,
            )
            self.last_error = ""
            time.sleep(0.15)
            return self.is_running
        except Exception as exc:
            self.last_error = f"{type(exc).__name__}: {exc}"
            self._process = None
            return False

    def stop(self) -> None:
        process = self._process
        self._process = None
        if process is None or process.poll() is not None:
            return
        try:
            process.terminate()
            process.wait(timeout=2.0)
        except Exception:
            try:
                process.kill()
            except Exception:
                pass
