"""Extensible built-in plugin contracts and discovery helpers."""

from core.plugins.api import (
    PluginHost,
    PluginManifest,
    PluginRuntime,
)
from core.plugins.registry import PluginLoadError, PluginRegistry

__all__ = [
    "PluginHost",
    "PluginLoadError",
    "PluginManifest",
    "PluginRegistry",
    "PluginRuntime",
]
