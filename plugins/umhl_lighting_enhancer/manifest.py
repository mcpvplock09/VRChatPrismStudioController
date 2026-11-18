from __future__ import annotations

from dataclasses import dataclass
from typing import Literal


OSC_PREFIX = "/avatar/parameters/"


@dataclass(frozen=True, slots=True)
class UMHLSection:
    section_id: str
    label_key: str
    order: int


@dataclass(frozen=True, slots=True)
class UMHLParameter:
    key: str
    kind: Literal["bool", "float"]
    section_id: str
    label: str
    default: bool | float

    @property
    def address(self) -> str:
        return f"{OSC_PREFIX}{self.key}"

    @property
    def label_key(self) -> str:
        return (
            "parameter."
            f"{self.key.replace('/', '.')}"
        )


SECTIONS = (
    UMHLSection(
        "main",
        "section.main",
        0,
    ),
    UMHLSection(
        "sun_override",
        "section.sun_override",
        1,
    ),
    UMHLSection(
        "flare",
        "section.flare",
        2,
    ),
    UMHLSection(
        "backlight",
        "section.backlight",
        3,
    ),
)


PARAMETERS = (
    UMHLParameter("LE_Enabled", "bool", "main", "Master Switch", False),
    UMHLParameter("LE_Sync_Enabled", "bool", "main", "Sync Switch", False),
    UMHLParameter("LE_DepthLight", "bool", "main", "Depth Light", False),
    UMHLParameter(
        "LE_Flare_Enabled",
        "bool",
        "flare",
        "Sunshine Flare Switch",
        False,
    ),
    UMHLParameter(
        "LE_Flare_ExposureRadial",
        "float",
        "flare",
        "Exposure",
        0.2,
    ),
    UMHLParameter(
        "LE_Flare_DepthLimit",
        "float",
        "flare",
        "X-Ray",
        1.0,
    ),
    UMHLParameter(
        "LE_BackLight_Enabled",
        "bool",
        "backlight",
        "BackLight Switch",
        False,
    ),
    UMHLParameter(
        "LE_BackLight_Exposure",
        "float",
        "backlight",
        "Exposure",
        0.1,
    ),
    UMHLParameter(
        "LE_BackLight_SunThreshold",
        "float",
        "backlight",
        "Sun Threshold",
        0.75,
    ),
    UMHLParameter(
        "LE_BackLight_ViewThreshold",
        "float",
        "backlight",
        "Rim Threshold",
        0.2,
    ),
    UMHLParameter(
        "LE_BackLight_Blend",
        "float",
        "backlight",
        "Blend",
        0.8,
    ),
    UMHLParameter(
        "LE_BackLight_Smooth",
        "float",
        "backlight",
        "Smooth",
        0.4,
    ),
    UMHLParameter(
        "LE_BackLight_MinDistance",
        "float",
        "backlight",
        "Min Distance",
        0.0,
    ),
    UMHLParameter(
        "LE_BackLight_MaxDistance",
        "float",
        "backlight",
        "Max Distance",
        1.0,
    ),
    UMHLParameter(
        "LE_Flare_SunColorOverride",
        "bool",
        "sun_override",
        "Color Override",
        False,
    ),
    UMHLParameter(
        "LE_Flare_SunColorHue",
        "float",
        "sun_override",
        "Color Hue",
        0.0,
    ),
    UMHLParameter(
        "LE_Flare_SunColorSaturation",
        "float",
        "sun_override",
        "Color Saturation",
        1.0,
    ),
    UMHLParameter(
        "LE_Flare_SunDirectionOverride",
        "bool",
        "sun_override",
        "Direction Override",
        False,
    ),
    UMHLParameter(
        "LE_Flare_SunDirectionX",
        "float",
        "sun_override",
        "Direction Vertical",
        0.3,
    ),
    UMHLParameter(
        "LE_Flare_SunDirectionY",
        "float",
        "sun_override",
        "Direction Horizontal",
        0.5,
    ),
)


PARAMETERS_BY_KEY = {parameter.key: parameter for parameter in PARAMETERS}
PARAMETERS_BY_ADDRESS = {
    parameter.address: parameter for parameter in PARAMETERS
}
PARAMETER_KEYS = frozenset(PARAMETERS_BY_KEY)
DEFAULT_VALUES = {
    parameter.key: parameter.default for parameter in PARAMETERS
}

DIRECTION_ELEVATION_KEY = "LE_Flare_SunDirectionX"
DIRECTION_AZIMUTH_KEY = "LE_Flare_SunDirectionY"
DEFAULT_ELEVATION_DEGREES = -36.0
DEFAULT_AZIMUTH_DEGREES = 0.0
COLOR_HUE_KEY = "LE_Flare_SunColorHue"
COLOR_SATURATION_KEY = "LE_Flare_SunColorSaturation"
DEFAULT_HUE_DEGREES = 0.0
DEFAULT_STRENGTH_PERCENT = 100.0

