from __future__ import annotations

from dataclasses import dataclass
from typing import Literal


LLC_VERSION = "2.12.2"
CATALOG_SCHEMA_VERSION = 1
PARAMETER_PREFIX = "/avatar/parameters/LightLimitChanger/Parameter/"
SYSTEM_PREFIX = "/avatar/parameters/LightLimitChanger/System/"
SYSTEM_INDEX_ADDRESS = f"{SYSTEM_PREFIX}ParameterSyncerIndex"
SYSTEM_VALUE_ADDRESS = f"{SYSTEM_PREFIX}ParameterSyncerValue"
SYSTEM_OVERRIDE_ADDRESS = f"{SYSTEM_PREFIX}ParameterSyncerOverrideIndex"
SYSTEM_CURRENT_INDEX_ADDRESS = (
    f"{SYSTEM_PREFIX}CurrentParameterSyncIndex"
)

ShaderId = Literal["general", "lilToon", "poiyomi"]
ShaderCapabilityId = Literal["general", "lilToon", "poiyomi", "unlitWF"]


@dataclass(frozen=True, slots=True)
class LLCParameterSpec:
    control_id: str
    label: str
    section: Literal["light", "backlight"]
    ui_group: str
    shader: ShaderId
    kind: Literal["bool", "float"]
    path: str
    raw_min: float = 0.0
    raw_max: float = 1.0
    default_raw: float = 0.0
    default_bool: bool = False
    transform: str = "linear"
    animation_default: bool = True
    color_group: str = ""

    @property
    def key(self) -> str:
        return self.control_id

    @property
    def aliases(self) -> tuple[str, ...]:
        return (self.path,)

    @property
    def osc_min(self) -> float:
        return 0.0

    @property
    def osc_max(self) -> float:
        return 1.0

    @property
    def address(self) -> str:
        return f"{PARAMETER_PREFIX}{self.path}"

    @property
    def label_key(self) -> str:
        return (
            "plugins.llc_shader_controller.control."
            f"{self.control_id}"
        )

    @property
    def default(self) -> bool | float:
        if self.kind == "bool":
            return self.default_bool
        if self.raw_max == self.raw_min:
            return 0.0
        return max(
            0.0,
            min(
                1.0,
                (self.default_raw - self.raw_min)
                / (self.raw_max - self.raw_min),
            ),
        )


@dataclass(frozen=True, slots=True)
class LLCShaderCapability:
    shader_id: ShaderCapabilityId
    label: str
    has_controllable_parameters: bool
    note: str = ""


@dataclass(frozen=True, slots=True)
class LLCColorGroup:
    group_id: str
    label_key: str
    ui_group: str
    rgb_keys: tuple[str, str, str]
    intensity_key: str
    alpha_key: str = ""

    @property
    def controlled_keys(self) -> frozenset[str]:
        keys = {*self.rgb_keys, self.intensity_key}
        if self.alpha_key:
            keys.add(self.alpha_key)
        return frozenset(keys)

    def has_complete_rgb(self, supported: set[str]) -> bool:
        return all(key in supported for key in self.rgb_keys)


SHADER_CAPABILITIES = (
    LLCShaderCapability("general", "General", True),
    LLCShaderCapability("lilToon", "lilToon", True),
    LLCShaderCapability("poiyomi", "Poiyomi", True),
    LLCShaderCapability(
        "unlitWF",
        "UnlitWF",
        False,
        "LLC 2.12.2 exposes no controllable UnlitWF parameters.",
    ),
)


def _float(
    control_id: str,
    label: str,
    section: Literal["light", "backlight"],
    ui_group: str,
    shader: ShaderId,
    path: str,
    raw_min: float,
    raw_max: float,
    default_raw: float,
    *,
    transform: str = "linear",
    animation_default: bool = True,
    color_group: str = "",
) -> LLCParameterSpec:
    return LLCParameterSpec(
        control_id=control_id,
        label=label,
        section=section,
        ui_group=ui_group,
        shader=shader,
        kind="float",
        path=path,
        raw_min=raw_min,
        raw_max=raw_max,
        default_raw=default_raw,
        transform=transform,
        animation_default=animation_default,
        color_group=color_group,
    )


