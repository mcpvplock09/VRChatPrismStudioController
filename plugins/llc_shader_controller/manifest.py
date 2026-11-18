from __future__ import annotations

from dataclasses import dataclass
from typing import Literal


OSC_PREFIX = "/avatar/parameters/"


@dataclass(frozen=True, slots=True)
class LLCSection:
    section_id: str
    label_key: str
    order: int


@dataclass(frozen=True, slots=True)
class LLCControl:
    key: str
    kind: Literal["bool", "float"]
    section_id: str
    label: str
    default: bool | float
    transform: Literal[
        "unit",
        "temperature",
        "horizontal",
        "vertical",
    ] = "unit"
    osc_min: float = 0.0
    osc_max: float = 1.0
    aliases: tuple[str, ...] = ()

    @property
    def label_key(self) -> str:
        return f"control.{self.key}"


SECTIONS = (
    LLCSection(
        "light",
        "tab.light",
        0,
    ),
    LLCSection(
        "backlight",
        "tab.backlight",
        1,
    ),
)


CONTROLS = (
    LLCControl(
        "enabled",
        "bool",
        "light",
        "LLC Enable",
        False,
        aliases=("LightLimitEnable", "LLC_Enabled"),
    ),
    LLCControl(
        "brightness_min",
        "float",
        "light",
        "Brightness Lower Limit",
        0.05,
        aliases=("LightLimitMin", "LLC_BrightnessMin"),
    ),
    LLCControl(
        "brightness_max",
        "float",
        "light",
        "Brightness Upper Limit",
        1.0,
        aliases=("LightLimitMax", "LLC_BrightnessMax"),
    ),
    LLCControl(
        "color_temperature",
        "float",
        "light",
        "Color Temperature",
        0.0,
        transform="temperature",
        osc_min=-1.0,
        osc_max=1.0,
        aliases=(
            "LightLimitColorTemp",
            "LLC_ColorTemperature",
        ),
    ),
    LLCControl(
        "saturation",
        "float",
        "light",
        "Saturation",
        1.0,
        aliases=("LightLimitSaturation", "LLC_Saturation"),
    ),
    LLCControl(
        "direction_horizontal",
        "float",
        "light",
        "Light Direction Horizontal",
        0.5,
        transform="horizontal",
        aliases=(
            "LightLimitDirectionHorizontal",
            "LightLimitLightDirectionHorizontal",
            "LightLimitLightDirectionX",
            "LLC_LightDirectionHorizontal",
        ),
    ),
    LLCControl(
        "direction_vertical",
        "float",
        "light",
        "Light Direction Vertical",
        0.5,
        transform="vertical",
        aliases=(
            "LightLimitDirectionVertical",
            "LightLimitLightDirectionVertical",
            "LightLimitLightDirectionY",
            "LLC_LightDirectionVertical",
        ),
    ),
    LLCControl(
        "backlight_enabled",
        "bool",
        "backlight",
        "Backlight Enable",
        False,
        aliases=(
            "LightLimitBacklightEnabled",
            "LLC_BacklightEnabled",
        ),
    ),
    LLCControl(
        "backlight_strength",
        "float",
        "backlight",
        "Backlight Strength",
        0.5,
        aliases=(
            "LightLimitBacklightStrength",
            "LLC_BacklightStrength",
        ),
    ),
    LLCControl(
        "backlight_range",
        "float",
        "backlight",
        "Backlight Range",
        0.65,
        aliases=(
            "LightLimitBacklightRange",
            "LLC_BacklightRange",
        ),
    ),
    LLCControl(
        "backlight_blur",
        "float",
        "backlight",
        "Backlight Blur",
        0.05,
        aliases=(
            "LightLimitBacklightBlur",
            "LLC_BacklightBlur",
        ),
    ),
    LLCControl(
        "backlight_light_influence",
        "float",
        "backlight",
        "Backlight Light Influence",
        0.5,
        aliases=(
            "LightLimitBacklightDirectionality",
            "LightLimitBacklightLightInfluence",
            "LLC_BacklightLightInfluence",
        ),
    ),
    LLCControl(
        "backlight_view_influence",
        "float",
        "backlight",
        "Backlight View Influence",
        0.0,
        aliases=(
            "LightLimitBacklightViewInfluence",
            "LightLimitBacklightViewDirection",
            "LLC_BacklightViewInfluence",
        ),
    ),
)


