from __future__ import annotations

import re
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping
from uuid import uuid4

from core.constants import FAVORITES_IMPORT_MAX_ITEMS
from core.plugins.storage import (
    atomic_write_json,
    backup_invalid_file,
    read_json_object,
)
from core.plugins.validation import validate_osc_value
from plugins.toneloom.manifest import (
    PARAMETERS_BY_KEY,
    PLUGIN_ID,
    PLUGIN_VERSION,
)

FAVORITES_SCHEMA_VERSION = 1
MAX_FAVORITE_NAME_LENGTH = 80


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def validate_snapshot(raw: Any) -> dict[str, bool | float]:
    if not isinstance(raw, Mapping):
        raise ValueError("favorite values must be an object")
    cleaned: dict[str, bool | float] = {}
    for key, value in raw.items():
        parameter = PARAMETERS_BY_KEY.get(str(key))
        if parameter is None:
            raise ValueError(f"unknown ToneLoom parameter: {key}")
        validated = validate_osc_value(
            parameter.kind,
            value,
            parameter.minimum,
            parameter.maximum,
        )
        if validated is None:
            raise ValueError(f"invalid value for {key}")
        cleaned[parameter.key] = validated
    if not cleaned:
        raise ValueError("favorite cannot be empty")
    return cleaned


def validate_name(name: str) -> str:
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
    def from_dict(cls, raw: Mapping[str, Any]) -> Favorite:
        if not isinstance(raw, Mapping):
            raise ValueError("favorite must be an object")
        favorite_id = str(raw.get("id") or "").strip()
        if not favorite_id:
            raise ValueError("favorite id cannot be empty")
        created_at = str(raw.get("created_at") or _utc_now())
        used_raw = raw.get("last_used_at")
        return cls(
            favorite_id=favorite_id,
            name=validate_name(str(raw.get("name") or "")),
            values=validate_snapshot(raw.get("values")),
            created_at=created_at,
            updated_at=str(raw.get("updated_at") or created_at),
            last_used_at=str(used_raw) if used_raw else None,
        )


class FavoritesRepository:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.favorites: list[Favorite] = []
        self.last_backup_path: Path | None = None
        self.last_notice = ""

    def load(self) -> list[Favorite]:
        if not self.path.exists():
            self.favorites = []
            return self.favorites
        try:
            raw = read_json_object(self.path)
            self.favorites = self._from_payload(raw)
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

    def add(
        self,
        name: str,
        values: Mapping[str, bool | float],
    ) -> Favorite:
        timestamp = _utc_now()
        favorite = Favorite(
            favorite_id=uuid4().hex,
            name=self._unique_name(name),
            values=validate_snapshot(values),
            created_at=timestamp,
            updated_at=timestamp,
        )
        self.favorites.append(favorite)
        self.save()
        return favorite

    def rename(self, favorite_id: str, name: str) -> Favorite:
        cleaned = validate_name(name)
        if self._name_conflicts(cleaned, ignore_id=favorite_id):
            raise ValueError("favorite name already exists")
        index = self._index_of(favorite_id)
        updated = replace(
            self.favorites[index],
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
            favorite_id=uuid4().hex,
            name=self._unique_name(source.name),
            values=dict(source.values),
            created_at=timestamp,
            updated_at=timestamp,
        )
        index = self._index_of(favorite_id)
        self.favorites.insert(index + 1, duplicate)
        self.save()
        return duplicate

    def delete(self, favorite_id: str) -> None:
        del self.favorites[self._index_of(favorite_id)]
        self.save()

    def mark_used(self, favorite_id: str) -> Favorite:
        index = self._index_of(favorite_id)
        timestamp = _utc_now()
        updated = replace(
            self.favorites[index],
            updated_at=timestamp,
            last_used_at=timestamp,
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
        by_id = {item.favorite_id: item for item in self.favorites}
        self.favorites = [by_id[favorite_id] for favorite_id in ids]
        self.save()

    def import_payload(self, payload: Mapping[str, Any]) -> int:
        imported = self._from_payload(payload)
        if len(imported) > FAVORITES_IMPORT_MAX_ITEMS:
            raise ValueError("too many favorites to import")
        for favorite in imported:
            timestamp = _utc_now()
            self.favorites.append(
                Favorite(
                    favorite_id=uuid4().hex,
                    name=self._unique_name(favorite.name),
                    values=dict(favorite.values),
                    created_at=timestamp,
                    updated_at=timestamp,
                )
            )
        self.save()
        return len(imported)

    def to_export_payload(self) -> dict[str, Any]:
        return {
            "schema_version": FAVORITES_SCHEMA_VERSION,
            "plugin_id": PLUGIN_ID,
            "plugin_version": PLUGIN_VERSION,
            "favorites": [item.to_dict() for item in self.favorites],
        }

    def get(self, favorite_id: str) -> Favorite:
        return self.favorites[self._index_of(favorite_id)]

    def _from_payload(self, raw: Any) -> list[Favorite]:
        if not isinstance(raw, Mapping):
            raise ValueError("favorites payload must be an object")
        if int(raw.get("schema_version", -1)) != FAVORITES_SCHEMA_VERSION:
            raise ValueError("unsupported favorites schema")
        if str(raw.get("plugin_id") or "") != PLUGIN_ID:
            raise ValueError("favorites belong to another plugin")
        items = raw.get("favorites")
        if not isinstance(items, list):
            raise ValueError("favorites must be a list")
        if any(not isinstance(item, Mapping) for item in items):
            raise ValueError("each favorite must be an object")
        favorites = [Favorite.from_dict(item) for item in items]
        ids = [item.favorite_id for item in favorites]
        if len(ids) != len(set(ids)):
            raise ValueError("duplicate favorite ids")
        names = [item.name.casefold() for item in favorites]
        if len(names) != len(set(names)):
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
            item.favorite_id != ignore_id and item.name.casefold() == folded
            for item in self.favorites
        )

    def _unique_name(self, requested: str) -> str:
        base = validate_name(requested)
        if not self._name_conflicts(base):
            return base
        suffix = 2
        while True:
            suffix_text = f" ({suffix})"
            candidate = (
                f"{base[: MAX_FAVORITE_NAME_LENGTH - len(suffix_text)].rstrip()}{suffix_text}"
            )
            if not self._name_conflicts(candidate):
                return candidate
            suffix += 1
