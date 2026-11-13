from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime
import json
from typing import Any


@dataclass
class PhotoCaptureMetadata:
    world_id: str = ""
    world_name: str = ""
    instance_id: str = ""
    focal_length_mm: float = 50.0
    aperture_f: float = 2.8
    exposure_ev: float = 0.0
    focus_mode: str = "Point AF"
    camera_model: str = "VRCLens"
    camera_make: str = "VRChat"
    camera_profile_id: str = "vrclens"
    captured_at: str = field(
        default_factory=lambda: datetime.now().strftime("%Y:%m:%d %H:%M:%S")
    )
    timezone_offset: str = field(
        default_factory=lambda: datetime.now().astimezone().strftime("%z")
    )
    photographer: str = ""
    copyright: str = ""
    keywords: list[str] = field(default_factory=list)
    zoom_radial: float = 0.0
    aperture_radial: float = 0.0
    exposure_radial: float = 0.5
    focus_radial: float = 0.0
    camera_position: tuple[float, float, float] = (0.0, 0.0, 0.0)
    camera_rotation: tuple[float, float, float] = (0.0, 0.0, 0.0)
    image_width: int = 0
    image_height: int = 0
    metadata_version: int = 2

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["application"] = "VRChat Prism Studio Controller"
        payload["camera_position"] = [
            round(float(value), 3) for value in self.camera_position
        ]
        payload["camera_rotation"] = [
            round(float(value), 2) for value in self.camera_rotation
        ]
        payload["osc_raw"] = {
            "zoom_radial": round(float(self.zoom_radial), 4),
            "aperture_radial": round(float(self.aperture_radial), 4),
            "exposure_radial": round(float(self.exposure_radial), 4),
            "focus_radial": round(float(self.focus_radial), 4),
        }
        return payload

    def to_json(self) -> str:
        return json.dumps(
            self.to_dict(),
            ensure_ascii=True,
            separators=(",", ":"),
        )
