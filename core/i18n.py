from __future__ import annotations

import json
import locale
from pathlib import Path
import re
import sys
import threading
from typing import Any

from core.paths import AppPaths


SUPPORTED_LANGUAGES = ("en", "zh-TW", "zh-CN", "ja")
PLACEHOLDER_PATTERN = re.compile(r"\{([a-zA-Z_][a-zA-Z0-9_]*)\}")


def _windows_ui_language() -> str:
    if sys.platform == "win32":
        try:
            import ctypes

            lang_id = int(ctypes.windll.kernel32.GetUserDefaultUILanguage())
            primary = lang_id & 0x3FF
            sublanguage = (lang_id >> 10) & 0x3F
            if primary == 0x04:
                if sublanguage in {0x01, 0x03, 0x05}:
                    return "zh-TW"
                return "zh-CN"
            if primary == 0x11:
                return "ja"
        except Exception:
            pass
    language, _ = locale.getlocale()
    normalized = (language or "en").replace("_", "-").lower()
    if normalized.startswith("zh"):
        if any(part in normalized for part in ("tw", "hk", "mo", "hant")):
            return "zh-TW"
        return "zh-CN"
    if normalized.startswith("ja"):
        return "ja"
    return "en"


def detect_system_language() -> str:
    return _windows_ui_language()


def flatten_messages(data: dict[str, Any], prefix: str = "") -> dict[str, str]:
    output: dict[str, str] = {}
    for key, value in data.items():
        full_key = f"{prefix}.{key}" if prefix else key
        if isinstance(value, dict):
            output.update(flatten_messages(value, full_key))
        elif isinstance(value, str):
            output[full_key] = value
    return output


class Translator:
    def __init__(
        self,
        language: str = "auto",
        *,
        lang_dir: Path | None = None,
    ) -> None:
        self.lang_dir = lang_dir or AppPaths.discover().lang_dir
        self._catalogues: dict[str, dict[str, str]] = {}
        self.missing_keys: set[str] = set()
        self._lock = threading.RLock()
        self.language = "en"
        self.set_language(language)

    def _load(self, language: str) -> dict[str, str]:
        if language in self._catalogues:
            return self._catalogues[language]
        path = self.lang_dir / f"{language}.json"
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(raw, dict):
                raise ValueError(f"invalid locale root: {path}")
            catalogue = flatten_messages(raw)
        except (OSError, ValueError, json.JSONDecodeError):
            catalogue = {}
        self._catalogues[language] = catalogue
        return catalogue

    def set_language(self, language: str) -> str:
        requested = language
        if requested == "auto":
            requested = detect_system_language()
        if requested not in SUPPORTED_LANGUAGES:
            requested = "en"
        self.language = requested
        self._load("en")
        self._load(requested)
        return requested

    def translate(self, key: str, **params: Any) -> str:
        text = self._load(self.language).get(key)
        if text is None:
            text = self._load("en").get(key)
        if text is None:
            with self._lock:
                self.missing_keys.add(key)
            return key
        try:
            return text.format(**params)
        except (KeyError, ValueError):
            with self._lock:
                self.missing_keys.add(key)
            return text

    t = translate

    def language_label(self, code: str) -> str:
        key = "language.auto" if code == "auto" else f"language.{code}"
        return self.translate(key)

    @classmethod
    def validate_catalogues(cls, lang_dir: Path) -> list[str]:
        errors: list[str] = []
        catalogues: dict[str, dict[str, str]] = {}
        for language in SUPPORTED_LANGUAGES:
            path = lang_dir / f"{language}.json"
            try:
                raw = json.loads(path.read_text(encoding="utf-8"))
                catalogues[language] = flatten_messages(raw)
            except (OSError, ValueError, json.JSONDecodeError) as exc:
                errors.append(f"{language}: {exc}")
        if not catalogues:
            return errors
        expected = set(catalogues.get("en", {}))
        for language, catalogue in catalogues.items():
            missing = expected - set(catalogue)
            extra = set(catalogue) - expected
            if missing:
                errors.append(f"{language}: missing keys: {', '.join(sorted(missing))}")
            if extra:
                errors.append(f"{language}: extra keys: {', '.join(sorted(extra))}")
            for key, value in catalogue.items():
                if key not in expected:
                    continue
                placeholders = set(PLACEHOLDER_PATTERN.findall(value))
                english_placeholders = set(
                    PLACEHOLDER_PATTERN.findall(catalogues["en"].get(key, ""))
                )
                if placeholders != english_placeholders:
                    errors.append(
                        f"{language}.{key}: placeholder mismatch "
                        f"{sorted(placeholders)} != {sorted(english_placeholders)}"
                    )
        return errors
