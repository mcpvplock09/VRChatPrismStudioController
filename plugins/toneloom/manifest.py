from __future__ import annotations

import math
from collections.abc import Mapping
from collections.abc import Set as AbstractSet
from dataclasses import dataclass
from typing import Literal

OSC_PREFIX = "/avatar/parameters/"
PLUGIN_ID = "toneloom"
PLUGIN_VERSION = "0.4.0"
TONE_LOOM_COMPATIBILITY = "1.3.00"

Kind = Literal["bool", "float"]
Section = Literal[
    "main",
    "brightness",
    "grade",
    "backlight",
    "rim",
    "shadow",
    "light_adjust",
    "direction",
    "audiolink",
]

ENABLE = "ToneLoom/Enable"
BRIGHTNESS = "ToneLoom/Brightness"
BRIGHTNESS_MIN = "ToneLoom/BrightnessMin"
BRIGHTNESS_MAX = "ToneLoom/BrightnessMax"
COLOR_TEMP = "ToneLoom/ColorTemp"
HSVG_ENABLE = "ToneLoom/HSVG/Enable"
HUE = "ToneLoom/Hue"
SATURATION = "ToneLoom/Saturation"
VALUE = "ToneLoom/Value"
GAMMA = "ToneLoom/Gamma"

BACKLIGHT_ENABLE = "ToneLoom/Backlight/Enable"
BACKLIGHT_COLOR_HUE = "ToneLoom/Backlight/ColorHue"
BACKLIGHT_COLOR_X = "ToneLoom/Backlight/ColorX"
BACKLIGHT_COLOR_Y = "ToneLoom/Backlight/ColorY"
BACKLIGHT_INTENSITY = "ToneLoom/Backlight/Intensity"
BACKLIGHT_BORDER = "ToneLoom/Backlight/Border"
BACKLIGHT_BLUR = "ToneLoom/Backlight/Blur"
BACKLIGHT_MAIN_STRENGTH = "ToneLoom/Backlight/MainStrength"
BACKLIGHT_NORMAL_STRENGTH = "ToneLoom/Backlight/NormalStrength"
BACKLIGHT_VIEW_STRENGTH = "ToneLoom/Backlight/ViewStrength"

RIM_ENABLE = "ToneLoom/Rim/Enable"
RIM_COLOR_X = "ToneLoom/Rim/ColorX"
RIM_COLOR_Y = "ToneLoom/Rim/ColorY"
RIM_INTENSITY = "ToneLoom/Rim/Intensity"
RIM_ALPHA = "ToneLoom/Rim/Alpha"
RIM_MAIN_STRENGTH = "ToneLoom/Rim/MainStrength"
RIM_ENABLE_LIGHTING = "ToneLoom/Rim/EnableLighting"
RIM_SHADOW_MASK = "ToneLoom/Rim/ShadowMask"
RIM_BORDER = "ToneLoom/Rim/Border"
RIM_BLUR = "ToneLoom/Rim/Blur"
RIM_NORMAL_STRENGTH = "ToneLoom/Rim/NormalStrength"
RIM_FRESNEL_POWER = "ToneLoom/Rim/FresnelPower"

SHADOW_ENABLE = "ToneLoom/Shadow/Enable"
SHADOW_BORDER = "ToneLoom/Shadow/Border"
SHADOW_BLUR = "ToneLoom/Shadow/Blur"
SHADOW_NORMAL_STRENGTH = "ToneLoom/Shadow/NormalStrength"
SHADOW_RECEIVE = "ToneLoom/Shadow/Receive"
SHADOW_CONTRAST = "ToneLoom/Shadow/Contrast"

LIGHT_ADJUST_ENABLE = "ToneLoom/LightAdjust/Enable"
MONOCHROME_LIGHTING = "ToneLoom/LightAdjust/Monochrome"
AS_UNLIT = "ToneLoom/LightAdjust/AsUnlit"
VERTEX_LIGHT_STRENGTH = "ToneLoom/LightAdjust/VertexLightStrength"
SHADOW_ENV_STRENGTH = "ToneLoom/LightAdjust/ShadowEnvStrength"

LIGHT_DIR_ENABLE = "ToneLoom/LightDir/Enable"
LIGHT_DIR_VERTICAL = "ToneLoom/LightDir/Vertical"
LIGHT_DIR_HORIZONTAL = "ToneLoom/LightDir/Horizontal"

AUDIOLINK_INTENSITY = "ToneLoom/AudioLink/Intensity"


