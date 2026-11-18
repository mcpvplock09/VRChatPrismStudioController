from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Literal, Mapping

from core.constants import FAVORITES_IMPORT_MAX_BYTES
from plugins.ochikage.manifest import (
    BRIDGE_KEYS,
    BRIDGE_PARAMETERS,
    NATIVE_REQUIRED_KEYS,
    PARAMETERS,
    PARAMETERS_BY_KEY,
    SOLID_KEY,
)


BridgeStatus = Literal["not_installed", "partial", "ready"]


@dataclass(frozen=True, slots=True)
class OSCConfigEntry:
    name: str
    address: str
    value_type: str
    has_input: bool


@dataclass(frozen=True, slots=True)
class Capabilities:
    native_detected: bool
    bridge_status: BridgeStatus
    supported_keys: frozenset[str]
    missing_native_keys: tuple[str, ...] = ()
    missing_bridge_keys: tuple[str, ...] = ()
    note: str = ""

    @property
    def bridge_ready(self) -> bool:
        return self.bridge_status == "ready"

    @property
    def ready(self) -> bool:
        return self.native_detected


def unavailable_capabilities(note: str = "") -> Capabilities:
    return Capabilities(
        native_detected=False,
        bridge_status="not_installed",
        supported_keys=frozenset(),
        missing_native_keys=tuple(
            PARAMETERS_BY_KEY[key].address for key in sorted(NATIVE_REQUIRED_KEYS)
        ),
        missing_bridge_keys=tuple(
            parameter.address for parameter in BRIDGE_PARAMETERS
        ),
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
        type_data = input_data if isinstance(input_data, Mapping) else output_data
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
    """Return the newest known Avatar OSC config as a startup fallback."""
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
    missing_native: list[str] = []
    for parameter in PARAMETERS:
        if parameter.bridge:
            continue
        entry = available.get(parameter.address)
        if entry is None:
            if parameter.key in NATIVE_REQUIRED_KEYS or (
                parameter.key == SOLID_KEY and not parameter.optional
            ):
                missing_native.append(parameter.address)
            continue
        if _entry_matches_kind(entry, parameter.kind):
            supported.add(parameter.key)

    native_detected = not missing_native
    if not native_detected:
        return Capabilities(
            native_detected=False,
            bridge_status="not_installed",
            supported_keys=frozenset(supported),
            missing_native_keys=tuple(missing_native),
            missing_bridge_keys=tuple(
                parameter.address for parameter in BRIDGE_PARAMETERS
            ),
            note="Ochikage 1.3.x native parameter signature not found.",
        )

    missing_bridge = [
        parameter.address
        for parameter in BRIDGE_PARAMETERS
        if parameter.address not in available
        or not _entry_matches_kind(
            available[parameter.address],
            parameter.kind,
        )
    ]
    for parameter in BRIDGE_PARAMETERS:
        entry = available.get(parameter.address)
        if entry is not None and _entry_matches_kind(entry, parameter.kind):
            supported.add(parameter.key)
    bridge_status: BridgeStatus
    if not missing_bridge:
        bridge_status = "ready"
    elif len(missing_bridge) == len(BRIDGE_KEYS):
        bridge_status = "not_installed"
    else:
        bridge_status = "partial"
    return Capabilities(
        native_detected=True,
        bridge_status=bridge_status,
        supported_keys=frozenset(supported),
        missing_bridge_keys=tuple(missing_bridge),
        note=(
            "Ochikage native controls detected; optional bridge is ready."
            if bridge_status == "ready"
            else "Ochikage native controls detected; optional bridge is not installed."
            if bridge_status == "not_installed"
            else "Ochikage bridge parameter set is incomplete."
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
