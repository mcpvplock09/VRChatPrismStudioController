from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

OSC_PREFIX = "/avatar/parameters/"
PLUGIN_ID = "shadowfield"
PLUGIN_VERSION = "1.0.0"
SHADOWFIELD_COMPATIBILITY = "1.2.2"

YAW_MIN_DEGREES = -180.0
YAW_MAX_DEGREES = 180.0
PITCH_MIN_DEGREES = -89.0
PITCH_MAX_DEGREES = 89.0


@dataclass(frozen=True, slots=True)
class ShadowFieldParameter:
    key: str
    kind: Literal["bool", "float"]
    section: Literal["mode", "direction", "shadow", "effects", "maintenance"]
    default: bool | float
    required: bool = False
    preset: bool = False
    trigger: bool = False

    @property
    def address(self) -> str:
        return f"{OSC_PREFIX}{self.key}"

    @property
    def label_key(self) -> str:
        return "parameter." + self.key


PARAMETERS = (
    ShadowFieldParameter(
        "ShF_EnableSync",
        "bool",
        "mode",
        False,
        required=True,
    ),
    ShadowFieldParameter(
        "ShF_EnableLocal",
        "bool",
        "mode",
        False,
        required=True,
    ),
    ShadowFieldParameter(
        "ShF_LocalOnly",
        "bool",
        "mode",
        False,
        required=True,
    ),
    ShadowFieldParameter("ShF_Controller", "bool", "mode", False),
    ShadowFieldParameter("ShF_CamOnly", "bool", "mode", False),
    ShadowFieldParameter("ShF_ForGimmickCamera", "bool", "mode", False),
    ShadowFieldParameter("ShF_WorldFix", "bool", "mode", False),
    ShadowFieldParameter(
        "ShF_OffsetYaw",
        "float",
        "direction",
        0.5,
        required=True,
        preset=True,
    ),
    ShadowFieldParameter(
        "ShF_OffsetPitch",
        "float",
        "direction",
        0.25,
        required=True,
        preset=True,
    ),
    ShadowFieldParameter(
        "ShF_Shadow",
        "float",
        "shadow",
        0.75,
        required=True,
        preset=True,
    ),
    ShadowFieldParameter(
        "ShF_ShadowBlur",
        "float",
        "shadow",
        1.0,
        required=True,
        preset=True,
    ),
    ShadowFieldParameter("ShF_Shade", "float", "shadow", 0.0, preset=True),
    ShadowFieldParameter("ShF_LightSize", "float", "shadow", 0.5, preset=True),
    ShadowFieldParameter("ShF_AreaRadius", "float", "shadow", 0.0, preset=True),
    ShadowFieldParameter(
        "ShF_EditAreaRadius",
        "bool",
        "shadow",
        False,
        preset=True,
    ),
    ShadowFieldParameter(
        "ShF_PBSize_Stretch",
        "float",
        "shadow",
        0.0,
        preset=True,
    ),
    ShadowFieldParameter(
        "ShF_PBSize_Squish",
        "float",
        "shadow",
        0.0,
        preset=True,
    ),
    ShadowFieldParameter(
        "ShF_AOIntensity",
        "float",
        "shadow",
        0.5,
        preset=True,
    ),
    ShadowFieldParameter("ShF_AORange", "float", "shadow", 0.5, preset=True),
    ShadowFieldParameter("ShF_Exposure", "float", "shadow", 0.5, preset=True),
    ShadowFieldParameter("ShF_Brightness", "float", "shadow", 0.5, preset=True),
    ShadowFieldParameter("ShF_Saturation", "float", "shadow", 0.4, preset=True),
    ShadowFieldParameter(
        "ShF_BloomIntensity",
        "float",
        "effects",
        0.5,
        preset=True,
    ),
    ShadowFieldParameter("ShF_BloomRange", "float", "effects", 0.5, preset=True),
    ShadowFieldParameter("ShF_BloomRed", "bool", "effects", True, preset=True),
    ShadowFieldParameter("ShF_BloomRand", "bool", "effects", True, preset=True),
    ShadowFieldParameter(
        "ShF_VolumeShadow",
        "float",
        "effects",
        0.5,
        preset=True,
    ),
    ShadowFieldParameter(
        "ShF_VolumeFogIntensity",
        "float",
        "effects",
        0.5,
        preset=True,
    ),
    ShadowFieldParameter("ShF_Vignette", "bool", "effects", True, preset=True),
    ShadowFieldParameter("ShF_LetterBox", "bool", "effects", False, preset=True),
    ShadowFieldParameter("ShF_Hatching", "bool", "effects", False, preset=True),
    ShadowFieldParameter(
        "ShF_HatchingAngle",
        "float",
        "effects",
        0.25,
        preset=True,
    ),
    ShadowFieldParameter(
        "ShF_ParamReset",
        "bool",
        "maintenance",
        False,
        trigger=True,
    ),
    ShadowFieldParameter(
        "ShF_ParamClear",
        "bool",
        "maintenance",
        False,
        trigger=True,
    ),
)

PARAMETERS_BY_KEY = {parameter.key: parameter for parameter in PARAMETERS}
PARAMETERS_BY_ADDRESS = {
    parameter.address: parameter for parameter in PARAMETERS
}
PARAMETER_KEYS = tuple(PARAMETERS_BY_KEY)
STATIC_KEYS = frozenset(
    parameter.key for parameter in PARAMETERS if not parameter.trigger
)
PRESET_KEYS = frozenset(
    parameter.key for parameter in PARAMETERS if parameter.preset
)
MODE_KEYS = frozenset(
    parameter.key for parameter in PARAMETERS if parameter.section == "mode"
)
DIRECTION_KEYS = frozenset(
    parameter.key
    for parameter in PARAMETERS
    if parameter.section == "direction"
)
REQUIRED_KEYS = frozenset(
    parameter.key for parameter in PARAMETERS if parameter.required
)
TRIGGER_KEYS = frozenset(
    parameter.key for parameter in PARAMETERS if parameter.trigger
)
DEFAULT_VALUES = {
    parameter.key: parameter.default for parameter in PARAMETERS
}
STATIC_DEFAULTS = {
    key: DEFAULT_VALUES[key] for key in STATIC_KEYS
}
PRESET_DEFAULTS = {
    key: DEFAULT_VALUES[key] for key in PRESET_KEYS
}


