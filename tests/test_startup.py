from __future__ import annotations

import threading
import time
import unittest

from core.startup.service_state import ServiceState
from core.startup.task_runner import BackgroundTaskManager


class StartupTests(unittest.TestCase):
    def test_background_result_is_drained_on_caller_thread(self) -> None:
        manager = BackgroundTaskManager()
        caller = threading.get_ident()
        observed: list[int] = []
        manager.submit(
            "model",
            lambda: (time.sleep(0.05), "ok")[1],
        )
        deadline = time.time() + 2.0
        while time.time() < deadline:
            manager.drain(lambda _result: observed.append(threading.get_ident()))
            if observed:
                break
            time.sleep(0.01)
        self.assertEqual(observed, [caller])
        self.assertEqual(manager.state("model"), ServiceState.READY)

    def test_error_is_captured(self) -> None:
        manager = BackgroundTaskManager()
        results = []
        manager.submit("broken", lambda: 1 / 0)
        deadline = time.time() + 2.0
        while time.time() < deadline:
            manager.drain(results.append)
            if results:
                break
            time.sleep(0.01)
        self.assertEqual(len(results), 1)
        self.assertIsInstance(results[0].error, ZeroDivisionError)
        self.assertEqual(manager.state("broken"), ServiceState.ERROR)


if __name__ == "__main__":
    unittest.main()
