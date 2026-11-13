from __future__ import annotations

import os
from pathlib import Path
import tempfile
import time
import unittest

from core.world.tracker import VRChatLogWorldTracker


PRIVATE_LINES = """
2026.11.14 01:05:09 Destination fetching: wrld_aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee:12345~private(usr_11111111-1111-1111-1111-111111111111)~region(jp)
2026.11.14 01:05:11 Entering Room: Private 世界
2026.11.14 01:05:11 Joining wrld_aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee:12345~private(usr_11111111-1111-1111-1111-111111111111)~region(jp)
2026.11.14 01:05:11 Joining or Creating Room: Private 世界
"""

PUBLIC_LINES = """
2026.11.14 01:06:00 Destination fetching: wrld_11111111-2222-3333-4444-555555555555:54321~group(grp_aaaaaaaa-1111-2222-3333-444444444444)~groupAccessType(public)~region(us)
2026.11.14 01:06:01 Entering Room: Public World
2026.11.14 01:06:01 Joining wrld_11111111-2222-3333-4444-555555555555:54321~group(grp_aaaaaaaa-1111-2222-3333-444444444444)~groupAccessType(public)~region(us)
2026.11.14 01:06:01 Joining or Creating Room: Public World
"""


class WorldTests(unittest.TestCase):
    def test_private_and_public_worlds_from_local_log(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            log = root / "output_log_2026-11-14_01-00-00.txt"
            log.write_text(PRIVATE_LINES, encoding="utf-8")
            tracker = VRChatLogWorldTracker(
                root, process_checker=lambda: True, poll_interval_sec=0.1
            )
            private = tracker.poll()
            self.assertEqual(private.world_name, "Private 世界")
            self.assertTrue(private.is_private)
            self.assertTrue(private.is_live)

            log.write_text(PRIVATE_LINES + PUBLIC_LINES, encoding="utf-8")
            public = tracker.poll()
            self.assertEqual(public.world_name, "Public World")
            self.assertFalse(public.is_private)
            self.assertEqual(
                public.world_id, "wrld_11111111-2222-3333-4444-555555555555"
            )

    def test_vrchat_closed_clears_world(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            (root / "output_log_1.txt").write_text(PUBLIC_LINES, encoding="utf-8")
            running = [True]
            tracker = VRChatLogWorldTracker(
                root, process_checker=lambda: running[0], poll_interval_sec=0.1
            )
            self.assertTrue(tracker.poll().is_live)
            running[0] = False
            result = tracker.poll()
            self.assertFalse(result.vrchat_running)
            self.assertFalse(result.is_live)
            self.assertEqual(result.world_id, "")

    def test_entry_beyond_old_768kb_tail_is_found(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            log = root / "output_log_large.txt"
            log.write_text(
                PUBLIC_LINES + ("Debug filler line\n" * 100000),
                encoding="utf-8",
            )
            tracker = VRChatLogWorldTracker(
                root, process_checker=lambda: True, poll_interval_sec=0.1
            )
            self.assertEqual(tracker.poll().world_name, "Public World")

    def test_log_rotation_is_detected(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            first = root / "output_log_1.txt"
            first.write_text(PRIVATE_LINES, encoding="utf-8")
            tracker = VRChatLogWorldTracker(
                root, process_checker=lambda: True, poll_interval_sec=0.1
            )
            tracker.poll()
            second = root / "output_log_2.txt"
            second.write_text(PUBLIC_LINES, encoding="utf-8")
            now = time.time() + 5
            os.utime(second, (now, now))
            rotated = tracker.poll()
            self.assertEqual(rotated.world_name, "Public World")


if __name__ == "__main__":
    unittest.main()