@dataclass(frozen=True, slots=True)
class ToneLoomParameter:
    key: str
    kind: Kind
    section: Section
    control: Literal[
        "toggle",
        "slider",
        "wheel_x",
        "wheel_y",
        "hue",
        "direction_v",
        "direction_h",
    ]
    default: bool | float
    minimum: float | None
    maximum: float | None
    label_key: str

    @property
    def address(self) -> str:
        return OSC_PREFIX + self.key

    @property
    def raw_address(self) -> str:
        return self.address + "/Raw"

    @property
    def raw_key(self) -> str:
        return self.key + "/Raw"


def _toggle(key: str, section: Section, label: str, default: bool = False) -> ToneLoomParameter:
    return ToneLoomParameter(key, "bool", section, "toggle", default, None, None, label)


def _float(
    key: str,
    section: Section,
    control: Literal["slider", "wheel_x", "wheel_y", "hue", "direction_v", "direction_h"],
    default: float,
    label: str,
    minimum: float = 0.0,
    maximum: float = 1.0,
) -> ToneLoomParameter:
    return ToneLoomParameter(key, "float", section, control, default, minimum, maximum, label)


PARAMETERS = (
    _toggle(ENABLE, "main", "param.enable"),
    _float(BRIGHTNESS, "brightness", "slider", 0.5, "param.linear_brightness"),
    _float(BRIGHTNESS_MIN, "brightness", "slider", 0.0, "param.lower_limit"),
    _float(BRIGHTNESS_MAX, "brightness", "slider", 1.0, "param.upper_limit"),
    _float(COLOR_TEMP, "grade", "slider", 0.5, "param.color_temperature"),
    _toggle(HSVG_ENABLE, "grade", "param.hsvg_enable"),
    _float(HUE, "grade", "slider", 0.5, "param.hue"),
    _float(SATURATION, "grade", "slider", 0.5, "param.saturation"),
    _float(VALUE, "grade", "slider", 0.5, "param.value"),
    _float(GAMMA, "grade", "slider", 0.5, "param.gamma"),
    _toggle(BACKLIGHT_ENABLE, "backlight", "param.backlight_enable"),
    _float(BACKLIGHT_COLOR_HUE, "backlight", "hue", 0.0, "param.backlight_hue"),
    _float(BACKLIGHT_COLOR_X, "backlight", "wheel_x", 0.0, "param.color_x", -1.0, 1.0),
    _float(BACKLIGHT_COLOR_Y, "backlight", "wheel_y", 0.0, "param.color_y", -1.0, 1.0),
    _float(BACKLIGHT_INTENSITY, "backlight", "slider", 0.25, "param.intensity"),
    _float(BACKLIGHT_BORDER, "backlight", "slider", 0.65, "param.border"),
    _float(BACKLIGHT_BLUR, "backlight", "slider", 0.25, "param.blur"),
    _float(BACKLIGHT_MAIN_STRENGTH, "backlight", "slider", 0.0, "param.main_texture"),
    _float(BACKLIGHT_NORMAL_STRENGTH, "backlight", "slider", 1.0, "param.normal_map"),
    _float(BACKLIGHT_VIEW_STRENGTH, "backlight", "slider", 1.0, "param.view_dependence"),
    _toggle(RIM_ENABLE, "rim", "param.rim_enable"),
    _float(RIM_COLOR_X, "rim", "wheel_x", 0.0, "param.color_x", -1.0, 1.0),
    _float(RIM_COLOR_Y, "rim", "wheel_y", 0.0, "param.color_y", -1.0, 1.0),
    _float(RIM_INTENSITY, "rim", "slider", 0.0, "param.intensity"),
    _float(RIM_ALPHA, "rim", "slider", 0.5, "param.opacity"),
    _float(RIM_MAIN_STRENGTH, "rim", "slider", 0.0, "param.main_texture"),
    _float(RIM_ENABLE_LIGHTING, "rim", "slider", 1.0, "param.world_light"),
    _float(RIM_SHADOW_MASK, "rim", "slider", 0.5, "param.shadow_mask"),
    _float(RIM_BORDER, "rim", "slider", 0.5, "param.border"),
    _float(RIM_BLUR, "rim", "slider", 0.65, "param.blur"),
    _float(RIM_NORMAL_STRENGTH, "rim", "slider", 1.0, "param.normal_map"),
    _float(RIM_FRESNEL_POWER, "rim", "slider", 0.35, "param.fineness"),
    _toggle(SHADOW_ENABLE, "shadow", "param.shadow_enable"),
    _float(SHADOW_BORDER, "shadow", "slider", 0.5, "param.border"),
    _float(SHADOW_BLUR, "shadow", "slider", 0.5, "param.blur"),
    _float(SHADOW_NORMAL_STRENGTH, "shadow", "slider", 1.0, "param.normal_map"),
    _toggle(SHADOW_RECEIVE, "shadow", "param.receive_shadows"),
    _float(SHADOW_CONTRAST, "shadow", "slider", 0.0, "param.contrast"),
    _toggle(LIGHT_ADJUST_ENABLE, "light_adjust", "param.light_adjust_enable"),
    _float(MONOCHROME_LIGHTING, "light_adjust", "slider", 0.0, "param.monochrome"),
    _float(AS_UNLIT, "light_adjust", "slider", 0.0, "param.unlit"),
    _float(VERTEX_LIGHT_STRENGTH, "light_adjust", "slider", 0.0, "param.vertex_light"),
    _float(SHADOW_ENV_STRENGTH, "light_adjust", "slider", 0.0, "param.shadow_ambient"),
    _toggle(LIGHT_DIR_ENABLE, "direction", "param.direction_enable"),
    _float(LIGHT_DIR_VERTICAL, "direction", "direction_v", 0.0, "param.vertical"),
    _float(LIGHT_DIR_HORIZONTAL, "direction", "direction_h", 0.5, "param.horizontal"),
    _float(AUDIOLINK_INTENSITY, "audiolink", "slider", 0.5, "param.audiolink_intensity"),
)

