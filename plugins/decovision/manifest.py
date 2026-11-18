from __future__ import annotations

from dataclasses import dataclass
from typing import Literal


OSC_PREFIX = "/avatar/parameters/DecoVision/"


@dataclass(frozen=True, slots=True)
class DecoVisionSection:
    section_id: str
    label_key: str
    order: int


@dataclass(frozen=True, slots=True)
class DecoVisionParameter:
    key: str
    kind: Literal["bool", "float"]
    section_id: str
    label: str
    control: Literal["switch", "slider", "reset"] = "switch"

    @property
    def address(self) -> str:
        return f"{OSC_PREFIX}{self.key}"

    @property
    def label_key(self) -> str:
        return f"parameter.{self.key.replace('/', '.')}"


SECTIONS = (
    DecoVisionSection(
        "color_exposure",
        "section.color_exposure",
        0,
    ),
    DecoVisionSection(
        "stylization",
        "section.stylization",
        1,
    ),
    DecoVisionSection(
        "lens_light",
        "section.lens_light",
        2,
    ),
    DecoVisionSection(
        "noise_screen",
        "section.noise_screen",
        3,
    ),
    DecoVisionSection(
        "retro_mosaic",
        "section.retro_mosaic",
        4,
    ),
    DecoVisionSection(
        "vision_reset",
        "section.vision_reset",
        5,
    ),
)


