from __future__ import annotations

from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Mapping

from core.camera.types import (
    CLIENT_CAMERA_TYPE_ALIASES,
    FOCUS_MODE_ALIASES,
    VL2_RESOLUTION_ALIASES,
    ClientCameraType,
    FocusMode,
    VL2Resolution,
)
from core.math_utils import clamp
from core.preview.types import GuideLineType


CONFIG_SCHEMA_VERSION = 2
LANGUAGES = ("auto", "en", "zh-TW", "zh-CN", "ja")
THEME_VALUES = ("auto", "dark", "light")
GUIDE_ALIASES = {
    "off": GuideLineType.NONE,
    "無參考線 (Off)": GuideLineType.NONE,
    "thirds": GuideLineType.RULE_OF_THIRDS,
    "三分法九宮格 (Rule of Thirds)": GuideLineType.RULE_OF_THIRDS,
    "golden_ratio": GuideLineType.GOLDEN_RATIO,
    "黃金分割線 (Phi 1:0.618:1)": GuideLineType.GOLDEN_RATIO,
    "diagonals": GuideLineType.DIAGONALS,
    "對角線構圖 (Diagonals)": GuideLineType.DIAGONALS,
    "crosshair": GuideLineType.CROSSHAIR,
    "中心十字準星 (Crosshair)": GuideLineType.CROSSHAIR,
    "all": GuideLineType.ALL,
    "全部顯示 (All Guides)": GuideLineType.ALL,
}
THEME_ALIASES = {
    "auto": "auto",
    "自動偵測": "auto",
    "dark": "dark",
    "深色模式": "dark",
    "light": "light",
    "淺色模式": "light",
}


def _mapping(value: Any) -> Mapping[str, Any]:
    return value if isinstance(value, Mapping) else {}


def _str(value: Any, default: str = "") -> str:
    return value.strip() if isinstance(value, str) else default


def _bool(value: Any, default: bool) -> bool:
    return bool(value) if isinstance(value, bool) else default


def _float(
    value: Any,
    default: float,
    low: float | None = None,
    high: float | None = None,
) -> float:
    try:
        result = float(value)
    except (TypeError, ValueError):
        result = default
    return clamp(result, low, high) if low is not None and high is not None else result


def _int(value: Any, default: int, low: int, high: int) -> int:
    try:
        result = int(value)
    except (TypeError, ValueError):
        result = default
    return int(clamp(result, low, high))


@dataclass
class AppUiConfig:
    language: str = "auto"
    theme: str = "auto"
    window_geometry: str = "1120x820"
    dock_height: int = 282

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> "AppUiConfig":
        language = _str(raw.get("language"), "auto")
        if language not in LANGUAGES:
            language = "auto"
        theme = THEME_ALIASES.get(_str(raw.get("theme"), "auto"), "auto")
        return cls(
            language=language,
            theme=theme,
            window_geometry=_str(raw.get("window_geometry"), "1120x820"),
            dock_height=_int(raw.get("dock_height"), 282, 96, 2000),
        )


@dataclass
class OscConfig:
    sender_ip: str = "127.0.0.1"
    sender_port: int = 9000
    listen_ip: str = "127.0.0.1"
    listen_port: int = 9001

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> "OscConfig":
        return cls(
            sender_ip=_str(raw.get("sender_ip"), "127.0.0.1"),
            sender_port=_int(raw.get("sender_port"), 9000, 1, 65535),
            listen_ip=_str(raw.get("listen_ip"), "127.0.0.1"),
            listen_port=_int(raw.get("listen_port"), 9001, 1, 65535),
        )


@dataclass
class LensConfig:
    min_focal_mm: float = 12.0
    max_focal_mm: float = 300.0
    min_aperture_f: float = 1.2
    max_aperture_f: float = 22.0

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> "LensConfig":
        low_focal = _float(raw.get("min_focal_mm"), 12.0, 1.0, 2000.0)
        high_focal = _float(raw.get("max_focal_mm"), 300.0, 1.0, 3000.0)
        low_aperture = _float(raw.get("min_aperture_f"), 1.2, 0.5, 64.0)
        high_aperture = _float(raw.get("max_aperture_f"), 22.0, 0.5, 64.0)
        if high_focal < low_focal:
            low_focal, high_focal = high_focal, low_focal
        if high_aperture < low_aperture:
            low_aperture, high_aperture = high_aperture, low_aperture
        return cls(low_focal, high_focal, low_aperture, high_aperture)


