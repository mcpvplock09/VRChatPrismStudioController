from __future__ import annotations

import math
from typing import Any, Literal

from core.plugins.api import OscValue


def validate_osc_value(
    kind: Literal["bool", "float"],
    raw: Any,
    minimum: float | None = None,
    maximum: float | None = None,
) -> OscValue | None:
    """Validate an incoming OSC value without clamping.

    Boolean parameters only accept real booleans or numeric 0/1. Float
    parameters accept finite int/float values (never bool) inside the
    declared range. Strings, objects, NaN/Inf and out-of-range values are
    rejected by returning None.
    """
    if kind == "bool":
        if isinstance(raw, bool):
            return raw
        if isinstance(raw, (int, float)) and not isinstance(raw, bool):
            if float(raw) == 1.0:
                return True
            if float(raw) == 0.0:
                return False
        return None

    if isinstance(raw, bool) or not isinstance(raw, (int, float)):
        return None
    value = float(raw)
    if not math.isfinite(value):
        return None
    if minimum is not None and value < float(minimum):
        return None
    if maximum is not None and value > float(maximum):
        return None
    return value
