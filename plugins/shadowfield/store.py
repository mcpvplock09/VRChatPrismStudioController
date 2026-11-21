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
from plugins.shadowfield.manifest import (
    PARAMETERS_BY_KEY,
    PLUGIN_ID,
    PLUGIN_VERSION,
    STATIC_KEYS,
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
    require_complete: bool = False,
) -> dict[str, bool | float]:
    if not isinstance(raw, Mapping):
        raise ValueError("values must be an object")
    unknown = set(raw) - STATIC_KEYS
    if unknown:
        raise ValueError(
            "unknown ShadowField parameters: " + ", ".join(sorted(unknown))
        )
    values: dict[str, bool | float] = {}
    for raw_key, value in raw.items():
        key = str(raw_key)
        spec = PARAMETERS_BY_KEY[key]
        if spec.kind == "bool":
            if not isinstance(value, bool):
                raise ValueError(f"{key} must be Bool")
            values[key] = value
            continue
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError(f"{key} must be Float")
        number = float(value)
        if not 0.0 <= number <= 1.0:
            raise ValueError(f"{key} must be between 0 and 1")
        values[key] = number
    if require_complete and set(values) != set(STATIC_KEYS):
        missing = sorted(set(STATIC_KEYS) - set(values))
        raise ValueError(
            "missing ShadowField parameters: " + ", ".join(missing)
        )
    return values


def normalize_snapshot(
    values: Mapping[str, bool | float],
) -> dict[str, bool | float]:
    return validate_parameter_values(values, require_complete=False)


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
    def from_dict(cls, raw: Mapping[str, Any]) -> Favorite:
        favorite_id = str(raw.get("id") or "").strip()
        if not favorite_id:
            raise ValueError("favorite id cannot be empty")
        name = _validate_name(str(raw.get("name") or ""))
        values = normalize_snapshot(raw.get("values"))
        created_at = str(raw.get("created_at") or _utc_now())
        updated_at = str(raw.get("updated_at") or created_at)
        used_raw = raw.get("last_used_at")
        return cls(
            favorite_id,
            name,
            values,
            created_at,
            updated_at,
            str(used_raw) if used_raw else None,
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

    def add(
        self,
        name: str,
        values: Mapping[str, bool | float],
    ) -> Favorite:
        timestamp = _utc_now()
        favorite = Favorite(
            uuid4().hex,
            self._unique_name(name),
            normalize_snapshot(values),
            timestamp,
            timestamp,
        )
        self.favorites.append(favorite)
        self.save()
        return favorite

    def rename(self, favorite_id: str, name: str) -> Favorite:
        cleaned = _validate_name(name)
        index = self._index_of(favorite_id)
        if self._name_conflicts(cleaned, ignore_id=favorite_id):
            raise ValueError("favorite name already exists")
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
            uuid4().hex,
            self._unique_name(source.name),
            dict(source.values),
            timestamp,
            timestamp,
        )
        self.favorites.insert(self._index_of(favorite_id) + 1, duplicate)
        self.save()
        return duplicate

    def delete(self, favorite_id: str) -> None:
        del self.favorites[self._index_of(favorite_id)]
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
        expected = {item.favorite_id for item in self.favorites}
        if len(ids) != len(self.favorites) or set(ids) != expected:
            raise ValueError("ordered ids must contain every favorite once")
        by_id = {item.favorite_id: item for item in self.favorites}
        self.favorites = [by_id[favorite_id] for favorite_id in ids]
        self.save()

    def import_payload(self, payload: Mapping[str, Any]) -> int:
        imported = self._favorites_from_payload(payload)
        if len(imported) > FAVORITES_IMPORT_MAX_ITEMS:
            raise ValueError("too many favorites to import")
        for favorite in imported:
            self.favorites.append(
                Favorite(
                    uuid4().hex,
                    self._unique_name(favorite.name),
                    dict(favorite.values),
                    _utc_now(),
                    _utc_now(),
                )
            )
        self.save()
        return len(imported)

    def to_export_payload(self) -> dict[str, Any]:
        return {
            "schema_version": FAVORITES_SCHEMA_VERSION,
            "plugin_id": PLUGIN_ID,
            "plugin_version": PLUGIN_VERSION,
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
        if str(raw.get("plugin_id") or "") != PLUGIN_ID:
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
                base[: MAX_FAVORITE_NAME_LENGTH - len(suffix_text)].rstrip()
                + suffix_text
            )
            if not self._name_conflicts(candidate):
                return candidate
            suffix += 1


class ProfileStateStore:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.last_backup_path: Path | None = None
        self.last_notice = ""
        self._profiles: dict[str, dict[str, bool | float]] = {}
        self._load_once = False

    def load_all(self) -> dict[str, dict[str, bool | float]]:
        if self._load_once:
            return {key: dict(value) for key, value in self._profiles.items()}
        self._load_once = True
        if not self.path.exists():
            return {}
        try:
            raw = read_json_object(self.path)
            if int(raw.get("schema_version", -1)) != STATE_SCHEMA_VERSION:
                raise ValueError("unsupported state schema")
            if str(raw.get("plugin_id") or "") != PLUGIN_ID:
                raise ValueError("state belongs to another plugin")
            profiles_raw = raw.get("profiles")
            if not isinstance(profiles_raw, Mapping):
                raise ValueError("profiles must be an object")
            profiles: dict[str, dict[str, bool | float]] = {}
            for avatar_id, values in profiles_raw.items():
                cleaned_id = str(avatar_id).strip()
                if not cleaned_id:
                    continue
                profiles[cleaned_id] = validate_parameter_values(values)
            self._profiles = profiles
            self.last_notice = ""
        except (OSError, ValueError, TypeError) as exc:
            self.last_backup_path = backup_invalid_file(self.path, "state")
            self._profiles = {}
            self.last_notice = f"state_invalid:{exc}"
        return {key: dict(value) for key, value in self._profiles.items()}

    def load(self, avatar_id: str) -> dict[str, bool | float]:
        profiles = self.load_all()
        return dict(profiles.get(str(avatar_id), {}))

    def save(
        self,
        avatar_id: str,
        values: Mapping[str, bool | float],
    ) -> None:
        cleaned_id = str(avatar_id or "default").strip() or "default"
        validated = validate_parameter_values(values)
        self.load_all()
        self._profiles[cleaned_id] = validated
        atomic_write_json(
            self.path,
            {
                "schema_version": STATE_SCHEMA_VERSION,
                "plugin_id": PLUGIN_ID,
                "plugin_version": PLUGIN_VERSION,
                "profiles": {
                    key: dict(profile)
                    for key, profile in self._profiles.items()
                },
            },
        )


class ShadowFieldSelfTest:
    @staticmethod
    def validate_catalog() -> tuple[str, ...]:
        errors: list[str] = []
        addresses = [parameter.address for parameter in PARAMETERS_BY_KEY.values()]
        if len(addresses) != len(set(addresses)):
            errors.append("duplicate OSC address")
        if not {"ShF_OffsetYaw", "ShF_OffsetPitch"} <= set(PARAMETERS_BY_KEY):
            errors.append("direction parameters missing")
        return tuple(errors)
