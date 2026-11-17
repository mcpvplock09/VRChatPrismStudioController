from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime, timezone
from pathlib import Path
import re
from typing import Any, Iterable, Mapping
from uuid import uuid4

from core.plugins.storage import (
    atomic_write_json,
    backup_invalid_file,
    read_json_object,
)
from core.constants import FAVORITES_IMPORT_MAX_ITEMS
from plugins.decovision.manifest import (
    PARAMETERS_BY_KEY,
    PARAMETER_KEYS,
    RESET_KEY,
    VISION_MODE_KEYS,
)


FAVORITES_SCHEMA_VERSION = 1
STATE_SCHEMA_VERSION = 1
MAX_FAVORITE_NAME_LENGTH = 80


def _utc_now() -> str:
    return (
        datetime.now(timezone.utc)
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z")
    )


def validate_parameter_values(
    raw: Any,
    *,
    require_complete: bool,
) -> dict[str, bool | float]:
    if not isinstance(raw, Mapping):
        raise ValueError("favorite values must be an object")
    values: dict[str, bool | float] = {}
    unknown = set(raw) - PARAMETER_KEYS
    if unknown:
        raise ValueError(
            "unknown DecoVision parameters: " + ", ".join(sorted(unknown))
        )
    for key, value in raw.items():
        spec = PARAMETERS_BY_KEY[str(key)]
        if spec.kind == "bool":
            if not isinstance(value, bool):
                raise ValueError(f"{key} must be Bool")
            values[spec.key] = value
        else:
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise ValueError(f"{key} must be Float")
            number = float(value)
            if not 0.0 <= number <= 1.0:
                raise ValueError(f"{key} must be between 0 and 1")
            values[spec.key] = number
    values[RESET_KEY] = False
    if require_complete and set(values) != set(PARAMETER_KEYS):
        missing = sorted(set(PARAMETER_KEYS) - set(values))
        raise ValueError(
            "missing DecoVision parameters: " + ", ".join(missing)
        )
    return values


def normalize_snapshot(
    values: Mapping[str, bool | float],
) -> dict[str, bool | float]:
    normalized = validate_parameter_values(values, require_complete=True)
    enabled_modes = [
        key for key in VISION_MODE_KEYS if bool(normalized.get(key))
    ]
    selected = enabled_modes[0] if enabled_modes else None
    for key in VISION_MODE_KEYS:
        normalized[key] = key == selected
    normalized[RESET_KEY] = False
    return normalized


def _validate_name(name: str) -> str:
    cleaned = re.sub(r"\s+", " ", str(name).strip())
    if not cleaned:
        raise ValueError("favorite name cannot be empty")
    if len(cleaned) > MAX_FAVORITE_NAME_LENGTH:
        raise ValueError("favorite name is too long")
    return cleaned


@dataclass(frozen=True, slots=True)
class Favorite:
    favorite_id: str
    name: str
    values: dict[str, bool | float]
    created_at: str
    updated_at: str
    last_used_at: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.favorite_id,
            "name": self.name,
            "values": dict(self.values),
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "last_used_at": self.last_used_at,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> "Favorite":
        favorite_id = str(raw.get("id") or "").strip()
        if not favorite_id:
            raise ValueError("favorite id cannot be empty")
        name = _validate_name(str(raw.get("name") or ""))
        values = normalize_snapshot(raw.get("values"))
        created_at = str(raw.get("created_at") or _utc_now())
        updated_at = str(raw.get("updated_at") or created_at)
        used_raw = raw.get("last_used_at")
        last_used_at = str(used_raw) if used_raw else None
        return cls(
            favorite_id,
            name,
            values,
            created_at,
            updated_at,
            last_used_at,
        )