@dataclass
class CameraConfig:
    profile: str = ClientCameraType.VRCLENS.value
    lens: LensConfig = field(default_factory=LensConfig)
    default_focus_mode: str = FocusMode.POINT_AF.value
    vl2_resolution: str = VL2Resolution.FHD_1080P.value

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> "CameraConfig":
        profile_value = _str(raw.get("profile"), ClientCameraType.VRCLENS.value)
        profile = CLIENT_CAMERA_TYPE_ALIASES.get(profile_value, ClientCameraType.VRCLENS)
        focus_value = _str(raw.get("default_focus_mode"), FocusMode.POINT_AF.value)
        focus = FOCUS_MODE_ALIASES.get(focus_value, FocusMode.POINT_AF)
        resolution_value = _str(raw.get("vl2_resolution"), VL2Resolution.FHD_1080P.value)
        resolution = VL2_RESOLUTION_ALIASES.get(
            resolution_value, VL2Resolution.FHD_1080P
        )
        return cls(
            profile=profile.value,
            lens=LensConfig.from_dict(_mapping(raw.get("lens"))),
            default_focus_mode=focus.value,
            vl2_resolution=resolution.value,
        )


@dataclass
class PreviewConfig:
    spout_sender_name: str = "VRCSender1"
    dual_view: bool = True
    show_histogram: bool = True
    guide_type: str = GuideLineType.RULE_OF_THIRDS.value
    show_crosshair: bool = False
    show_safe_area: bool = False
    show_hud_info: bool = True

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> "PreviewConfig":
        guide = GUIDE_ALIASES.get(
            _str(raw.get("guide_type"), GuideLineType.RULE_OF_THIRDS.value),
            GuideLineType.RULE_OF_THIRDS,
        )
        return cls(
            spout_sender_name=_str(raw.get("spout_sender_name"), "VRCSender1"),
            dual_view=_bool(raw.get("dual_view"), True),
            show_histogram=_bool(raw.get("show_histogram"), True),
            guide_type=guide.value,
            show_crosshair=_bool(raw.get("show_crosshair"), False),
            show_safe_area=_bool(raw.get("show_safe_area"), False),
            show_hud_info=_bool(raw.get("show_hud_info"), True),
        )


@dataclass
class InputConfig:
    sensitivity: float = 1.0
    move_speed_mps: float = 2.5
    sprint_multiplier: float = 3.0
    roll_speed_dps: float = 45.0
    wheel_zoom_step_radial: float = 0.04
    mouse_sensitivity: float = 0.22

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> "InputConfig":
        return cls(
            sensitivity=_float(raw.get("sensitivity"), 1.0, 0.05, 3.0),
            move_speed_mps=_float(raw.get("move_speed_mps"), 2.5, 0.05, 100.0),
            sprint_multiplier=_float(
                raw.get("sprint_multiplier"), 3.0, 1.0, 20.0
            ),
            roll_speed_dps=_float(raw.get("roll_speed_dps"), 45.0, 1.0, 720.0),
            wheel_zoom_step_radial=_float(
                raw.get("wheel_zoom_step_radial"), 0.04, 0.001, 0.5
            ),
            mouse_sensitivity=_float(
                raw.get("mouse_sensitivity"), 0.22, 0.01, 5.0
            ),
        )


@dataclass
class AIConfig:
    enabled: bool = True
    timeline_width: int = 320
    scan_duration_sec: float = 8.0
    selected_model: str = ""
    record_timeline: bool = True
    score_threshold: float = 6.0
    timeline_max_entries: int = 200
    orbit_radius_m: float = 2.0

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> "AIConfig":
        return cls(
            enabled=_bool(raw.get("enabled"), True),
            timeline_width=_int(raw.get("timeline_width"), 320, 220, 2000),
            scan_duration_sec=_float(
                raw.get("scan_duration_sec"), 8.0, 1.0, 60.0
            ),
            selected_model=_str(raw.get("selected_model")),
            record_timeline=_bool(raw.get("record_timeline"), True),
            score_threshold=_float(
                raw.get("score_threshold"), 6.0, 1.0, 10.0
            ),
            timeline_max_entries=_int(
                raw.get("timeline_max_entries"), 200, 20, 5000
            ),
            orbit_radius_m=_float(raw.get("orbit_radius_m"), 2.0, 0.5, 30.0),
        )


@dataclass
class PathsConfig:
    photo_dir: str = field(
        default_factory=lambda: str(Path.home() / "Pictures" / "VRChat")
    )
    vrchat_log_dir: str = ""
    model_dir: str = ""

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> "PathsConfig":
        default_photo = str(Path.home() / "Pictures" / "VRChat")
        return cls(
            photo_dir=_str(raw.get("photo_dir"), default_photo),
            vrchat_log_dir=_str(raw.get("vrchat_log_dir")),
            model_dir=_str(raw.get("model_dir")),
        )


