from __future__ import annotations

import struct
from typing import Any, List, Tuple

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
    end = buf.find(b"\x00", offset)
    if end == -1:
        raise ValueError("Invalid OSC string: missing null terminator")
    s = buf[offset:end].decode("utf-8", errors="replace")
    next_offset = (end + 4) & ~3
    return s, next_offset


def decode_osc_packet(packet: bytes) -> List[Tuple[str, List[Any]]]:
    if not packet:
        return []
    if packet.startswith(b"#bundle\x00"):
        results: List[Tuple[str, List[Any]]] = []
        offset = 16
        while offset + 4 <= len(packet):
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
            val = struct.unpack(">f", packet[offset:offset + 4])[0]
            args.append(float(val))
            offset += 4
        elif tag == "i":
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
            val = struct.unpack(">d", packet[offset:offset + 8])[0]
            args.append(float(val))
            offset += 8
    return [(address, args)]
