from __future__ import annotations

from typing import Any, Mapping

from core.camera.types import (
    CLIENT_CAMERA_TYPE_ALIASES,
    FOCUS_MODE_ALIASES,
    VL2_RESOLUTION_ALIASES,
    ClientCameraType,
    FocusMode,
    VL2Resolution,
)
from core.config.schema import GUIDE_ALIASES, THEME_ALIASES
from core.preview.types import GuideLineType


def migrate_v1(raw: Mapping[str, Any]) -> dict[str, Any]:
    """Convert the former flat configuration while dropping secrets and runtime state."""
    camera_type = CLIENT_CAMERA_TYPE_ALIASES.get(
        str(raw.get("camera_type", "")), ClientCameraType.VRCLENS
    )
    focus_mode = FOCUS_MODE_ALIASES.get(
        str(raw.get("focus_mode", "")), FocusMode.POINT_AF
    )
    resolution = VL2_RESOLUTION_ALIASES.get(
        str(raw.get("vl2_resolution", "")), VL2Resolution.FHD_1080P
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
            "vl2_resolution": resolution.value,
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
        "ai": {
            "enabled": raw.get("ai_enabled", True),
            "timeline_width": raw.get("ai_timeline_width", 320),
            "scan_duration_sec": raw.get("ai_scan_duration_sec", 8.0),
            "selected_model": raw.get("ai_selected_model", ""),
            "record_timeline": raw.get("ai_record_timeline", True),
            "score_threshold": raw.get("ai_score_threshold", 6.0),
            "timeline_max_entries": raw.get("ai_timeline_max_entries", 200),
            "orbit_radius_m": raw.get("ai_orbit_radius_m", 2.0),
        },
        "paths": {
            "photo_dir": raw.get("photo_dir", ""),
            "vrchat_log_dir": raw.get("vrchat_log_dir", ""),
            "model_dir": raw.get("model_dir", ""),
        },
        "metadata": {
            "photographer": "",
            "copyright": "",
            "keywords": [],
        },
    }
