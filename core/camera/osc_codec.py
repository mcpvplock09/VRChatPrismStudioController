from __future__ import annotations

import struct
from typing import Any, List, Sequence, Tuple

BUNDLE_PREFIX = b"#bundle\x00"
IMMEDIATE_TIMETAG = b"\x00" * 8

def _osc_pad4(data: bytes) -> bytes:
    rem = len(data) % 4
    pad_len = 4 - rem if rem != 0 else 4
    return data + (b"\x00" * pad_len)


def encode_osc_message(address: str, *args: Any) -> bytes:
    if not address.startswith("/"):
        address = "/" + address
    addr_bytes = _osc_pad4(address.encode("utf-8"))

    type_tags = [","]
    arg_payloads: List[bytes] = []

    for arg in args:
        if isinstance(arg, bool):
            type_tags.append("T" if arg else "F")
        elif isinstance(arg, int):
            type_tags.append("i")
            arg_payloads.append(struct.pack(">i", arg))
        elif isinstance(arg, float):
            type_tags.append("f")
            arg_payloads.append(struct.pack(">f", arg))
        elif isinstance(arg, str):
            type_tags.append("s")
            arg_payloads.append(_osc_pad4(arg.encode("utf-8")))
        else:
            raise TypeError(f"Unsupported OSC argument type: {type(arg)}")

    tag_bytes = _osc_pad4("".join(type_tags).encode("ascii"))
    return addr_bytes + tag_bytes + b"".join(arg_payloads)


def _read_osc_string(buf: bytes, offset: int) -> Tuple[str, int]:
    if offset < 0 or offset >= len(buf):
        raise ValueError("Invalid OSC string: offset out of range")
    end = buf.find(b"\x00", offset)
    if end == -1:
        raise ValueError("Invalid OSC string: missing null terminator")
    s = buf[offset:end].decode("utf-8", errors="replace")
    next_offset = (end + 4) & ~3
    return s, next_offset


def _require_bytes(packet: bytes, offset: int, count: int) -> None:
    if offset < 0 or count < 0 or offset + count > len(packet):
        raise ValueError("Truncated OSC packet")


def encode_osc_bundle(
    messages: Sequence[Tuple[str, Tuple[Any, ...]]],
) -> bytes:
    """Pack several OSC messages into one bundle with an immediate timetag."""
    elements = [encode_osc_message(address, *args) for address, args in messages]
    body = bytearray(BUNDLE_PREFIX + IMMEDIATE_TIMETAG)
    for element in elements:
        body.extend(struct.pack(">i", len(element)))
        body.extend(element)
    return bytes(body)


def decode_osc_packet(packet: bytes) -> List[Tuple[str, List[Any]]]:
    if not packet:
        return []
    if packet.startswith(BUNDLE_PREFIX):
        if len(packet) < 16:
            return []
        results: List[Tuple[str, List[Any]]] = []
        offset = 16
        while offset + 4 <= len(packet):
            _require_bytes(packet, offset, 4)
            elem_size = struct.unpack(">i", packet[offset:offset + 4])[0]
            offset += 4
            if elem_size <= 0 or offset + elem_size > len(packet):
                break
            elem_data = packet[offset:offset + elem_size]
            results.extend(decode_osc_packet(elem_data))
            offset += elem_size
        return results

    address, offset = _read_osc_string(packet, 0)
    if offset >= len(packet):
        return [(address, [])]
    type_tag, offset = _read_osc_string(packet, offset)
    if not type_tag.startswith(","):
        return [(address, [])]

    args: List[Any] = []
    for tag in type_tag[1:]:
        if tag == "f":
            _require_bytes(packet, offset, 4)
            val = struct.unpack(">f", packet[offset:offset + 4])[0]
            args.append(float(val))
            offset += 4
        elif tag == "i":
            _require_bytes(packet, offset, 4)
            val = struct.unpack(">i", packet[offset:offset + 4])[0]
            args.append(int(val))
            offset += 4
        elif tag == "T":
            args.append(True)
        elif tag == "F":
            args.append(False)
        elif tag == "N":
            args.append(None)
        elif tag == "s":
            s_val, offset = _read_osc_string(packet, offset)
            args.append(s_val)
        elif tag == "d":
            _require_bytes(packet, offset, 8)
            val = struct.unpack(">d", packet[offset:offset + 8])[0]
            args.append(float(val))
            offset += 8
        elif tag == "b":
            _require_bytes(packet, offset, 4)
            size = struct.unpack(">i", packet[offset:offset + 4])[0]
            offset += 4
            if size < 0:
                raise ValueError("Invalid OSC blob size")
            _require_bytes(packet, offset, size)
            args.append(packet[offset:offset + size])
            offset += (size + 3) & ~3
        elif tag in ("h", "t", "c", "r", "m"):
            # 64-bit tags share an 8-byte payload.
            _require_bytes(packet, offset, 8)
            offset += 8
    return [(address, args)]
