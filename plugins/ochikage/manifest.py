from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Literal


OSC_PREFIX = "/avatar/parameters/"
NATIVE_PREFIX = "Ochikage/"
BRIDGE_PREFIX = "PSC/Ochikage/"

PLUGIN_ID = "ochikage"
PLUGIN_VERSION = "1.0.2"
CATALOG_SCHEMA_VERSION = 1
OCHIKAGE_COMPATIBILITY = "1.3.x"

AZIMUTH_MIN_DEGREES = -180.0
AZIMUTH_MAX_DEGREES = 180.0
ELEVATION_MIN_DEGREES = -90.0
ELEVATION_MAX_DEGREES = 90.0
POSITION_MIN_CENTIMETERS = -100.0
POSITION_MAX_CENTIMETERS = 100.0
SCALE_MIN = 2.0
SCALE_MAX = 50.0
SCALE_DEFAULT = 5.0


@dataclass(frozen=True, slots=True)
class OchikageSection:
    section_id: str
    label_key: str
    order: int


@dataclass(frozen=True, slots=True)
class OchikageParameter:
    key: str
    kind: Literal["bool", "float"]
    section_id: str
    label: str
    default: bool | float
    bridge: bool = False
    visible: bool = True
    persistent: bool = True
    optional: bool = False

    @property
    def address(self) -> str:
        return f"{OSC_PREFIX}{self.key}"

    @property
    def label_key(self) -> str:
        return "parameter." + self.key.replace("/", ".")


SECTIONS = (
    OchikageSection("shadow", "section.shadow", 0),
    OchikageSection("color", "section.color", 1),
    OchikageSection("behavior", "section.behavior", 2),
    OchikageSection("presets", "section.presets", 3),
)


