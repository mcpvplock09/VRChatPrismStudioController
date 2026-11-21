from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Literal, Mapping

from core.constants import FAVORITES_IMPORT_MAX_BYTES
from plugins.shadowfield.manifest import (
    PARAMETERS,
    REQUIRED_KEYS,
    STATIC_KEYS,
)


@dataclass(frozen=True, slots=True)
class OSCConfigEntry:
    name: str
    address: str
    value_type: str
    has_input: bool


@dataclass(frozen=True, slots=True)
class Capabilities:
    detected: bool
    status: Literal["ready", "partial", "missing"]
    supported_keys: frozenset[str]
    missing_required: tuple[str, ...] = ()
    missing_optional: tuple[str, ...] = ()
    note: str = ""

    @property
    def is_connected(self) -> bool:
        return self.detected

    @property
    def is_complete(self) -> bool:
        return self.detected and not self.missing_optional


def unavailable_capabilities(note: str = "") -> Capabilities:
    return Capabilities(
        detected=False,
        status="missing",
        supported_keys=frozenset(),
        missing_required=tuple(sorted(REQUIRED_KEYS)),
        note=note,
    )


def normalize_parameter_address(address: str) -> str:
    cleaned = str(address or "").strip()
    if not cleaned or "\x00" in cleaned:
        raise ValueError("invalid OSC address")
    if not cleaned.startswith("/avatar/parameters/"):
        cleaned = "/avatar/parameters/" + cleaned.lstrip("/")
    if cleaned == "/avatar/parameters/" or any(
        ord(character) < 32 for character in cleaned
    ):
        raise ValueError("invalid OSC avatar parameter address")
    return cleaned


def parse_osc_entries(raw: Any) -> tuple[OSCConfigEntry, ...]:
    entries: list[OSCConfigEntry] = []
    if isinstance(raw, Mapping) and isinstance(raw.get("parameters"), list):
        iterator = raw["parameters"]
    elif isinstance(raw, list):
        iterator = raw
    else:
        iterator = ()
    for item in iterator:
        if not isinstance(item, Mapping):
            continue
        name = str(item.get("name") or "")
        input_data = item.get("input")
        output_data = item.get("output")
        input_address = (
            str(input_data.get("address") or "")
            if isinstance(input_data, Mapping)
            else ""
        )
        output_address = (
            str(output_data.get("address") or "")
            if isinstance(output_data, Mapping)
            else ""
        )
        try:
            address = normalize_parameter_address(
                input_address or output_address
            )
        except ValueError:
            continue
        type_data = (
            input_data if isinstance(input_data, Mapping) else output_data
        )
        value_type = (
            str(type_data.get("type") or "")
            if isinstance(type_data, Mapping)
            else ""
        )
        entries.append(
            OSCConfigEntry(
                name=name,
                address=address,
                value_type=value_type,
                has_input=bool(input_address),
            )
        )
    return tuple(entries)


def read_osc_config_entries(path: Path) -> tuple[OSCConfigEntry, ...]:
    if path.stat().st_size > FAVORITES_IMPORT_MAX_BYTES:
        raise ValueError("OSC configuration is too large")
    raw = json.loads(path.read_text(encoding="utf-8-sig"))
    entries = parse_osc_entries(raw)
    if not entries:
        raise ValueError("OSC configuration contains no avatar parameters")
    return entries


def vrchat_osc_root() -> Path | None:
    profile = os.environ.get("USERPROFILE")
    if not profile:
        return None
    return (
        Path(profile)
        / "AppData"
        / "LocalLow"
        / "VRChat"
        / "VRChat"
        / "OSC"
    )


def read_avatar_osc_entries(
    avatar_id: str,
    *,
    root: Path | None = None,
) -> tuple[OSCConfigEntry, ...]:
    avatar_id = str(avatar_id or "").strip()
    if not avatar_id or Path(avatar_id).name != avatar_id:
        return ()
    osc_root = root or vrchat_osc_root()
    if osc_root is None:
        return ()
    try:
        if not osc_root.is_dir():
            return ()
        paths = list(osc_root.glob(f"*/Avatars/{avatar_id}.json"))
        if not paths:
            return ()
        latest = max(paths, key=lambda item: item.stat().st_mtime)
        return read_osc_config_entries(latest)
    except (OSError, ValueError, TypeError):
        return ()


def read_latest_avatar_osc_entries(
    *,
    root: Path | None = None,
) -> tuple[str, tuple[OSCConfigEntry, ...]] | None:
    osc_root = root or vrchat_osc_root()
    if osc_root is None:
        return None
    try:
        if not osc_root.is_dir():
            return None
        paths = list(osc_root.glob("*/Avatars/avtr_*.json"))
        if not paths:
            return None
        latest = max(paths, key=lambda item: item.stat().st_mtime)
        return latest.stem, read_osc_config_entries(latest)
    except (OSError, ValueError, TypeError):
        return None


def detect_capabilities(
    entries: Iterable[OSCConfigEntry],
) -> Capabilities:
    items = tuple(entries)
    if not items:
        return unavailable_capabilities("Avatar OSC configuration not found.")
    available = {
        entry.address: entry
        for entry in items
        if entry.has_input
    }
    supported: set[str] = set()
    for parameter in PARAMETERS:
        entry = available.get(parameter.address)
        if entry is not None and _entry_matches_kind(entry, parameter.kind):
            supported.add(parameter.key)

    missing_required = sorted(REQUIRED_KEYS - supported)
    if missing_required:
        return Capabilities(
            detected=False,
            status="missing",
            supported_keys=frozenset(),
            missing_required=tuple(missing_required),
            note="ShadowField 1.2.2 parameter signature not found.",
        )
    missing_optional = sorted(STATIC_KEYS - supported)
    return Capabilities(
        detected=True,
        status="partial" if missing_optional else "ready",
        supported_keys=frozenset(supported),
        missing_optional=tuple(missing_optional),
        note=(
            "ShadowField 1.2.2 detected."
            if not missing_optional
            else "ShadowField detected with missing optional parameters."
        ),
    )


def _entry_matches_kind(
    entry: OSCConfigEntry,
    kind: Literal["bool", "float"],
) -> bool:
    declared = entry.value_type.strip().casefold()
    if not declared:
        return True
    if kind == "bool":
        return declared in {"bool", "boolean"}
    return declared in {"float", "number"}