assert len(PARAMETERS) == 20
assert len(PARAMETERS_BY_ADDRESS) == 20
assert sum(item.kind == "bool" for item in PARAMETERS) == 7
assert sum(item.kind == "float" for item in PARAMETERS) == 13
assert all(
    item.address.startswith(f"{OSC_PREFIX}LE_") for item in PARAMETERS
)


def parameters_for_section(
    section_id: str,
) -> tuple[UMHLParameter, ...]:
    return tuple(
        parameter
        for parameter in PARAMETERS
        if parameter.section_id == section_id
    )


def clamp_unit(value: float) -> float:
    return max(0.0, min(1.0, float(value)))


def elevation_to_value(elevation_degrees: float) -> float:
    """Map -90..90 degrees to the 0..1 Direction Vertical parameter."""
    return clamp_unit((float(elevation_degrees) + 90.0) / 180.0)


def value_to_elevation(value: float) -> float:
    """Map the 0..1 Direction Vertical parameter to -90..90 degrees."""
    return clamp_unit(value) * 180.0 - 90.0


def azimuth_to_value(azimuth_degrees: float) -> float:
    """Map -180..180 degrees to the 0..1 Direction Horizontal parameter."""
    return clamp_unit((float(azimuth_degrees) + 180.0) / 360.0)


def value_to_azimuth(value: float) -> float:
    """Map the 0..1 Direction Horizontal parameter to -180..180 degrees."""
    return clamp_unit(value) * 360.0 - 180.0


def hue_degrees_to_value(hue_degrees: float) -> float:
    """Map 0..360 degrees to the 0..1 Color Hue parameter."""
    return clamp_unit(float(hue_degrees) / 360.0)


def value_to_hue_degrees(value: float) -> float:
    """Map the 0..1 Color Hue parameter to 0..360 degrees."""
    return clamp_unit(value) * 360.0


def strength_percent_to_value(percent: float) -> float:
    """Map 0..100 percent to the 0..1 Color Saturation parameter."""
    return clamp_unit(float(percent) / 100.0)


def value_to_strength_percent(value: float) -> float:
    """Map the 0..1 Color Saturation parameter to 0..100 percent."""
    return clamp_unit(value) * 100.0


assert abs(
    DEFAULT_VALUES[DIRECTION_ELEVATION_KEY]
    - elevation_to_value(DEFAULT_ELEVATION_DEGREES)
) < 1e-9
assert abs(
    DEFAULT_VALUES[DIRECTION_AZIMUTH_KEY]
    - azimuth_to_value(DEFAULT_AZIMUTH_DEGREES)
) < 1e-9
assert abs(
    DEFAULT_VALUES[COLOR_HUE_KEY]
    - hue_degrees_to_value(DEFAULT_HUE_DEGREES)
) < 1e-9
assert abs(
    DEFAULT_VALUES[COLOR_SATURATION_KEY]
    - strength_percent_to_value(DEFAULT_STRENGTH_PERCENT)
) < 1e-9


def self_test() -> list[str]:
    """Static validation of the UMHL LightingEnhancer manifest."""
    errors: list[str] = []
    keys = [parameter.key for parameter in PARAMETERS]
    if len(keys) != len(set(keys)):
        errors.append("duplicate parameter keys")
    seen_addresses: set[str] = set()
    for parameter in PARAMETERS:
        if not parameter.key.strip():
            errors.append("parameter key cannot be empty")
        if parameter.kind not in ("bool", "float"):
            errors.append(f"{parameter.key}: invalid kind {parameter.kind!r}")
        if not parameter.label_key or parameter.label_key.startswith("plugins."):
            errors.append(f"{parameter.key}: label key must be relative")
        if not parameter.address.startswith("/avatar/parameters/"):
            errors.append(f"{parameter.key}: invalid address")
        if parameter.address in seen_addresses:
            errors.append(f"duplicate address: {parameter.address}")
        seen_addresses.add(parameter.address)
        if parameter.kind == "float" and not 0.0 <= float(parameter.default) <= 1.0:
            errors.append(f"{parameter.key}: default outside 0..1")
        if parameter.kind == "bool" and not isinstance(parameter.default, bool):
            errors.append(f"{parameter.key}: bool default must be bool")
    section_ids = [section.section_id for section in SECTIONS]
    if len(section_ids) != len(set(section_ids)):
        errors.append("duplicate section ids")
    for section in SECTIONS:
        if not section.label_key or section.label_key.startswith("plugins."):
            errors.append(f"{section.section_id}: label key must be relative")
        if not isinstance(section.order, int):
            errors.append(f"{section.section_id}: order must be an int")
    return errors