PARAMETERS = (
    OchikageParameter(
        "Ochikage/Enable",
        "bool",
        "shadow",
        "Ochikage Enable",
        True,
    ),
    OchikageParameter(
        "Ochikage/SetShadowtDir",
        "bool",
        "shadow",
        "Use Right Hand Direction",
        False,
        persistent=False,
    ),
    OchikageParameter(
        "Ochikage/BluarScale",
        "float",
        "shadow",
        "Shadow Blur",
        0.1,
    ),
    OchikageParameter(
        "Ochikage/ColorR",
        "float",
        "color",
        "Red",
        0.0,
    ),
    OchikageParameter(
        "Ochikage/ColorG",
        "float",
        "color",
        "Green",
        0.0,
    ),
    OchikageParameter(
        "Ochikage/ColorB",
        "float",
        "color",
        "Blue",
        0.0,
    ),
    OchikageParameter(
        "Ochikage/ColorA",
        "float",
        "color",
        "Alpha",
        0.5,
    ),
    OchikageParameter(
        "Ochikage/IsLocal",
        "bool",
        "behavior",
        "Local Only Visibility",
        False,
    ),
    OchikageParameter(
        "Ochikage/IsWorld",
        "bool",
        "behavior",
        "World Camera Mode",
        False,
        visible=False,
        persistent=False,
        optional=True,
    ),
    OchikageParameter(
        "Ochikage/Solid",
        "bool",
        "behavior",
        "Solid Shadow",
        False,
        optional=True,
    ),
    OchikageParameter(
        "PSC/Ochikage/Azimuth",
        "float",
        "shadow",
        "Azimuth",
        0.5,
        bridge=True,
    ),
    OchikageParameter(
        "PSC/Ochikage/Elevation",
        "float",
        "shadow",
        "Elevation",
        0.5,
        bridge=True,
    ),
    OchikageParameter(
        "PSC/Ochikage/OffsetX",
        "float",
        "shadow",
        "Horizontal Offset",
        0.5,
        bridge=True,
    ),
    OchikageParameter(
        "PSC/Ochikage/OffsetY",
        "float",
        "shadow",
        "Vertical Offset",
        0.5,
        bridge=True,
    ),
    OchikageParameter(
        "PSC/Ochikage/OffsetZ",
        "float",
        "shadow",
        "Depth Offset",
        0.5,
        bridge=True,
    ),
    OchikageParameter(
        "PSC/Ochikage/Scale",
        "float",
        "shadow",
        "Orthographic Scale",
        (SCALE_DEFAULT - SCALE_MIN) / (SCALE_MAX - SCALE_MIN),
        bridge=True,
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
VISIBLE_PARAMETERS = tuple(
    parameter for parameter in PARAMETERS if parameter.visible
)
VISIBLE_KEYS = frozenset(parameter.key for parameter in VISIBLE_PARAMETERS)
PERSISTENT_KEYS = frozenset(
    parameter.key for parameter in PARAMETERS if parameter.persistent
)
BRIDGE_PARAMETERS = tuple(
    parameter for parameter in PARAMETERS if parameter.bridge
)
BRIDGE_KEYS = frozenset(parameter.key for parameter in BRIDGE_PARAMETERS)
NATIVE_KEYS = frozenset(
    parameter.key for parameter in PARAMETERS if not parameter.bridge
)

AZIMUTH_KEY = "PSC/Ochikage/Azimuth"
ELEVATION_KEY = "PSC/Ochikage/Elevation"
OFFSET_X_KEY = "PSC/Ochikage/OffsetX"
OFFSET_Y_KEY = "PSC/Ochikage/OffsetY"
OFFSET_Z_KEY = "PSC/Ochikage/OffsetZ"
SCALE_KEY = "PSC/Ochikage/Scale"
ENABLE_KEY = "Ochikage/Enable"
DIRECTION_TRIGGER_KEY = "Ochikage/SetShadowtDir"
BLUR_KEY = "Ochikage/BluarScale"
COLOR_R_KEY = "Ochikage/ColorR"
COLOR_G_KEY = "Ochikage/ColorG"
COLOR_B_KEY = "Ochikage/ColorB"
COLOR_A_KEY = "Ochikage/ColorA"
LOCAL_KEY = "Ochikage/IsLocal"
SOLID_KEY = "Ochikage/Solid"

NATIVE_REQUIRED_KEYS = frozenset(
    {
        ENABLE_KEY,
        DIRECTION_TRIGGER_KEY,
        BLUR_KEY,
        COLOR_R_KEY,
        COLOR_G_KEY,
        COLOR_B_KEY,
        COLOR_A_KEY,
        LOCAL_KEY,
    }
)

POSITION_KEYS = (OFFSET_X_KEY, OFFSET_Y_KEY, OFFSET_Z_KEY)
COLOR_KEYS = (COLOR_R_KEY, COLOR_G_KEY, COLOR_B_KEY, COLOR_A_KEY)


def parameters_for_section(
    section_id: str,
) -> tuple[OchikageParameter, ...]:
    return tuple(
        parameter
        for parameter in VISIBLE_PARAMETERS
        if parameter.section_id == section_id
    )


def clamp_unit(value: float) -> float:
    return max(0.0, min(1.0, float(value)))


def azimuth_to_value(degrees: float) -> float:
    return clamp_unit(
        (float(degrees) - AZIMUTH_MIN_DEGREES)
        / (AZIMUTH_MAX_DEGREES - AZIMUTH_MIN_DEGREES)
    )


def value_to_azimuth(value: float) -> float:
    return (
        AZIMUTH_MIN_DEGREES
        + clamp_unit(value)
        * (AZIMUTH_MAX_DEGREES - AZIMUTH_MIN_DEGREES)
    )


def elevation_to_value(degrees: float) -> float:
    return clamp_unit(
        (float(degrees) - ELEVATION_MIN_DEGREES)
        / (ELEVATION_MAX_DEGREES - ELEVATION_MIN_DEGREES)
    )


def value_to_elevation(value: float) -> float:
    return (
        ELEVATION_MIN_DEGREES
        + clamp_unit(value)
        * (ELEVATION_MAX_DEGREES - ELEVATION_MIN_DEGREES)
    )


def centimeters_to_value(centimeters: float) -> float:
    return clamp_unit(
        (float(centimeters) - POSITION_MIN_CENTIMETERS)
        / (POSITION_MAX_CENTIMETERS - POSITION_MIN_CENTIMETERS)
    )


def value_to_centimeters(value: float) -> float:
    return (
        POSITION_MIN_CENTIMETERS
        + clamp_unit(value)
        * (POSITION_MAX_CENTIMETERS - POSITION_MIN_CENTIMETERS)
    )


def scale_to_value(size: float) -> float:
    return clamp_unit(
        (float(size) - SCALE_MIN) / (SCALE_MAX - SCALE_MIN)
    )


def value_to_scale(value: float) -> float:
    return SCALE_MIN + clamp_unit(value) * (SCALE_MAX - SCALE_MIN)


def _preset(
    preset_id: str,
    label_key: str,
    *,
    azimuth: float = 0.0,
    elevation: float = 0.0,
    scale: float = SCALE_DEFAULT,
) -> tuple[str, str, dict[str, bool | float]]:
    values: dict[str, bool | float] = {
        AZIMUTH_KEY: azimuth_to_value(azimuth),
        ELEVATION_KEY: elevation_to_value(elevation),
        OFFSET_X_KEY: 0.5,
        OFFSET_Y_KEY: 0.5,
        OFFSET_Z_KEY: 0.5,
        SCALE_KEY: scale_to_value(scale),
    }
    return preset_id, label_key, values


BUILTIN_PRESETS = (
    _preset("neutral", "preset.neutral"),
    _preset("left_45", "preset.left_45", azimuth=-45.0, elevation=15.0),
    _preset("right_45", "preset.right_45", azimuth=45.0, elevation=15.0),
    _preset("top", "preset.top", elevation=70.0, scale=4.0),
    _preset("low", "preset.low", elevation=-25.0, scale=6.0),
    _preset("portrait", "preset.portrait", elevation=10.0, scale=3.0),
    _preset("wide", "preset.wide", elevation=0.0, scale=15.0),
)
BUILTIN_PRESETS_BY_ID = {
    preset_id: (label_key, values)
    for preset_id, label_key, values in BUILTIN_PRESETS
}


def validate_keys(keys: Iterable[str]) -> frozenset[str]:
    unknown = set(keys) - PARAMETER_KEYS
    if unknown:
        raise ValueError(
            "unknown Ochikage parameters: " + ", ".join(sorted(unknown))
        )
    return frozenset(keys)


def self_test() -> list[str]:
    errors: list[str] = []
    keys = [parameter.key for parameter in PARAMETERS]
    addresses = [parameter.address for parameter in PARAMETERS]
    if len(keys) != len(set(keys)):
        errors.append("duplicate parameter keys")
    if len(addresses) != len(set(addresses)):
        errors.append("duplicate parameter addresses")
    for parameter in PARAMETERS:
        if parameter.kind not in ("bool", "float"):
            errors.append(f"{parameter.key}: invalid kind")
        if not parameter.address.startswith(OSC_PREFIX):
            errors.append(f"{parameter.key}: invalid address")
        if not parameter.label_key.startswith("parameter."):
            errors.append(f"{parameter.key}: invalid label key")
        if parameter.kind == "bool" and not isinstance(
            parameter.default,
            bool,
        ):
            errors.append(f"{parameter.key}: bool default")
        if parameter.kind == "float" and not (
            0.0 <= float(parameter.default) <= 1.0
        ):
            errors.append(f"{parameter.key}: float default")
    section_ids = [section.section_id for section in SECTIONS]
    if len(section_ids) != len(set(section_ids)):
        errors.append("duplicate section ids")
    if OCHIKAGE_COMPATIBILITY != "1.3.x":
        errors.append("unexpected Ochikage compatibility target")
    if BRIDGE_KEYS != frozenset(
        {
            AZIMUTH_KEY,
            ELEVATION_KEY,
            OFFSET_X_KEY,
            OFFSET_Y_KEY,
            OFFSET_Z_KEY,
            SCALE_KEY,
        }
    ):
        errors.append("unexpected bridge parameter set")
    return errors
