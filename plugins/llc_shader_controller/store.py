from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime, timezone
from pathlib import Path
import re
from typing import Any, Mapping
from uuid import uuid4

from core.constants import FAVORITES_IMPORT_MAX_ITEMS
from core.plugins.storage import (
    atomic_write_json,
    backup_invalid_file,
    read_json_object,
)
from plugins.llc_shader_controller.manifest import (
    CATALOG_BY_ID,
    CONTROL_IDS,
    DEFAULT_VALUES,
)
from plugins.llc_shader_controller.mapping import (
    LLCConfigCapabilities,
    migrate_legacy_mapping,
    unavailable_capabilities,
    validate_mapping,
)


PLUGIN_ID = "llc_shader_controller"
PLUGIN_VERSION = "2.0.1"
PROFILE_SCHEMA_VERSION = 2
PRESET_SCHEMA_VERSION = 2
STATE_SCHEMA_VERSION = 2
MAX_PROFILE_ID_LENGTH = 160
MAX_PRESET_NAME_LENGTH = 80


def _utc_now() -> str:
    return (
        datetime.now(timezone.utc)
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z")
    )


@dataclass(frozen=True, slots=True)
class LLCProfile:
    avatar_id: str
    avatar_name: str
    capabilities: LLCConfigCapabilities
    updated_at: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "avatar_id": self.avatar_id,
            "avatar_name": self.avatar_name,
            "capabilities": self.capabilities.to_dict(),
            "updated_at": self.updated_at,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> "LLCProfile":
        avatar_id = str(raw.get("avatar_id") or "default").strip()
        if not avatar_id or len(avatar_id) > MAX_PROFILE_ID_LENGTH:
            raise ValueError("invalid LLC profile avatar id")
        avatar_name = str(raw.get("avatar_name") or "").strip()
        if len(avatar_name) > 256:
            raise ValueError("LLC profile avatar name is too long")
        capability_raw = raw.get("capabilities")
        if isinstance(capability_raw, Mapping):
            capabilities = LLCConfigCapabilities.from_dict(capability_raw)
        else:
            mapping = migrate_legacy_mapping(raw.get("mapping") or {})
            controls = {
                key: address
                for key, address in mapping.items()
                if address
            }
            capabilities = LLCConfigCapabilities(
                transport="expanded" if controls else "unavailable",
                direction_mode=(
                    "advanced"
                    if {
                        "direction_enabled",
                        "direction_horizontal",
                        "direction_vertical",
                    }.issubset(controls)
                    else "standard"
                    if "light_direction" in controls
                    else "partial"
                    if set(controls)
                    & {
                        "direction_enabled",
                        "direction_horizontal",
                        "direction_vertical",
                    }
                    else "unavailable"
                ),
                controls=controls,
                available_controls=frozenset(controls),
                note="Migrated from LLC profile schema v1.",
            )
        return cls(
            avatar_id=avatar_id,
            avatar_name=avatar_name,
            capabilities=capabilities,
            updated_at=str(raw.get("updated_at") or _utc_now()),
        )


class LLCProfileStore:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.profiles: dict[str, LLCProfile] = {}
        self.last_backup_path: Path | None = None
        self.last_notice = ""

    def load(self) -> dict[str, LLCProfile]:
        if not self.path.exists():
            self.profiles = {}
            return self.profiles
        try:
            raw = read_json_object(self.path)
            version = int(raw.get("schema_version", -1))
            if version not in {1, PROFILE_SCHEMA_VERSION}:
                raise ValueError("unsupported LLC profile schema")
            if str(raw.get("plugin_id") or "") != PLUGIN_ID:
                raise ValueError("LLC profiles belong to another plugin")
            items = raw.get("profiles")
            if not isinstance(items, list):
                raise ValueError("LLC profiles must be a list")
            profiles = [LLCProfile.from_dict(item) for item in items]
            ids = [item.avatar_id for item in profiles]
            if len(ids) != len(set(ids)):
                raise ValueError("duplicate LLC profile ids")
            self.profiles = {item.avatar_id: item for item in profiles}
            self.last_notice = ""
        except (OSError, TypeError, ValueError) as exc:
            self.last_backup_path = backup_invalid_file(
                self.path,
                "llc-profiles",
            )
            self.profiles = {}
            self.last_notice = f"profiles_invalid:{exc}"
        return self.profiles

    def get(self, avatar_id: str) -> LLCProfile | None:
        return self.profiles.get(str(avatar_id or "default"))

    def save(self, profile: LLCProfile) -> LLCProfile:
        normalized = replace(
            profile,
            avatar_id=str(profile.avatar_id or "default").strip(),
            capabilities=profile.capabilities,
            updated_at=_utc_now(),
        )
        if not normalized.avatar_id:
            raise ValueError("LLC profile avatar id cannot be empty")
        self.profiles[normalized.avatar_id] = normalized
        self._write()
        return normalized

    def remove(self, avatar_id: str) -> None:
        self.profiles.pop(str(avatar_id), None)
        self._write()

    def to_payload(self) -> dict[str, Any]:
        return {
            "schema_version": PROFILE_SCHEMA_VERSION,
            "plugin_id": PLUGIN_ID,
            "plugin_version": PLUGIN_VERSION,
            "profiles": [
                self.profiles[key].to_dict()
                for key in sorted(self.profiles)
            ],
        }

    def _write(self) -> None:
        atomic_write_json(self.path, self.to_payload())


