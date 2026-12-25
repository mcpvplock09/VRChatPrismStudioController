from __future__ import annotations

import json
import os
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Iterable, Mapping

from core.constants import FAVORITES_IMPORT_MAX_BYTES
from plugins.toneloom.manifest import (
    OSC_PREFIX,
    PARAMETERS,
    ToneLoomParameter,
    parameter_for_address,
)


@dataclass(frozen=True, slots=True)
class OSCEntry:
    name: str
    address: str
    value_type: str
    has_input: bool


@dataclass(frozen=True, slots=True)
class TransportSlot:
    """One native input, including its compressed local-only alias."""

    logical_key: str
    physical_key: str
    address: str

    @property
    def compressed(self) -> bool:
        return self.physical_key.endswith("/Raw")


@dataclass(frozen=True, slots=True)
class Capabilities:
    detected: bool = False
    slots: tuple[TransportSlot, ...] = ()
    note: str = ""

    @property
    def supported_keys(self) -> frozenset[str]:
        return frozenset(slot.logical_key for slot in self.slots)

    @property
    def compressed_count(self) -> int:
        return sum(slot.compressed for slot in self.slots)

    @property
    def uses_raw(self) -> bool:
        return self.compressed_count > 0

    def slot_for(self, logical_key: str) -> TransportSlot | None:
        return next(
            (slot for slot in self.slots if slot.logical_key == logical_key),
            None,
        )


def normalize_address(address: str) -> str:
    cleaned = str(address or "").strip()
    if not cleaned or "\x00" in cleaned:
        raise ValueError("invalid OSC address")
    if not cleaned.startswith(OSC_PREFIX):
        cleaned = OSC_PREFIX + cleaned.lstrip("/")
    if cleaned == OSC_PREFIX or any(ord(character) < 32 for character in cleaned):
        raise ValueError("invalid avatar parameter address")
    return cleaned


def _kind_matches(declared: str, parameter: ToneLoomParameter) -> bool:
    value_type = declared.strip().casefold()
    if not value_type:
        return True
    if parameter.kind == "bool":
        return value_type in {"bool", "boolean"}
    return value_type in {"float", "number"}


def parse_osc_entries(raw: Any) -> tuple[OSCEntry, ...]:
    if isinstance(raw, Mapping) and isinstance(raw.get("parameters"), list):
        source: Iterable[Any] = raw["parameters"]
    elif isinstance(raw, list):
        source = raw
    else:
        source = ()
    entries: list[OSCEntry] = []
    for item in source:
        if not isinstance(item, Mapping):
            continue
        name = str(item.get("name") or "").strip()
        input_data = item.get("input")
        output_data = item.get("output")
        input_address = (
            str(input_data.get("address") or "") if isinstance(input_data, Mapping) else ""
        )
        output_address = (
            str(output_data.get("address") or "") if isinstance(output_data, Mapping) else ""
        )
        try:
            address = normalize_address(input_address or output_address)
        except ValueError:
            continue
        type_source = input_data if isinstance(input_data, Mapping) else output_data
        value_type = str(type_source.get("type") or "") if isinstance(type_source, Mapping) else ""
        entries.append(
            OSCEntry(
                name=name,
                address=address,
                value_type=value_type,
                has_input=bool(input_address),
            )
        )
    return tuple(entries)


def detect_capabilities(entries: Iterable[OSCEntry]) -> Capabilities:
    inputs = tuple(entry for entry in entries if entry.has_input)
    if not inputs:
        return Capabilities(note="OSC input list is empty or unavailable.")
    slots: list[TransportSlot] = []
    for parameter in PARAMETERS:
        candidates: list[tuple[str, bool]] = [(parameter.key, False)]
        if parameter.kind == "float":
            candidates.insert(0, (parameter.raw_key, True))
        for physical_key, _is_raw in candidates:
            entry = next(
                (
                    item
                    for item in inputs
                    if item.name == physical_key and _kind_matches(item.value_type, parameter)
                ),
                None,
            )
            if entry is None:
                entry = next(
                    (
                        item
                        for item in inputs
                        if item.address == OSC_PREFIX + physical_key
                        and _kind_matches(item.value_type, parameter)
                    ),
                    None,
                )
            if entry is not None:
                slots.append(
                    TransportSlot(
                        logical_key=parameter.key,
                        physical_key=physical_key,
                        address=entry.address,
                    )
                )
                break
    if not slots:
        return Capabilities(note="No ToneLoom controls were advertised by OSC.")
    return Capabilities(
        detected=True,
        slots=tuple(slots),
        note="ToneLoom native controls detected.",
    )


def observe_address(
    capabilities: Capabilities,
    address: str,
    value_type: str,
) -> Capabilities:
    """Add or replace one transport slot from live OSC feedback."""
    try:
        normalized = normalize_address(address)
    except ValueError:
        return capabilities
    decoded = parameter_for_address(normalized)
    if decoded is None:
        return capabilities
    parameter, _is_raw = decoded
    if not _kind_matches(value_type, parameter):
        return capabilities
    physical_key = normalized.removeprefix(OSC_PREFIX)
    slot = TransportSlot(parameter.key, physical_key, normalized)
    slots = tuple(
        slot if existing.logical_key == parameter.key else existing
        for existing in capabilities.slots
    )
    if not any(existing.logical_key == parameter.key for existing in capabilities.slots):
        slots = (*slots, slot)
    return replace(
        capabilities,
        detected=True,
        slots=slots,
        note="ToneLoom native controls detected.",
    )


def vrchat_osc_root() -> Path | None:
    profile = os.environ.get("USERPROFILE")
    if not profile:
        return None
    return Path(profile) / "AppData" / "LocalLow" / "VRChat" / "VRChat" / "OSC"


def _read_config(path: Path) -> tuple[OSCEntry, ...]:
    if path.stat().st_size > FAVORITES_IMPORT_MAX_BYTES:
        raise ValueError("OSC configuration is too large")
    return parse_osc_entries(json.loads(path.read_text(encoding="utf-8-sig")))


def read_avatar_osc_entries(
    avatar_id: str,
    *,
    root: Path | None = None,
) -> tuple[OSCEntry, ...]:
    avatar_id = str(avatar_id or "").strip()
    if not avatar_id or Path(avatar_id).name != avatar_id:
        return ()
    osc_root = root or vrchat_osc_root()
    if osc_root is None:
        return ()
    try:
        paths = list(osc_root.glob(f"*/Avatars/{avatar_id}.json"))
        if not paths:
            return ()
        latest = max(paths, key=lambda item: item.stat().st_mtime)
        return _read_config(latest)
    except (OSError, ValueError, TypeError):
        return ()


def read_latest_avatar(
    *,
    root: Path | None = None,
) -> tuple[str, Capabilities] | None:
    osc_root = root or vrchat_osc_root()
    if osc_root is None:
        return None
    try:
        paths = list(osc_root.glob("*/Avatars/avtr_*.json"))
        if not paths:
            return None
        latest = max(paths, key=lambda item: item.stat().st_mtime)
        return latest.stem, detect_capabilities(_read_config(latest))
    except (OSError, ValueError, TypeError):
        return None