PARAMETERS = (
    DecoVisionParameter(
        "DecoMode/LightB", "float", "color_exposure", "Light B"
    ),
    DecoVisionParameter(
        "DecoMode/LightG", "float", "color_exposure", "Light G"
    ),
    DecoVisionParameter(
        "DecoMode/LightR", "float", "color_exposure", "Light R"
    ),
    DecoVisionParameter(
        "DecoMode/DarkB", "float", "color_exposure", "Dark B"
    ),
    DecoVisionParameter(
        "DecoMode/DarkG", "float", "color_exposure", "Dark G"
    ),
    DecoVisionParameter(
        "DecoMode/DarkR", "float", "color_exposure", "Dark R"
    ),
    DecoVisionParameter(
        "DecoMode/HueShift", "float", "color_exposure", "Hue Shift"
    ),
    DecoVisionParameter(
        "DecoMode/Saturation", "float", "color_exposure", "Saturation"
    ),
    DecoVisionParameter(
        "DecoMode/ColorFilter", "float", "color_exposure", "Color Filter"
    ),
    DecoVisionParameter(
        "DecoMode/ColorTemperature",
        "float",
        "color_exposure",
        "Color Temperature",
    ),
    DecoVisionParameter(
        "DecoMode/Expousure", "float", "color_exposure", "Exposure"
    ),
    DecoVisionParameter(
        "DecoMode/WhiteLevel", "float", "color_exposure", "White Level"
    ),
    DecoVisionParameter(
        "DecoMode/BlackLevel", "float", "color_exposure", "Black Level"
    ),
    DecoVisionParameter(
        "DecoMode/DTProcess", "bool", "stylization", "Duotone Process"
    ),
    DecoVisionParameter(
        "DecoMode/DuoTone", "bool", "stylization", "Duotone"
    ),
    DecoVisionParameter(
        "DecoMode/EdgeA", "float", "stylization", "Edge Alpha"
    ),
    DecoVisionParameter(
        "DecoMode/EdgeB", "float", "stylization", "Edge Blue"
    ),
    DecoVisionParameter(
        "DecoMode/EdgeG", "float", "stylization", "Edge Green"
    ),
    DecoVisionParameter(
        "DecoMode/EdgeR", "float", "stylization", "Edge Red"
    ),
    DecoVisionParameter(
        "DecoMode/EdgeThickness", "float", "stylization", "Edge Thickness"
    ),
    DecoVisionParameter(
        "DecoMode/Edge", "bool", "stylization", "Edge Detection"
    ),
    DecoVisionParameter(
        "DecoMode/PapteTexSwitch",
        "bool",
        "stylization",
        "Paper Texture Switch",
    ),
    DecoVisionParameter(
        "DecoMode/PaperTexScale",
        "float",
        "stylization",
        "Paper Texture Scale",
    ),
    DecoVisionParameter(
        "DecoMode/PaperTex", "bool", "stylization", "Paper Texture"
    ),
    DecoVisionParameter(
        "DecoMode/PosterizeStep",
        "float",
        "stylization",
        "Posterize Steps",
    ),
    DecoVisionParameter(
        "DecoMode/Posterize", "bool", "stylization", "Posterize"
    ),
    DecoVisionParameter(
        "DecoMode/KuwaharaRadius",
        "float",
        "stylization",
        "Watercolor Radius",
    ),
    DecoVisionParameter(
        "DecoMode/KuwaharaFilter",
        "bool",
        "stylization",
        "Watercolor Filter",
    ),
    DecoVisionParameter(
        "DecoMode/ChromaticAberration",
        "float",
        "lens_light",
        "Chromatic Aberration",
    ),
    DecoVisionParameter(
        "DecoMode/ChromaticAberrationMode",
        "bool",
        "lens_light",
        "Chromatic Aberration Mode",
    ),
    DecoVisionParameter(
        "DecoMode/GlowRadius", "float", "lens_light", "Glow Radius"
    ),
    DecoVisionParameter(
        "DecoMode/GlowIntensity", "float", "lens_light", "Glow Intensity"
    ),
    DecoVisionParameter(
        "DecoMode/Glow", "bool", "lens_light", "Glow"
    ),
    DecoVisionParameter(
        "DecoMode/ThresholdValue",
        "float",
        "lens_light",
        "Threshold Value",
    ),
    DecoVisionParameter(
        "DecoMode/Threshold", "bool", "lens_light", "Threshold"
    ),
    DecoVisionParameter(
        "DecoMode/Tonemapping",
        "float",
        "lens_light",
        "Tonemapping",
    ),
    DecoVisionParameter(
        "DecoMode/BloomBoost", "float", "lens_light", "Bloom Boost"
    ),
    DecoVisionParameter(
        "DecoMode/GateWeaveYSpd",
        "float",
        "noise_screen",
        "Vertical Screen Shake",
    ),
    DecoVisionParameter(
        "DecoMode/GateWeaveXSpd",
        "float",
        "noise_screen",
        "Horizontal Screen Shake",
    ),
    DecoVisionParameter(
        "DecoMode/GateWeave", "bool", "noise_screen", "Screen Shake"
    ),
    DecoVisionParameter(
        "DecoMode/FlickerCycle", "float", "noise_screen", "Flicker Cycle"
    ),
    DecoVisionParameter(
        "DecoMode/FlickerBrightness",
        "float",
        "noise_screen",
        "Flicker Brightness",
    ),
    DecoVisionParameter(
        "DecoMode/Flicker", "bool", "noise_screen", "Flicker"
    ),
    DecoVisionParameter(
        "DecoMode/VignetteColor",
        "bool",
        "noise_screen",
        "Vignette Color",
    ),
    DecoVisionParameter(
        "DecoMode/VignetteShape",
        "bool",
        "noise_screen",
        "Vignette Shape",
    ),
    DecoVisionParameter(
        "DecoMode/VignetteSmoothness",
        "float",
        "noise_screen",
        "Vignette Smoothness",
    ),
    DecoVisionParameter(
        "DecoMode/VignetteCenterSize",
        "float",
        "noise_screen",
        "Vignette Center",
    ),
    DecoVisionParameter(
        "DecoMode/VignetteIntensity",
        "float",
        "noise_screen",
        "Vignette Intensity",
    ),
    DecoVisionParameter(
        "DecoMode/Vignette", "bool", "noise_screen", "Vignette"
    ),
    DecoVisionParameter(
        "DecoMode/FilmDustIntensity",
        "float",
        "noise_screen",
        "Film Dust Intensity",
    ),
    DecoVisionParameter(
        "DecoMode/FilmDust", "bool", "noise_screen", "Film Dust"
    ),
    DecoVisionParameter(
        "DecoMode/ToSepia", "bool", "retro_mosaic", "Sepia"
    ),
    DecoVisionParameter(
        "DecoMode/ColorInversion",
        "bool",
        "retro_mosaic",
        "Color Inversion",
    ),
    DecoVisionParameter(
        "DecoMode/MosaicFillColor",
        "float",
        "retro_mosaic",
        "Mosaic Fill Color",
    ),
    DecoVisionParameter(
        "DecoMode/MosaicFillOutSide",
        "bool",
        "retro_mosaic",
        "Mosaic Fill Outside",
    ),
    DecoVisionParameter(
        "DecoMode/MosaicEdgeSoftness",
        "float",
        "retro_mosaic",
        "Mosaic Edge Softness",
    ),
    DecoVisionParameter(
        "DecoMode/MosaicCellRadius",
        "float",
        "retro_mosaic",
        "Mosaic Cell Radius",
    ),
    DecoVisionParameter(
        "DecoMode/MosaicShape", "bool", "retro_mosaic", "Mosaic Shape"
    ),
    DecoVisionParameter(
        "DecoMode/Mosaic", "bool", "retro_mosaic", "Mosaic"
    ),
    DecoVisionParameter(
        "DecoMode/Reset",
        "bool",
        "vision_reset",
        "Reset",
        control="reset",
    ),
    DecoVisionParameter(
        "VisionMode/Hold", "bool", "vision_reset", "Hold Mode"
    ),
    DecoVisionParameter(
        "VisionMode/All", "bool", "vision_reset", "All Views"
    ),
    DecoVisionParameter(
        "VisionMode/CameraOnly",
        "bool",
        "vision_reset",
        "Camera Only",
    ),
    DecoVisionParameter(
        "VisionMode/PlayerView",
        "bool",
        "vision_reset",
        "Player View",
    ),
    DecoVisionParameter(
        "VisionMode/None", "bool", "vision_reset", "No View"
    ),
)