class LLCStateStore:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.last_backup_path: Path | None = None
        self.last_notice = ""

    def load(self) -> dict[str, bool | float]:
        if not self.path.exists():
            return {}
        try:
            raw = read_json_object(self.path)
            version = int(raw.get("schema_version", -1))
            if version not in {1, STATE_SCHEMA_VERSION}:
                raise ValueError("unsupported LLC state schema")
            if str(raw.get("plugin_id") or "") != PLUGIN_ID:
                raise ValueError("LLC state belongs to another plugin")
            values = raw.get("values")
            if version == 1:
                values = migrate_legacy_values(values)
            return normalize_values(values)
        except (OSError, TypeError, ValueError) as exc:
            self.last_backup_path = backup_invalid_file(
                self.path,
                "llc-state",
            )
            self.last_notice = f"state_invalid:{exc}"
            return {}

    def save(self, values: Mapping[str, bool | float]) -> None:
        atomic_write_json(
            self.path,
            {
                "schema_version": STATE_SCHEMA_VERSION,
                "plugin_id": PLUGIN_ID,
                "values": normalize_values(values),
            },
        )


def normalize_values(raw: Any) -> dict[str, bool | float]:
    if not isinstance(raw, Mapping):
        raise ValueError("LLC preset values must be an object")
    raw = {
        key: value
        for key, value in raw.items()
        if key != "enabled"
    }
    unknown = set(raw) - CONTROL_IDS
    if unknown:
        raise ValueError(
            "unknown LLC controls: " + ", ".join(sorted(unknown))
        )
    values = dict(DEFAULT_VALUES)
    for key, value in raw.items():
        spec = CATALOG_BY_ID[str(key)]
        if spec.kind == "bool":
            if not isinstance(value, bool):
                raise ValueError(f"{key} must be Bool")
            values[spec.control_id] = value
        else:
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise ValueError(f"{key} must be Float")
            number = float(value)
            if not 0.0 <= number <= 1.0:
                raise ValueError(f"{key} must be between 0 and 1")
            values[spec.control_id] = number
    return values


def migrate_legacy_values(raw: Any) -> Any:
    """Map v1 single-axis direction values onto the LLC 2.12.2 IDs."""
    if not isinstance(raw, Mapping):
        return raw
    values = dict(raw)
    values.pop("enabled", None)
    if "direction_horizontal" in values:
        horizontal = values.pop("direction_horizontal")
        values.setdefault("light_direction", horizontal)
    values.pop("direction_vertical", None)
    return values


def _validate_name(name: str) -> str:
    cleaned = re.sub(r"\s+", " ", str(name).strip())
    if not cleaned:
        raise ValueError("LLC preset name cannot be empty")
    if len(cleaned) > MAX_PRESET_NAME_LENGTH:
        raise ValueError("LLC preset name is too long")
    return cleaned


@dataclass(frozen=True, slots=True)
class LLCPreset:
    preset_id: str
    name: str
    values: dict[str, bool | float]
    created_at: str
    updated_at: str
    last_used_at: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.preset_id,
            "name": self.name,
            "values": dict(self.values),
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "last_used_at": self.last_used_at,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> "LLCPreset":
        preset_id = str(raw.get("id") or "").strip()
        if not preset_id:
            raise ValueError("LLC preset id cannot be empty")
        created_at = str(raw.get("created_at") or _utc_now())
        return cls(
            preset_id=preset_id,
            name=_validate_name(str(raw.get("name") or "")),
            values=normalize_values(raw.get("values")),
            created_at=created_at,
            updated_at=str(raw.get("updated_at") or created_at),
            last_used_at=(
                str(raw["last_used_at"])
                if raw.get("last_used_at")
                else None
            ),
        )


