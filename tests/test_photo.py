from __future__ import annotations

import io
import os
import struct
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from PIL import Image

from core.photo.exif_writer import PhotoMetadataWriter
from core.photo.metadata import PhotoCaptureMetadata
from core.photo.watcher import VRChatPhotoWatcher


def image_bytes(image: Image.Image) -> bytes:
    stream = io.BytesIO()
    image.save(stream, format=image.format or "PNG")
    return stream.getvalue()


def png_idat(data: bytes) -> bytes:
    offset = 8
    result = bytearray()
    while offset + 12 <= len(data):
        length = struct.unpack(">I", data[offset : offset + 4])[0]
        chunk_type = data[offset + 4 : offset + 8]
        payload = data[offset + 8 : offset + 8 + length]
        if chunk_type == b"IDAT":
            result.extend(payload)
        offset += 12 + length
    return bytes(result)


def jpeg_scan_data(data: bytes) -> bytes:
    marker = b"\xff\xda"
    position = data.find(marker)
    return data[position:] if position >= 0 else b""


class PhotoMetadataTests(unittest.TestCase):
    def metadata(self) -> PhotoCaptureMetadata:
        return PhotoCaptureMetadata(
            world_id="wrld_11111111-2222-3333-4444-555555555555",
            world_name="Golden Hour 残照",
            instance_id="12345~private(usr_test)~region(jp)",
            focal_length_mm=85.0,
            aperture_f=2.8,
            exposure_ev=-0.3,
            focus_mode="Manual Focus",
            camera_model="VirtualLens2",
            camera_profile_id="virtual_lens2",
            photographer="Test Photographer",
            copyright="Copyright 2026",
            keywords=["VRChat", "portrait"],
            camera_position=(1.0, 2.0, 3.0),
            camera_rotation=(4.0, 5.0, 6.0),
        )

    def test_png_metadata_without_changing_pixels_or_idat(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "photo.png"
            image = Image.new("RGBA", (48, 32))
            for y in range(32):
                for x in range(48):
                    image.putpixel((x, y), (x * 5 % 256, y * 7 % 256, 90, 255))
            image.save(path, format="PNG")
            before = path.read_bytes()
            before_pixels = Image.open(path).convert("RGBA").tobytes()
            PhotoMetadataWriter.write_metadata(path, self.metadata())
            after = path.read_bytes()
            after_pixels = Image.open(path).convert("RGBA").tobytes()
            self.assertEqual(before_pixels, after_pixels)
            self.assertEqual(png_idat(before), png_idat(after))
            result = PhotoMetadataWriter.read_metadata(path)
            self.assertIn("xmp", result)
            self.assertEqual(result["vrc_metadata"]["world_name"], "Golden Hour 残照")

    def test_jpeg_metadata_without_reencoding_scan_data(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "photo.jpg"
            image = Image.new("RGB", (48, 32), (30, 40, 50))
            image.save(path, format="JPEG", quality=91)
            before = path.read_bytes()
            before_pixels = Image.open(path).tobytes()
            PhotoMetadataWriter.apply(path, self.metadata())
            after = path.read_bytes()
            self.assertEqual(before_pixels, Image.open(path).tobytes())
            self.assertEqual(jpeg_scan_data(before), jpeg_scan_data(after))
            result = PhotoMetadataWriter.read_metadata(path)
            self.assertEqual(result["model"], "VirtualLens2")
            self.assertEqual(result["focal_length_mm"], 85.0)
            self.assertEqual(result["focal_length_35mm_mm"], 85)
            self.assertAlmostEqual(float(result["aperture_f"]), 2.8, places=3)

    def test_35mm_focal_length_uses_current_camera_focal_length(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "fractional-focal.jpg"
            Image.new("RGB", (32, 32), (10, 20, 30)).save(path, format="JPEG")
            metadata = self.metadata()
            metadata.focal_length_mm = 37.6
            PhotoMetadataWriter.write_metadata(path, metadata)

            result = PhotoMetadataWriter.read_metadata(path)
            self.assertEqual(result["focal_length_mm"], 37.6)
            self.assertEqual(result["focal_length_35mm_mm"], 38)

    def test_repeat_write_is_idempotent_for_exif_segments(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "photo.jpg"
            Image.new("RGB", (32, 32), (10, 20, 30)).save(path, format="JPEG")
            metadata = self.metadata()
            PhotoMetadataWriter.write_metadata(path, metadata)
            first = path.read_bytes()
            PhotoMetadataWriter.write_metadata(path, metadata)
            second = path.read_bytes()
            self.assertEqual(first.count(b"Exif\x00\x00"), second.count(b"Exif\x00\x00"))
            self.assertEqual(
                first.count(b"http://ns.adobe.com/xap/1.0/"),
                second.count(b"http://ns.adobe.com/xap/1.0/"),
            )

    def test_watcher_finds_new_photo_inside_existing_month_directory(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            photo_root = Path(temp_dir) / "VRChat"
            month_dir = photo_root / "2026-11"
            month_dir.mkdir(parents=True)
            first = month_dir / "first.png"
            Image.new("RGB", (16, 16), (20, 30, 40)).save(
                first,
                format="PNG",
            )

            watcher = VRChatPhotoWatcher(photo_root)
            watcher.initialize_baseline()
            root_mtime_ns = photo_root.stat().st_mtime_ns
            second = month_dir / "second.png"
            Image.new("RGB", (16, 16), (50, 60, 70)).save(
                second,
                format="PNG",
            )
            # Reproduce the stale cache condition: adding a file inside the
            # month folder does not require the photo root mtime to change.
            os.utime(photo_root, ns=(root_mtime_ns, root_mtime_ns))

            tagged = watcher.scan_once()

            self.assertEqual([path for path, _metadata in tagged], [second])
            result = PhotoMetadataWriter.read_metadata(second)
            self.assertEqual(result["model"], "VRCLens")
            self.assertIn("vrc_metadata", result)

    def test_watcher_freezes_planned_exposure_and_image_size_in_metadata(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            photo_root = Path(temp_dir) / "VRChat"
            photo_root.mkdir()
            context = SimpleNamespace(
                exposure_ev=-0.2962,
                exposure_radial=0.4506333,
            )
            seen_paths: list[Path] = []

            def provider(created_path: Path):
                seen_paths.append(created_path)
                return context

            watcher = VRChatPhotoWatcher(
                photo_root,
                capture_context_provider=provider,
            )
            watcher.initialize_baseline()
            path = photo_root / "bracket.png"
            Image.new("RGB", (48, 32), (20, 30, 40)).save(path, format="PNG")

            tagged = watcher.scan_once()

            self.assertEqual(seen_paths, [path])
            self.assertEqual(len(tagged), 1)
            _path, metadata = tagged[0]
            self.assertEqual(metadata.exposure_ev, -0.2962)
            self.assertEqual(metadata.exposure_radial, 0.4506333)
            self.assertEqual((metadata.image_width, metadata.image_height), (48, 32))
            result = PhotoMetadataWriter.read_metadata(path)
            self.assertAlmostEqual(
                float(result["vrc_metadata"]["exposure_ev"]),
                -0.2962,
                places=4,
            )

    def test_watcher_does_not_report_an_unreadable_new_photo(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            photo_root = Path(temp_dir) / "VRChat"
            photo_root.mkdir()
            watcher = VRChatPhotoWatcher(photo_root)
            watcher.initialize_baseline()
            partial = photo_root / "still-writing.png"
            partial.write_bytes(b"not a complete PNG")

            self.assertEqual(watcher.scan_once(), [])
            self.assertNotIn(partial, watcher._known_files)

    def test_watcher_notifies_on_file_creation_before_image_is_writable(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            photo_root = Path(temp_dir) / "VRChat"
            photo_root.mkdir()
            created: list[Path] = []
            provider_calls: list[Path] = []
            context = SimpleNamespace(
                exposure_ev=0.7,
                exposure_radial=0.616667,
            )

            def provider(path: Path):
                provider_calls.append(path)
                return context

            watcher = VRChatPhotoWatcher(
                photo_root,
                on_photo_created=created.append,
                capture_context_provider=provider,
            )
            watcher.initialize_baseline()
            path = photo_root / "VRChat_2026-12-15_12-00-00.000_7680x4320.png"
            path.touch()

            self.assertEqual(watcher.scan_once(), [])
            self.assertEqual(created, [path])
            self.assertEqual(provider_calls, [path])

            Image.new("RGB", (48, 32), (20, 30, 40)).save(path, format="PNG")
            tagged = watcher.scan_once()
            self.assertEqual(len(tagged), 1)
            self.assertEqual(created, [path])
            self.assertEqual(provider_calls, [path])
            self.assertEqual(tagged[0][1].exposure_ev, 0.7)


if __name__ == "__main__":
    unittest.main()
