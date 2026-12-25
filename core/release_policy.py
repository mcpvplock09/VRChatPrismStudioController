from __future__ import annotations

from collections.abc import Iterable


# Plugins that stay available in a local source checkout but must never be
# bundled into public release artifacts.
RELEASE_EXCLUDED_PLUGIN_IDS = frozenset({"lume_optic"})


def is_release_excluded_plugin(plugin_id: str) -> bool:
    return plugin_id in RELEASE_EXCLUDED_PLUGIN_IDS


def filter_release_modules(module_names: Iterable[str]) -> list[str]:
    """Return module names that are safe to include in public bundles."""
    included: list[str] = []
    for module_name in module_names:
        parts = module_name.split(".")
        if (
            len(parts) >= 2
            and parts[0] == "plugins"
            and is_release_excluded_plugin(parts[1])
        ):
            continue
        included.append(module_name)
    return included
