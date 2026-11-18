from __future__ import annotations

import json
from pathlib import Path
import re
from typing import Any, Iterable, Mapping

from core.constants import FAVORITES_IMPORT_MAX_BYTES
from plugins.llc_shader_controller.manifest import (
    CONTROL_KEYS,
    CONTROLS,
    OSC_PREFIX,
)


MAX_ADDRESS_LENGTH = 256
_ADDRESS_CONTROL_CHARACTERS = re.compile(r"[\x00-\x1f\x7f]")


def parameter_name(address: str) -> str:
    normalized = normalize_parameter_address(address)
    return (
        normalized[len(OSC_PREFIX) :]
        if normalized.startswith(OSC_PREFIX)
        else ""
    )


def normalize_parameter_address(address: str) -> str:
    cleaned = str(address or "").strip()
    if not cleaned:
        return ""
    if len(cleaned) > MAX_ADDRESS_LENGTH:
        raise ValueError("OSC parameter address is too long")
    if _ADDRESS_CONTROL_CHARACTERS.search(cleaned):
        raise ValueError("OSC parameter address contains control characters")
    if cleaned.startswith(OSC_PREFIX):
        name = cleaned[len(OSC_PREFIX) :]
    else:
        name = cleaned.lstrip("/")
        if name.startswith("avatar/parameters/"):
            name = name[len("avatar/parameters/") :]
        cleaned = f"{OSC_PREFIX}{name}"
    if not cleaned.startswith(OSC_PREFIX) or cleaned == OSC_PREFIX:
        raise ValueError("OSC parameter address must name an avatar parameter")
    if any(part in {"", ".", ".."} for part in cleaned.split("/")[3:]):
        raise ValueError("invalid OSC parameter address")
    return cleaned


def empty_mapping() -> dict[str, str]:
    return {control.key: "" for control in CONTROLS}


def validate_mapping(raw: Any) -> dict[str, str]:
    if not isinstance(raw, Mapping):
        raise ValueError("LLC mapping must be an object")
    unknown = set(raw) - CONTROL_KEYS
    if unknown:
        raise ValueError(
            "unknown LLC controls: " + ", ".join(sorted(unknown))
        )
    mapping = empty_mapping()
    seen: dict[str, str] = {}
    for key, value in raw.items():
        if not isinstance(value, str):
            raise ValueError(f"{key} mapping must be a string")
        address = normalize_parameter_address(value)
        if address:
            folded = address.casefold()
            if folded in seen:
                raise ValueError(
                    f"OSC parameter is mapped more than once: {address}"
                )
            seen[folded] = str(key)
        mapping[str(key)] = address
    return mapping


def mapped_control_keys(mapping: Mapping[str, str]) -> frozenset[str]:
    return frozenset(
        key for key, address in mapping.items() if str(address).strip()
    )


def alias_mapping() -> dict[str, str]:
    """Return the conservative default alias for each LLC control."""
    return {
        control.key: (
            f"{OSC_PREFIX}{control.aliases[0]}"
            if control.aliases
            else ""
        )
        for control in CONTROLS
    }


def auto_detect_mapping(
    candidates: Iterable[str],
    existing: Mapping[str, str] | None = None,
) -> dict[str, str]:
    normalized_candidates = _unique_addresses(candidates)
    by_name = {
        parameter_name(address).casefold(): address
        for address in normalized_candidates
    }
    detected = validate_mapping(existing or empty_mapping())
    used = {
        address.casefold()
        for address in detected.values()
        if address
    }
    for control in CONTROLS:
        current = detected[control.key]
        if current:
            continue
        for alias in control.aliases:
            candidate = by_name.get(alias.casefold())
            if candidate and candidate.casefold() not in used:
                detected[control.key] = candidate
                used.add(candidate.casefold())
                break
    return detected


def read_osc_config(path: Path) -> tuple[str, ...]:
    if path.stat().st_size > FAVORITES_IMPORT_MAX_BYTES:
        raise ValueError("OSC configuration is too large")
    raw = json.loads(path.read_text(encoding="utf-8-sig"))
    addresses = _collect_addresses(raw)
    if not addresses:
        raise ValueError("OSC configuration contains no avatar parameters")
    return tuple(sorted(addresses, key=str.casefold))


def _collect_addresses(value: Any) -> set[str]:
    addresses: set[str] = set()
    stack = [value]
    while stack:
        current = stack.pop()
        if isinstance(current, str):
            if current.startswith(OSC_PREFIX):
                try:
                    addresses.add(normalize_parameter_address(current))
                except ValueError:
                    continue
        elif isinstance(current, Mapping):
            stack.extend(current.values())
        elif isinstance(current, (list, tuple)):
            stack.extend(current)
        if len(addresses) > 10000:
            raise ValueError("OSC configuration contains too many parameters")
    return addresses


def _unique_addresses(candidates: Iterable[str]) -> tuple[str, ...]:
    found: dict[str, str] = {}
    for candidate in candidates:
        try:
            address = normalize_parameter_address(candidate)
        except ValueError:
            continue
        if address:
            found.setdefault(address.casefold(), address)
    return tuple(sorted(found.values(), key=str.casefold))
