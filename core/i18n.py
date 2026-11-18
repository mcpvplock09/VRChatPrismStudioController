from __future__ import annotations

import json
import locale
import logging
from pathlib import Path
import re
import sys
import threading
from typing import Any, Iterable

from core.plugin_ids import (
    PLUGIN_ID_RULE_TEXT,
    is_valid_plugin_id,
    require_valid_plugin_id,
)
from core.paths import AppPaths


SUPPORTED_LANGUAGES = ("en", "zh-TW", "zh-CN", "ja")
PLACEHOLDER_PATTERN = re.compile(r"\{([a-zA-Z_][a-zA-Z0-9_]*)\}")
logger = logging.getLogger(__name__)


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


class PluginTranslator:
    """Scoped translator for one plugin namespace."""

    def __init__(self, owner: "Translator", plugin_id: str) -> None:
        self._owner = owner
        self.plugin_id = plugin_id

    def translate(self, key: str, **params: Any) -> str:
        if key.startswith("plugins."):
            own = f"plugins.{self.plugin_id}."
            if key.startswith(own):
                logger.warning(
                    "Plugin %s used a fully qualified key %r; "
                    "relative keys are preferred",
                    self.plugin_id,
                    key,
                )
                key = key[len(own):]
            else:
                with self._owner._lock:
                    self._owner.missing_keys.add(key)
                return key
        return self._owner._translate_plugin(self.plugin_id, key, params)

    t = translate


class Translator:
    def __init__(
        self,
        language: str = "auto",
        *,
        lang_dir: Path | None = None,
        plugin_locales: dict[str, Path] | None = None,
    ) -> None:
        self.lang_dir = lang_dir or AppPaths.discover().lang_dir
        self._catalogues: dict[str, dict[str, str]] = {}
        self._plugin_catalogues: dict[str, dict[str, dict[str, str]]] = {}
        self.missing_keys: set[str] = set()
        self._lock = threading.RLock()
        self.language = "en"
        for plugin_id, locales_dir in (plugin_locales or {}).items():
            self.register_plugin_locales(plugin_id, Path(locales_dir))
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

    def register_plugin_locales(
        self,
        plugin_id: str,
        locales_dir: Path,
    ) -> list[str]:
        """Load one plugin's locale files and return non-fatal errors."""
        if not is_valid_plugin_id(plugin_id):
            return [f"{plugin_id}: plugin id must {PLUGIN_ID_RULE_TEXT}"]
        errors: list[str] = []
        catalogues: dict[str, dict[str, str]] = {}
        en = self._read_plugin_catalogue(
            plugin_id,
            locales_dir,
            "en",
            errors,
        )
        if en is None:
            with self._lock:
                self._plugin_catalogues[plugin_id] = {}
            return errors
        catalogues["en"] = en
        for language in SUPPORTED_LANGUAGES:
            if language == "en":
                continue
            catalogue = self._read_plugin_catalogue(
                plugin_id,
                locales_dir,
                language,
                errors,
            )
            if catalogue is None:
                continue
            catalogues[language] = catalogue
            missing = set(en) - set(catalogue)
            extra = set(catalogue) - set(en)
            if missing:
                errors.append(
                    f"{plugin_id}.{language}: missing keys: "
                    + ", ".join(sorted(missing))
                )
            if extra:
                errors.append(
                    f"{plugin_id}.{language}: extra keys: "
                    + ", ".join(sorted(extra))
                )
            for key, value in catalogue.items():
                if key not in en:
                    continue
                placeholders = set(PLACEHOLDER_PATTERN.findall(value))
                english_placeholders = set(
                    PLACEHOLDER_PATTERN.findall(en[key])
                )
                if placeholders != english_placeholders:
                    errors.append(
                        f"{plugin_id}.{language}.{key}: placeholder mismatch "
                        f"{sorted(placeholders)} != "
                        f"{sorted(english_placeholders)}"
                    )
        with self._lock:
            self._plugin_catalogues[plugin_id] = catalogues
        return errors

    def _read_plugin_catalogue(
        self,
        plugin_id: str,
        locales_dir: Path,
        language: str,
        errors: list[str],
    ) -> dict[str, str] | None:
        path = Path(locales_dir) / f"{language}.json"
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(raw, dict):
                raise ValueError(f"invalid locale root: {path}")
        except FileNotFoundError:
            if language == "en":
                errors.append(f"{plugin_id}: en.json is missing: {path}")
            return None
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            errors.append(f"{plugin_id}.{language}: {exc}")
            return None
        flattened = flatten_messages(raw)
        prefixed: dict[str, str] = {}
        for key, value in flattened.items():
            if key.startswith("plugins."):
                errors.append(
                    f"{plugin_id}.{language}: key must be relative: {key}"
                )
                continue
            prefixed[f"plugins.{plugin_id}.{key}"] = value
        return prefixed

    def _translate_plugin(
        self,
        plugin_id: str,
        relative_key: str,
        params: dict[str, Any],
    ) -> str:
        full_key = f"plugins.{plugin_id}.{relative_key}"
        with self._lock:
            catalogues = self._plugin_catalogues.get(plugin_id, {})
        text = (catalogues.get(self.language) or catalogues.get("en") or {}).get(
            full_key
        )
        if text is None:
            with self._lock:
                self.missing_keys.add(full_key)
            return full_key
        try:
            return text.format(**params)
        except (KeyError, ValueError):
            with self._lock:
                self.missing_keys.add(full_key)
            return text

    def for_plugin(self, plugin_id: str) -> PluginTranslator:
        require_valid_plugin_id(plugin_id)
        return PluginTranslator(self, plugin_id)

    def language_label(self, code: str) -> str:
        key = "language.auto" if code == "auto" else f"language.{code}"
        return self.translate(key)

    @classmethod
    def validate_catalogues(
        cls,
        lang_dir: Path,
        *,
        plugin_ids: Iterable[str] = (),
    ) -> list[str]:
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
            for plugin_id in plugin_ids:
                prefix = f"plugins.{plugin_id}."
                leftovers = sorted(
                    key for key in catalogue if key.startswith(prefix)
                )
                if leftovers:
                    errors.append(
                        f"{language}: plugin keys in shared catalogue: "
                        + ", ".join(leftovers)
                    )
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

    @classmethod
    def validate_plugin_locales(
        cls,
        plugin_id: str,
        locales_dir: Path,
    ) -> list[str]:
        """Validate one plugin locale directory without registering it."""
        probe = cls(language="en", lang_dir=AppPaths.discover().lang_dir)
        return probe.register_plugin_locales(plugin_id, Path(locales_dir))