def _bool(
    control_id: str,
    label: str,
    section: Literal["light", "backlight"],
    ui_group: str,
    shader: ShaderId,
    path: str,
    default: bool,
    *,
    animation_default: bool = True,
) -> LLCParameterSpec:
    return LLCParameterSpec(
        control_id=control_id,
        label=label,
        section=section,
        ui_group=ui_group,
        shader=shader,
        kind="bool",
        path=path,
        default_bool=default,
        animation_default=animation_default,
    )


CATALOG = (
    _bool(
        "direction_enabled",
        "Detailed Direction Override",
        "light",
        "direction",
        "general",
        "Light/LightDirection.Enable",
        False,
    ),
    _float(
        "direction_horizontal",
        "Horizontal Direction",
        "light",
        "direction",
        "general",
        "Light/LightDirection.X",
        0,
        1,
        0.5,
        transform="horizontal",
    ),
    _float(
        "direction_vertical",
        "Vertical Direction",
        "light",
        "direction",
        "general",
        "Light/LightDirection.Y",
        0,
        1,
        0.5,
        transform="vertical",
    ),
    _float(
        "light_direction",
        "Light Direction",
        "light",
        "direction",
        "general",
        "Light/LightDirection",
        0,
        1,
        0,
    ),
    _float(
        "emission_strength",
        "Emission Strength",
        "light",
        "lighting",
        "general",
        "Light/EmissionStrength",
        0,
        1,
        1,
    ),
    _float(
        "monochrome",
        "Light Monochrome",
        "light",
        "lighting",
        "general",
        "Light/Monochrome",
        0,
        1,
        0,
    ),
    _float(
        "unlit",
        "Unlit",
        "light",
        "lighting",
        "general",
        "Light/Unlit",
        0,
        1,
        0,
    ),
    _float(
        "brightness_max",
        "Brightness Upper Limit",
        "light",
        "lighting",
        "general",
        "Light/MaxLight",
        0,
        10,
        1,
    ),
    _float(
        "brightness_min",
        "Brightness Lower Limit",
        "light",
        "lighting",
        "general",
        "Light/MinLight",
        0,
        1,
        0.05,
    ),
    _float(
        "color_temperature",
        "Color Temperature",
        "light",
        "color",
        "general",
        "Color/ColorTemperature",
        -1,
        1,
        0,
        transform="temperature",
    ),
    _float(
        "gamma",
        "Gamma",
        "light",
        "color",
        "general",
        "Color/Gamma",
        0.01,
        2,
        1,
    ),
    _float(
        "color_brightness",
        "Color Brightness",
        "light",
        "color",
        "general",
        "Color/Brightness",
        0,
        2,
        1,
    ),
    _float(
        "saturation",
        "Saturation",
        "light",
        "color",
        "general",
        "Color/Saturation",
        0,
        2,
        1,
    ),
    _float(
        "hue",
        "Hue",
        "light",
        "color",
        "general",
        "Color/Hue",
        -1,
        1,
        0,
    ),
    _float(
        "shadow_env_strength",
        "Shadow Environment Strength",
        "light",
        "shader_advanced",
        "lilToon",
        "LilToon/ShadowEnvStrength",
        0,
        1,
        0,
        animation_default=False,
    ),
    _float(
        "vertex_light_strength",
        "Vertex Light Strength",
        "light",
        "shader_advanced",
        "lilToon",
        "LilToon/VertexLightStrength",
        0,
        1,
        0,
        animation_default=False,
    ),
    _float(
        "poiyomi_max_additive",
        "Poiyomi Additive Max Light",
        "light",
        "shader_advanced",
        "poiyomi",
        "Poiyomi/MaxAdditiveLight",
        0,
        10,
        1,
        animation_default=False,
    ),
    _float(
        "poiyomi_monochrome_additive",
        "Poiyomi Additive Monochrome",
        "light",
        "shader_advanced",
        "poiyomi",
        "Poiyomi/MonochromeAdditive",
        0,
        1,
        0,
        animation_default=False,
    ),
    _float(
        "pp_lighting_multiplier",
        "PP Lighting Multiplier",
        "light",
        "shader_advanced",
        "poiyomi",
        "Poiyomi/PPAnimations/LightingMultiplier",
        0,
        5,
        1,
    ),
    _float(
        "pp_lighting_addition",
        "PP Lighting Addition",
        "light",
        "shader_advanced",
        "poiyomi",
        "Poiyomi/PPAnimations/LightingAddition",
        -5,
        5,
        0,
    ),
    _float(
        "pp_emission_multiplier",
        "PP Emission Multiplier",
        "light",
        "shader_advanced",
        "poiyomi",
        "Poiyomi/PPAnimations/EmissionMultiplier",
        0,
        5,
        1,
    ),
    _float(
        "pp_final_color_multiplier",
        "PP Final Color Multiplier",
        "light",
        "shader_advanced",
        "poiyomi",
        "Poiyomi/PPAnimations/FinalColorMultiplier",
        0,
        5,
        1,
    ),
    _bool(
        "ssao_enabled",
        "SSAO Toggle",
        "light",
        "shader_advanced",
        "poiyomi",
        "Poiyomi/SSAO/Toggle",
        True,
    ),
    _float(
        "ssao_intensity",
        "SSAO Intensity",
        "light",
        "shader_advanced",
        "poiyomi",
        "Poiyomi/SSAO/Intensity",
        0,
        5,
        1,
        animation_default=False,
    ),
    _float(
        "ssao_radius",
        "SSAO Radius",
        "light",
        "shader_advanced",
        "poiyomi",
        "Poiyomi/SSAO/Radius",
        0.001,
        0.05,
        0.002,
        animation_default=False,
    ),
    _float(
        "ssao_quality",
        "SSAO Quality",
        "light",
        "shader_advanced",
        "poiyomi",
        "Poiyomi/SSAO/Quality",
        1,
        10,
        2.4,
        animation_default=False,
    ),
    _float(
        "lil_vrc_lv_rim_border",
        "VRC LV Rim Border",
        "light",
        "shader_advanced",
        "lilToon",
        "LilToon/VRCLV/RimBorder",
        0,
        3,
        0.85,
    ),
    _float(
        "lil_vrc_lv_rim_blur",
        "VRC LV Rim Blur",
        "light",
        "shader_advanced",
        "lilToon",
        "LilToon/VRCLV/RimBlur",
        0,
        1,
        0.35,
    ),
    _bool(
        "backlight_enabled",
        "Backlight Enable",
        "backlight",
        "backlight",
        "lilToon",
        "LilToon/Backlight/UseBacklight",
        False,
    ),
    _float(
        "backlight_color_r",
        "Backlight Color R",
        "backlight",
        "backlight",
        "lilToon",
        "LilToon/Backlight/BacklightColor.r",
        0,
        2,
        1,
        color_group="lil_backlight_color",
    ),
    _float(
        "backlight_color_g",
        "Backlight Color G",
        "backlight",
        "backlight",
        "lilToon",
        "LilToon/Backlight/BacklightColor.g",
        0,
        2,
        1,
        color_group="lil_backlight_color",
    ),
    _float(
        "backlight_color_b",
        "Backlight Color B",
        "backlight",
        "backlight",
        "lilToon",
        "LilToon/Backlight/BacklightColor.b",
        0,
        2,
        1,
        color_group="lil_backlight_color",
    ),
    _float(
        "backlight_strength",
        "Backlight Intensity",
        "backlight",
        "backlight",
        "lilToon",
        "LilToon/Backlight/BacklightColor.intensity",
        0,
        2,
        0,
    ),
    _float(
        "backlight_range",
        "Backlight Border",
        "backlight",
        "backlight",
        "lilToon",
        "LilToon/Backlight/BacklightBorder",
        0,
        1,
        0.65,
    ),
    _float(
        "backlight_blur",
        "Backlight Blur",
        "backlight",
        "backlight",
        "lilToon",
        "LilToon/Backlight/BacklightBlur",
        0,
        1,
        0.05,
    ),
    _float(
        "backlight_light_influence",
        "Backlight Directivity",
        "backlight",
        "backlight",
        "lilToon",
        "LilToon/Backlight/BacklightDirectivity",
        0,
        5,
        5,
    ),
    _float(
        "backlight_view_influence",
        "Backlight View Influence",
        "backlight",
        "backlight",
        "lilToon",
        "LilToon/Backlight/BacklightViewStrength",
        0,
        1,
        0,
    ),
    _float(
        "backlight_main_strength",
        "Backlight Main Color Strength",
        "backlight",
        "backlight_advanced",
        "lilToon",
        "LilToon/Backlight/BacklightMainStrength",
        0,
        1,
        0,
        animation_default=False,
    ),
    _bool(
        "backlight_receive_shadow",
        "Backlight Receive Shadow",
        "backlight",
        "backlight_advanced",
        "lilToon",
        "LilToon/Backlight/ReceiveShadow",
        True,
        animation_default=False,
    ),
    _bool(
        "backlight_backface_mask",
        "Backlight Backface Mask",
        "backlight",
        "backlight_advanced",
        "lilToon",
        "LilToon/Backlight/BackfaceMask",
        True,
        animation_default=False,
    ),
    _bool(
        "rimlight_enabled",
        "Rimlight Enable",
        "backlight",
        "backlight_advanced",
        "lilToon",
        "LilToon/Rimlight/UseRimLight",
        True,
        animation_default=False,
    ),
    _float(
        "rimlight_color_r",
        "Rimlight Color R",
        "backlight",
        "backlight_advanced",
        "lilToon",
        "LilToon/Rimlight/Color.r",
        0,
        1,
        0.66,
        animation_default=False,
        color_group="lil_rim_color",
    ),
    _float(
        "rimlight_color_g",
        "Rimlight Color G",
        "backlight",
        "backlight_advanced",
        "lilToon",
        "LilToon/Rimlight/Color.g",
        0,
        1,
        0.5,
        animation_default=False,
        color_group="lil_rim_color",
    ),
    _float(
        "rimlight_color_b",
        "Rimlight Color B",
        "backlight",
        "backlight_advanced",
        "lilToon",
        "LilToon/Rimlight/Color.b",
        0,
        1,
        0.48,
        animation_default=False,
        color_group="lil_rim_color",
    ),
    _float(
        "rimlight_color_a",
        "Rimlight Color A",
        "backlight",
        "backlight_advanced",
        "lilToon",
        "LilToon/Rimlight/Color.a",
        0,
        1,
        0.3,
        animation_default=False,
        color_group="lil_rim_color",
    ),
    _float(
        "rimlight_color_intensity",
        "Rimlight Color Intensity",
        "backlight",
        "backlight_advanced",
        "lilToon",
        "LilToon/Rimlight/Color.intensity",
        0,
        2,
        0,
        animation_default=False,
    ),
    _float(
        "rimlight_main_strength",
        "Rimlight Main Color Strength",
        "backlight",
        "backlight_advanced",
        "lilToon",
        "LilToon/Rimlight/MainColorStrength",
        0,
        1,
        0,
        animation_default=False,
    ),
    _float(
        "rimlight_lighting",
        "Rimlight Lighting",
        "backlight",
        "backlight_advanced",
        "lilToon",
        "LilToon/Rimlight/RimEnableLighting",
        0,
        1,
        1,
        animation_default=False,
    ),
    _float(
        "rimlight_shadow_mask",
        "Rimlight Shadow Mask",
        "backlight",
        "backlight_advanced",
        "lilToon",
        "LilToon/Rimlight/RimShadowMask",
        0,
        1,
        0.5,
        animation_default=False,
    ),
    _bool(
        "rimlight_backface_mask",
        "Rimlight Backface Mask",
        "backlight",
        "backlight_advanced",
        "lilToon",
        "LilToon/Rimlight/RimBackfaceMask",
        True,
        animation_default=False,
    ),
    _float(
        "rimlight_border",
        "Rimlight Border",
        "backlight",
        "backlight_advanced",
        "lilToon",
        "LilToon/Rimlight/RimBorder",
        0,
        1,
        0.5,
        animation_default=False,
    ),
    _float(
        "rimlight_blur",
        "Rimlight Blur",
        "backlight",
        "backlight_advanced",
        "lilToon",
        "LilToon/Rimlight/RimBlur",
        0,
        1,
        0.65,
        animation_default=False,
    ),
    _float(
        "rimlight_fresnel_power",
        "Rimlight Fresnel Power",
        "backlight",
        "backlight_advanced",
        "lilToon",
        "LilToon/Rimlight/RimFresnelPower",
        0.01,
        50,
        3.5,
        animation_default=False,
    ),
    _float(
        "distance_fade_start",
        "Distance Fade Start",
        "backlight",
        "backlight_advanced",
        "lilToon",
        "LilToon/DistanceFade/Start",
        0,
        10,
        0.1,
        animation_default=False,
    ),
    _float(
        "distance_fade_end",
        "Distance Fade End",
        "backlight",
        "backlight_advanced",
        "lilToon",
        "LilToon/DistanceFade/End",
        0,
        10,
        0.01,
        animation_default=False,
    ),
    _float(
        "distance_fade_strength",
        "Distance Fade Strength",
        "backlight",
        "backlight_advanced",
        "lilToon",
        "LilToon/DistanceFade/Strength",
        0,
        2,
        0,
        animation_default=False,
    ),
    _float(
        "distance_fade_color_r",
        "Distance Fade Color R",
        "backlight",
        "backlight_advanced",
        "lilToon",
        "LilToon/DistanceFade/FadeColor.r",
        0,
        5,
        0,
        animation_default=False,
        color_group="lil_distance_fade_color",
    ),
    _float(
        "distance_fade_color_g",
        "Distance Fade Color G",
        "backlight",
        "backlight_advanced",
        "lilToon",
        "LilToon/DistanceFade/FadeColor.g",
        0,
        5,
        0,
        animation_default=False,
        color_group="lil_distance_fade_color",
    ),
    _float(
        "distance_fade_color_b",
        "Distance Fade Color B",
        "backlight",
        "backlight_advanced",
        "lilToon",
        "LilToon/DistanceFade/FadeColor.b",
        0,
        5,
        0,
        animation_default=False,
        color_group="lil_distance_fade_color",
    ),
    _float(
        "distance_fade_color_a",
        "Distance Fade Color A",
        "backlight",
        "backlight_advanced",
        "lilToon",
        "LilToon/DistanceFade/FadeColor.a",
        0,
        5,
        0,
        animation_default=False,
        color_group="lil_distance_fade_color",
    ),
    _float(
        "distance_fade_color_intensity",
        "Distance Fade Color Intensity",
        "backlight",
        "backlight_advanced",
        "lilToon",
        "LilToon/DistanceFade/FadeColor.intensity",
        0,
        1,
        0,
        animation_default=False,
    ),
    _bool(
        "distance_fade_backface_force_shadow",
        "Distance Fade Backface Force Shadow",
        "backlight",
        "backlight_advanced",
        "lilToon",
        "LilToon/DistanceFade/BackfaceForceShadow",
        False,
        animation_default=False,
    ),
    _float(
        "distance_fade_rim_color_r",
        "Distance Fade Rim Color R",
        "backlight",
        "backlight_advanced",
        "lilToon",
        "LilToon/DistanceFade/RimColor.r",
        0,
        1,
        0,
        animation_default=False,
        color_group="lil_distance_fade_rim_color",
    ),
    _float(
        "distance_fade_rim_color_g",
        "Distance Fade Rim Color G",
        "backlight",
        "backlight_advanced",
        "lilToon",
        "LilToon/DistanceFade/RimColor.g",
        0,
        1,
        0,
        animation_default=False,
        color_group="lil_distance_fade_rim_color",
    ),
    _float(
        "distance_fade_rim_color_b",
        "Distance Fade Rim Color B",
        "backlight",
        "backlight_advanced",
        "lilToon",
        "LilToon/DistanceFade/RimColor.b",
        0,
        1,
        0,
        animation_default=False,
        color_group="lil_distance_fade_rim_color",
    ),
    _float(
        "distance_fade_rim_color_intensity",
        "Distance Fade Rim Color Intensity",
        "backlight",
        "backlight_advanced",
        "lilToon",
        "LilToon/DistanceFade/RimColor.intensity",
        0,
        1,
        0,
        animation_default=False,
    ),
    _float(
        "distance_fade_rim_fresnel_power",
        "Distance Fade Rim Fresnel Power",
        "backlight",
        "backlight_advanced",
        "lilToon",
        "LilToon/DistanceFade/RimFresnelPower",
        0.01,
        50,
        5,
        animation_default=False,
    ),
    _float(
        "poi_backlight_color_r",
        "Poiyomi Backlight Color R",
        "backlight",
        "poiyomi_backlight",
        "poiyomi",
        "Poiyomi/Backlight/BacklightColor.r",
        0,
        2,
        1,
        color_group="poi_backlight_color",
    ),
    _float(
        "poi_backlight_color_g",
        "Poiyomi Backlight Color G",
        "backlight",
        "poiyomi_backlight",
        "poiyomi",
        "Poiyomi/Backlight/BacklightColor.g",
        0,
        2,
        1,
        color_group="poi_backlight_color",
    ),
    _float(
        "poi_backlight_color_b",
        "Poiyomi Backlight Color B",
        "backlight",
        "poiyomi_backlight",
        "poiyomi",
        "Poiyomi/Backlight/BacklightColor.b",
        0,
        2,
        1,
        color_group="poi_backlight_color",
    ),
    _float(
        "poi_backlight_color_a",
        "Poiyomi Backlight Color A",
        "backlight",
        "poiyomi_backlight",
        "poiyomi",
        "Poiyomi/Backlight/BacklightColor.a",
        0,
        2,
        1,
        color_group="poi_backlight_color",
    ),
    _float(
        "poi_backlight_strength",
        "Poiyomi Backlight Intensity",
        "backlight",
        "poiyomi_backlight",
        "poiyomi",
        "Poiyomi/Backlight/BacklightColor.intensity",
        0,
        2,
        0,
    ),
    _float(
        "poi_backlight_main_strength",
        "Poiyomi Backlight Main Strength",
        "backlight",
        "poiyomi_backlight",
        "poiyomi",
        "Poiyomi/Backlight/BacklightMainStrength",
        0,
        1,
        0,
        animation_default=False,
    ),
    _float(
        "poi_backlight_range",
        "Poiyomi Backlight Border",
        "backlight",
        "poiyomi_backlight",
        "poiyomi",
        "Poiyomi/Backlight/BacklightBorder",
        0,
        1,
        0.65,
    ),
    _float(
        "poi_backlight_blur",
        "Poiyomi Backlight Blur",
        "backlight",
        "poiyomi_backlight",
        "poiyomi",
        "Poiyomi/Backlight/BacklightBlur",
        0,
        1,
        0.05,
    ),
    _float(
        "poi_backlight_directivity",
        "Poiyomi Backlight Directivity",
        "backlight",
        "poiyomi_backlight",
        "poiyomi",
        "Poiyomi/Backlight/BacklightDirectivity",
        0,
        5,
        5,
    ),
    _float(
        "poi_backlight_view_strength",
        "Poiyomi Backlight View Influence",
        "backlight",
        "poiyomi_backlight",
        "poiyomi",
        "Poiyomi/Backlight/BacklightViewStrength",
        0,
        1,
        0,
    ),
    _bool(
        "poi_backlight_receive_shadow",
        "Poiyomi Backlight Receive Shadow",
        "backlight",
        "poiyomi_backlight",
        "poiyomi",
        "Poiyomi/Backlight/ReceiveShadow",
        True,
        animation_default=False,
    ),
    _bool(
        "poi_backlight_backface_mask",
        "Poiyomi Backlight Backface Mask",
        "backlight",
        "poiyomi_backlight",
        "poiyomi",
        "Poiyomi/Backlight/BackfaceMask",
        True,
        animation_default=False,
    ),
)