@dataclass
class MetadataConfig:
    photographer: str = ""
    copyright: str = ""
    keywords: list[str] = field(default_factory=list)

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> "MetadataConfig":
        keywords_raw = raw.get("keywords", [])
        keywords = []
        if isinstance(keywords_raw, list):
            keywords = [
                str(value).strip()[:128]
                for value in keywords_raw
                if str(value).strip()
            ]
        return cls(
            photographer=_str(raw.get("photographer"))[:256],
            copyright=_str(raw.get("copyright"))[:512],
            keywords=keywords[:32],
        )


@dataclass
class AppConfigV2:
    app: AppUiConfig = field(default_factory=AppUiConfig)
    osc: OscConfig = field(default_factory=OscConfig)
    camera: CameraConfig = field(default_factory=CameraConfig)
    preview: PreviewConfig = field(default_factory=PreviewConfig)
    input: InputConfig = field(default_factory=InputConfig)
    ai: AIConfig = field(default_factory=AIConfig)
    paths: PathsConfig = field(default_factory=PathsConfig)
    metadata: MetadataConfig = field(default_factory=MetadataConfig)

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> "AppConfigV2":
        return cls(
            app=AppUiConfig.from_dict(_mapping(raw.get("app"))),
            osc=OscConfig.from_dict(_mapping(raw.get("osc"))),
            camera=CameraConfig.from_dict(_mapping(raw.get("camera"))),
            preview=PreviewConfig.from_dict(_mapping(raw.get("preview"))),
            input=InputConfig.from_dict(_mapping(raw.get("input"))),
            ai=AIConfig.from_dict(_mapping(raw.get("ai"))),
            paths=PathsConfig.from_dict(_mapping(raw.get("paths"))),
            metadata=MetadataConfig.from_dict(_mapping(raw.get("metadata"))),
        )

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        return {"schema_version": CONFIG_SCHEMA_VERSION, **payload}

    @property
    def theme_mode(self) -> str:
        return self.app.theme

    @theme_mode.setter
    def theme_mode(self, value: str) -> None:
        self.app.theme = THEME_ALIASES.get(value, "auto")

    @property
    def language(self) -> str:
        return self.app.language

    @language.setter
    def language(self, value: str) -> None:
        self.app.language = value if value in LANGUAGES else "auto"

    @property
    def window_geometry(self) -> str:
        return self.app.window_geometry

    @window_geometry.setter
    def window_geometry(self, value: str) -> None:
        self.app.window_geometry = value

    @property
    def camera_type(self) -> str:
        return self.camera.profile

    @camera_type.setter
    def camera_type(self, value: str) -> None:
        self.camera.profile = CLIENT_CAMERA_TYPE_ALIASES.get(
            value, ClientCameraType.VRCLENS
        ).value

    @property
    def focus_mode(self) -> str:
        return self.camera.default_focus_mode

    @focus_mode.setter
    def focus_mode(self, value: str) -> None:
        self.camera.default_focus_mode = FOCUS_MODE_ALIASES.get(
            value, FocusMode.POINT_AF
        ).value

    @property
    def vl2_resolution(self) -> str:
        return self.camera.vl2_resolution

    @vl2_resolution.setter
    def vl2_resolution(self, value: str) -> None:
        self.camera.vl2_resolution = VL2_RESOLUTION_ALIASES.get(
            value, VL2Resolution.FHD_1080P
        ).value

    @property
    def min_focal_mm(self) -> float:
        return self.camera.lens.min_focal_mm

    @min_focal_mm.setter
    def min_focal_mm(self, value: float) -> None:
        self.camera.lens.min_focal_mm = float(value)

    @property
    def max_focal_mm(self) -> float:
        return self.camera.lens.max_focal_mm

    @max_focal_mm.setter
    def max_focal_mm(self, value: float) -> None:
        self.camera.lens.max_focal_mm = float(value)

    @property
    def min_aperture_f(self) -> float:
        return self.camera.lens.min_aperture_f

    @min_aperture_f.setter
    def min_aperture_f(self, value: float) -> None:
        self.camera.lens.min_aperture_f = float(value)

    @property
    def max_aperture_f(self) -> float:
        return self.camera.lens.max_aperture_f

    @max_aperture_f.setter
    def max_aperture_f(self, value: float) -> None:
        self.camera.lens.max_aperture_f = float(value)

    @property
    def photo_dir(self) -> str:
        return self.paths.photo_dir

    @photo_dir.setter
    def photo_dir(self, value: str) -> None:
        self.paths.photo_dir = value

    @property
    def vrchat_log_dir(self) -> str:
        return self.paths.vrchat_log_dir

    @vrchat_log_dir.setter
    def vrchat_log_dir(self, value: str) -> None:
        self.paths.vrchat_log_dir = value

    @property
    def model_dir(self) -> str:
        return self.paths.model_dir

    @model_dir.setter
    def model_dir(self, value: str) -> None:
        self.paths.model_dir = value
