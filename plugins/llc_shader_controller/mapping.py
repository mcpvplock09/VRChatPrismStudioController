from __future__ import annotations

from dataclasses import dataclass, field
import json
import os
from pathlib import Path
import re
from typing import Any, Iterable, Mapping, Literal

from core.constants import FAVORITES_IMPORT_MAX_BYTES
from plugins.llc_shader_controller.catalog import (
    CATALOG,
    CATALOG_BY_ID,
    CATALOG_SCHEMA_VERSION,
    CONTROL_IDS,
    LLCParameterSpec,
    LLC_VERSION,
    PARAMETER_PREFIX,
    SYSTEM_PREFIX,
    SYSTEM_CURRENT_INDEX_ADDRESS,
    SYSTEM_INDEX_ADDRESS,
    SYSTEM_OVERRIDE_ADDRESS,
    SYSTEM_VALUE_ADDRESS,
)
from plugins.llc_shader_controller.manifest import LLCControl


OSC_PREFIX = "/avatar/parameters/"
MAX_ADDRESS_LENGTH = 384
_ADDRESS_CONTROL_CHARACTERS = re.compile(r"[\x00-\x1f\x7f]")

LEGACY_INDEX_ADDRESS = f"{OSC_PREFIX}Index"
LEGACY_VALUE_ADDRESS = f"{OSC_PREFIX}Value"


Transport = Literal[
    "expanded",
    "compressed",
    "mixed",
    "unavailable",
    "unverified",
]
DirectionMode = Literal[
    "standard",
    "advanced",
    "partial",
    "unavailable",
]


@dataclass(frozen=True, slots=True)
class OSCConfigEntry:
    name: str
    address: str
    value_type: str = ""
    has_input: bool = True


@dataclass(frozen=True, slots=True)
class LLCConfigCapabilities:
    transport: Transport
    direction_mode: DirectionMode
    controls: dict[str, str] = field(default_factory=dict)
    compressed_indices: dict[str, int] = field(default_factory=dict)
    available_controls: frozenset[str] = frozenset()
    llc_version: str = LLC_VERSION
    catalog_schema_version: int = CATALOG_SCHEMA_VERSION
    index_address: str = SYSTEM_INDEX_ADDRESS
    value_address: str = SYSTEM_VALUE_ADDRESS
    override_address: str = SYSTEM_OVERRIDE_ADDRESS
    note: str = ""

    @property
    def is_connected(self) -> bool:
        return (
            self.transport == "expanded"
            and bool(self.controls)
            and bool(self.available_controls)
        )

    def supports(self, control_id: str) -> bool:
        return control_id in self.available_controls

    def direct_address(self, control_id: str) -> str:
        return self.controls.get(control_id, "")

    def compressed_index(self, control_id: str) -> int | None:
        return self.compressed_indices.get(control_id)

    def to_dict(self) -> dict[str, Any]:
        return {
            "transport": self.transport,
            "direction_mode": self.direction_mode,
            "controls": dict(self.controls),
            "compressed_indices": {
                key: int(value)
                for key, value in self.compressed_indices.items()
            },
            "available_controls": sorted(self.available_controls),
            "llc_version": self.llc_version,
            "catalog_schema_version": self.catalog_schema_version,
            "index_address": self.index_address,
            "value_address": self.value_address,
            "override_address": self.override_address,
            "note": self.note,
        }

    @classmethod
    def from_dict(cls, raw: Any) -> "LLCConfigCapabilities":
        if not isinstance(raw, Mapping):
            return unavailable_capabilities("missing capabilities")
        transport = str(raw.get("transport") or "unavailable")
        if transport not in {
            "expanded",
            "compressed",
            "mixed",
            "unavailable",
            "unverified",
        }:
            transport = "unavailable"
        direction = str(raw.get("direction_mode") or "unavailable")
        if direction not in {
            "standard",
            "advanced",
            "partial",
            "unavailable",
        }:
            direction = "unavailable"
        controls_raw = raw.get("controls")
        controls = (
            {
                key: address
                for key, address in validate_mapping(controls_raw).items()
                if address
            }
            if isinstance(controls_raw, Mapping)
            else {}
        )
        indices: dict[str, int] = {}
        advanced_direction = {
            "direction_enabled",
            "direction_horizontal",
            "direction_vertical",
        }
        if direction == "standard":
            inactive_direction = advanced_direction
        elif direction == "advanced":
            inactive_direction = {"light_direction"}
        elif direction in {"partial", "unavailable"}:
            inactive_direction = advanced_direction | {"light_direction"}
        else:
            inactive_direction = set()
        for key in inactive_direction:
            controls.pop(key, None)
            indices.pop(key, None)
        available = set(controls)
        if controls:
            transport = "expanded"
        elif indices:
            transport = "compressed"
        elif transport not in {"unavailable", "unverified"}:
            transport = "unavailable"
        return cls(
            transport=transport,  # type: ignore[arg-type]
            direction_mode=direction,  # type: ignore[arg-type]
            controls=controls,
            compressed_indices={},
            available_controls=frozenset(available),
            llc_version=str(raw.get("llc_version") or LLC_VERSION),
            catalog_schema_version=int(
                raw.get("catalog_schema_version") or 0
            ),
            index_address=str(
                raw.get("index_address") or SYSTEM_INDEX_ADDRESS
            ),
            value_address=str(
                raw.get("value_address") or SYSTEM_VALUE_ADDRESS
            ),
            override_address=str(
                raw.get("override_address") or SYSTEM_OVERRIDE_ADDRESS
            ),
            note=str(raw.get("note") or ""),
        )


