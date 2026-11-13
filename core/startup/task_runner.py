from __future__ import annotations

from dataclasses import dataclass
import threading
import time
import uuid
from typing import Any, Callable

from core.startup.service_state import ServiceState


@dataclass
class TaskResult:
    job_id: str
    name: str
    success: bool
    value: Any = None
    error: BaseException | None = None
    elapsed_ms: float = 0.0


class BackgroundTaskManager:
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._results: list[TaskResult] = []
        self._states: dict[str, ServiceState] = {}
        self._cancelled = False
        self._threads: set[threading.Thread] = set()

    @property
    def cancelled(self) -> bool:
        with self._lock:
            return self._cancelled

    def state(self, name: str) -> ServiceState:
        with self._lock:
            return self._states.get(name, ServiceState.PENDING)

    def set_state(self, name: str, state: ServiceState) -> None:
        with self._lock:
            self._states[name] = state

    def submit(
        self,
        name: str,
        function: Callable[[], Any],
        *,
        on_success: Callable[[Any], None] | None = None,
        on_error: Callable[[BaseException], None] | None = None,
    ) -> str:
        job_id = uuid.uuid4().hex
        self.set_state(name, ServiceState.LOADING)

        def run() -> None:
            started = time.perf_counter()
            try:
                value = function()
                result = TaskResult(
                    job_id,
                    name,
                    True,
                    value=value,
                    elapsed_ms=(time.perf_counter() - started) * 1000.0,
                )
            except BaseException as exc:
                result = TaskResult(
                    job_id,
                    name,
                    False,
                    error=exc,
                    elapsed_ms=(time.perf_counter() - started) * 1000.0,
                )
            with self._lock:
                current = threading.current_thread()
                self._threads.discard(current)
                if self._cancelled:
                    return
                self._results.append(result)
                self._states[name] = (
                    ServiceState.READY if result.success else ServiceState.ERROR
                )

        thread = threading.Thread(target=run, name=f"vrcpsc-{name}", daemon=True)
        with self._lock:
            self._threads.add(thread)
        thread.start()
        return job_id

    def drain(
        self,
        handler: Callable[[TaskResult], None],
    ) -> None:
        with self._lock:
            if self._cancelled:
                return
            results = self._results
            self._results = []
        for result in results:
            handler(result)

    def cancel_all(self, timeout_sec: float = 0.5) -> None:
        with self._lock:
            self._cancelled = True
            threads = list(self._threads)
            self._results.clear()
        deadline = time.perf_counter() + max(0.0, timeout_sec)
        for thread in threads:
            remaining = deadline - time.perf_counter()
            if remaining <= 0:
                break
            thread.join(timeout=remaining)
