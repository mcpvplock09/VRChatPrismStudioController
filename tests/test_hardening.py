from __future__ import annotations

from pathlib import Path
import socket
import tempfile
import time
import unittest

from core.camera.controller import CameraController
from core.camera.osc_codec import decode_osc_packet, encode_osc_bundle, encode_osc_message
from core.config.schema import OscConfig
from core.config.store import ConfigStore
from plugins.decovision.store import FavoritesRepository
from plugins.decovision.manifest import PARAMETERS


class RecordingSocket:
    def __init__(self) -> None:
        self.payloads: list[bytes] = []

    def sendto(self, payload: bytes, _target: object) -> int:
        self.payloads.append(payload)
        return len(payload)

    def close(self) -> None:
        pass


class OscCodecHardeningTests(unittest.TestCase):
    def test_bundle_round_trip_preserves_messages(self) -> None:
        messages = [
            ("/avatar/parameters/ps_x", (1.5,)),
            ("/avatar/parameters/ps_flag", (True,)),
            ("/avatar/parameters/ps_label", ("hello",)),
        ]
        packet = encode_osc_bundle(messages)
        decoded = decode_osc_packet(packet)
        self.assertEqual(len(decoded), 3)
        self.assertEqual(decoded[0][0], "/avatar/parameters/ps_x")
        self.assertAlmostEqual(decoded[0][1][0], 1.5)
        self.assertEqual(decoded[1][1], [True])
        self.assertEqual(decoded[2][1], ["hello"])

    def test_truncated_float_packet_raises_value_error(self) -> None:
        packet = encode_osc_message("/test/value", 1.25)
        with self.assertRaises(ValueError):
            decode_osc_packet(packet[:-2])

    def test_truncated_bundle_is_ignored(self) -> None:
        self.assertEqual(decode_osc_packet(b"#bundle\x00\x00"), [])

    def test_blob_with_invalid_size_is_rejected(self) -> None:
        payload = (
            b"/test/blob\x00\x00"
            + b",b\x00\x00\x00\x00"
            + (-1).to_bytes(4, "big", signed=True)
        )
        with self.assertRaises(ValueError):
            decode_osc_packet(payload)


class CameraTransmitterTests(unittest.TestCase):
    def _controller_with_recorder(self) -> tuple[CameraController, RecordingSocket]:
        controller = CameraController(sender_port=0, listen_port=0)
        controller._tx_sock.close()
        recorder = RecordingSocket()
        controller._tx_sock = recorder  # type: ignore[assignment]
        return controller, recorder

    def test_queued_pose_sends_single_bundle(self) -> None:
        controller, recorder = self._controller_with_recorder()
        try:
            controller.apply_mouse_look(12.0, -4.0, send_now=False)
            deadline = time.monotonic() + 2.0
            while not recorder.payloads and time.monotonic() < deadline:
                time.sleep(0.01)
            self.assertEqual(len(recorder.payloads), 1)
            decoded = decode_osc_packet(recorder.payloads[0])
            self.assertIn("/avatar/parameters/ps_x", [addr for addr, _ in decoded])
        finally:
            controller.stop()

    def test_stop_flushes_pending_pose(self) -> None:
        controller, recorder = self._controller_with_recorder()
        controller.apply_mouse_look(5.0, 0.0, send_now=False)
        controller.stop()
        self.assertGreaterEqual(len(recorder.payloads), 1)

    def test_malformed_packet_does_not_kill_listener(self) -> None:
        controller = CameraController(
            sender_port=0,
            listen_port=0,
        )
        try:
            controller.start_listener()
            self.assertIsNotNone(controller._rx_sock)
            rx_sock = controller._rx_sock
            port = rx_sock.getsockname()[1]
            sender = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            try:
                sender.sendto(
                    b"/x\x00\x00\x00,f\x00\x00\x00",
                    ("127.0.0.1", port),
                )
                sender.sendto(
                    encode_osc_message("/avatar/parameters/ps_x", 7.0),
                    ("127.0.0.1", port),
                )
                deadline = time.monotonic() + 2.0
                while time.monotonic() < deadline:
                    if controller.snapshot().pos_x == 7.0:
                        break
                    time.sleep(0.01)
                self.assertEqual(controller.snapshot().pos_x, 7.0)
                self.assertTrue(controller._rx_thread.is_alive())
            finally:
                sender.close()
        finally:
            controller.stop()


class ConfigSanitizationTests(unittest.TestCase):
    def test_invalid_backup_redacts_secret_keys(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "config.json"
            path.write_text(
                '{"vrchat_password": "secret-value", "schema_version": "abc"}',
                encoding="utf-8",
            )
            store = ConfigStore(path)
            store.load()
            self.assertIsNotNone(store.last_backup_path)
            backup = store.last_backup_path.read_text(encoding="utf-8")
            self.assertNotIn("secret-value", backup)
            self.assertNotIn("vrchat_password", backup)

    def test_unparseable_config_gets_redacted_stub(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "config.json"
            path.write_text('{"vrchat_password": "secret-value"', encoding="utf-8")
            store = ConfigStore(path)
            store.load()
            self.assertIsNotNone(store.last_backup_path)
            backup = store.last_backup_path.read_text(encoding="utf-8")
            self.assertNotIn("secret-value", backup)

    def test_invalid_ip_falls_back_to_loopback(self) -> None:
        config = OscConfig.from_dict(
            {
                "sender_ip": "not-an-ip",
                "listen_ip": "0.0.0.0",
                "sender_port": 9000,
                "listen_port": 9001,
            }
        )
        self.assertEqual(config.sender_ip, "127.0.0.1")
        self.assertEqual(config.listen_ip, "0.0.0.0")


class FavoritesImportGuardTests(unittest.TestCase):
    def test_oversized_import_is_rejected(self) -> None:
        sample = {
            param.key: (False if param.kind == "bool" else 0.5)
            for param in PARAMETERS
        }
        items = []
        for index in range(501):
            items.append(
                {
                    "id": f"id-{index}",
                    "name": f"Name {index}",
                    "values": dict(sample),
                    "created_at": "2026-01-01T00:00:00Z",
                    "updated_at": "2026-01-01T00:00:00Z",
                }
            )
        with tempfile.TemporaryDirectory() as temp_dir:
            repo = FavoritesRepository(Path(temp_dir) / "favorites.json")
            with self.assertRaises(ValueError):
                repo.import_payload(
                    {
                        "schema_version": 1,
                        "plugin_id": "decovision",
                        "plugin_version": "1.3.5b",
                        "favorites": items,
                    }
                )


if __name__ == "__main__":
    unittest.main()