class FavoritesRepository:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.favorites: list[Favorite] = []
        self.last_backup_path: Path | None = None
        self.last_notice: str = ""

    def load(self) -> list[Favorite]:
        if not self.path.exists():
            self.favorites = []
            return self.favorites
        try:
            raw = read_json_object(self.path)
            self.favorites = self._favorites_from_payload(raw)
            self.last_notice = ""
        except (OSError, ValueError, TypeError) as exc:
            self.last_backup_path = backup_invalid_file(
                self.path,
                "favorites",
            )
            self.favorites = []
            self.last_notice = f"favorites_invalid:{exc}"
        return self.favorites

    def save(self) -> None:
        atomic_write_json(self.path, self.to_export_payload())

    def add(self, name: str, values: Mapping[str, bool | float]) -> Favorite:
        timestamp = _utc_now()
        favorite = Favorite(
            uuid4().hex,
            self._unique_name(name),
            normalize_snapshot(values),
            timestamp,
            timestamp,
            None,
        )
        self.favorites.append(favorite)
        self.save()
        return favorite

    def rename(self, favorite_id: str, name: str) -> Favorite:
        cleaned = _validate_name(name)
        index = self._index_of(favorite_id)
        if self._name_conflicts(cleaned, ignore_id=favorite_id):
            raise ValueError("favorite name already exists")
        current = self.favorites[index]
        updated = replace(
            current,
            name=cleaned,
            updated_at=_utc_now(),
        )
        self.favorites[index] = updated
        self.save()
        return updated

    def duplicate(self, favorite_id: str) -> Favorite:
        source = self.get(favorite_id)
        timestamp = _utc_now()
        duplicate = Favorite(
            uuid4().hex,
            self._unique_name(source.name),
            dict(source.values),
            timestamp,
            timestamp,
            None,
        )
        index = self._index_of(favorite_id)
        self.favorites.insert(index + 1, duplicate)
        self.save()
        return duplicate

    def delete(self, favorite_id: str) -> None:
        index = self._index_of(favorite_id)
        del self.favorites[index]
        self.save()

    def mark_used(self, favorite_id: str) -> Favorite:
        index = self._index_of(favorite_id)
        updated = replace(
            self.favorites[index],
            last_used_at=_utc_now(),
            updated_at=_utc_now(),
        )
        self.favorites[index] = updated
        self.save()
        return updated

    def reorder(self, ordered_ids: Iterable[str]) -> None:
        ids = list(ordered_ids)
        if len(ids) != len(self.favorites) or set(ids) != {
            item.favorite_id for item in self.favorites
        }:
            raise ValueError("ordered ids must contain every favorite once")
        mapping = {item.favorite_id: item for item in self.favorites}
        self.favorites = [mapping[favorite_id] for favorite_id in ids]
        self.save()

    def import_payload(self, payload: Mapping[str, Any]) -> int:
        imported = self._favorites_from_payload(payload)
        if len(imported) > FAVORITES_IMPORT_MAX_ITEMS:
            raise ValueError(
                f"too many favorites to import: {len(imported)} "
                f"(max {FAVORITES_IMPORT_MAX_ITEMS})"
            )
        for favorite in imported:
            copied = Favorite(
                uuid4().hex,
                self._unique_name(favorite.name),
                dict(favorite.values),
                _utc_now(),
                _utc_now(),
                None,
            )
            self.favorites.append(copied)
        self.save()
        return len(imported)

    def to_export_payload(self) -> dict[str, Any]:
        return {
            "schema_version": FAVORITES_SCHEMA_VERSION,
            "plugin_id": "decovision",
            "plugin_version": "1.3.5b",
            "favorites": [favorite.to_dict() for favorite in self.favorites],
        }

    def get(self, favorite_id: str) -> Favorite:
        return self.favorites[self._index_of(favorite_id)]

    def _favorites_from_payload(
        self,
        raw: Mapping[str, Any],
    ) -> list[Favorite]:
        if int(raw.get("schema_version", -1)) != FAVORITES_SCHEMA_VERSION:
            raise ValueError("unsupported favorites schema")
        if str(raw.get("plugin_id") or "") != "decovision":
            raise ValueError("favorites belong to another plugin")
        items_raw = raw.get("favorites")
        if not isinstance(items_raw, list):
            raise ValueError("favorites must be a list")
        favorites = [Favorite.from_dict(item) for item in items_raw]
        ids = [item.favorite_id for item in favorites]
        if len(ids) != len(set(ids)):
            raise ValueError("duplicate favorite ids")
        if len({item.name.casefold() for item in favorites}) != len(favorites):
            raise ValueError("duplicate favorite names")
        return favorites

    def _index_of(self, favorite_id: str) -> int:
        for index, favorite in enumerate(self.favorites):
            if favorite.favorite_id == favorite_id:
                return index
        raise KeyError(favorite_id)

    def _name_conflicts(self, name: str, *, ignore_id: str = "") -> bool:
        folded = name.casefold()
        return any(
            item.favorite_id != ignore_id
            and item.name.casefold() == folded
            for item in self.favorites
        )

    def _unique_name(self, requested: str) -> str:
        base = _validate_name(requested)
        if not self._name_conflicts(base):
            return base
        suffix = 2
        while True:
            suffix_text = f" ({suffix})"
            candidate = (
                f"{base[: MAX_FAVORITE_NAME_LENGTH - len(suffix_text)].rstrip()}"
                f"{suffix_text}"
            )
            if not self._name_conflicts(candidate):
                return candidate
            suffix += 1


class ParameterStateStore:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.last_backup_path: Path | None = None
        self.last_notice: str = ""

    def load(self) -> dict[str, bool | float]:
        if not self.path.exists():
            return {}
        try:
            raw = read_json_object(self.path)
            if int(raw.get("schema_version", -1)) != STATE_SCHEMA_VERSION:
                raise ValueError("unsupported state schema")
            if str(raw.get("plugin_id") or "") != "decovision":
                raise ValueError("state belongs to another plugin")
            return validate_parameter_values(
                raw.get("values"),
                require_complete=False,
            )
        except (OSError, ValueError, TypeError) as exc:
            self.last_backup_path = backup_invalid_file(
                self.path,
                "state",
            )
            self.last_notice = f"state_invalid:{exc}"
            return {}

    def save(self, values: Mapping[str, bool | float]) -> None:
        validated = validate_parameter_values(
            values,
            require_complete=False,
        )
        atomic_write_json(
            self.path,
            {
                "schema_version": STATE_SCHEMA_VERSION,
                "plugin_id": "decovision",
                "values": validated,
            },
        )
