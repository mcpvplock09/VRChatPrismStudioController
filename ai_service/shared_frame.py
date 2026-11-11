"""Small, acknowledgement-based shared-memory frame ring for local IPC."""

from __future__ import annotations

import threading
import time
import uuid
from dataclasses import dataclass
from multiprocessing import shared_memory
from typing import Dict, Optional, Tuple

import numpy as np


@dataclass(frozen=True)
class WritableSlot:
    index: int
    name: str


class SharedFrameWriter:
    """Writer side of a three-slot, latest-frame shared-memory ring."""

    def __init__(self, slot_bytes: int, slot_count: int = 3) -> None:
        if slot_bytes <= 0:
            raise ValueError("slot_bytes must be positive")
        if slot_count < 2:
            raise ValueError("slot_count must be at least two")
        session = f"{uuid.uuid4().hex[:12]}"
        self.slot_bytes = int(slot_bytes)
        self._lock = threading.Lock()
        self._memories: Dict[int, shared_memory.SharedMemory] = {}
        self._names: Dict[int, str] = {}
        self._busy: Dict[int, Tuple[int, float]] = {}
        self._closed = False
        for index in range(int(slot_count)):
            name = f"vrcpsc_ai_{session}_{index}"
            memory = shared_memory.SharedMemory(name=name, create=True, size=self.slot_bytes)
            self._memories[index] = memory
            self._names[index] = name

    def acquire_slot(self) -> Optional[WritableSlot]:
        with self._lock:
            if self._closed:
                return None
            for index in range(len(self._memories)):
                if index not in self._busy:
                    return WritableSlot(index=index, name=self._names[index])
            return None

    def write(
        self,
        slot: WritableSlot,
        frame_id: int,
        frame_rgb: np.ndarray,
    ) -> Tuple[int, int, int]:
        rgb = np.asarray(frame_rgb)
        if rgb.dtype != np.uint8 or rgb.ndim != 3 or rgb.shape[2] != 3:
            raise ValueError("frame_rgb must be uint8 RGB with shape HxWx3")
        contiguous = np.ascontiguousarray(rgb)
        payload = memoryview(contiguous).cast("B")
        with self._lock:
            memory = self._memories.get(slot.index)
            if self._closed or memory is None:
                raise RuntimeError("shared-frame writer is closed")
            if payload.nbytes > self.slot_bytes:
                raise ValueError(
                    f"frame requires {payload.nbytes} bytes, slot only has {self.slot_bytes}"
                )
            memory.buf[: payload.nbytes] = payload
            self._busy[slot.index] = (int(frame_id), time.monotonic())
        return int(contiguous.shape[1]), int(contiguous.shape[0]), int(contiguous.shape[2])

    def acknowledge(self, frame_id: int) -> bool:
        with self._lock:
            for index, (busy_frame_id, _created_at) in list(self._busy.items()):
                if busy_frame_id == int(frame_id):
                    del self._busy[index]
                    return True
        return False

    def release_stale(self, max_age_sec: float = 5.0) -> int:
        now = time.monotonic()
        released = 0
        with self._lock:
            for index, (_frame_id, created_at) in list(self._busy.items()):
                if now - created_at >= max_age_sec:
                    del self._busy[index]
                    released += 1
        return released

    def release_all(self) -> None:
        with self._lock:
            self._busy.clear()

    def close(self) -> None:
        with self._lock:
            if self._closed:
                return
            self._closed = True
            self._busy.clear()
            memories = list(self._memories.values())
            self._memories.clear()
            self._names.clear()
        for memory in memories:
            try:
                memory.close()
            finally:
                try:
                    memory.unlink()
                except FileNotFoundError:
                    pass


class SharedFrameReader:
    """Reader side that attaches on demand and keeps a read-only numpy view."""

    def __init__(self) -> None:
        self._memories: Dict[str, shared_memory.SharedMemory] = {}

    def read_rgb(
        self,
        slot_name: str,
        width: int,
        height: int,
        channels: int = 3,
    ) -> np.ndarray:
        if channels not in (3, 4):
            raise ValueError("channels must be 3 or 4")
        expected = int(width) * int(height) * int(channels)
        if expected <= 0:
            raise ValueError("invalid frame dimensions")
        memory = self._memories.get(slot_name)
        if memory is None:
            memory = shared_memory.SharedMemory(name=slot_name, create=False)
            self._memories[slot_name] = memory
        if expected > len(memory.buf):
            raise ValueError("shared-memory slot is smaller than the declared frame")
        raw = np.frombuffer(memory.buf, dtype=np.uint8, count=expected)
        shaped = raw.reshape((int(height), int(width), int(channels)))
        return np.array(shaped[:, :, :3], dtype=np.uint8, copy=True, order="C")

    def close(self) -> None:
        memories = list(self._memories.values())
        self._memories.clear()
        for memory in memories:
            try:
                memory.close()
            except Exception:
                pass
