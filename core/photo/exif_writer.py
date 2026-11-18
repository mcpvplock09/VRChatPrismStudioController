from __future__ import annotations

import html
import math
import os
from pathlib import Path
import shutil
import struct
import tempfile
from typing import Any, Iterable
import zlib

from PIL import Image

from core.photo.metadata import PhotoCaptureMetadata


SOFTWARE_NAME = "VRChat Prism Studio Controller 2.4.0"
XMP_NAMESPACE = "https://github.com/mcpvplock09/VRChatPrismStudioController/ns/1.0/"


def _ascii(value: str) -> bytes:
    return value.encode("ascii", errors="replace") + b"\x00"


def _rational(value: float, denominator: int = 1000) -> bytes:
    return struct.pack(
        "<II",
        max(0, int(round(float(value) * denominator))),
        denominator,
    )


def _srational(value: float, denominator: int = 1000) -> bytes:
    return struct.pack(
        "<ii",
        int(round(float(value) * denominator)),
        denominator,
    )


class PhotoMetadataWriter:
    TAG_IMAGE_DESCRIPTION = 0x010E
    TAG_MAKE = 0x010F
    TAG_MODEL = 0x0110
    TAG_SOFTWARE = 0x0131
    TAG_DATETIME = 0x0132
    TAG_ARTIST = 0x013B
    TAG_COPYRIGHT = 0x8298
    TAG_EXIF_IFD_POINTER = 0x8769

    TAG_COLOR_SPACE = 0xA001
    TAG_PIXEL_X = 0xA002
    TAG_PIXEL_Y = 0xA003
    TAG_FNUMBER = 0x829D
    TAG_EXIF_VERSION = 0x9000
    TAG_DATETIME_ORIGINAL = 0x9003
    TAG_DATETIME_DIGITIZED = 0x9004
    TAG_OFFSET_TIME_ORIGINAL = 0x9010
    TAG_EXPOSURE_BIAS_VALUE = 0x9204
    TAG_MAX_APERTURE_VALUE = 0x9205
    TAG_FOCAL_LENGTH = 0x920A
    TAG_USER_COMMENT = 0x9286
    TAG_FOCAL_LENGTH_35MM = 0xA405
    TAG_LENS_SPECIFICATION = 0xA432
    TAG_LENS_MAKE = 0xA433
    TAG_LENS_MODEL = 0xA434

    @staticmethod
    def _pack_ifd(
        entries: list[tuple[int, int, int, bytes]],
        data_start_offset: int,
    ) -> tuple[bytes, bytes]:
        entries = sorted(entries, key=lambda item: item[0])
        header = [struct.pack("<H", len(entries))]
        data_blobs: list[bytes] = []
        current_offset = data_start_offset
        for tag, field_type, count, raw in entries:
            if len(raw) <= 4:
                value = raw.ljust(4, b"\x00")
                header.append(struct.pack("<HHII", tag, field_type, count, struct.unpack("<I", value)[0]))
            else:
                header.append(struct.pack("<HHII", tag, field_type, count, current_offset))
                if len(raw) % 2:
                    raw += b"\x00"
                data_blobs.append(raw)
                current_offset += len(raw)
        header.append(struct.pack("<I", 0))
        return b"".join(header), b"".join(data_blobs)

    @classmethod
    def build_exif_bytes(cls, meta: PhotoCaptureMetadata) -> bytes:
        def ascii_entry(tag: int, value: str) -> tuple[int, int, int, bytes]:
            payload = _ascii(value)
            return tag, 2, len(payload), payload

        def short_entry(tag: int, value: int) -> tuple[int, int, int, bytes]:
            return tag, 3, 1, struct.pack("<H", max(0, min(65535, int(value))))

        def long_entry(tag: int, value: int) -> tuple[int, int, int, bytes]:
            return tag, 4, 1, struct.pack("<I", max(0, int(value)))

        focal = max(1.0, float(meta.focal_length_mm))
        aperture = max(0.01, float(meta.aperture_f))
        apex_aperture = max(0.0, 2.0 * math.log2(aperture))
        dimensions = (
            long_entry(cls.TAG_PIXEL_X, meta.image_width)
            if meta.image_width
            else None
        )
        width_entry = [dimensions] if dimensions else []
        height_entry = (
            [long_entry(cls.TAG_PIXEL_Y, meta.image_height)]
            if meta.image_height
            else []
        )

        ifd0_entries: list[tuple[int, int, int, bytes]] = [
            ascii_entry(
                cls.TAG_IMAGE_DESCRIPTION,
                f"{meta.camera_make} {meta.camera_model} | {focal:.1f}mm f/{aperture:.2f}",
            ),
            ascii_entry(cls.TAG_MAKE, meta.camera_make),
            ascii_entry(cls.TAG_MODEL, meta.camera_model),
            ascii_entry(cls.TAG_SOFTWARE, SOFTWARE_NAME),
            ascii_entry(cls.TAG_DATETIME, meta.captured_at),
        ]
        if meta.photographer:
            ifd0_entries.append(ascii_entry(cls.TAG_ARTIST, meta.photographer))
        if meta.copyright:
            ifd0_entries.append(ascii_entry(cls.TAG_COPYRIGHT, meta.copyright))
        if meta.image_width or meta.image_height:
            ifd0_entries.extend(width_entry)
            ifd0_entries.extend(height_entry)

        user_comment = b"ASCII\x00\x00\x00" + meta.to_json().encode("ascii")
        lens_spec = (
            _rational(focal)
            + _rational(focal)
            + _rational(aperture)
            + _rational(aperture)
        )
        sub_entries: list[tuple[int, int, int, bytes]] = [
            (cls.TAG_FNUMBER, 5, 1, _rational(aperture)),
            (cls.TAG_EXIF_VERSION, 7, 4, b"0232"),
            ascii_entry(cls.TAG_DATETIME_ORIGINAL, meta.captured_at),
            ascii_entry(cls.TAG_DATETIME_DIGITIZED, meta.captured_at),
            ascii_entry(cls.TAG_OFFSET_TIME_ORIGINAL, meta.timezone_offset),
            (
                cls.TAG_EXPOSURE_BIAS_VALUE,
                10,
                1,
                _srational(meta.exposure_ev),
            ),
            (cls.TAG_MAX_APERTURE_VALUE, 5, 1, _rational(apex_aperture)),
            (cls.TAG_FOCAL_LENGTH, 5, 1, _rational(focal)),
            short_entry(cls.TAG_FOCAL_LENGTH_35MM, round(focal)),
            (cls.TAG_USER_COMMENT, 7, len(user_comment), user_comment),
            (cls.TAG_LENS_SPECIFICATION, 5, 4, lens_spec),
            ascii_entry(cls.TAG_LENS_MAKE, meta.camera_make),
            ascii_entry(cls.TAG_LENS_MODEL, f"{meta.camera_model} virtual lens"),
            short_entry(cls.TAG_COLOR_SPACE, 1),
        ]
        num_ifd0 = len(ifd0_entries) + 1
        ifd0_header_len = 2 + num_ifd0 * 12 + 4
        ifd0_data_start = 8 + ifd0_header_len
        _, dummy_data = cls._pack_ifd(
            ifd0_entries
            + [(cls.TAG_EXIF_IFD_POINTER, 4, 1, struct.pack("<I", 0))],
            ifd0_data_start,
        )
        sub_ifd_offset = ifd0_data_start + len(dummy_data)
        ifd0_header, ifd0_data = cls._pack_ifd(
            ifd0_entries
            + [(cls.TAG_EXIF_IFD_POINTER, 4, 1, struct.pack("<I", sub_ifd_offset))],
            ifd0_data_start,
        )
        sub_data_start = sub_ifd_offset + 2 + len(sub_entries) * 12 + 4
        sub_header, sub_data = cls._pack_ifd(sub_entries, sub_data_start)
        tiff = b"II" + struct.pack("<HI", 42, 8)
        return b"Exif\x00\x00" + tiff + ifd0_header + ifd0_data + sub_header + sub_data

    @staticmethod
    def build_xmp_xml(meta: PhotoCaptureMetadata) -> str:
        def esc(value: Any) -> str:
            return html.escape(str(value), quote=True)

        focal = max(1.0, float(meta.focal_length_mm))
        create_date = meta.captured_at.replace(":", "-", 2).replace(" ", "T")
        keywords = "".join(
            f"<rdf:li>{esc(keyword)}</rdf:li>" for keyword in meta.keywords
        )
        creator = (
            f"<dc:creator><rdf:Seq><rdf:li>{esc(meta.photographer)}</rdf:li></rdf:Seq></dc:creator>"
            if meta.photographer
            else ""
        )
        rights = (
            f'<dc:rights><rdf:Alt><rdf:li xml:lang="x-default">{esc(meta.copyright)}</rdf:li></rdf:Alt></dc:rights>'
            if meta.copyright
            else ""
        )
        subject = (
            f"<dc:subject><rdf:Bag>{keywords}</rdf:Bag></dc:subject>"
            if keywords
            else ""
        )
        title = meta.world_name or meta.world_id or "VRChat photograph"
        return (
            '<?xpacket begin="\ufeff" id="W5M0MpCehiHzreSzNTczkc9d"?>'
            '<x:xmpmeta xmlns:x="adobe:ns:meta/">'
            '<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">'
            '<rdf:Description rdf:about="" '
            'xmlns:tiff="http://ns.adobe.com/tiff/1.0/" '
            'xmlns:exif="http://ns.adobe.com/exif/1.0/" '
            'xmlns:aux="http://ns.adobe.com/exif/1.0/aux/" '
            'xmlns:xmp="http://ns.adobe.com/xap/1.0/" '
            'xmlns:dc="http://purl.org/dc/elements/1.1/" '
            f'xmlns:vrc="{XMP_NAMESPACE}">'
            f"<xmp:CreatorTool>{SOFTWARE_NAME}</xmp:CreatorTool>"
            f"<xmp:CreateDate>{create_date}{meta.timezone_offset[:3]}:{meta.timezone_offset[3:]}</xmp:CreateDate>"
            f"<tiff:Make>{esc(meta.camera_make)}</tiff:Make>"
            f"<tiff:Model>{esc(meta.camera_model)}</tiff:Model>"
            f"<exif:DateTimeOriginal>{meta.captured_at}</exif:DateTimeOriginal>"
            f"<exif:OffsetTimeOriginal>{esc(meta.timezone_offset)}</exif:OffsetTimeOriginal>"
            f"<exif:FNumber>{meta.aperture_f:.4f}</exif:FNumber>"
            f"<exif:FocalLength>{meta.focal_length_mm:.4f}</exif:FocalLength>"
            f"<exif:FocalLengthIn35mmFilm>{round(focal)}</exif:FocalLengthIn35mmFilm>"
            f"<exif:ExposureBiasValue>{meta.exposure_ev:.3f}</exif:ExposureBiasValue>"
            f"<aux:Lens>{esc(meta.camera_model)} virtual lens</aux:Lens>"
            f"<dc:title><rdf:Alt><rdf:li xml:lang=\"x-default\">{esc(title)}</rdf:li></rdf:Alt></dc:title>"
            + creator
            + subject
            + rights
            + f"<vrc:WorldID>{esc(meta.world_id)}</vrc:WorldID>"
            f"<vrc:WorldName>{esc(meta.world_name)}</vrc:WorldName>"
            f"<vrc:InstanceID>{esc(meta.instance_id)}</vrc:InstanceID>"
            f"<vrc:FocusMode>{esc(meta.focus_mode)}</vrc:FocusMode>"
            "<vrc:OSC>"
            f"<vrc:ZoomRadial>{meta.zoom_radial:.4f}</vrc:ZoomRadial>"
            f"<vrc:ApertureRadial>{meta.aperture_radial:.4f}</vrc:ApertureRadial>"
            f"<vrc:ExposureRadial>{meta.exposure_radial:.4f}</vrc:ExposureRadial>"
            f"<vrc:FocusRadial>{meta.focus_radial:.4f}</vrc:FocusRadial>"
            "</vrc:OSC>"
            "</rdf:Description></rdf:RDF></x:xmpmeta>"
            '<?xpacket end="w"?>'
        )

    @staticmethod
    def _png_chunk(chunk_type: bytes, payload: bytes) -> bytes:
        crc = zlib.crc32(chunk_type)
        crc = zlib.crc32(payload, crc) & 0xFFFFFFFF
        return (
            struct.pack(">I", len(payload))
            + chunk_type
            + payload
            + struct.pack(">I", crc)
        )

    @staticmethod
    def _iter_png_chunks(data: bytes) -> Iterable[tuple[bytes, bytes]]:
        offset = 8
        while offset + 12 <= len(data):
            length = struct.unpack(">I", data[offset : offset + 4])[0]
            chunk_type = data[offset + 4 : offset + 8]
            payload_end = offset + 8 + length
            if payload_end + 4 > len(data):
                raise ValueError("truncated PNG chunk")
            yield chunk_type, data[offset + 8 : payload_end]
            offset = payload_end + 4

    @classmethod
    def _inject_png_metadata(
        cls,
        raw: bytes,
        exif_payload: bytes,
        xmp_xml: str,
    ) -> bytes:
        xmp_payload = (
            b"XML:com.adobe.xmp\x00"
            b"\x00\x00"
            b"\x00"
            b"\x00"
            + xmp_xml.encode("utf-8")
        )
        output = [raw[:8]]
        inserted = False
        for chunk_type, payload in cls._iter_png_chunks(raw):
            if chunk_type == b"eXIf":
                continue
            if chunk_type == b"iTXt" and payload.startswith(b"XML:com.adobe.xmp\x00"):
                continue
            output.append(cls._png_chunk(chunk_type, payload))
            if chunk_type == b"IHDR":
                output.append(cls._png_chunk(b"eXIf", exif_payload[6:]))
                output.append(cls._png_chunk(b"iTXt", xmp_payload))
                inserted = True
        if not inserted:
            raise ValueError("PNG has no IHDR chunk")
        return b"".join(output)

    @staticmethod
    def _inject_jpeg_metadata(
        raw: bytes,
        exif_payload: bytes,
        xmp_xml: str,
    ) -> bytes:
        if not raw.startswith(b"\xff\xd8"):
            raise ValueError("JPEG SOI marker missing")
        xmp_payload = b"http://ns.adobe.com/xap/1.0/\x00" + xmp_xml.encode("utf-8")
        exif_segment = b"\xff\xe1" + struct.pack(">H", len(exif_payload) + 2) + exif_payload
        xmp_segment = b"\xff\xe1" + struct.pack(">H", len(xmp_payload) + 2) + xmp_payload
        output = [raw[:2], exif_segment, xmp_segment]
        offset = 2
        length = len(raw)
        while offset + 4 <= length:
            if raw[offset] != 0xFF:
                output.append(raw[offset:])
                break
            marker = raw[offset + 1]
            if marker in (0xDA, 0xD9):
                output.append(raw[offset:])
                break
            if marker in (0x00, 0x01) or 0xD0 <= marker <= 0xD8:
                output.append(raw[offset : offset + 2])
                offset += 2
                continue
            segment_length = struct.unpack(">H", raw[offset + 2 : offset + 4])[0]
            segment_end = offset + 2 + segment_length
            if segment_end > length:
                raise ValueError("truncated JPEG segment")
            payload = raw[offset + 4 : segment_end]
            is_exif = marker == 0xE1 and payload.startswith(b"Exif\x00\x00")
            is_xmp = marker == 0xE1 and payload.startswith(
                b"http://ns.adobe.com/xap/1.0/\x00"
            )
            if not is_exif and not is_xmp:
                output.append(raw[offset:segment_end])
            offset = segment_end
        return b"".join(output)

    @classmethod
    def write_metadata(cls, image_path: str | Path, meta: PhotoCaptureMetadata) -> None:
        path = Path(image_path)
        with Image.open(path) as image:
            width, height = image.size
            fmt = (image.format or path.suffix.lstrip(".")).upper()
        meta.image_width = int(width)
        meta.image_height = int(height)
        exif_payload = cls.build_exif_bytes(meta)
        xmp_xml = cls.build_xmp_xml(meta)
        raw = path.read_bytes()
        if fmt == "PNG" or path.suffix.lower() == ".png":
            result = cls._inject_png_metadata(raw, exif_payload, xmp_xml)
        elif fmt in {"JPG", "JPEG"} or path.suffix.lower() in {".jpg", ".jpeg"}:
            result = cls._inject_jpeg_metadata(raw, exif_payload, xmp_xml)
        else:
            raise ValueError(f"unsupported image format: {fmt}")

        temp_fd, temp_name = tempfile.mkstemp(
            prefix=f".{path.stem}.",
            suffix=path.suffix,
            dir=path.parent,
        )
        os.close(temp_fd)
        temp_path = Path(temp_name)
        try:
            temp_path.write_bytes(result)
            shutil.copystat(path, temp_path)
            os.replace(temp_path, path)
        finally:
            temp_path.unlink(missing_ok=True)

    apply = write_metadata

    @classmethod
    def read_metadata(cls, image_path: str | Path) -> dict[str, Any]:
        path = Path(image_path)
        result: dict[str, Any] = {}
        with Image.open(path) as image:
            exif = image.getexif()
            if exif:
                if cls.TAG_MAKE in exif:
                    result["make"] = str(exif[cls.TAG_MAKE]).rstrip("\x00")
                if cls.TAG_MODEL in exif:
                    result["model"] = str(exif[cls.TAG_MODEL]).rstrip("\x00")
                sub_ifd = exif.get_ifd(cls.TAG_EXIF_IFD_POINTER)
                if sub_ifd:
                    mapping = {
                        cls.TAG_FOCAL_LENGTH: "focal_length_mm",
                        cls.TAG_FOCAL_LENGTH_35MM: "focal_length_35mm_mm",
                        cls.TAG_FNUMBER: "aperture_f",
                        cls.TAG_EXPOSURE_BIAS_VALUE: "exposure_bias_ev",
                        cls.TAG_LENS_MODEL: "lens_model",
                    }
                    for tag, key in mapping.items():
                        if tag in sub_ifd:
                            result[key] = sub_ifd[tag]
                    raw_comment = sub_ifd.get(cls.TAG_USER_COMMENT)
                    if isinstance(raw_comment, bytes):
                        prefix = b"ASCII\x00\x00\x00"
                        if raw_comment.startswith(prefix):
                            try:
                                result["vrc_metadata"] = __import__("json").loads(
                                    raw_comment[len(prefix) :].decode("ascii")
                                )
                            except (ValueError, UnicodeDecodeError):
                                pass
            info = image.info
            if "XML:com.adobe.xmp" in info:
                result["xmp"] = info["XML:com.adobe.xmp"]
        return result