def normalize_parameter_address(address: str) -> str:
    cleaned = str(address or "").strip()
    if not cleaned:
        return ""
    if len(cleaned) > MAX_ADDRESS_LENGTH:
        raise ValueError("OSC parameter address is too long")
    if _ADDRESS_CONTROL_CHARACTERS.search(cleaned):
        raise ValueError("OSC parameter address contains control characters")
    if not cleaned.startswith(OSC_PREFIX):
        cleaned = f"{OSC_PREFIX}{cleaned.lstrip('/')}"
    if not cleaned.startswith(OSC_PREFIX) or cleaned == OSC_PREFIX:
        raise ValueError("OSC parameter address must name an avatar parameter")
    if any(part in {"", ".", ".."} for part in cleaned.split("/")[3:]):
        raise ValueError("invalid OSC parameter address")
    return cleaned


def parameter_name(address: str) -> str:
    normalized = normalize_parameter_address(address)
    return normalized[len(OSC_PREFIX) :]


def validate_mapping(raw: Any) -> dict[str, str]:
    if not isinstance(raw, Mapping):
        raise ValueError("LLC mapping must be an object")
    unknown = set(raw) - CONTROL_IDS
    if unknown:
        raise ValueError(
            "unknown LLC controls: " + ", ".join(sorted(unknown))
        )
    mapping = {spec.control_id: "" for spec in CATALOG}
    seen: dict[str, str] = {}
    for key, value in raw.items():
        address = normalize_parameter_address(str(value))
        if address:
            folded = address.casefold()
            if folded in seen:
                raise ValueError(
                    f"OSC parameter is mapped more than once: {address}"
                )
            seen[folded] = str(key)
        mapping[str(key)] = address
    return mapping


def unavailable_capabilities(note: str = "") -> LLCConfigCapabilities:
    return LLCConfigCapabilities(
        transport="unavailable",
        direction_mode="unavailable",
        note=note,
    )