CATALOG_BY_ID = {spec.control_id: spec for spec in CATALOG}
CONTROL_IDS = frozenset(CATALOG_BY_ID)
DEFAULT_VALUES = {spec.control_id: spec.default for spec in CATALOG}

COLOR_UI_GROUPS = (
    LLCColorGroup(
        "lil_backlight_color",
        "plugins.llc_shader_controller.color_group.lil_backlight",
        "backlight",
        (
            "backlight_color_r",
            "backlight_color_g",
            "backlight_color_b",
        ),
        "backlight_strength",
    ),
    LLCColorGroup(
        "lil_rim_color",
        "plugins.llc_shader_controller.color_group.lil_rimlight",
        "backlight_advanced",
        (
            "rimlight_color_r",
            "rimlight_color_g",
            "rimlight_color_b",
        ),
        "rimlight_color_intensity",
        "rimlight_color_a",
    ),
    LLCColorGroup(
        "lil_distance_fade_rim_color",
        "plugins.llc_shader_controller.color_group."
        "lil_distance_fade_rimlight",
        "backlight_advanced",
        (
            "distance_fade_rim_color_r",
            "distance_fade_rim_color_g",
            "distance_fade_rim_color_b",
        ),
        "distance_fade_rim_color_intensity",
    ),
    LLCColorGroup(
        "poi_backlight_color",
        "plugins.llc_shader_controller.color_group.poi_backlight",
        "poiyomi_backlight",
        (
            "poi_backlight_color_r",
            "poi_backlight_color_g",
            "poi_backlight_color_b",
        ),
        "poi_backlight_strength",
        "poi_backlight_color_a",
    ),
)

