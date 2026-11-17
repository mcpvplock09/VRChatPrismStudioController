from __future__ import annotations

import json
import os
from datetime import datetime
from pathlib import Path
import threading
from typing import Any

from core.config.migrations import migrate_v1, migrate_v2, migrate_v3, migrate_v4
from core.config.schema import AppConfigV2, CONFIG_SCHEMA_VERSION
from core.paths import AppPaths


SENSITIVE_OR_TRANSIENT_KEYS = {
    "vrchat_username",
    "vrchat_password",
    "vrchat_auth_cookie",
    "vrchat_twofactor_cookie",
    "vrchat_api_enabled",
    "vrchat_api_poll_interval_sec",
    "last_known_world_id",
    "last_known_world_name",
    "world_name_cache",
}


def _sanitize_payload(value: Any) -> Any:
    """Recursively strip sensitive or transient keys from a JSON payload."""
    if isinstance(value, dict):
        return {
            str(key): _sanitize_payload(item)
            for key, item in value.items()
            if str(key) not in SENSITIVE_OR_TRANSIENT_KEYS
        }
    if isinstance(value, list):
        return [_sanitize_payload(item) for item in value]
    return value


class ConfigStore:
    def __init__(self, path: str | Path | None = None) -> None:
        self.path = Path(path) if path is not None else AppPaths.discover().config_path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self.last_notice: str = ""
        self.last_backup_path: Path | None = None
        self.data = AppConfigV2()

    def load(self) -> AppConfigV2:
        with self._lock:
            if not self.path.exists():
                self.data = AppConfigV2()
                self.save(self.data)
                return self.data

            try:
                raw = json.loads(self.path.read_text(encoding="utf-8"))
                if not isinstance(raw, dict):
                    raise ValueError("configuration root must be an object")
            except (OSError, ValueError, json.JSONDecodeError) as exc:
                self._backup_invalid()
                self.data = AppConfigV2()
                self.last_notice = f"config_invalid:{exc}"
                self.save(self.data)
                return self.data

            version = raw.get("schema_version")
            try:
                version_number = (
                    1 if version is None else int(version)
                )
            except (TypeError, ValueError):
                self._backup_invalid()
                self.data = AppConfigV2()
                self.last_notice = "config_invalid:schema_version"
                self.save(self.data)
                return self.data

            if version_number < CONFIG_SCHEMA_VERSION:
                self.last_notice = "config_migrated"
                self._backup_schema(version_number)
                if version_number < 2:
                    raw = migrate_v1(raw)
                if version_number < 3:
                    raw = migrate_v2(raw)
                if version_number < 4:
                    raw = migrate_v3(raw)
                if version_number < 5:
                    raw = migrate_v4(raw)
                self.data = AppConfigV2.from_dict(raw)
                self.save(self.data)
            elif version_number > CONFIG_SCHEMA_VERSION:
                self.last_notice = "config_newer_than_application"
                self.data = AppConfigV2()
                return self.data
            else:
                self.data = AppConfigV2.from_dict(raw)
            return self.data

    def save(self, data: AppConfigV2 | None = None) -> None:
        with self._lock:
            if data is not None:
                self.data = data
            payload = json.dumps(
                self.data.to_dict(),
                indent=2,
                ensure_ascii=False,
            ) + "\n"
            temp_path = self.path.with_suffix(self.path.suffix + ".tmp")
            try:
                temp_path.write_text(payload, encoding="utf-8", newline="\n")
                os.replace(temp_path, self.path)
            finally:
                try:
                    temp_path.unlink(missing_ok=True)
                except OSError:
                    pass

    def _backup_schema(self, version_number: int) -> None:
        if not self.path.exists():
            return
        destination = self.path.with_suffix(f".v{version_number}.bak.json")
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            if not isinstance(raw, dict):
                return
            sanitized = {
                key: value
                for key, value in raw.items()
                if key not in SENSITIVE_OR_TRANSIENT_KEYS
            }
            destination.write_text(
                json.dumps(sanitized, indent=2, ensure_ascii=False) + "\n",
                encoding="utf-8",
            )
            self.last_backup_path = destination
        except OSError:
            pass

    def _backup_invalid(self) -> None:
        if not self.path.exists():
            return
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        destination = self.path.with_name(f"config.invalid-{stamp}.json")
        try:
            raw = self.path.read_text(encoding="utf-8")
            try:
                parsed = json.loads(raw)
            except ValueError:
                parsed = None
            if isinstance(parsed, dict):
                payload = _sanitize_payload(parsed)
            else:
                payload = {
                    "redacted": True,
                    "note": (
                        "Unparseable configuration was replaced; the raw "
                        "content was withheld to avoid leaking secrets."
                    ),
                }
            destination.write_text(
                json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
                encoding="utf-8",
            )
            self.last_backup_path = destination
        except OSError:
            pass
