"""Local WebSocket AI sidecar for AI Virtual Photographer."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import signal
import threading
import time
from pathlib import Path
from typing import Any, Dict, Optional

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
_MODEL_ROOT = Path(os.environ.get("VRC_PSC_MODEL_ROOT", _PROJECT_ROOT / "models"))
_ANIME_HF_HOME = Path(
    os.environ.get(
        "VRC_PSC_HF_HOME",
        _MODEL_ROOT / "hf_home",
    )
)
os.environ["HF_HOME"] = str(_ANIME_HF_HOME)

from .features import FeaturePipeline
from .protocol import (
    PROTOCOL_VERSION,
    CameraSnapshot,
    FrameMessage,
    decode_message,
    make_message,
)
from .shared_frame import SharedFrameReader
from .trajectory import TrajectoryLogger


class AIServiceSession:
    def __init__(
        self,
        websocket: Any,
        pipeline: FeaturePipeline,
        expected_token: str,
        trajectory_logger: TrajectoryLogger,
    ) -> None:
        self.websocket = websocket
        self.pipeline = pipeline
        self.expected_token = expected_token
        self.trajectory_logger = trajectory_logger
        self.reader = SharedFrameReader()
        self.mode = "manual"
        self._send_lock = asyncio.Lock()
        self._queue: asyncio.Queue[tuple[FrameMessage, Any]] = asyncio.Queue(maxsize=1)
        self._worker: Optional[asyncio.Task[Any]] = None
        self._deep_worker: Optional[asyncio.Task[Any]] = None
        self._last_image_lock = threading.Lock()
        self._last_frame: Optional[FrameMessage] = None
        self._last_rgb: Any = None
        self._closed = False

    async def send(self, message_type: str, **payload: Any) -> None:
        if self._closed:
            return
        async with self._send_lock:
            await self.websocket.send(
                json.dumps(make_message(message_type, **payload), ensure_ascii=False)
            )

    async def _ensure_worker(self) -> None:
        if self._worker is None or self._worker.done():
            self._worker = asyncio.create_task(self._process_loop())

    def _enqueue_latest(self, frame: FrameMessage, rgb: Any) -> None:
        if self._queue.full():
            try:
                self._queue.get_nowait()
            except asyncio.QueueEmpty:
                pass
        try:
            self._queue.put_nowait((frame, rgb))
        except asyncio.QueueFull:
            pass

    async def _process_loop(self) -> None:
        while not self._closed:
            frame, rgb = await self._queue.get()
            started = time.perf_counter()
            try:
                observation, action = await asyncio.to_thread(
                    self.pipeline.analyze,
                    rgb,
                    frame.camera,
                )
                with self._last_image_lock:
                    self._last_frame = frame
                    self._last_rgb = rgb
                latency_ms = (time.perf_counter() - started) * 1000.0
                await self.send(
                    "observation",
                    frame_id=frame.frame_id,
                    camera_state_seq=frame.camera_state_seq,
                    capture_ts=frame.capture_ts,
                    processed_ts=time.time(),
                    latency_ms=round(latency_ms, 3),
                    mode=self.mode,
                    camera=frame.camera.to_dict(),
                    **observation,
                )
                if action is not None:
                    await self.send(
                        "camera_recommendation",
                        frame_id=frame.frame_id,
                        camera_state_seq=frame.camera_state_seq,
                        camera=frame.camera.to_dict(),
                        action=action.to_dict(),
                    )
                if action is not None and action.auto_safe and self.mode == "auto":
                    await self.send(
                        "camera_action",
                        frame_id=frame.frame_id,
                        camera_state_seq=frame.camera_state_seq,
                        action=action.to_dict(),
                    )
                await asyncio.to_thread(
                    self.trajectory_logger.observation,
                    frame,
                    observation,
                    action,
                    latency_ms,
                )
            except Exception as exc:
                await asyncio.to_thread(
                    self.trajectory_logger.error,
                    frame.frame_id,
                    f"{type(exc).__name__}: {exc}",
                )
                await self.send(
                    "error",
                    error=f"{type(exc).__name__}: {exc}",
                    frame_id=frame.frame_id,
                )

    async def run(self) -> None:
        try:
            async for raw in self.websocket:
                try:
                    message = json.loads(raw)
                    message_type, payload = decode_message(message)
                except Exception as exc:
                    await self.send("error", error=str(exc))
                    continue

                if message_type == "hello":
                    if self.expected_token and str(payload.get("token") or "") != self.expected_token:
                        await self.send("error", error="authentication failed")
                        await self.websocket.close(code=1008, reason="authentication failed")
                        return
                    await self.send(
                        "hello_ack",
                        protocol_version=PROTOCOL_VERSION,
                        capabilities={
                            "shared_memory": True,
                            "modes": ["manual", "assist", "auto"],
                            "backends": self.pipeline.backend_status(),
                            "model_root": self.pipeline.model_registry.paths.root.as_posix(),
                            "blockers": self.pipeline.model_registry.blockers(),
                        },
                    )
                elif message_type == "set_mode":
                    requested = str(payload.get("mode") or "manual").lower()
                    if requested not in ("manual", "assist", "auto"):
                        await self.send("error", error=f"unsupported mode: {requested}")
                        continue
                    self.mode = requested
                    await self.send("event", event="mode_changed", mode=self.mode)
                elif message_type == "frame":
                    try:
                        frame = FrameMessage.from_dict(payload.get("frame"))
                        rgb = await asyncio.to_thread(
                            self.reader.read_rgb,
                            frame.slot_name,
                            frame.width,
                            frame.height,
                            frame.channels,
                        )
                    except Exception as exc:
                        await self.send(
                            "error",
                            error=f"invalid frame: {type(exc).__name__}: {exc}",
                        )
                        continue
                    await self.send("frame_ack", frame_id=frame.frame_id)
                    self._enqueue_latest(frame, rgb)
                    await self._ensure_worker()
                elif message_type == "ping":
                    await self.send("pong", sent_at=payload.get("sent_at"))
                elif message_type == "deep_score_request":
                    if self._deep_worker is None or self._deep_worker.done():
                        self._deep_worker = asyncio.create_task(
                            self._run_deep_score(str(payload.get("prompt") or ""))
                        )
                    else:
                        await self.send(
                            "deep_score_result",
                            ok=False,
                            error="deep score already running",
                        )
                elif message_type == "event" and payload.get("event") == "stop":
                    return
                elif message_type == "event" and payload.get("event") == "preference":
                    await asyncio.to_thread(
                        self.trajectory_logger.preference,
                        int(payload.get("frame_id") or 0),
                        str(payload.get("rating") or "unknown"),
                        str(payload.get("note") or ""),
                    )
        finally:
            self._closed = True
            if self._worker is not None and not self._worker.done():
                self._worker.cancel()
                await asyncio.gather(self._worker, return_exceptions=True)
            if self._deep_worker is not None and not self._deep_worker.done():
                self._deep_worker.cancel()
                await asyncio.gather(self._deep_worker, return_exceptions=True)
            self.reader.close()

    async def _run_deep_score(self, prompt: str) -> None:
        with self._last_image_lock:
            frame = self._last_frame
            rgb = self._last_rgb
        if frame is None or rgb is None:
            await self.send(
                "deep_score_result",
                ok=False,
                error="no frame available for deep score",
            )
            return
        try:
            result = await asyncio.to_thread(
                self.pipeline.score_deep_preference,
                rgb,
                prompt or None,
            )
            await self.send(
                "deep_score_result",
                ok=result.get("raw_score") is not None and not result.get("error"),
                frame_id=frame.frame_id,
                camera=frame.camera.to_dict(),
                evaluation=result,
            )
        except Exception as exc:
            await self.send(
                "deep_score_result",
                ok=False,
                frame_id=frame.frame_id,
                error=f"{type(exc).__name__}: {exc}",
            )


async def run_server(
    host: str = "127.0.0.1",
    port: int = 8765,
    expected_token: Optional[str] = None,
) -> None:
    from websockets.asyncio.server import serve

    if host not in {"127.0.0.1", "localhost", "::1"}:
        raise ValueError("AI service refuses non-loopback bind addresses")
    pipeline = FeaturePipeline()
    trajectory_logger = TrajectoryLogger()
    token = expected_token if expected_token is not None else os.environ.get("VRC_PSC_AI_TOKEN", "")
    stop = asyncio.Event()

    async def handler(websocket: Any) -> None:
        session = AIServiceSession(websocket, pipeline, token, trajectory_logger)
        await session.run()

    loop = asyncio.get_running_loop()
    for sig_name in ("SIGINT", "SIGTERM"):
        sig = getattr(signal, sig_name, None)
        if sig is not None:
            try:
                loop.add_signal_handler(sig, stop.set)
            except (NotImplementedError, RuntimeError):
                pass

    try:
        async with serve(handler, host, port, max_size=2 * 1024 * 1024):
            print(f"AI Virtual Photographer service listening on ws://{host}:{port}", flush=True)
            await stop.wait()
    finally:
        pipeline.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="VRC PSC AI Virtual Photographer sidecar")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--token", default=None)
    args = parser.parse_args()
    try:
        asyncio.run(run_server(args.host, args.port, args.token))
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
