from __future__ import annotations

import dataclasses
import math
import threading
import time
from typing import Any, Callable, List, Optional, Tuple

from ai.aesthetic import AI_BUILTIN_MODEL_KEY, AICandidateShot, AestheticEvaluationResult, AestheticPredictorEngine
from core.camera.calibration import LensCalibrationConfig
from core.camera.controller import VRCPrismOSCController
from core.camera.types import CameraSettings, PrismCameraState
from core.math_utils import clamp, clamp01, euler_unity_basis_vectors, wrap_angle_180
from core.spout2.receiver import Spout2FrameReceiver

class AIAutoFramingController:
    """
    「AI取景拍攝」自動環繞取景與快門觸發控制器：
      - 當玩家按下「AI取景拍攝」時，以當前鏡頭前方的目標主體為中心，
        在玩家指定的 `duration_sec` 內自動在主體周圍旋轉移動鏡頭、
        測試不同視角 (橫向環繞角、俯仰角、三分法構圖偏移) 與人像/特寫焦距及光圈。
      - 即時讀取 Spout2 畫面並透過 `AestheticPredictorEngine` (支援 `model/` 資料夾下的 NIMA / Aesthetic-Predictor) 計算美學分數。
      - 可依固定取樣間隔把達標分數、時間、相機座標、角度與鏡頭參數送至右側時間線。
      - 掃描完成後自動將鏡頭移動至美學分數最高的位置、角度與焦距，自動設定主體對焦點，並觸發 VRChat 快門拍照 (`/usercamera/Capture`)。
    """

    def __init__(
        self,
        osc_controller: VRCPrismOSCController,
        spout_receiver: Optional[Spout2FrameReceiver] = None,
        frame_provider: Optional[Callable[[], Optional[Any]]] = None,
        aesthetic_engine: Optional[AestheticPredictorEngine] = None,
        duration_sec: float = 8.0,
        orbit_radius_m: float = 2.0,
        translate: Callable[..., str] | None = None,
    ) -> None:
        self.osc_controller = osc_controller
        self.spout_receiver = spout_receiver
        self.frame_provider = frame_provider
        self.aesthetic_engine = aesthetic_engine or AestheticPredictorEngine()
        self.duration_sec = clamp(float(duration_sec), 1.0, 60.0)
        self.sampling_interval_sec = 1.0
        self.record_each_second = True
        self.score_threshold = 6.0
        self.orbit_radius_m = max(0.5, float(orbit_radius_m))
        self.is_scanning = False
        self.status_overlay_text: str = ""
        self.last_best_shot: Optional[AICandidateShot] = None
        self.timeline_records: List[AICandidateShot] = []
        self.sampled_count = 0
        self.recorded_count = 0
        self.filtered_count = 0
        self._lock = threading.Lock()
        self._timeline_lock = threading.Lock()
        self.translate = translate or (lambda key, **_: key)

    def _timeline_accepts(self, shot: AICandidateShot) -> bool:
        return bool(self.record_each_second and shot.evaluation.total_score >= self.score_threshold)

    def _record_timeline_shot(self, shot: AICandidateShot) -> bool:
        if not self._timeline_accepts(shot):
            return False
        with self._timeline_lock:
            self.timeline_records.append(shot)
        return True

    def clear_timeline_records(self) -> None:
        with self._timeline_lock:
            self.timeline_records.clear()

    def build_candidate_trajectory(
        self,
        base_state: PrismCameraState,
        calibration: LensCalibrationConfig,
        num_steps: int = 10,
    ) -> List[Tuple[float, float, float, float, float, float, float, float]]:
        """
        以當前相機正前方 `orbit_radius_m` 處的主體中心為支點，
        生成環繞主體的候選 `(pos_x, pos_y, pos_z, pitch_deg, yaw_deg, roll_deg, zoom_radial, aperture_radial)` 列表。
        """
        n = max(1, int(num_steps))
        px0, py0, pz0 = base_state.pos_x, base_state.pos_y, base_state.pos_z
        pitch0, yaw0 = base_state.pitch_deg, base_state.yaw_deg
        base_focal = calibration.radial_to_focal_mm(base_state.zoom_radial)

        # 1. 計算當前鏡頭正前方距離 R 的主體錨點座標 P_subject
        _, _, (fx, fy, fz) = euler_unity_basis_vectors(pitch0, yaw0, 0.0)
        r0 = self.orbit_radius_m
        subj_x = px0 + fx * r0
        subj_y = py0 + fy * r0
        subj_z = pz0 + fz * r0

        # 2. 設計環繞角度、高度俯仰與焦距組合 (包含當前基準、三分法左右側角、微仰角人像、微俯角特寫與不同焦段)
        # 候選焦距：圍繞當前焦距與經典人像焦段 (35mm, 50mm, 85mm, 105mm)
        candidate_focals = [
            base_focal,
            clamp(base_focal * 0.80, calibration.min_focal_mm, calibration.max_focal_mm),
            clamp(50.0, calibration.min_focal_mm, calibration.max_focal_mm),
            clamp(85.0, calibration.min_focal_mm, calibration.max_focal_mm),
            clamp(base_focal * 1.25, calibration.min_focal_mm, calibration.max_focal_mm),
            clamp(35.0, calibration.min_focal_mm, calibration.max_focal_mm),
            clamp(105.0, calibration.min_focal_mm, calibration.max_focal_mm),
        ]
        # 候選光圈 f 值 (大光圈景深至適中銳利光圈)
        candidate_apertures = [2.0, 2.8, 1.8, 4.0, 2.2]

        trajectory: List[Tuple[float, float, float, float, float, float, float, float]] = []
        for i in range(n):
            if i == 0:
                # 第 0 步：保留原始位置但將 Roll 校正水平
                trajectory.append(
                    (px0, py0, pz0, pitch0, yaw0, 0.0, base_state.zoom_radial, base_state.aperture_radial)
                )
                continue

            phase = (i / float(max(1, n - 1))) * 2.0 * math.pi
            # 橫向環繞角度 (-18° ~ +18°)
            delta_orbit_yaw = 18.0 * math.sin(phase)
            # 垂直俯仰角度 (-5° ~ +6°)
            delta_orbit_pitch = 5.5 * math.cos(phase * 0.5)

            cand_focal = candidate_focals[i % len(candidate_focals)]
            cand_ap_f = clamp(
                candidate_apertures[i % len(candidate_apertures)],
                calibration.min_aperture_f,
                calibration.max_aperture_f,
            )
            cand_zoom_rad = calibration.focal_mm_to_radial(cand_focal)
            cand_ap_rad = calibration.aperture_f_to_radial(cand_ap_f)

            # 根據焦距變化微調環繞半徑 (Dolly-Zoom 補償，使主體在畫面中保持合適大小)
            focal_ratio = clamp(cand_focal / max(12.0, base_focal), 0.65, 1.45)
            orbit_r = r0 * (focal_ratio ** 0.35)

            orbit_yaw = wrap_angle_180(yaw0 + delta_orbit_yaw)
            orbit_pitch = clamp(pitch0 + delta_orbit_pitch, -75.0, 75.0)

            # 由該方向反向推算相機在球面上的 3D 位置，使鏡頭對準 P_subject 並帶有些許三分法構圖視角偏移
            _, _, (dir_x, dir_y, dir_z) = euler_unity_basis_vectors(orbit_pitch, orbit_yaw, 0.0)
            cam_x = subj_x - dir_x * orbit_r
            cam_y = subj_y - dir_y * orbit_r
            cam_z = subj_z - dir_z * orbit_r

            # 加入微幅三分法取景視角偏移 (±3.5°)，讓主體自然落在三分交點附近
            framing_yaw_offset = 3.5 * math.cos(phase)
            framing_pitch_offset = -1.8 * math.sin(phase)
            look_yaw = wrap_angle_180(orbit_yaw + framing_yaw_offset)
            look_pitch = clamp(orbit_pitch + framing_pitch_offset, -85.0, 85.0)

            trajectory.append(
                (cam_x, cam_y, cam_z, look_pitch, look_yaw, 0.0, cand_zoom_rad, cand_ap_rad)
            )

        return trajectory

    def execute_auto_framing_capture(
        self,
        num_steps: Optional[int] = None,
        step_dwell_sec: Optional[float] = None,
        shutter_settle_sec: float = 0.15,
        on_progress: Optional[Callable[[int, int, AICandidateShot, AICandidateShot], None]] = None,
        on_timeline_record: Optional[Callable[[AICandidateShot], None]] = None,
        on_completed: Optional[Callable[[AICandidateShot], None]] = None,
    ) -> Optional[AICandidateShot]:
        """
        同步執行一輪玩家指定秒數的 AI 環繞取景評分與快門觸發 (可於背景執行緒呼叫或直接於測試中呼叫)：
          1. 依序移動鏡頭至每個環繞候選點並發送 OSC
          2. 每秒擷取畫面並以 `AestheticPredictorEngine` 評分，依門檻選擇是否加入時間線
          3. 找出最高分候選點，將相機定位至該最佳位置/角度/焦距/光圈，設定對焦點並觸發快門拍照。
        """
        with self._lock:
            if self.is_scanning:
                return None
            self.is_scanning = True

        try:
            base_state = dataclasses.replace(self.osc_controller.state)
            cal = dataclasses.replace(self.osc_controller.calibration)
            steps = (
                max(1, int(num_steps))
                if num_steps is not None
                else max(1, int(round(self.duration_sec / self.sampling_interval_sec)))
            )
            dwell = (
                float(step_dwell_sec)
                if step_dwell_sec is not None
                else (self.duration_sec / float(steps))
            )
            dwell = max(0.0, min(float(self.sampling_interval_sec), dwell))
            self.clear_timeline_records()
            self.sampled_count = 0
            self.recorded_count = 0
            self.filtered_count = 0
            scan_started_at = time.perf_counter()

            candidates = self.build_candidate_trajectory(base_state, cal, num_steps=steps)
            best_shot: Optional[AICandidateShot] = None

            for idx, (cx, cy, cz, cpitch, cyaw, croll, czoom, cap_rad) in enumerate(candidates, 1):
                self.osc_controller.apply_settings(
                    CameraSettings(
                    pos_x=cx,
                    pos_y=cy,
                    pos_z=cz,
                    pitch_deg=cpitch,
                    yaw_deg=cyaw,
                    roll_deg=croll,
                    zoom_radial=czoom,
                    aperture_radial=cap_rad,
                    ),
                    send_now=False,
                )
                self.osc_controller.send_all(immediate=True)

                if dwell > 0.0:
                    time.sleep(dwell)

                focal_mm = self.osc_controller.current_focal_length_mm
                aperture_f = self.osc_controller.current_aperture_f
                exposure_ev = self.osc_controller.current_exposure_ev
                pose_tuple = (cx, cy, cz, cpitch, cyaw, croll)

                if self.frame_provider is not None:
                    frame_rgb = self.frame_provider()
                elif self.spout_receiver is not None:
                    frame_rgb = self.spout_receiver.receive_frame(
                        focal_mm=focal_mm,
                        aperture_f=aperture_f,
                        camera_pose=pose_tuple,
                        exposure_ev=exposure_ev,
                    )
                else:
                    frame_rgb = None
                if frame_rgb is None:
                    self.status_overlay_text = self.translate(
                        "ai.viewfinder_unavailable"
                    )
                    return None
                eval_res = self.aesthetic_engine.evaluate_frame(frame_rgb)
                elapsed_sec = time.perf_counter() - scan_started_at

                shot = AICandidateShot(
                    step_index=idx,
                    pos_x=cx,
                    pos_y=cy,
                    pos_z=cz,
                    pitch_deg=cpitch,
                    yaw_deg=cyaw,
                    roll_deg=croll,
                    zoom_radial=czoom,
                    focal_mm=focal_mm,
                    aperture_radial=cap_rad,
                    aperture_f=aperture_f,
                    evaluation=eval_res,
                    elapsed_sec=elapsed_sec,
                )

                if best_shot is None or shot.evaluation.total_score > best_shot.evaluation.total_score:
                    best_shot = shot

                self.sampled_count += 1
                if self._record_timeline_shot(shot):
                    self.recorded_count += 1
                    if on_timeline_record is not None:
                        on_timeline_record(shot)
                elif self.record_each_second:
                    self.filtered_count += 1

                self.status_overlay_text = self.translate(
                    "ai.progress",
                    current=idx,
                    total=steps,
                    elapsed=elapsed_sec,
                    score=shot.evaluation.total_score,
                    best=best_shot.evaluation.total_score,
                    focal=best_shot.focal_mm,
                    aperture=best_shot.aperture_f,
                    records=self.recorded_count,
                    filtered=self.filtered_count,
                    model=eval_res.model_name,
                )
                if on_progress is not None:
                    on_progress(idx, steps, shot, best_shot)

            if best_shot is not None:
                # 鎖定最佳美學角度、焦距、光圈與主體對焦點
                self.osc_controller.apply_settings(
                    CameraSettings(
                    pos_x=best_shot.pos_x,
                    pos_y=best_shot.pos_y,
                    pos_z=best_shot.pos_z,
                    pitch_deg=best_shot.pitch_deg,
                    yaw_deg=best_shot.yaw_deg,
                    roll_deg=best_shot.roll_deg,
                    zoom_radial=best_shot.zoom_radial,
                    aperture_radial=best_shot.aperture_radial,
                    ),
                    send_now=False,
                )
                u_best, v_best = best_shot.evaluation.subject_uv
                self.osc_controller.set_focus_point_uv(u_best, v_best, send_now=False)
                self.osc_controller.send_all(immediate=True)

                if shutter_settle_sec > 0.0:
                    time.sleep(shutter_settle_sec)

                # 觸發 VRChat 原生快門拍照
                self.osc_controller.trigger_vrchat_capture()
                self.last_best_shot = best_shot
                self.status_overlay_text = self.translate(
                    "ai.progress_complete",
                    score=best_shot.evaluation.total_score,
                    records=self.recorded_count,
                    filtered=self.filtered_count,
                )
                if on_completed is not None:
                    on_completed(best_shot)

            return best_shot
        finally:
            with self._lock:
                self.is_scanning = False
