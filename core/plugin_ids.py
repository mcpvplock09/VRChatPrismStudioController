from __future__ import annotations

import re


# Public, human-readable description used in errors and documentation.
PLUGIN_ID_RULE_TEXT = (
    "start with a lowercase ASCII letter and contain only "
    "lowercase letters, digits, and underscores"
)

# Internal implementation detail; callers should use is_valid_plugin_id().
_PLUGIN_ID_PATTERN = re.compile(r"^[a-z][a-z0-9_]*$")


def is_valid_plugin_id(plugin_id: str) -> bool:
    return bool(_PLUGIN_ID_PATTERN.match(plugin_id))


def require_valid_plugin_id(
    plugin_id: str,
    *,
    field: str = "plugin_id",
) -> str:
    if not is_valid_plugin_id(plugin_id):
        raise ValueError(f"{field} must {PLUGIN_ID_RULE_TEXT}")
    return plugin_id
