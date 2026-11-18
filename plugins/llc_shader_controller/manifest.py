from __future__ import annotations

from typing import Iterable

from plugins.llc_shader_controller.catalog import (
    CATALOG,
    CATALOG_BY_ID,
    CATALOG_SCHEMA_VERSION,
    CONTROL_IDS,
    DEFAULT_VALUES,
    LLCParameterSpec,
    LLC_VERSION,
    PARAMETER_PREFIX,
    SYSTEM_PREFIX,
    controls_for_group,
    controls_for_section,
)


OSC_PREFIX = "/avatar/parameters/"

# Compatibility names used by the existing plugin architecture.
LLCControl = LLCParameterSpec
CONTROLS = CATALOG
CONTROLS_BY_KEY = CATALOG_BY_ID
CONTROL_KEYS = CONTROL_IDS
PARAMETERS = CATALOG
PARAMETER_KEYS = CONTROL_IDS

TEMPERATURE_MIN_KELVIN = 2000.0
TEMPERATURE_NEUTRAL_KELVIN = 6500.0
TEMPERATURE_MAX_KELVIN = 10000.0
HORIZONTAL_MIN_DEGREES = -180.0
HORIZONTAL_MAX_DEGREES = 180.0
VERTICAL_MIN_DEGREES = -90.0
VERTICAL_MAX_DEGREES = 90.0

DIRECTION_ENABLED_KEY = "direction_enabled"
DIRECTION_ELEVATION_KEY = "direction_vertical"
DIRECTION_AZIMUTH_KEY = "direction_horizontal"
STANDARD_LIGHT_DIRECTION_KEY = "light_direction"
COLOR_HUE_KEY = "hue"
COLOR_SATURATION_KEY = "saturation"

ANIMATED_CONTROL_IDS = frozenset(
    spec.control_id
    for spec in CATALOG
    if spec.animation_default
)


def clamp(value: float, low: float = 0.0, high: float = 1.0) -> float:
    return max(low, min(high, float(value)))


def kelvin_to_value(kelvin: float) -> float:
    """Map 2000..10000 K to LLC's -1..1 color-temperature offset."""
    temperature = clamp(
        kelvin,
        TEMPERATURE_MIN_KELVIN,
        TEMPERATURE_MAX_KELVIN,
    )
    if temperature < TEMPERATURE_NEUTRAL_KELVIN:
        return clamp(
            -(TEMPERATURE_NEUTRAL_KELVIN - temperature)
            / (TEMPERATURE_NEUTRAL_KELVIN - TEMPERATURE_MIN_KELVIN),
            -1.0,
            0.0,
        )
    return clamp(
        (temperature - TEMPERATURE_NEUTRAL_KELVIN)
        / (TEMPERATURE_MAX_KELVIN - TEMPERATURE_NEUTRAL_KELVIN),
        0.0,
        1.0,
    )


def value_to_kelvin(value: float) -> float:
    normalized = clamp(value, -1.0, 1.0)
    if normalized < 0.0:
        return (
            TEMPERATURE_NEUTRAL_KELVIN
            + normalized
            * (TEMPERATURE_NEUTRAL_KELVIN - TEMPERATURE_MIN_KELVIN)
        )
    return (
        TEMPERATURE_NEUTRAL_KELVIN
        + normalized
        * (TEMPERATURE_MAX_KELVIN - TEMPERATURE_NEUTRAL_KELVIN)
    )


def temperature_name(kelvin: float) -> str:
    if kelvin < 5000.0:
        return "warm"
    if kelvin > 7000.0:
        return "cool"
    return "neutral"


def horizontal_to_value(degrees: float) -> float:
    return clamp(
        (float(degrees) - HORIZONTAL_MIN_DEGREES)
        / (HORIZONTAL_MAX_DEGREES - HORIZONTAL_MIN_DEGREES),
    )


def value_to_horizontal(value: float) -> float:
    return (
        HORIZONTAL_MIN_DEGREES
        + clamp(value) * (HORIZONTAL_MAX_DEGREES - HORIZONTAL_MIN_DEGREES)
    )


def vertical_to_value(degrees: float) -> float:
    return clamp(
        (float(degrees) - VERTICAL_MIN_DEGREES)
        / (VERTICAL_MAX_DEGREES - VERTICAL_MIN_DEGREES),
    )


def value_to_vertical(value: float) -> float:
    return (
        VERTICAL_MIN_DEGREES
        + clamp(value) * (VERTICAL_MAX_DEGREES - VERTICAL_MIN_DEGREES)
    )


def value_to_display(
    control: LLCParameterSpec,
    value: float,
) -> float:
    if control.transform == "temperature":
        return value_to_kelvin(value)
    if control.transform == "horizontal":
        return value_to_horizontal(value)
    if control.transform == "vertical":
        return value_to_vertical(value)
    return control.raw_min + clamp(value) * (
        control.raw_max - control.raw_min
    )


def display_to_value(
    control: LLCParameterSpec,
    value: float,
) -> float:
    if control.transform == "temperature":
        return kelvin_to_value(value)
    if control.transform == "horizontal":
        return horizontal_to_value(value)
    if control.transform == "vertical":
        return vertical_to_value(value)
    if control.raw_max == control.raw_min:
        return 0.0
    return clamp(
        (float(value) - control.raw_min)
        / (control.raw_max - control.raw_min)
    )


def parameters_for_section(section_id: str) -> tuple[LLCParameterSpec, ...]:
    return controls_for_section(section_id)


def parameters_for_group(group_id: str) -> tuple[LLCParameterSpec, ...]:
    return controls_for_group(group_id)


def validate_manifest(
    controls: Iterable[LLCParameterSpec] = CATALOG,
) -> list[str]:
    errors: list[str] = []
    items = tuple(controls)
    ids = [item.control_id for item in items]
    paths = [item.path for item in items]
    if len(ids) != len(set(ids)):
        errors.append("duplicate control ids")
    if len(paths) != len(set(paths)):
        errors.append("duplicate parameter paths")
    for item in items:
        if not item.control_id.strip():
            errors.append("control id cannot be empty")
        if not item.path or item.path.startswith("/"):
            errors.append(f"{item.control_id}: invalid path")
        if item.kind not in ("bool", "float"):
            errors.append(f"{item.control_id}: invalid kind")
        if item.kind == "float" and item.raw_max <= item.raw_min:
            errors.append(f"{item.control_id}: invalid range")
    if LLC_VERSION != "2.12.2":
        errors.append("unexpected LLC catalog version")
    if CATALOG_SCHEMA_VERSION < 1:
        errors.append("invalid LLC catalog schema version")
    return errors