def self_test() -> list[str]:
    """Static validation of the DecoVision parameter manifest."""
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
        if parameter.control not in ("switch", "slider", "reset"):
            errors.append(f"{parameter.key}: invalid control")
        if not parameter.label_key or parameter.label_key.startswith("plugins."):
            errors.append(f"{parameter.key}: label key must be relative")
        if not parameter.address.startswith("/avatar/parameters/"):
            errors.append(f"{parameter.key}: invalid address")
        if parameter.address in seen_addresses:
            errors.append(f"duplicate address: {parameter.address}")
        seen_addresses.add(parameter.address)
    section_ids = [section.section_id for section in SECTIONS]
    if len(section_ids) != len(set(section_ids)):
        errors.append("duplicate section ids")
    for section in SECTIONS:
        if not section.label_key or section.label_key.startswith("plugins."):
            errors.append(f"{section.section_id}: label key must be relative")
        if not isinstance(section.order, int):
            errors.append(f"{section.section_id}: order must be an int")
    return errors


PARAMETERS_BY_KEY = {parameter.key: parameter for parameter in PARAMETERS}
PARAMETERS_BY_ADDRESS = {
    parameter.address: parameter for parameter in PARAMETERS
}
PARAMETER_KEYS = frozenset(PARAMETERS_BY_KEY)
VISION_MODE_KEYS = (
    "VisionMode/All",
    "VisionMode/CameraOnly",
    "VisionMode/PlayerView",
    "VisionMode/None",
)
RESET_KEY = "DecoMode/Reset"

assert len(PARAMETERS) == 65
assert len(PARAMETERS_BY_ADDRESS) == 65
assert sum(item.kind == "bool" for item in PARAMETERS) == 27
assert sum(item.kind == "float" for item in PARAMETERS) == 38


def parameters_for_section(
    section_id: str,
) -> tuple[DecoVisionParameter, ...]:
    return tuple(
        parameter
        for parameter in PARAMETERS
        if parameter.section_id == section_id
    )
