import json
import logging
import os
import threading
import time
from collections import deque
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import cv2
import numpy as np
import torch
from ultralytics import YOLO

from app.ai.model_manifest import resolve_effective_engine_mode
from app.ai.pose_features import PoseGeometryExtractor
from app.ai.posture_model import PostureClassifierService
from app.ai.temporal_memory import TemporalMemoryManager
from app.config import settings
from app.database import SessionLocal
from app.models import Incident
from app.mqtt_client import mqtt_manager
from app.services.door_preview import DoorPreview, Motion
from app.services.preview_history import PreviewHistory
from app.services.track_stability import CameraMotion, TrackLinks, foot_point, has_ground_reference
from app.services.camera_health import CameraHealthMonitor
from app.services.event_manager import EventStateMachine, compute_m1_heuristic_risk
from app.telegram_notifier import telegram_notifier

logger = logging.getLogger("behavior_engine")

_SKELETON_EDGES: Tuple[Tuple[int, int], ...] = (
    (5, 6), (5, 7), (7, 9), (6, 8), (8, 10),
    (5, 11), (6, 12), (11, 12), (11, 13), (13, 15), (12, 14), (14, 16),
)


class BehaviorAnalysisEngine:
    """
    Runtime Edge AI Behavior Engine for M1a / M1b (and extensible to M3..M5 in Nhóm B):
    - Single inference pass per unique frame_id
    - YOLOv8n-Pose + ByteTrack + 3-State PoseGeometry + Verified POLAR PostureMLP
    - 4Hz TemporalMemory + CameraHealthMonitor + Monotonic EventStateMachine
    - Strict simulation isolation when IOT_SOURCE == 'simulation'
    """

    def __init__(self):
        self.roi_config_path = settings.ROI_CONFIG_PATH
        self.frame_width = settings.FRAME_WIDTH
        self.frame_height = settings.FRAME_HEIGHT
        self.current_roi_percent: List[Tuple[float, float]] = self._load_initial_roi_percent()
        self.roi_polygon: Optional[np.ndarray] = None
        self.update_roi_from_percent(self.current_roi_percent)

        self.device, self.device_name = self._resolve_device(settings.YOLO_DEVICE)
        self.pose_model: Optional[YOLO] = None
        self.posture_service: Optional[PostureClassifierService] = None
        self.geom_extractor = PoseGeometryExtractor(conf_threshold=settings.YOLO_CONF_THRESHOLD)
        # Match once across the whole frame instead of re-linking by proximity per person.
        self.temporal_memory = TemporalMemoryManager(sampling_hz=4, relink_max_gap_sec=0)
        self.links = TrackLinks()
        self.camera_motion = CameraMotion()
        self.moving = False
        self.camera_health = CameraHealthMonitor()
        self.fsm = EventStateMachine(cooldown_sec=settings.ALARM_COOLDOWN_SECONDS)

        self.effective_mode: str = "M0"
        self.fallback_reason: Optional[str] = None
        self.model_a_active: bool = False
        self.model_b1_active: bool = False
        self.model_b2_active: bool = False
        self.camera_health_status: str = "CAMERA_NORMAL"
        self.current_risk_score: float = 0.0
        self.current_fps: float = 0.0
        self.completed = deque(maxlen=45)
        self.last_inference_ms: float = 0.0

        self.preview = None
        self.preview_history = PreviewHistory()
        self.people = []
        self.motions = {}
        self.lock_path = Path(self.roi_config_path or "roi.json").with_suffix(".lock.json")
        self.lock_points = []
        if self.lock_path.is_file():
            try:
                self.lock_points = json.loads(self.lock_path.read_text())["points"]
            except (ValueError, KeyError, OSError):
                logger.warning("Lock zone unavailable")
        self._last_processed_frame_id: int = -1
        self._last_camera_session_id: int = -1
        self._infer_lock = threading.Lock()
        self._frame_lock = threading.Lock()
        self._latest_annotated_frame: Optional[np.ndarray] = None
        self._bg_running = False
        self._bg_thread: Optional[threading.Thread] = None

    @staticmethod
    def _resolve_device(requested: str) -> Tuple[str, str]:
        req = (requested or "auto").strip().lower()
        if req == "auto":
            if torch.cuda.is_available():
                return "cuda:0", torch.cuda.get_device_name(0)
            return "cpu", "CPU"
        if req.startswith("cuda") and torch.cuda.is_available():
            idx = int(req.split(":")[1]) if ":" in req else 0
            return f"cuda:{idx}", torch.cuda.get_device_name(idx)
        return "cpu", "CPU"

    def _load_initial_roi_percent(self) -> List[Tuple[float, float]]:
        if self.roi_config_path and os.path.exists(self.roi_config_path):
            try:
                data = json.loads(Path(self.roi_config_path).read_text(encoding="utf-8"))
                pts = data.get("points", [])
                if len(pts) >= 3:
                    return [(float(p[0]), float(p[1])) for p in pts]
            except Exception:
                pass
        return [(float(p[0]), float(p[1])) for p in settings.DEFAULT_ROI_PERCENT]

    def save_roi_percent(self, points_pct: List[Tuple[float, float]], persist: bool = True):
        normalized = [(round(float(pt[0]), 4), round(float(pt[1]), 4)) for pt in points_pct]
        self.current_roi_percent = normalized
        self.update_roi_from_percent(normalized)
        if persist and self.roi_config_path:
            os.makedirs(os.path.dirname(os.path.abspath(self.roi_config_path)), exist_ok=True)
            payload = {
                "points": [[p[0], p[1]] for p in normalized],
                "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            }
            Path(self.roi_config_path).write_text(json.dumps(payload, indent=2), encoding="utf-8")

    def update_roi_from_percent(self, points_pct: List[Tuple[float, float]]):
        self.current_roi_percent = [(float(pt[0]), float(pt[1])) for pt in points_pct]
        pixel_points = [
            [int(pt[0] * self.frame_width), int(pt[1] * self.frame_height)]
            for pt in self.current_roi_percent
        ]
        self.roi_polygon = np.array(pixel_points, dtype=np.int32)

    def reset_motion(self):
        self.temporal_memory.reset_all()
        self.links.recent.clear()
        self.people = []
        self.motions.clear()
        if self.preview:
            self.preview.memory.reset_all()

    def set_lock_zone(self, points):
        with self._infer_lock:
            self.lock_path.parent.mkdir(parents=True, exist_ok=True)
            self.lock_path.write_text(json.dumps({"points": points}))
            self.lock_points = points
            self.reset_motion()

    def initialize_models(self, m0_detector_ok: bool = True) -> str:
        """Lazily loads YOLOv8n-Pose and verified PostureMLP; resolves safe effective engine mode."""
        models_dir = Path(settings.MODELS_DIR)
        pose_path = Path(settings.POSE_MODEL_PATH)
        ref_manifest = models_dir.resolve().parent.parent / "docs" / "milestones" / "nhom_a" / "model_manifest.json"

        pose_ok = False
        if pose_path.is_file():
            try:
                if self.pose_model is None:
                    self.pose_model = YOLO(str(pose_path))
                pose_ok = True
            except Exception as exc:
                logger.error(f"Failed to load pose backbone {pose_path.name}: {exc}")
                self.pose_model = None
                pose_ok = False

        if pose_ok:
            self.posture_service = PostureClassifierService(
                weights_path=models_dir / "posture_mlp.pt",
                manifest_path=models_dir / "posture_mlp.manifest.json",
                schema_path=models_dir / "feature_schema.json",
                scaler_path=models_dir / "posture_scaler.npz",
                backbone_path=pose_path,
                reference_manifest_path=ref_manifest if ref_manifest.is_file() else None,
                device=self.device,
            )
            self.model_a_active = self.posture_service.is_ready
            if self.model_a_active:
                self.geom_extractor.fallback_alpha = self.posture_service.fallback_alpha
        else:
            self.posture_service = None
            self.model_a_active = False

        eff_mode, reason = resolve_effective_engine_mode(
            requested_mode=settings.ENGINE_MODE,
            model_a_ok=self.model_a_active,
            model_b1_ok=False,
            model_b2_ok=False,
            m1_use_posture_mlp=settings.M1_USE_POSTURE_MLP,
            pose_backbone_ok=pose_ok,
            m0_detector_ok=m0_detector_ok,
        )
        if not self.model_a_active and self.posture_service is not None and self.posture_service.load_error:
            reason = f"{reason} ({self.posture_service.load_error})" if reason else self.posture_service.load_error

        self.effective_mode = eff_mode
        self.fallback_reason = reason
        if eff_mode in ("M1a", "M0", "UNAVAILABLE"):
            self.model_a_active = False
        if settings.CHARADES_PREVIEW and eff_mode == "M1b" and self.preview is None:
            try:
                self.preview = DoorPreview()
            except Exception:
                logger.exception("Charades preview unavailable, keeping M1b rules")
        return self.effective_mode

    def start_background_loop(self, camera_mgr):
        if self._bg_running:
            return
        self.initialize_models()
        self._bg_running = True
        self._bg_thread = threading.Thread(target=self._background_worker, args=(camera_mgr,), daemon=True)
        self._bg_thread.start()
        logger.info(f"BehaviorAnalysisEngine started in mode {self.effective_mode}.")

    def stop_background_loop(self):
        self._bg_running = False
        if self._bg_thread and self._bg_thread.is_alive():
            self._bg_thread.join(timeout=1.5)

    def get_latest_annotated_frame(self) -> Optional[np.ndarray]:
        with self._frame_lock:
            return self._latest_annotated_frame.copy() if self._latest_annotated_frame is not None else None

    def get_metrics(self) -> Dict:
        score_src = "heuristic_rules" if self.effective_mode in ("M1a", "M1b") else "dwell_rule"
        return {
            "fps": round(self.current_fps, 2),
            "inference_ms": round(self.last_inference_ms, 2),
            "device": self.device,
            "device_name": self.device_name,
            "engine_mode": self.effective_mode,
            "score_source": score_src,
            "model_a_active": self.model_a_active,
            "model_b1_active": self.model_b1_active,
            "model_b2_active": self.model_b2_active,
            "camera_health": self.camera_health_status,
            "active_alert_level": self.fsm.state,
            "current_risk_score": round(self.current_risk_score, 2),
            "fallback_reason": self.fallback_reason,
            "people": self.people,
            "camera_moving": self.moving,
            "tcn_preview": self.preview is not None and self.effective_mode == "M1b",
            "lock_zone": self.lock_points,
            "active_tracks": len(self.temporal_memory.active_tracks),
            "roi_points": [list(p) for p in self.current_roi_percent],
        }

    def _background_worker(self, camera_mgr):
        while self._bg_running:
            pkt = camera_mgr.get_frame_packet()
            now_mono = time.monotonic()
            if pkt.is_hardware_connected and pkt.frame_id == self._last_processed_frame_id and pkt.camera_session_id == self._last_camera_session_id:
                time.sleep(0.008)
                continue
            self._last_processed_frame_id = pkt.frame_id
            annotated = self.process_packet(
                pkt.frame,
                pkt.frame_id,
                pkt.capture_monotonic_ts,
                now_mono,
                pkt.is_hardware_connected,
                camera_session_id=pkt.camera_session_id,
            )
            with self._frame_lock:
                self._latest_annotated_frame = annotated
            time.sleep(0.005)

    def reset_session_state(self):
        """Resets temporal buffers, camera EMA, tracker state, and FSM alerts on camera session reconnect."""
        self.reset_motion()
        self.camera_motion = CameraMotion()
        self.moving = False
        self.camera_health.reset()
        self.fsm.resolve_all()
        self.current_risk_score = 0.0
        self.completed.clear()
        self.current_fps = 0.0
        if self.pose_model is not None and getattr(self.pose_model, "predictor", None) is not None:
            self.pose_model.predictor = None

    def process_packet(
        self,
        frame: np.ndarray,
        frame_id: int,
        capture_mono_ts: float,
        now_mono_ts: float,
        is_connected: bool,
        camera_session_id: int = 1,
    ) -> np.ndarray:
        with self._infer_lock:
            if self._last_camera_session_id != -1 and camera_session_id != self._last_camera_session_id:
                self.reset_session_state()
            self._last_camera_session_id = camera_session_id

            h, w = frame.shape[:2]
            if (w != self.frame_width or h != self.frame_height) and self.roi_polygon is not None:
                self.frame_width, self.frame_height = w, h
                self.update_roi_from_percent(self.current_roi_percent)

            if not is_connected or self.effective_mode == "UNAVAILABLE":
                self.reset_motion()
                self.current_risk_score = 0.0
                self.current_fps = 0.0
                self.completed.clear()
                health = self.camera_health.evaluate(frame, frame_id, capture_mono_ts, now_mono_ts, False)
                self.camera_health_status = health.status
                return frame

            t_inf0 = time.perf_counter()
            results = self.pose_model.track(
                source=frame,
                classes=[0],
                persist=True,
                tracker="bytetrack.yaml",
                verbose=False,
                conf=settings.YOLO_CONF_THRESHOLD,
                device=self.device,
            ) if self.pose_model is not None else []
            self.last_inference_ms = (time.perf_counter() - t_inf0) * 1000.0

            active_ids = set()
            detections = []
            scene = np.array([[0, 0], [w, 0], [w, h], [0, h]], np.int32)
            lock = (np.asarray(self.lock_points) * [w, h]).astype(np.int32) if self.lock_points else None
            max_area_ratio = 0.0
            frame_area = max(1.0, float(w * h))
            top_risk = 0.0
            top_behavior = "NORMAL_PASSING"
            top_tid: Optional[int] = None
            top_bbox: Optional[Tuple[int, int, int, int]] = None

            boxes = results[0].boxes if results and results[0].boxes is not None else []
            tracked = [(idx, int(box.id[0].item()), tuple(map(int, box.xyxy[0].cpu().numpy())),
                        float(box.conf[0].item())) for idx, box in enumerate(boxes) if box.id is not None]
            bounds = {key: rect for _, key, rect, _ in tracked}
            self.moving = self.camera_motion.update(frame, bounds.values(), capture_mono_ts)
            if self.moving:
                self.reset_motion()
            elif tracked:
                links = self.links.match(bounds, capture_mono_ts)
                kpts_batch = results[0].keypoints.data.cpu().numpy() if results[0].keypoints is not None else None

                for idx, raw_id, rect, conf in tracked:
                    tid = links[raw_id]
                    active_ids.add(tid)
                    x1, y1, x2, y2 = rect
                    area_ratio = max(0.0, (x2 - x1) * (y2 - y1)) / frame_area
                    max_area_ratio = max(max_area_ratio, area_ratio)

                    kp = kpts_batch[idx] if (kpts_batch is not None and idx < len(kpts_batch)) else np.zeros((17, 3), dtype=np.float32)
                    geom = self.geom_extractor.extract(kp)

                    if self.model_a_active and self.posture_service is not None:
                        probs7, posture_label = self.posture_service.predict_probs_7(
                            geom.values, geom.masks, scale_mode=geom.scale_mode
                        )
                    else:
                        probs7 = np.zeros(7, dtype=np.float32)
                        posture_label = geom.scale_mode

                    anchor = foot_point(rect, kp)
                    located = has_ground_reference(rect, kp, w, h)
                    inputs = dict(
                        track_id=tid,
                        anchor_xy=anchor,
                        bbox_xyxy=[x1, y1, x2, y2],
                        bbox_conf=conf,
                        kpts=kp,
                        geom=geom,
                        posture_probs_7=probs7,
                    )
                    snap = self.temporal_memory.update_track(ts_sec=capture_mono_ts, **inputs,
                        roi_polygon=self.roi_polygon, interaction_polygon=lock, anchor_valid=located)
                    motion = self.motions.setdefault(tid, Motion())
                    turns, touch = motion.update(capture_mono_ts, np.array(anchor) / [w, h],
                                                 located and snap.inside_roi, lock is not None and snap.in_interaction_zone)
                    posture_label = motion.posture(capture_mono_ts, probs7, posture_label)
                    prediction = None
                    if self.preview and self.effective_mode == "M1b":
                        try:
                            # Charades was trained using the bottom center of the bounding box.
                            inputs["anchor_xy"] = ((x1 + x2) * .5, float(y2))
                            candidate = self.preview.sample(motion, capture_mono_ts, scene, **inputs)
                            prediction = motion.supported(candidate, touch, located and snap.inside_roi and probs7.sum() > .99)
                        except Exception:
                            logger.exception("Disabling experimental preview")
                            self.preview = None

                    risk, beh_label = compute_m1_heuristic_risk(
                        inside_roi=snap.inside_roi,
                        in_interaction_zone=lock is not None and snap.in_interaction_zone,
                        continuous_dwell_sec=snap.continuous_dwell_sec,
                        cumulative_dwell_60s_sec=snap.cumulative_dwell_60s_sec,
                        # Keep the history for display, but do not latch pacing for a whole minute.
                        reentry_count_60s=snap.reentry_count_60s if snap.continuous_dwell_sec <= 4 else 0,
                        bent_in_zone_sec=touch,
                        direction_changes=turns if turns and capture_mono_ts - motion.turns[-1] <= 4 else 0,
                        pose_quality=geom.pose_quality,
                        loitering_threshold_sec=settings.LOITERING_THRESHOLD_SECONDS,
                    )
                    if not located:
                        risk, beh_label = 0., "UNCONFIRMED"
                    if risk >= top_risk:
                        top_risk = risk
                        top_behavior = beh_label
                        top_tid = tid
                        top_bbox = (x1, y1, x2, y2)

                    detections.append({
                        "id": tid,
                        "turns": turns,
                        "wrist_seconds": round(touch, 2),
                        "tcn": prediction,
                        "bbox": (x1, y1, x2, y2),
                        "anchor": (int(anchor[0]), int(anchor[1])),
                        "kpts": kp,
                        "posture": posture_label,
                        "behavior": beh_label,
                        "risk": risk,
                        "dwell": snap.continuous_dwell_sec,
                        "inside": located and snap.inside_roi,
                    })

            self.temporal_memory.cleanup_inactive_tracks(active_ids, capture_mono_ts)
            self.people = [{k: d[k] for k in ("id", "posture", "behavior", "risk", "dwell", "turns", "wrist_seconds", "tcn")}
                           for d in sorted(detections, key=lambda d: -d["risk"])]
            if settings.CAMERA_PREVIEW_ONLY:
                self.preview_history.observe(self.people)
            self.motions = {k: v for k, v in self.motions.items() if capture_mono_ts - v.last <= .5}
            if self.preview:
                self.preview.memory.cleanup_inactive_tracks(active_ids, capture_mono_ts)
            health = self.camera_health.evaluate(
                frame, frame_id, capture_mono_ts, now_mono_ts, is_connected=True, max_person_area_ratio=max_area_ratio
            )
            self.camera_health_status = health.status
            self.current_risk_score = top_risk

            decision = self.fsm.step(
                ts_mono=capture_mono_ts,
                is_armed=mqtt_manager.is_armed,
                risk_score=top_risk,
                behavior_label=top_behavior,
                track_id=top_tid,
            )
            if decision.should_notify and not settings.CAMERA_PREVIEW_ONLY:
                self._dispatch_decision(frame, decision, top_tid, top_bbox)

            self.completed.append(time.perf_counter())
            self.current_fps = (len(self.completed) - 1) / max(.001, self.completed[-1] - self.completed[0])

            return self._render_hud(frame, detections, decision)

    def _dispatch_decision(
        self,
        frame: Optional[np.ndarray],
        decision,
        track_id: Optional[int],
        bbox: Optional[Tuple[int, int, int, int]],
        is_simulated_override: Optional[bool] = None,
    ):
        is_sim = bool(
            is_simulated_override
            if is_simulated_override is not None
            else (settings.IOT_SOURCE == "simulation")
        )

        snap_path = None
        if frame is not None:
            os.makedirs(settings.SNAPSHOT_DIR, exist_ok=True)
            ts_str = datetime.now().strftime("%Y%m%d_%H%M%S")
            prefix = "sim_" if is_sim else ""
            fname = f"{prefix}{decision.event_type.lower()}_{ts_str}.jpg"
            snap_path = os.path.join(settings.SNAPSHOT_DIR, fname)
            vis = frame.copy()
            if bbox is not None:
                cv2.rectangle(vis, (bbox[0], bbox[1]), (bbox[2], bbox[3]), (0, 0, 255), 3)
            cv2.putText(
                vis,
                f"[{decision.alert_level}] {decision.event_type} | Risk {decision.risk_score:.0f}/100",
                (20, 35),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.7,
                (0, 0, 255),
                2,
            )
            cv2.imwrite(snap_path, vis)

        desc = (
            f"[{decision.alert_level}] {decision.event_type} "
            f"(Risk Score: {decision.risk_score:.0f}/100, Mode: {self.effective_mode})"
        )
        if is_sim:
            desc = "[SIMULATION] " + desc

        try:
            db = SessionLocal()
            inc = Incident(
                timestamp=datetime.now(),
                event_type=decision.event_type,
                description=desc,
                snapshot_path=snap_path,
                person_id=track_id,
                dwell_time=None,
                event_uid=decision.event_uid,
                alert_level=decision.alert_level,
                peak_score=decision.risk_score,
                reason_code=decision.reason_code,
                is_simulated=is_sim,
            )
            db.add(inc)
            db.commit()
            db.close()
        except Exception as exc:
            logger.error(f"DB error saving behavior event: {exc}")

        # STRICT ISOLATION: Simulation events NEVER publish to real physical MQTT or real Telegram!
        if not is_sim:
            if decision.should_sound_siren:
                if settings.IOT_SOURCE == "mqtt_hardware":
                    mqtt_manager.publish_alarm("ON")
                else:
                    mqtt_manager.alarm_active = True
                    mqtt_manager._update_db_state()
            alert_msg = (
                f"🚨 <b>[{decision.alert_level}] CẢNH BÁO HÀNH VI CỬA NHÀ</b>\n"
                f"• <b>Sự kiện:</b> {decision.event_type}\n"
                f"• <b>Risk Score:</b> {decision.risk_score:.0f}/100\n"
                f"• <b>Engine:</b> {self.effective_mode}\n"
            )
            telegram_notifier.enqueue_alert(alert_msg, snap_path, priority=decision.alert_level)

    def _render_hud(self, frame: np.ndarray, detections: List[Dict], decision) -> np.ndarray:
        vis = frame.copy()
        if self.roi_polygon is not None:
            has_in = any(d["inside"] for d in detections)
            col = (0, 0, 220) if has_in else (0, 200, 0)
            cv2.polylines(vis, [self.roi_polygon], True, col, 2)
            mask = np.zeros_like(vis)
            cv2.fillPoly(mask, [self.roi_polygon], col)
            cv2.addWeighted(mask, 0.14, vis, 0.86, 0, vis)

        if self.lock_points:
            zone = (np.asarray(self.lock_points) * [vis.shape[1], vis.shape[0]]).astype(np.int32)
            cv2.polylines(vis, [zone], True, (0, 190, 255), 2)
        for d in detections:
            x1, y1, x2, y2 = d["bbox"]
            risk = d["risk"]
            col = (0, 0, 255) if risk >= 80 else ((0, 165, 255) if risk >= 45 else (0, 230, 100))
            cv2.rectangle(vis, (x1, y1), (x2, y2), col, 2)
            cv2.circle(vis, d["anchor"], 5, col, -1)

            kp = d["kpts"]
            for i1, i2 in _SKELETON_EDGES:
                if kp[i1, 2] >= 0.40 and kp[i2, 2] >= 0.40:
                    p1 = (int(kp[i1, 0]), int(kp[i1, 1]))
                    p2 = (int(kp[i2, 0]), int(kp[i2, 1]))
                    cv2.line(vis, p1, p2, (255, 220, 80), 2)

            lbl = f"ID#{d['id']} {d['posture']} | {d['behavior']} | Risk:{risk:.0f}"
            cv2.putText(vis, lbl, (x1, max(45, y1 - 8)), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 2)

        cv2.rectangle(vis, (0, 0), (vis.shape[1], 38), (22, 22, 28), -1)
        sim_tag = " [SIMULATION]" if settings.IOT_SOURCE == "simulation" else ""
        hud_txt = (
            f"MODE:{self.effective_mode}{sim_tag} | STATE:{decision.alert_level} | "
            f"CAM:{self.camera_health_status.replace('CAMERA_', '')} | FPS:{self.current_fps:.1f}"
        )
        cv2.putText(vis, hud_txt, (14, 25), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (120, 255, 180), 2)
        return vis


behavior_engine = BehaviorAnalysisEngine()