CONTROLS_BY_KEY = {control.key: control for control in CONTROLS}
CONTROL_KEYS = frozenset(CONTROLS_BY_KEY)
DEFAULT_VALUES = {
    control.key: control.default for control in CONTROLS
}

TEMPERATURE_MIN_KELVIN = 2000.0
TEMPERATURE_NEUTRAL_KELVIN = 6500.0
TEMPERATURE_MAX_KELVIN = 10000.0
HORIZONTAL_MIN_DEGREES = -180.0
HORIZONTAL_MAX_DEGREES = 180.0
VERTICAL_MIN_DEGREES = -90.0
VERTICAL_MAX_DEGREES = 90.0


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


def temperature_name(kelvin: float) -> Literal["warm", "neutral", "cool"]:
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


def normalized_to_osc(control: LLCControl, value: float) -> float:
    normalized = clamp(value)
    if control.osc_min == 0.0 and control.osc_max == 1.0:
        return normalized
    return control.osc_min + normalized * (
        control.osc_max - control.osc_min
    )


def osc_to_normalized(control: LLCControl, value: float) -> float:
    if control.osc_max == control.osc_min:
        return 0.0
    return clamp(
        (float(value) - control.osc_min)
        / (control.osc_max - control.osc_min)
    )


def value_to_display(control: LLCControl, value: float) -> float:
    if control.transform == "temperature":
        return value_to_kelvin(value)
    if control.transform == "horizontal":
        return value_to_horizontal(value)
    if control.transform == "vertical":
        return value_to_vertical(value)
    return osc_to_normalized(control, value)


def display_to_value(control: LLCControl, value: float) -> float:
    if control.transform == "temperature":
        return kelvin_to_value(value)
    if control.transform == "horizontal":
        return horizontal_to_value(value)
    if control.transform == "vertical":
        return vertical_to_value(value)
    return normalized_to_osc(control, value)


def controls_for_section(section_id: str) -> tuple[LLCControl, ...]:
    return tuple(
        control
        for control in CONTROLS
        if control.section_id == section_id
    )


assert len(CONTROLS) == 13
assert len(CONTROLS_BY_KEY) == 13
assert len({alias.casefold() for item in CONTROLS for alias in item.aliases}) == sum(
    len(item.aliases) for item in CONTROLS
)
assert abs(value_to_kelvin(0.0) - TEMPERATURE_NEUTRAL_KELVIN) < 1e-9
assert abs(value_to_horizontal(0.5)) < 1e-9
assert abs(value_to_vertical(0.5)) < 1e-9


def self_test() -> list[str]:
    """Static validation of the LLC Shader Controller manifest."""
    errors: list[str] = []
    keys = [control.key for control in CONTROLS]
    if len(keys) != len(set(keys)):
        errors.append("duplicate control keys")
    seen_aliases: set[str] = set()
    for control in CONTROLS:
        if not control.key.strip():
            errors.append("control key cannot be empty")
        if control.kind not in ("bool", "float"):
            errors.append(f"{control.key}: invalid kind {control.kind!r}")
        if not control.label_key or control.label_key.startswith("plugins."):
            errors.append(f"{control.key}: label key must be relative")
        if (
            not isinstance(control.osc_min, (int, float))
            or not isinstance(control.osc_max, (int, float))
            or control.osc_min > control.osc_max
        ):
            errors.append(f"{control.key}: invalid OSC range")
        if control.kind == "float" and not (
            control.osc_min <= float(control.default) <= control.osc_max
        ):
            errors.append(f"{control.key}: default outside OSC range")
        if control.kind == "bool" and not isinstance(control.default, bool):
            errors.append(f"{control.key}: bool default must be bool")
        for alias in control.aliases:
            if not alias or not alias.strip() or "/" in alias:
                errors.append(f"{control.key}: invalid alias {alias!r}")
                continue
            folded = alias.casefold()
            if folded in seen_aliases:
                errors.append(f"duplicate alias: {alias}")
            seen_aliases.add(folded)
    section_ids = [section.section_id for section in SECTIONS]
    if len(section_ids) != len(set(section_ids)):
        errors.append("duplicate section ids")
    for section in SECTIONS:
        if not section.label_key or section.label_key.startswith("plugins."):
            errors.append(f"{section.section_id}: label key must be relative")
        if not isinstance(section.order, int):
            errors.append(f"{section.section_id}: order must be an int")
    return errors