class LLCPresetStore:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.presets: list[LLCPreset] = []
        self.last_backup_path: Path | None = None
        self.last_notice = ""

    def load(self) -> list[LLCPreset]:
        if not self.path.exists():
            self.presets = []
            return self.presets
        try:
            raw = read_json_object(self.path)
            version = int(raw.get("schema_version", -1))
            if version not in {1, PRESET_SCHEMA_VERSION}:
                raise ValueError("unsupported LLC preset schema")
            if str(raw.get("plugin_id") or "") != PLUGIN_ID:
                raise ValueError("LLC presets belong to another plugin")
            items = raw.get("presets")
            if not isinstance(items, list):
                raise ValueError("LLC presets must be a list")
            self.presets = []
            for item in items:
                if not isinstance(item, Mapping):
                    raise ValueError("LLC preset must be an object")
                normalized = dict(item)
                if version == 1:
                    normalized["values"] = migrate_legacy_values(
                        item.get("values")
                    )
                self.presets.append(LLCPreset.from_dict(normalized))
            ids = [item.preset_id for item in self.presets]
            if len(ids) != len(set(ids)):
                raise ValueError("duplicate LLC preset ids")
            if len({item.name.casefold() for item in self.presets}) != len(
                self.presets
            ):
                raise ValueError("duplicate LLC preset names")
            self.last_notice = ""
        except (OSError, TypeError, ValueError) as exc:
            self.last_backup_path = backup_invalid_file(
                self.path,
                "llc-presets",
            )
            self.presets = []
            self.last_notice = f"presets_invalid:{exc}"
        return self.presets

    def add(
        self,
        name: str,
        values: Mapping[str, bool | float],
    ) -> LLCPreset:
        timestamp = _utc_now()
        preset = LLCPreset(
            uuid4().hex,
            self._unique_name(name),
            normalize_values(values),
            timestamp,
            timestamp,
        )
        self.presets.append(preset)
        self.save()
        return preset

    def duplicate(self, preset_id: str) -> LLCPreset:
        source = self.get(preset_id)
        timestamp = _utc_now()
        duplicate = LLCPreset(
            uuid4().hex,
            self._unique_name(source.name),
            dict(source.values),
            timestamp,
            timestamp,
        )
        self.presets.insert(self._index_of(preset_id) + 1, duplicate)
        self.save()
        return duplicate

    def delete(self, preset_id: str) -> None:
        del self.presets[self._index_of(preset_id)]
        self.save()

    def mark_used(self, preset_id: str) -> LLCPreset:
        index = self._index_of(preset_id)
        updated = replace(
            self.presets[index],
            last_used_at=_utc_now(),
            updated_at=_utc_now(),
        )
        self.presets[index] = updated
        self.save()
        return updated

    def get(self, preset_id: str) -> LLCPreset:
        return self.presets[self._index_of(preset_id)]

    def save(self) -> None:
        if len(self.presets) > FAVORITES_IMPORT_MAX_ITEMS:
            raise ValueError("too many LLC presets")
        atomic_write_json(
            self.path,
            {
                "schema_version": PRESET_SCHEMA_VERSION,
                "plugin_id": PLUGIN_ID,
                "plugin_version": PLUGIN_VERSION,
                "presets": [preset.to_dict() for preset in self.presets],
            },
        )

    def _index_of(self, preset_id: str) -> int:
        for index, preset in enumerate(self.presets):
            if preset.preset_id == preset_id:
                return index
        raise KeyError(preset_id)

    def _unique_name(self, requested: str) -> str:
        base = _validate_name(requested)
        names = {preset.name.casefold() for preset in self.presets}
        if base.casefold() not in names:
            return base
        index = 2
        while True:
            suffix = f" ({index})"
            candidate = (
                base[: MAX_PRESET_NAME_LENGTH - len(suffix)].rstrip()
                + suffix
            )
            if candidate.casefold() not in names:
                return candidate
            index += 1