PARAMETERS_BY_KEY = {parameter.key: parameter for parameter in PARAMETERS}
PARAMETERS_BY_ADDRESS = {parameter.address: parameter for parameter in PARAMETERS}


def normalize_key(key: str) -> str:
    cleaned = str(key or "").strip().lstrip("/")
    if cleaned.startswith("avatar/parameters/"):
        cleaned = cleaned.removeprefix("avatar/parameters/")
    return cleaned


def parameter_for_address(address: str) -> tuple[ToneLoomParameter, bool] | None:
    key = normalize_key(address)
    is_raw = key.endswith("/Raw")
    if is_raw:
        key = key[:-4]
    parameter = PARAMETERS_BY_KEY.get(key)
    if parameter is None:
        return None
    if is_raw and parameter.kind != "float":
        return None
    return parameter, is_raw


def direction_vector(vertical: float, horizontal: float) -> tuple[float, float, float]:
    """Return ToneLoom's object-space surface-to-light direction."""
    theta = (float(vertical) % 1.0) * math.tau
    phi = (float(horizontal) % 1.0) * math.tau
    sin_theta = math.sin(theta)
    return (
        sin_theta * -math.sin(phi),
        math.cos(theta),
        sin_theta * -math.cos(phi),
    )


def vertical_zone(value: float) -> str:
    value %= 1.0
    zones = (
        (0.125, "top"),
        (0.375, "front"),
        (0.625, "bottom"),
        (0.875, "behind"),
    )
    return next((name for limit, name in zones if value < limit), "top")


def horizontal_zone(value: float) -> str:
    value %= 1.0
    zones = (
        (0.125, "behind"),
        (0.375, "left"),
        (0.625, "front"),
        (0.875, "right"),
    )
    return next((name for limit, name in zones if value < limit), "behind")


def direction_activation_values(
    supported: AbstractSet[str],
    current: Mapping[str, bool | float],
) -> dict[str, bool]:
    """Return only the native gates needed to make direction changes visible."""
    return {
        gate: True
        for gate in (ENABLE, LIGHT_DIR_ENABLE)
        if gate in supported and not bool(current.get(gate, False))
    }


def self_test() -> list[str]:
    errors: list[str] = []
    keys = [parameter.key for parameter in PARAMETERS]
    if len(keys) != len(set(keys)):
        errors.append("duplicate parameter keys")
    if len(PARAMETERS_BY_ADDRESS) != len(PARAMETERS):
        errors.append("duplicate parameter addresses")
    for parameter in PARAMETERS:
        if parameter.kind == "bool":
            if not isinstance(parameter.default, bool):
                errors.append(f"{parameter.key}: bool default is not bool")
            if parameter.minimum is not None or parameter.maximum is not None:
                errors.append(f"{parameter.key}: bool has a numeric range")
        else:
            minimum = float(parameter.minimum)
            maximum = float(parameter.maximum)
            if minimum > maximum:
                errors.append(f"{parameter.key}: inverted range")
            if not minimum <= float(parameter.default) <= maximum:
                errors.append(f"{parameter.key}: default outside range")
    sample = direction_vector(0.25, 0.5)
    if not all(abs(a - b) < 1e-9 for a, b in zip(sample, (0.0, 0.0, 1.0))):
        errors.append("direction_vector front convention is inconsistent")
    return errors
