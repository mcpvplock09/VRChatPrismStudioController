"""Threaded WebSocket client and shared-memory frame publisher for VRC PSC."""

from __future__ import annotations

import asyncio
import json
import os
import threading
import time
from typing import Any, Callable, Dict, Optional

import numpy as np

from .protocol import CameraSnapshot, FrameMessage, decode_message, make_message
from .shared_frame import SharedFrameWriter


class AIServiceClient:
    """Non-blocking local sidecar client. Safe to leave disabled."""

    def __init__(
        self,
        url: Optional[str] = None,
        token: Optional[str] = None,
        frame_hz: Optional[float] = None,
        max_frame_width: int = 960,
        max_frame_height: int = 720,
        on_message: Optional[Callable[[Dict[str, Any]], None]] = None,
        on_status: Optional[Callable[[str, bool], None]] = None,
    ) -> None:
        self.url = url or os.environ.get("VRC_PSC_AI_WS_URL", "ws://127.0.0.1:8765")
        self.token = token if token is not None else os.environ.get("VRC_PSC_AI_TOKEN", "")
        self.frame_hz = max(
            0.2,
            float(frame_hz or os.environ.get("VRC_PSC_AI_FRAME_HZ", "5.0")),
        )
        self.max_frame_width = max(224, int(max_frame_width))
        self.max_frame_height = max(224, int(max_frame_height))
        self.on_message = on_message
        self.on_status = on_status

        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._outbound: Optional[asyncio.Queue[Dict[str, Any]]] = None
        self._connected = threading.Event()
        self._state_lock = threading.Lock()
        self._last_frame_at = 0.0
        self._frame_id = 0
        self._mode = "manual"
        self._sender = ""
        self._writer = SharedFrameWriter(
            slot_bytes=self.max_frame_width * self.max_frame_height * 3,
            slot_count=3,
        )

    @property
    def is_running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    @property
    def is_connected(self) -> bool:
        return self._connected.is_set()

    def _emit_status(self, message: str, connected: Optional[bool] = None) -> None:
        is_connected = self.is_connected if connected is None else bool(connected)
        if self.on_status is not None:
            try:
                self.on_status(message, is_connected)
            except Exception:
                pass

    def start(self) -> None:
        if self.is_running:
            return
        self._stop_event.clear()
        self._thread = threading.Thread(
            target=self._thread_main,
            name="AIServiceClient",
            daemon=True,
        )
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        self._connected.clear()
        self._writer.release_all()
        loop = self._loop
        queue = self._outbound
        if loop is not None and queue is not None:
            try:
                loop.call_soon_threadsafe(queue.put_nowait, make_message("event", event="stop"))
            except Exception:
                pass
        thread = self._thread
        if thread is not None and thread.is_alive():
            thread.join(timeout=2.0)
        self._thread = None
        self._writer.release_all()

    def close(self) -> None:
        self.stop()
        self._writer.close()

    def set_mode(self, mode: str) -> None:
        with self._state_lock:
            self._mode = str(mode).lower()
        self._queue_message(make_message("set_mode", mode=self._mode))

    def send_event(self, event: str, **payload: Any) -> bool:
        return self._queue_message(make_message("event", event=str(event), **payload))

    def request_deep_score(self, prompt: str = "") -> bool:
        return self._queue_message(
            make_message("deep_score_request", prompt=str(prompt))
        )

    def set_sender(self, sender: str) -> None:
        with self._state_lock:
            self._sender = str(sender)

    def _queue_message(self, message: Dict[str, Any]) -> bool:
        loop = self._loop
        queue = self._outbound
        if loop is None or queue is None or self._stop_event.is_set():
            return False
        try:
            loop.call_soon_threadsafe(self._enqueue_latest, message)
            return True
        except RuntimeError:
            return False

    def _enqueue_latest(self, message: Dict[str, Any]) -> None:
        queue = self._outbound
        if queue is None:
            return
        if queue.full():
            try:
                queue.get_nowait()
            except asyncio.QueueEmpty:
                pass
        try:
            queue.put_nowait(message)
        except asyncio.QueueFull:
            pass

    @staticmethod
    def _prepare_frame(
        frame_rgb: np.ndarray,
        max_width: int,
        max_height: int,
    ) -> np.ndarray:
        rgb = np.asarray(frame_rgb)
        if rgb.ndim != 3 or rgb.shape[2] < 3:
            raise ValueError("frame must be HxWx3 RGB")
        rgb = np.ascontiguousarray(rgb[:, :, :3], dtype=np.uint8)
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

    def publish_frame(
        self,
        frame_rgb: np.ndarray,
        camera: CameraSnapshot,
        sender: str = "",
    ) -> bool:
        if not self.is_connected or self._stop_event.is_set():
            return False
        now = time.monotonic()
        min_interval = 1.0 / self.frame_hz
        if now - self._last_frame_at < min_interval:
            return False
        self._last_frame_at = now
        self._writer.release_stale(max_age_sec=5.0)
        slot = self._writer.acquire_slot()
        if slot is None:
            return False
        try:
            prepared = self._prepare_frame(
                frame_rgb,
                self.max_frame_width,
                self.max_frame_height,
            )
            original_height, original_width = np.asarray(frame_rgb).shape[:2]
            with self._state_lock:
                self._frame_id += 1
                frame_id = self._frame_id
                mode = self._mode
                active_sender = sender or self._sender
            width, height, channels = self._writer.write(slot, frame_id, prepared)
            frame = FrameMessage(
                frame_id=frame_id,
                capture_ts=time.time(),
                camera_state_seq=time.monotonic_ns() // 1_000_000,
                slot_name=slot.name,
                slot_index=slot.index,
                width=width,
                height=height,
                channels=channels,
                original_width=original_width,
                original_height=original_height,
                sender=active_sender,
                camera=camera,
                mode=mode,
            )
            if self._queue_message(make_message("frame", frame=frame.to_dict())):
                return True
            self._writer.acknowledge(frame_id)
        except Exception:
            self._writer.release_all()
        return False

    def _thread_main(self) -> None:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        self._loop = loop
        try:
            loop.run_until_complete(self._run())
        finally:
            self._connected.clear()
            self._writer.release_all()
            self._outbound = None
            self._loop = None
            try:
                loop.close()
            except Exception:
                pass

    async def _run(self) -> None:
        import websockets

        self._outbound = asyncio.Queue(maxsize=32)
        backoff = 0.25
        while not self._stop_event.is_set():
            try:
                async with websockets.connect(
                    self.url,
                    max_size=2 * 1024 * 1024,
                    open_timeout=3.0,
                    close_timeout=1.0,
                ) as websocket:
                    await websocket.send(
                        json.dumps(
                            make_message(
                                "hello",
                                client="VRChatPrismStudioController",
                                supports_shared_memory=True,
                                token=self.token,
                            ),
                            ensure_ascii=False,
                        )
                    )
                    self._connected.set()
                    self._emit_status(f"AI service connected: {self.url}", True)
                    backoff = 0.25
                    sender = asyncio.create_task(self._send_loop(websocket))
                    receiver = asyncio.create_task(self._receive_loop(websocket))
                    stopper = asyncio.create_task(self._wait_for_stop())
                    done, pending = await asyncio.wait(
                        {sender, receiver, stopper},
                        return_when=asyncio.FIRST_COMPLETED,
                    )
                    for task in pending:
                        task.cancel()
                    await asyncio.gather(*pending, return_exceptions=True)
                    for task in done:
                        try:
                            task.result()
                        except asyncio.CancelledError:
                            pass
                        except Exception as exc:
                            self._emit_status(f"AI service error: {type(exc).__name__}: {exc}", False)
            except asyncio.CancelledError:
                break
            except Exception as exc:
                self._emit_status(f"AI service unavailable: {type(exc).__name__}: {exc}", False)
            finally:
                self._connected.clear()
                self._writer.release_all()
            if self._stop_event.wait(backoff):
                break
            backoff = min(5.0, backoff * 1.8)

    async def _wait_for_stop(self) -> None:
        while not self._stop_event.is_set():
            await asyncio.sleep(0.1)

    async def _send_loop(self, websocket: Any) -> None:
        queue = self._outbound
        if queue is None:
            return
        while not self._stop_event.is_set():
            message = await queue.get()
            if message.get("type") == "event" and message.get("payload", {}).get("event") == "stop":
                return
            await websocket.send(json.dumps(message, ensure_ascii=False))

    async def _receive_loop(self, websocket: Any) -> None:
        async for raw in websocket:
            try:
                message = json.loads(raw)
                message_type, payload = decode_message(message)
                if message_type == "frame_ack":
                    self._writer.acknowledge(int(payload.get("frame_id") or 0))
                    continue
                if self.on_message is not None:
                    self.on_message({"type": message_type, "payload": payload})
            except Exception:
                continue
