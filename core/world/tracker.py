from __future__ import annotations

import dataclasses
from dataclasses import dataclass
from datetime import datetime
import ctypes
from ctypes import wintypes
import os
from pathlib import Path
import re
import subprocess
import sys
import threading
import time
from typing import Callable, Optional


WORLD_ID_PATTERN = r"wrld_[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"


@dataclass(frozen=True)
class WorldInfo:
    world_id: str = ""
    world_name: str = ""
    instance_id: str = ""
    source: str = "none"
    updated_at: str = ""
    is_live: bool = False
    vrchat_running: bool = False

    @property
    def is_known(self) -> bool:
        return bool(self.world_id)

    @property
    def is_private(self) -> bool:
        return "~private(" in self.instance_id


def default_process_checker() -> bool:
    if os.name != "nt":
        return False
    class ProcessEntry32W(ctypes.Structure):
        _fields_ = [
            ("dwSize", wintypes.DWORD),
            ("cntUsage", wintypes.DWORD),
            ("th32ProcessID", wintypes.DWORD),
            ("th32DefaultHeapID", ctypes.c_size_t),
            ("th32ModuleID", wintypes.DWORD),
            ("cntThreads", wintypes.DWORD),
            ("th32ParentProcessID", wintypes.DWORD),
            ("pcPriClassBase", wintypes.LONG),
            ("dwFlags", wintypes.DWORD),
            ("szExeFile", wintypes.WCHAR * 260),
        ]

    kernel32 = ctypes.windll.kernel32
    kernel32.CreateToolhelp32Snapshot.argtypes = [
        wintypes.DWORD,
        wintypes.DWORD,
    ]
    kernel32.CreateToolhelp32Snapshot.restype = ctypes.c_void_p
    kernel32.Process32FirstW.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(ProcessEntry32W),
    ]
    kernel32.Process32FirstW.restype = wintypes.BOOL
    kernel32.Process32NextW.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(ProcessEntry32W),
    ]
    kernel32.Process32NextW.restype = wintypes.BOOL
    kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
    kernel32.CloseHandle.restype = wintypes.BOOL
    snapshot = kernel32.CreateToolhelp32Snapshot(0x00000002, 0)
    invalid_handle = ctypes.c_void_p(-1).value
    if snapshot == invalid_handle or not snapshot:
        return False
    entry = ProcessEntry32W()
    entry.dwSize = ctypes.sizeof(ProcessEntry32W)
    try:
        if not kernel32.Process32FirstW(snapshot, ctypes.byref(entry)):
            return False
        while True:
            if entry.szExeFile.lower() == "vrchat.exe":
                return True
            if not kernel32.Process32NextW(snapshot, ctypes.byref(entry)):
                break
    finally:
        kernel32.CloseHandle(snapshot)
    creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        result = subprocess.run(
            ["tasklist", "/FI", "IMAGENAME eq VRChat.exe", "/NH"],
            capture_output=True,
            text=True,
            timeout=3.0,
            creationflags=creation_flags,
            check=False,
        )
        return "vrchat.exe" in result.stdout.lower()
    except (OSError, subprocess.SubprocessError):
        return False


