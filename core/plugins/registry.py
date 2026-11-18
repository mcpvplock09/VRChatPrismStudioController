from __future__ import annotations

from dataclasses import dataclass
import importlib
import pkgutil
from types import ModuleType
from typing import Iterable

from core.plugins.api import (
    PluginManifest,
)
from core.plugin_ids import require_valid_plugin_id


@dataclass(frozen=True, slots=True)
class PluginLoadError:
    module_name: str
    error: str


class PluginRegistry:
    """Discover built-in plugins while isolating invalid or broken modules."""

    def __init__(
        self,
        manifests: Iterable[PluginManifest] = (),
        errors: Iterable[PluginLoadError] = (),
    ) -> None:
        ordered = sorted(
            manifests,
            key=lambda item: (
                item.order,
                item.plugin_id,
            ),
        )
        self.manifests = tuple(ordered)
        self.errors = tuple(errors)

    @classmethod
    def discover(cls, package_name: str = "plugins") -> "PluginRegistry":
        errors: list[PluginLoadError] = []
        manifests: list[PluginManifest] = []
        seen_plugins: set[str] = set()

        try:
            package = importlib.import_module(package_name)
        except Exception as exc:
            return cls(errors=(PluginLoadError(package_name, str(exc)),))

        package_paths = getattr(package, "__path__", None)
        if package_paths is None:
            return cls(
                errors=(
                    PluginLoadError(
                        package_name,
                        "plugin package is not a package",
                    ),
                )
            )

        for module_info in sorted(
            pkgutil.iter_modules(package_paths),
            key=lambda item: item.name,
        ):
            if module_info.name.startswith("_"):
                continue
            module_name = f"{package_name}.{module_info.name}"
            try:
                module = importlib.import_module(module_name)
                manifest = _manifest_from_module(module)
                _validate_manifest(manifest)
            except Exception as exc:
                errors.append(PluginLoadError(module_name, str(exc)))
                continue

            if manifest.plugin_id in seen_plugins:
                errors.append(
                    PluginLoadError(
                        module_name,
                        f"duplicate plugin id: {manifest.plugin_id}",
                    )
                )
                continue
            seen_plugins.add(manifest.plugin_id)
            manifests.append(manifest)

        return cls(manifests, errors)

    def find(self, plugin_id: str) -> PluginManifest | None:
        return next(
            (
                manifest
                for manifest in self.manifests
                if manifest.plugin_id == plugin_id
            ),
            None,
        )


def _manifest_from_module(module: ModuleType) -> PluginManifest:
    manifest = getattr(module, "PLUGIN", None)
    if not isinstance(manifest, PluginManifest):
        raise TypeError("module must export PLUGIN as PluginManifest")
    return manifest


def _validate_manifest(manifest: PluginManifest) -> None:
    require_valid_plugin_id(manifest.plugin_id)
    if not manifest.label_key.strip():
        raise ValueError("plugin label_key cannot be empty")
    if manifest.label_key.startswith("plugins."):
        raise ValueError(
            "plugin label_key must be relative to the plugin namespace"
        )
    if not manifest.version.strip():
        raise ValueError("plugin version cannot be empty")
    if not isinstance(manifest.order, int):
        raise TypeError("plugin order must be an int")
    if not callable(manifest.factory):
        raise TypeError("plugin factory must be callable")
