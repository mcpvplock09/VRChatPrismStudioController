from __future__ import annotations

from typing import List

from core.camera.adapters.base import CameraAdapter, OscMessage, PoseVectors
from core.camera.types import ClientCameraType, PrismCameraState


class VRChatNativeAdapter(CameraAdapter):
    camera_type = ClientCameraType.VRCHAT_NATIVE
    zoom_address = "/usercamera/Zoom"
    aperture_address = "/usercamera/Aperture"
    focus_address = "/usercamera/FocalDistance"
    exposure_address = "/usercamera/Exposure"
    physical_units = True
    POSE_PATH = "/usercamera/Pose"

    def build_pose_messages(
        self,
        state: PrismCameraState,
        vectors: PoseVectors,
    ) -> List[OscMessage]:
        return [
            (
                self.POSE_PATH,
                (
                    float(state.pos_x),
                    float(state.pos_y),
                    float(state.pos_z),
                    float(state.pitch_deg),
                    float(state.yaw_deg),
                    float(state.roll_deg),
                ),
            )
        ]