COLOR_UI_GROUPS_BY_ID = {
    group.group_id: group
    for group in COLOR_UI_GROUPS
}
COLOR_GROUP_BY_CONTROL_ID = {
    key: group.group_id
    for group in COLOR_UI_GROUPS
    for key in group.controlled_keys
}


def controls_for_section(section_id: str) -> tuple[LLCParameterSpec, ...]:
    return tuple(spec for spec in CATALOG if spec.section == section_id)


def controls_for_group(group_id: str) -> tuple[LLCParameterSpec, ...]:
    return tuple(spec for spec in CATALOG if spec.ui_group == group_id)


def color_groups_for_ui_group(
    ui_group: str,
) -> tuple[LLCColorGroup, ...]:
    return tuple(
        group
        for group in COLOR_UI_GROUPS
        if group.ui_group == ui_group
    )


assert len(CATALOG) == len(CATALOG_BY_ID)
assert len({spec.path for spec in CATALOG}) == len(CATALOG)
assert len(COLOR_UI_GROUPS) == 4
assert len(COLOR_UI_GROUPS_BY_ID) == len(COLOR_UI_GROUPS)
assert all(
    len(group.rgb_keys) == 3
    and all(key in CATALOG_BY_ID for key in group.controlled_keys)
    and all(
        CATALOG_BY_ID[key].color_group == group.group_id
        for key in group.rgb_keys
    )
    for group in COLOR_UI_GROUPS
)
assert len({shader.shader_id for shader in SHADER_CAPABILITIES}) == len(
    SHADER_CAPABILITIES
)