def unverified_capabilities() -> LLCConfigCapabilities:
    return LLCConfigCapabilities(
        transport="unverified",
        direction_mode="unavailable",
        note=(
            "Direct parameters have not been verified. Import the Avatar's "
            "OSC configuration."
        ),
    )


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
        address = input_address or output_address
        try:
            normalized = normalize_parameter_address(address)
        except ValueError:
            continue
        value_type = (
            str(input_data.get("type") or "")
            if isinstance(input_data, Mapping)
            else str(output_data.get("type") or "")
            if isinstance(output_data, Mapping)
            else ""
        )
        entries.append(
            OSCConfigEntry(
                name=name,
                address=normalized,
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


def read_osc_config(path: Path) -> tuple[str, ...]:
    return tuple(
        entry.address
        for entry in read_osc_config_entries(path)
    )


def vrchat_osc_root() -> Path | None:
    user_profile = os.environ.get("USERPROFILE")
    if not user_profile:
        return None
    return (
        Path(user_profile)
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


def read_avatar_osc_config(
    avatar_id: str,
    *,
    root: Path | None = None,
) -> tuple[str, ...]:
    return tuple(
        entry.address
        for entry in read_avatar_osc_entries(avatar_id, root=root)
    )


def read_latest_avatar_osc_config(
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


def _entry_matches_control_type(
    entry: OSCConfigEntry,
    spec: LLCParameterSpec,
) -> bool:
    declared = entry.value_type.strip().casefold()
    if not declared:
        return True
    if spec.kind == "bool":
        return declared in {"bool", "boolean"}
    return declared in {"float", "number"}


def detect_capabilities(
    entries: Iterable[OSCConfigEntry],
) -> LLCConfigCapabilities:
    items = tuple(entries)
    if not items:
        return unavailable_capabilities("Avatar OSC configuration not found.")
    by_address = {
        entry.address.casefold(): entry
        for entry in items
    }
    direct: dict[str, str] = {}
    for spec in CATALOG:
        entry = by_address.get(spec.address.casefold())
        if (
            entry is not None
            and entry.has_input
            and _entry_matches_control_type(entry, spec)
        ):
            direct[spec.control_id] = spec.address
    ordered_targets = [
        entry.address
        for entry in items
        if entry.address.startswith(PARAMETER_PREFIX)
    ]
    path_to_id = {
        f"{PARAMETER_PREFIX}{spec.path}".casefold(): spec.control_id
        for spec in CATALOG
    }
    compressed: dict[str, int] = {}
    seen: set[str] = set()
    for index, address in enumerate(ordered_targets, start=1):
        control_id = path_to_id.get(address.casefold())
        entry = by_address.get(address.casefold())
        if (
            control_id is None
            or control_id in seen
            or entry is None
            or not _entry_matches_control_type(
                entry,
                CATALOG_BY_ID[control_id],
            )
        ):
            continue
        seen.add(control_id)
        compressed[control_id] = index
    has_index = any(
        entry.has_input
        and entry.address in {SYSTEM_INDEX_ADDRESS, LEGACY_INDEX_ADDRESS}
        for entry in items
    )
    has_value = any(
        entry.has_input
        and entry.address in {SYSTEM_VALUE_ADDRESS, LEGACY_VALUE_ADDRESS}
        for entry in items
    )
    compression_available = has_index and has_value
    if not compression_available:
        compressed = {}
    available = set(direct)
    if direct:
        transport = "expanded"
    elif compressed:
        transport = "compressed"
    else:
        transport = "unavailable"
    direction_mode = _detect_direction_mode(available)
    if direction_mode == "standard":
        available.discard("direction_enabled")
        available.discard("direction_horizontal")
        available.discard("direction_vertical")
    elif direction_mode == "advanced":
        available.discard("light_direction")
    index_address = (
        SYSTEM_INDEX_ADDRESS
        if SYSTEM_INDEX_ADDRESS.casefold() in by_address
        else LEGACY_INDEX_ADDRESS
    )
    value_address = (
        SYSTEM_VALUE_ADDRESS
        if SYSTEM_VALUE_ADDRESS.casefold() in by_address
        else LEGACY_VALUE_ADDRESS
    )
    override_address = (
        SYSTEM_OVERRIDE_ADDRESS
        if SYSTEM_OVERRIDE_ADDRESS.casefold() in by_address
        else ""
    )
    notes: list[str] = []
    if compression_available or compressed:
        notes.append(
            "LLC parameter compression was detected. Disable it, rebuild "
            "and upload the Avatar, then re-import the OSC configuration."
        )
    if direction_mode == "partial":
        notes.append(
            "Enable LLC Lighting > Detailed Light Direction, then "
            "rebuild the Avatar to control vertical height."
        )
    note = " ".join(notes)
    direction_only_controls = {
        "direction_enabled",
        "direction_horizontal",
        "direction_vertical",
        "light_direction",
    }
    if direction_mode in {"partial", "unavailable"}:
        available -= direction_only_controls
    return LLCConfigCapabilities(
        transport=transport,
        direction_mode=direction_mode,
        controls=direct,
        compressed_indices={},
        available_controls=frozenset(available),
        index_address=index_address,
        value_address=value_address,
        override_address=override_address,
        note=note,
    )


def _detect_direction_mode(available: set[str]) -> DirectionMode:
    advanced = {
        "direction_enabled",
        "direction_horizontal",
        "direction_vertical",
    }
    if advanced.issubset(available):
        return "advanced"
    if "light_direction" in available:
        return "standard"
    if available & advanced:
        return "partial"
    return "unavailable"


LEGACY_ADDRESS_MAP = {
    f"{OSC_PREFIX}LightLimitMin": CATALOG_BY_ID["brightness_min"].address,
    f"{OSC_PREFIX}LightLimitMax": CATALOG_BY_ID["brightness_max"].address,
    f"{OSC_PREFIX}LightLimitColorTemp": (
        CATALOG_BY_ID["color_temperature"].address
    ),
    f"{OSC_PREFIX}LightLimitSaturation": (
        CATALOG_BY_ID["saturation"].address
    ),
    f"{OSC_PREFIX}LightLimitDirectionHorizontal": (
        CATALOG_BY_ID["light_direction"].address
    ),
    f"{OSC_PREFIX}LightLimitDirectionVertical": "",
    f"{OSC_PREFIX}LightLimitBacklightEnabled": (
        CATALOG_BY_ID["backlight_enabled"].address
    ),
    f"{OSC_PREFIX}LightLimitBacklightStrength": (
        CATALOG_BY_ID["backlight_strength"].address
    ),
    f"{OSC_PREFIX}LightLimitBacklightRange": (
        CATALOG_BY_ID["backlight_range"].address
    ),
    f"{OSC_PREFIX}LightLimitBacklightBlur": (
        CATALOG_BY_ID["backlight_blur"].address
    ),
    f"{OSC_PREFIX}LightLimitBacklightDirectionality": (
        CATALOG_BY_ID["backlight_light_influence"].address
    ),
    f"{OSC_PREFIX}LightLimitBacklightViewInfluence": (
        CATALOG_BY_ID["backlight_view_influence"].address
    ),
}


def migrate_legacy_mapping(raw: Mapping[str, Any]) -> dict[str, str]:
    legacy = dict(raw)
    legacy.pop("enabled", None)
    mapped = validate_mapping(legacy)
    migrated = {
        key: LEGACY_ADDRESS_MAP.get(address, address)
        for key, address in mapped.items()
    }
    if mapped.get("direction_horizontal"):
        migrated["light_direction"] = migrated["direction_horizontal"]
        migrated["direction_horizontal"] = ""
    migrated["direction_vertical"] = ""
    return validate_mapping(migrated)