def value_to_yaw(value: float) -> float:
    return YAW_MIN_DEGREES + max(0.0, min(1.0, float(value))) * 360.0


def value_to_pitch(value: float) -> float:
    span = PITCH_MAX_DEGREES - PITCH_MIN_DEGREES
    return PITCH_MIN_DEGREES + max(0.0, min(1.0, float(value))) * span


def yaw_to_value(degrees: float) -> float:
    normalized = (float(degrees) - YAW_MIN_DEGREES) / 360.0
    return max(0.0, min(1.0, normalized))


def pitch_to_value(degrees: float) -> float:
    span = PITCH_MAX_DEGREES - PITCH_MIN_DEGREES
    normalized = (float(degrees) - PITCH_MIN_DEGREES) / span
    return max(0.0, min(1.0, normalized))


def nearest_yaw(value: float, current_degrees: float) -> float:
    angle = value_to_yaw(value)
    while angle - current_degrees > 180.0:
        angle -= 360.0
    while angle - current_degrees < -180.0:
        angle += 360.0
    return angle


@dataclass(frozen=True, slots=True)
class ShadowFieldPresetSpec:
    preset_id: str
    label_key: str
    values: dict[str, bool | float]


def _preset(**overrides: bool | float) -> dict[str, bool | float]:
    values = dict(PRESET_DEFAULTS)
    values.update(overrides)
    return values


BUILTIN_PRESETS = (
    ShadowFieldPresetSpec(
        "official",
        "preset.official",
        _preset(),
    ),
    ShadowFieldPresetSpec(
        "soft",
        "preset.soft",
        _preset(
            ShF_Shadow=0.45,
            ShF_ShadowBlur=0.82,
            ShF_Shade=0.18,
            ShF_AOIntensity=0.62,
            ShF_BloomIntensity=0.35,
            ShF_BloomRange=0.62,
            ShF_OffsetPitch=0.32,
        ),
    ),
    ShadowFieldPresetSpec(
        "crisp",
        "preset.crisp",
        _preset(
            ShF_Shadow=0.95,
            ShF_ShadowBlur=0.12,
            ShF_Shade=0.05,
            ShF_AOIntensity=0.35,
            ShF_AORange=0.25,
            ShF_BloomIntensity=0.15,
            ShF_VolumeShadow=0.2,
            ShF_VolumeFogIntensity=0.15,
        ),
    ),
    ShadowFieldPresetSpec(
        "overhead",
        "preset.overhead",
        _preset(
            ShF_OffsetYaw=0.5,
            ShF_OffsetPitch=0.96,
            ShF_Shadow=0.82,
            ShF_ShadowBlur=0.55,
            ShF_AOIntensity=0.68,
            ShF_AORange=0.55,
        ),
    ),
    ShadowFieldPresetSpec(
        "cinematic",
        "preset.cinematic",
        _preset(
            ShF_Shadow=0.88,
            ShF_ShadowBlur=0.7,
            ShF_Shade=0.22,
            ShF_AOIntensity=0.65,
            ShF_Exposure=0.44,
            ShF_Brightness=0.56,
            ShF_Saturation=0.58,
            ShF_BloomIntensity=0.62,
            ShF_BloomRange=0.58,
            ShF_BloomRed=False,
            ShF_BloomRand=False,
            ShF_VolumeShadow=0.55,
            ShF_Vignette=True,
            ShF_LetterBox=True,
        ),
    ),
    ShadowFieldPresetSpec(
        "volumetric",
        "preset.volumetric",
        _preset(
            ShF_Shadow=0.82,
            ShF_ShadowBlur=0.72,
            ShF_VolumeShadow=0.86,
            ShF_VolumeFogIntensity=0.78,
            ShF_BloomIntensity=0.58,
            ShF_BloomRange=0.65,
            ShF_AOIntensity=0.55,
        ),
    ),
    ShadowFieldPresetSpec(
        "hatching",
        "preset.hatching",
        _preset(
            ShF_Shadow=0.84,
            ShF_ShadowBlur=0.76,
            ShF_Saturation=0.18,
            ShF_Hatching=True,
            ShF_HatchingAngle=0.32,
            ShF_BloomIntensity=0.22,
            ShF_Vignette=False,
        ),
    ),
    ShadowFieldPresetSpec(
        "clean",
        "preset.clean",
        _preset(
            ShF_Shadow=0.55,
            ShF_ShadowBlur=0.38,
            ShF_Shade=0.0,
            ShF_AOIntensity=0.0,
            ShF_AORange=0.3,
            ShF_Exposure=0.5,
            ShF_Brightness=0.5,
            ShF_Saturation=0.4,
            ShF_BloomIntensity=0.0,
            ShF_BloomRange=0.25,
            ShF_BloomRed=False,
            ShF_BloomRand=False,
            ShF_VolumeShadow=0.0,
            ShF_VolumeFogIntensity=0.0,
            ShF_Vignette=False,
            ShF_LetterBox=False,
            ShF_Hatching=False,
            ShF_AreaRadius=0.0,
            ShF_EditAreaRadius=False,
            ShF_PBSize_Stretch=0.0,
            ShF_PBSize_Squish=0.0,
        ),
    ),
)