class VRChatLogWorldTracker:
    RE_JOINING_WORLD = re.compile(
        rf"(?:Joining|Destination fetching:)\s+({WORLD_ID_PATTERN})(?::([^\s]+))?"
    )
    RE_ROOM_NAME = re.compile(
        r"(?:Entering Room|Joining or Creating Room):\s*(.+?)\s*$"
    )
    RE_LEFT_ROOM = re.compile(
        r"(?:OnLeftRoom|Left Room|OnRoomLeft|Left room)"
    )

    def __init__(
        self,
        log_dir: str | Path | None = None,
        *,
        process_checker: Callable[[], bool] | None = None,
        poll_interval_sec: float = 1.0,
    ) -> None:
        self.log_dir = (
            Path(log_dir)
            if log_dir is not None and str(log_dir).strip()
            else self._detect_default_log_dir()
        )
        self.process_checker = process_checker or default_process_checker
        self.poll_interval_sec = max(0.25, float(poll_interval_sec))
        self._current = WorldInfo()
        self._active_log: Path | None = None
        self._offset = 0
        self._pending_name = ""
        self._carry = ""
        self._running = False
        self._thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()
        self._lock = threading.RLock()

    @staticmethod
    def _detect_default_log_dir() -> Path:
        def _safe_exists(path: Path) -> bool:
            try:
                return path.exists()
            except OSError:
                return False

        candidates: list[Path] = []
        local_appdata = os.environ.get("LOCALAPPDATA", "")
        if local_appdata:
            candidates.append(Path(local_appdata) / "Low" / "VRChat" / "VRChat")
            candidates.append(
                Path(local_appdata).parent / "LocalLow" / "VRChat" / "VRChat"
            )
        appdata = os.environ.get("APPDATA", "")
        if appdata:
            candidates.append(
                Path(appdata).parent / "LocalLow" / "VRChat" / "VRChat"
            )
        candidates.append(
            Path.home() / "AppData" / "LocalLow" / "VRChat" / "VRChat"
        )
        return next((path for path in candidates if _safe_exists(path)), candidates[-1])

    def current(self) -> WorldInfo:
        with self._lock:
            return dataclasses.replace(self._current)

    def _set_current(
        self,
        *,
        world_id: str = "",
        world_name: str = "",
        instance_id: str = "",
        source: str,
        is_live: bool,
    ) -> None:
        with self._lock:
            self._current = WorldInfo(
                world_id=world_id,
                world_name=world_name,
                instance_id=instance_id,
                source=source,
                updated_at=datetime.now().isoformat(timespec="seconds"),
                is_live=is_live,
                vrchat_running=is_live,
            )

    def clear(self, *, running: bool = False, source: str = "none") -> None:
        with self._lock:
            self._current = WorldInfo(
                source=source,
                updated_at=datetime.now().isoformat(timespec="seconds"),
                is_live=False,
                vrchat_running=running,
            )
        self._pending_name = ""

    def parse_log_text(self, text: str, *, source: str = "log") -> WorldInfo:
        with self._lock:
            current_id = self._current.world_id
            current_name = self._current.world_name
            current_instance = self._current.instance_id
            for raw_line in text.splitlines():
                line = raw_line.rstrip("\r")
                room_match = self.RE_ROOM_NAME.search(line)
                if room_match:
                    self._pending_name = room_match.group(1).strip()
                    current_name = self._pending_name
                    continue
                join_match = self.RE_JOINING_WORLD.search(line)
                if join_match:
                    current_id = join_match.group(1)
                    current_instance = (join_match.group(2) or "").strip()
                    current_name = self._pending_name
                    continue
                if self.RE_LEFT_ROOM.search(line):
                    current_id = ""
                    current_name = ""
                    current_instance = ""
                    self._pending_name = ""

            if current_id:
                self._current = WorldInfo(
                    world_id=current_id,
                    world_name=current_name,
                    instance_id=current_instance,
                    source=source,
                    updated_at=datetime.now().isoformat(timespec="seconds"),
                    is_live=True,
                    vrchat_running=True,
                )
            else:
                self._current = WorldInfo(
                    source=source,
                    updated_at=datetime.now().isoformat(timespec="seconds"),
                    is_live=False,
                    vrchat_running=True,
                )
            return dataclasses.replace(self._current)

    def _latest_log(self) -> Path | None:
        try:
            files = sorted(
                self.log_dir.glob("output_log_*.txt"),
                key=lambda path: path.stat().st_mtime,
                reverse=True,
            )
        except OSError:
            return None
        return files[0] if files else None

    def _read_new_log_data(self, path: Path) -> str:
        try:
            size = path.stat().st_size
            if path != self._active_log or size < self._offset:
                self._active_log = path
                self._offset = 0
                self._pending_name = ""
                self._carry = ""
            if size == self._offset:
                return ""
            with path.open("rb") as stream:
                stream.seek(self._offset)
                data = stream.read()
            if not data:
                return ""
            self._offset += len(data)
            decoded = self._carry + data.decode("utf-8", errors="replace")
            lines = decoded.splitlines(keepends=True)
            if lines and not lines[-1].endswith(("\n", "\r")):
                self._carry = lines.pop()
            else:
                self._carry = ""
            return "".join(lines)
        except OSError:
            return ""

    def poll(self) -> WorldInfo:
        running = bool(self.process_checker())
        if not running:
            self.clear(running=False)
            self._active_log = None
            self._offset = 0
            self._carry = ""
            return self.current()

        path = self._latest_log()
        if path is None:
            self.clear(running=True, source="waiting_for_log")
            return self.current()
        text = self._read_new_log_data(path)
        if text:
            self.parse_log_text(text, source="local_log")
        else:
            with self._lock:
                current = dataclasses.replace(
                    self._current,
                    vrchat_running=True,
                    is_live=bool(self._current.world_id),
                )
                self._current = current
        return self.current()

    def sample_once(self) -> WorldInfo:
        return self.poll()

    def start(self) -> None:
        if self._running:
            return
        self._running = True
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def _run(self) -> None:
        while not self._stop_event.is_set():
            try:
                self.poll()
            except Exception:
                self.clear(running=False, source="error")
            self._stop_event.wait(self.poll_interval_sec)

    def stop(self) -> None:
        self._running = False
        self._stop_event.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=1.0)
