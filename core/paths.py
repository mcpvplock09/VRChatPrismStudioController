from __future__ import annotations

import sys
from dataclasses import dataclass
from pathlib import Path

from core.plugin_ids import (
    PLUGIN_ID_RULE_TEXT,
    is_valid_plugin_id,
)


def _runtime_roots() -> tuple[Path, Path]:
    if getattr(sys, "frozen", False):
        app_root = Path(sys.executable).resolve().parent
        resource_root = Path(getattr(sys, "_MEIPASS", app_root)).resolve()
        return app_root, resource_root

    project_root = Path(__file__).resolve().parents[1]
    return project_root, project_root


@dataclass(frozen=True)
class AppPaths:
    app_root: Path
    resource_root: Path

    @classmethod
    def discover(cls) -> "AppPaths":
        app_root, resource_root = _runtime_roots()
        return cls(app_root=app_root, resource_root=resource_root)

    @property
    def config_path(self) -> Path:
        return self.app_root / "config.json"

    @property
    def plugin_data_dir(self) -> Path:
        return self.app_root / "plugin-data"

    @property
    def lang_dir(self) -> Path:
        return self.resource_root / "lang"

    def plugin_locales_dir(self, plugin_id: str) -> Path:
        """Return the locale directory shipped inside one plugin package."""
        if not is_valid_plugin_id(plugin_id):
            raise ValueError(
                f"plugin id must {PLUGIN_ID_RULE_TEXT}: {plugin_id!r}"
            )
        plugins_root = (self.resource_root / "plugins").resolve()
        path = (plugins_root / plugin_id / "locales").resolve()
        if path.parent != plugins_root / plugin_id:
            raise ValueError(f"plugin id escapes the plugin directory: {plugin_id!r}")
        return path

    @property
    def assets_dir(self) -> Path:
        return self.resource_root / "assets"

    @property
    def icon_path(self) -> Path:
        return self.assets_dir / "icon.png"

    @property
    def logo_path(self) -> Path:
        return self.assets_dir / "logo.jpg"

    @property
    def transparent_logo_path(self) -> Path:
        generated = self.assets_dir / "logo-transparent.png"
        if generated.exists():
            return generated
        return self.resource_root / "build" / "logo-transparent.png"

    @property
    def log_path(self) -> Path:
        return self.app_root / "vrcpsc.log"

    def ensure_user_dirs(self) -> None:
        for path in (self.app_root, self.plugin_data_dir):
            path.mkdir(parents=True, exist_ok=True)


def get_app_base_dir() -> Path:
    return AppPaths.discover().app_root


def get_default_config_path() -> Path:
    return AppPaths.discover().config_path
