from __future__ import annotations

import copy
from typing import Any, Mapping

from core.camera.types import (
    CLIENT_CAMERA_TYPE_ALIASES,
    FOCUS_MODE_ALIASES,
    ClientCameraType,
    FocusMode,
)
from core.config.schema import GUIDE_ALIASES, THEME_ALIASES
from core.preview.types import GuideLineType

LEGACY_VL2_RESOLUTIONS = {
    "1080p": "1080p",
    "FHD (1080p, 1920x1080)": "1080p",
    "1440p": "1440p",
    "QHD (1440p, 2560x1440)": "1440p",
    "4k": "4k",
    "4K (2160p, 3840x2160)": "4k",
    "8k": "8k",
    "8K (4320p, 7680x4320)": "8k",
}


def migrate_v1(raw: Mapping[str, Any]) -> dict[str, Any]:
    """Convert the former flat configuration while dropping secrets and runtime state."""
    camera_type = CLIENT_CAMERA_TYPE_ALIASES.get(
        str(raw.get("camera_type", "")), ClientCameraType.VRCLENS
    )
    focus_mode = FOCUS_MODE_ALIASES.get(
        str(raw.get("focus_mode", "")), FocusMode.POINT_AF
    )
    resolution = LEGACY_VL2_RESOLUTIONS.get(
        str(raw.get("vl2_resolution", "")),
        "1080p",
    )
    guide = GUIDE_ALIASES.get(
        str(raw.get("guide_type", "")), GuideLineType.RULE_OF_THIRDS
    )
    theme = THEME_ALIASES.get(str(raw.get("theme_mode", "auto")), "auto")

    return {
        "schema_version": 2,
        "app": {
            "language": "auto",
            "theme": theme,
            "window_geometry": raw.get("window_geometry", "1120x820"),
            "dock_height": raw.get("dock_height", 282),
        },
        "osc": {
            "sender_ip": raw.get("sender_ip", "127.0.0.1"),
            "sender_port": raw.get("sender_port", 9000),
            "listen_ip": raw.get("listen_ip", "127.0.0.1"),
            "listen_port": raw.get("listen_port", 9001),
        },
        "camera": {
            "profile": camera_type.value,
            "lens": {
                "min_focal_mm": raw.get("min_focal_mm", 12.0),
                "max_focal_mm": raw.get("max_focal_mm", 300.0),
                "min_aperture_f": raw.get("min_aperture_f", 1.2),
                "max_aperture_f": raw.get("max_aperture_f", 22.0),
            },
            "default_focus_mode": focus_mode.value,
            "vl2_resolution": resolution,
        },
        "preview": {
            "spout_sender_name": raw.get("spout_sender_name", "VRCSender1"),
            "dual_view": raw.get("dual_view_0_and_90", True),
            "show_histogram": raw.get("show_histogram", True),
            "guide_type": guide.value,
            "show_crosshair": raw.get("show_crosshair", False),
            "show_safe_area": raw.get("show_safe_area", False),
            "show_hud_info": raw.get("show_hud_info", True),
        },
        "input": {
            "sensitivity": raw.get("sensitivity", 1.0),
            "move_speed_mps": raw.get("move_speed_mps", 2.5),
            "sprint_multiplier": raw.get("sprint_multiplier", 3.0),
            "roll_speed_dps": raw.get("roll_speed_dps", 45.0),
            "wheel_zoom_step_radial": raw.get("wheel_zoom_step_radial", 0.04),
            "mouse_sensitivity": raw.get("mouse_sensitivity", 0.22),
        },
        "paths": {
            "photo_dir": raw.get("photo_dir", ""),
            "vrchat_log_dir": raw.get("vrchat_log_dir", ""),
        },
        "metadata": {
            "photographer": "",
            "copyright": "",
            "keywords": [],
        },
    }


def migrate_v2(raw: Mapping[str, Any]) -> dict[str, Any]:
    """Move flat camera controls into independent per-adapter settings."""
    migrated = copy.deepcopy(dict(raw))
    migrated["schema_version"] = 3
    camera_raw = migrated.get("camera")
    camera = dict(camera_raw) if isinstance(camera_raw, Mapping) else {}

    focus_raw = str(camera.get("default_focus_mode", FocusMode.POINT_AF.value))
    focus = FOCUS_MODE_ALIASES.get(focus_raw, FocusMode.POINT_AF)
    resolution = LEGACY_VL2_RESOLUTIONS.get(
        str(camera.get("vl2_resolution", "1080p")),
        "1080p",
    )
    adapters_raw = camera.get("adapters")
    adapters: dict[str, dict[str, Any]] = {}
    if isinstance(adapters_raw, Mapping):
        for key, value in adapters_raw.items():
            if isinstance(value, Mapping):
                adapters[str(key)] = copy.deepcopy(dict(value))

    for camera_type in ClientCameraType:
        values = adapters.setdefault(camera_type.value, {})
        if "focus_mode" not in values:
            values["focus_mode"] = focus.value
        values.setdefault("focus_distance", 0.25)
        values.setdefault("exposure", 0.5)
        if camera_type == ClientCameraType.INTEGRAL:
            if values["focus_mode"] not in (
                FocusMode.POINT_AF.value,
                FocusMode.MANUAL_FOCUS.value,
            ):
                values["focus_mode"] = FocusMode.POINT_AF.value
        if camera_type == ClientCameraType.VIRTUALLENS2:
            values.setdefault("resolution", resolution)

    camera["adapters"] = adapters
    camera.pop("default_focus_mode", None)
    camera.pop("vl2_resolution", None)
    migrated["camera"] = camera
    return migrated


def migrate_v3(raw: Mapping[str, Any]) -> dict[str, Any]:
    """Add plugin workspace preferences without changing existing settings."""
    migrated = copy.deepcopy(dict(raw))
    migrated["schema_version"] = 4
    plugins_raw = migrated.get("plugins")
    plugins = (
        copy.deepcopy(dict(plugins_raw))
        if isinstance(plugins_raw, Mapping)
        else {}
    )
    plugins.setdefault("active_workspace", "camera")
    plugins.setdefault("active_plugin", "")
    plugins.pop("active_category", None)
    pages = plugins.get("plugin_pages")
    if not isinstance(pages, Mapping):
        plugins["plugin_pages"] = {}
    migrated["plugins"] = plugins
    return migrated


def migrate_v4(raw: Mapping[str, Any]) -> dict[str, Any]:
    """Remove the retired AI feature and reserve dock space for monitor controls."""
    migrated = copy.deepcopy(dict(raw))
    migrated["schema_version"] = 5
    migrated.pop("ai", None)

    app_raw = migrated.get("app")
    app = copy.deepcopy(dict(app_raw)) if isinstance(app_raw, Mapping) else {}
    app.setdefault("monitor_panel_width", 760)
    migrated["app"] = app

    paths_raw = migrated.get("paths")
    paths = copy.deepcopy(dict(paths_raw)) if isinstance(paths_raw, Mapping) else {}
    paths.pop("model_dir", None)
    migrated["paths"] = paths

    plugins_raw = migrated.get("plugins")
    plugins = (
        copy.deepcopy(dict(plugins_raw))
        if isinstance(plugins_raw, Mapping)
        else {}
    )
    if plugins.get("active_workspace") == "monitor":
        plugins["active_workspace"] = "camera"
    migrated["plugins"] = plugins
    return migrated
