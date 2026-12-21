import json
import logging
import os
import threading
import time
from datetime import datetime
from typing import Dict, List, Optional, Tuple

import cv2
import numpy as np
import torch
from ultralytics import YOLO

from app.config import settings
from app.mqtt_client import mqtt_manager

logger = logging.getLogger("loitering_engine")


class TrackedPerson:
    def __init__(self, track_id: int, entry_time: float):
        self.track_id = track_id
        self.first_seen_roi: float = entry_time
        self.last_seen_roi: float = entry_time
        self.is_inside_roi: bool = True
        self.alert_triggered: bool = False
        self.consecutive_outside_frames: int = 0


class LoiteringEngine:
    def __init__(self, roi_config_path: Optional[str] = None, device_override: Optional[str] = None):
        self.roi_config_path = roi_config_path or settings.ROI_CONFIG_PATH
        self.device, self.device_name = self._resolve_device(device_override or settings.YOLO_DEVICE)

        logger.info(
            f"Initializing YOLOv8 model from {settings.YOLO_MODEL_PATH} on {self.device} ({self.device_name})..."
        )
        self.model: Optional[YOLO] = None
        self.is_model_ready: bool = False
        self.load_error: Optional[str] = None
        try:
            if not os.path.isfile(settings.YOLO_MODEL_PATH):
                raise FileNotFoundError(f"Missing M0 detector weights: {settings.YOLO_MODEL_PATH}")
            self.model = YOLO(settings.YOLO_MODEL_PATH)
            self.is_model_ready = True
        except Exception as exc:
            self.is_model_ready = False
            self.load_error = str(exc)
            logger.error(f"Failed to load M0 YOLOv8 detector: {exc}")

        # Tracking dictionary: track_id -> TrackedPerson
        self.tracked_persons: Dict[int, TrackedPerson] = {}
        self._last_processed_frame_id: int = -1
        self._last_camera_session_id: int = -1

        # Region of Interest (ROI) polygon state
        self.roi_polygon: Optional[np.ndarray] = None
        self.frame_width = settings.FRAME_WIDTH
        self.frame_height = settings.FRAME_HEIGHT
        self.current_roi_percent: List[Tuple[float, float]] = self._load_initial_roi_percent()
        self.update_roi_from_percent(self.current_roi_percent)

        # Cooldown & threshold management
        self.last_alarm_time: float = 0.0
        self.alarm_cooldown: float = settings.ALARM_COOLDOWN_SECONDS
        self.loitering_threshold: float = settings.LOITERING_THRESHOLD_SECONDS
        self.conf_threshold: float = settings.YOLO_CONF_THRESHOLD

        # Performance telemetry
        self.current_fps: float = 0.0
        self.last_inference_ms: float = 0.0
        self._last_frame_ts: Optional[float] = None

        # Concurrency & background inference loop state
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
                with open(self.roi_config_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                pts = data.get("points", [])
                if len(pts) >= 3:
                    loaded = [(float(p[0]), float(p[1])) for p in pts]
                    logger.info(f"Loaded persisted ROI from {self.roi_config_path}: {loaded}")
                    return loaded
            except Exception as e:
                logger.warning(f"Failed to read persisted ROI file {self.roi_config_path}: {e}")
        return [(float(p[0]), float(p[1])) for p in settings.DEFAULT_ROI_PERCENT]

    def save_roi_percent(self, points_pct: List[Tuple[float, float]], persist: bool = True):
        """Updates ROI polygon from normalized points and persists to JSON disk config."""
        normalized = [(round(float(pt[0]), 4), round(float(pt[1]), 4)) for pt in points_pct]
        self.current_roi_percent = normalized
        self.update_roi_from_percent(normalized)

        if persist and self.roi_config_path:
            os.makedirs(os.path.dirname(os.path.abspath(self.roi_config_path)), exist_ok=True)
            payload = {
                "points": [[p[0], p[1]] for p in normalized],
                "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            }
            with open(self.roi_config_path, "w", encoding="utf-8") as f:
                json.dump(payload, f, indent=2)
            logger.info(f"Persisted calibrated ROI to {self.roi_config_path}")

    def update_roi_from_percent(self, points_pct: List[Tuple[float, float]]):
        """Converts normalized (0.0 to 1.0) points into integer pixel polygon."""
        self.current_roi_percent = [(float(pt[0]), float(pt[1])) for pt in points_pct]
        pixel_points = [
            [int(pt[0] * self.frame_width), int(pt[1] * self.frame_height)]
            for pt in self.current_roi_percent
        ]
        self.roi_polygon = np.array(pixel_points, dtype=np.int32)
        logger.info(f"ROI Polygon updated ({self.frame_width}x{self.frame_height}): {pixel_points}")

    def update_roi_pixels(self, points: List[List[int]]):
        """Directly sets ROI polygon using pixel coordinates."""
        self.roi_polygon = np.array(points, dtype=np.int32)
        if self.frame_width > 0 and self.frame_height > 0:
            self.current_roi_percent = [
                (round(pt[0] / self.frame_width, 4), round(pt[1] / self.frame_height, 4))
                for pt in points
            ]

    def is_point_in_roi(self, x: float, y: float) -> bool:
        """Uses cv2.pointPolygonTest to evaluate if a point is inside ROI."""
        if self.roi_polygon is None:
            return False
        res = cv2.pointPolygonTest(self.roi_polygon, (float(x), float(y)), False)
        return res >= 0

    def get_metrics(self) -> Dict:
        return {
            "fps": round(self.current_fps, 2),
            "inference_ms": round(self.last_inference_ms, 2),
            "device": self.device,
            "device_name": self.device_name,
            "active_tracks": len(self.tracked_persons),
            "loitering_threshold_s": self.loitering_threshold,
            "roi_points": [list(p) for p in self.current_roi_percent],
            "background_worker_active": self._bg_running,
        }

    def start_background_loop(self, camera_mgr):
        """Runs continuous background vision inference independent of open browser tabs."""
        if self._bg_running:
            return
        self._bg_running = True
        self._bg_thread = threading.Thread(
            target=self._background_worker,
            args=(camera_mgr,),
            daemon=True,
        )
        self._bg_thread.start()
        logger.info("Background Edge AI Vision worker started.")

    def stop_background_loop(self):
        self._bg_running = False
        if self._bg_thread and self._bg_thread.is_alive():
            self._bg_thread.join(timeout=1.5)
        logger.info("Background Edge AI Vision worker stopped.")

    def _background_worker(self, camera_mgr):
        while self._bg_running:
            if hasattr(camera_mgr, "get_frame_packet"):
                pkt = camera_mgr.get_frame_packet()
                if pkt.camera_session_id != self._last_camera_session_id:
                    self._last_camera_session_id = pkt.camera_session_id
                    self._last_processed_frame_id = -1
                    with self._infer_lock:
                        self.tracked_persons.clear()
                        if self.model is not None and getattr(self.model, "predictor", None) is not None:
                            self.model.predictor = None

                # Explicit freshness gate: do NOT accumulate dwell or run YOLO on offline banner or duplicate frame_id
                if not pkt.is_hardware_connected or not self.is_model_ready:
                    with self._infer_lock:
                        self.tracked_persons.clear()
                    with self._frame_lock:
                        self._latest_annotated_frame = pkt.frame
                    time.sleep(0.03)
                    continue

                if pkt.frame_id == self._last_processed_frame_id:
                    time.sleep(0.008)
                    continue

                self._last_processed_frame_id = pkt.frame_id
                frame = pkt.frame
            else:
                frame = camera_mgr.get_frame()
                if frame is None:
                    time.sleep(0.03)
                    continue

            annotated, _ = self.process_frame(frame)
            with self._frame_lock:
                self._latest_annotated_frame = annotated
            time.sleep(0.01)

    def get_latest_annotated_frame(self) -> Optional[np.ndarray]:
        with self._frame_lock:
            if self._latest_annotated_frame is not None:
                return self._latest_annotated_frame.copy()
        return None

    def process_frame(self, frame: np.ndarray) -> Tuple[np.ndarray, List[dict]]:
        """
        Runs YOLOv8 tracking with ByteTrack, calculates dwell time inside ROI polygon,
        annotates the frame, and triggers alerts if loitering exceeds threshold while ARMED.
        """
        if frame is None or not self.is_model_ready or self.model is None:
            return frame, []

        with self._infer_lock:
            t_frame_start = time.perf_counter()

            h, w, _ = frame.shape
            if (w != self.frame_width or h != self.frame_height) and self.roi_polygon is not None:
                self.frame_width, self.frame_height = w, h
                self.update_roi_from_percent(self.current_roi_percent)

            now = time.time()
            detections = []
            roi_has_person = False

            # Run ByteTrack on YOLOv8nano (class 0 = Person only)
            t_infer0 = time.perf_counter()
            results = self.model.track(
                source=frame,
                classes=[0],
                persist=True,
                tracker="bytetrack.yaml",
                verbose=False,
                conf=self.conf_threshold,
                device=self.device,
            )
            self.last_inference_ms = (time.perf_counter() - t_infer0) * 1000.0

            current_active_ids = set()

            if results and len(results) > 0 and results[0].boxes is not None:
                boxes = results[0].boxes
                for box in boxes:
                    if box.id is None:
                        continue

                    track_id = int(box.id[0].item())
                    current_active_ids.add(track_id)

                    xyxy = box.xyxy[0].cpu().numpy()
                    x1, y1, x2, y2 = map(int, xyxy)
                    conf = float(box.conf[0].item())

                    # Person anchor point: bottom-center (foot-level standing position)
                    anchor_x = (x1 + x2) / 2.0
                    anchor_y = float(y2)

                    inside = self.is_point_in_roi(anchor_x, anchor_y)

                    if inside:
                        roi_has_person = True
                        if track_id not in self.tracked_persons:
                            self.tracked_persons[track_id] = TrackedPerson(track_id, now)
                        else:
                            person = self.tracked_persons[track_id]
                            if not person.is_inside_roi:
                                person.first_seen_roi = now
                                person.alert_triggered = False
                            person.last_seen_roi = now
                            person.is_inside_roi = True
                            person.consecutive_outside_frames = 0
                    else:
                        if track_id in self.tracked_persons:
                            person = self.tracked_persons[track_id]
                            person.consecutive_outside_frames += 1
                            if person.consecutive_outside_frames > 30:  # ~1 second outside hysteresis
                                person.is_inside_roi = False

                    dwell_time = 0.0
                    if track_id in self.tracked_persons and self.tracked_persons[track_id].is_inside_roi:
                        dwell_time = now - self.tracked_persons[track_id].first_seen_roi

                    is_loitering = dwell_time >= self.loitering_threshold

                    # Trigger alarm ONLY when system is ARMED
                    if is_loitering and inside and mqtt_manager.is_armed:
                        person = self.tracked_persons[track_id]
                        if not person.alert_triggered and (now - self.last_alarm_time > self.alarm_cooldown):
                            person.alert_triggered = True
                            self.last_alarm_time = now
                            self._trigger_loitering_alert(frame, track_id, dwell_time, (x1, y1, x2, y2))

                    detections.append({
                        "id": track_id,
                        "bbox": [x1, y1, x2, y2],
                        "anchor": [int(anchor_x), int(anchor_y)],
                        "conf": conf,
                        "inside_roi": inside,
                        "dwell_time": round(dwell_time, 1),
                        "is_loitering": is_loitering,
                    })

            # Cleanup lost tracks
            all_ids = list(self.tracked_persons.keys())
            for tid in all_ids:
                if tid not in current_active_ids:
                    if now - self.tracked_persons[tid].last_seen_roi > 5.0:
                        del self.tracked_persons[tid]

            # Update FPS metrics
            frame_elapsed = max(1e-4, time.perf_counter() - t_frame_start)
            inst_fps = 1.0 / frame_elapsed
            if self.current_fps <= 0.0:
                self.current_fps = inst_fps
            else:
                self.current_fps = 0.85 * self.current_fps + 0.15 * inst_fps

            annotated_frame = self._render_overlays(frame, detections, roi_has_person)
            return annotated_frame, detections

    def _trigger_loitering_alert(
        self,
        frame: np.ndarray,
        track_id: int,
        dwell_time: float,
        bbox: Tuple[int, int, int, int],
    ):
        """Saves snapshot and dispatches alarm through MQTT & Telegram."""
        os.makedirs(settings.SNAPSHOT_DIR, exist_ok=True)
        timestamp_str = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"loiter_id{track_id}_{timestamp_str}.jpg"
        snapshot_filepath = os.path.join(settings.SNAPSHOT_DIR, filename)

        snap = frame.copy()
        x1, y1, x2, y2 = bbox
        cv2.rectangle(snap, (x1, y1), (x2, y2), (0, 0, 255), 3)
        cv2.putText(
            snap,
            f"ALERT: ID {track_id} Loitering {dwell_time:.1f}s",
            (x1, max(y1 - 10, 25)),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.7,
            (0, 0, 255),
            2,
        )
        cv2.putText(
            snap,
            datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            (20, snap.shape[0] - 20),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.6,
            (255, 255, 255),
            1,
        )
        cv2.imwrite(snapshot_filepath, snap)

        description = f"Phát hiện đối tượng (ID: {track_id}) lảng vảng trước cửa trên {dwell_time:.1f} giây."
        logger.warning(f"LOITERING DETECTED! Track ID: {track_id}, Dwell: {dwell_time:.1f}s")
        mqtt_manager.trigger_alarm(
            event_type="LOITERING",
            description=description,
            snapshot_path=snapshot_filepath,
            person_id=track_id,
            dwell_time=dwell_time,
        )

    def _render_overlays(self, frame: np.ndarray, detections: List[dict], roi_has_person: bool) -> np.ndarray:
        """Renders visual ROI boundaries, HUD statistics, FPS, and bounding boxes."""
        overlay = frame.copy()

        # 1. Draw ROI Polygon with alpha transparency
        if self.roi_polygon is not None:
            roi_color = (0, 0, 220) if roi_has_person else (0, 200, 0)
            cv2.polylines(overlay, [self.roi_polygon], isClosed=True, color=roi_color, thickness=2)

            mask = np.zeros_like(frame, dtype=np.uint8)
            cv2.fillPoly(mask, [self.roi_polygon], roi_color)
            cv2.addWeighted(mask, 0.15, overlay, 0.85, 0, overlay)

            cv2.putText(
                overlay,
                "DOOR ZONE (ROI)",
                (self.roi_polygon[0][0] + 10, self.roi_polygon[0][1] + 25),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.6,
                roi_color,
                2,
            )

        # 2. Draw Bounding Boxes and Tracking Badges
        for det in detections:
            x1, y1, x2, y2 = det["bbox"]
            track_id = det["id"]
            dwell = det["dwell_time"]
            is_loiter = det["is_loitering"]
            inside = det["inside_roi"]

            if is_loiter:
                box_color = (0, 0, 255)      # Red for Loitering Alarm
            elif inside:
                box_color = (0, 165, 255)    # Orange for inside ROI
            else:
                box_color = (0, 255, 0)      # Green for outside ROI

            cv2.rectangle(overlay, (x1, y1), (x2, y2), box_color, 2)

            ax, ay = det["anchor"]
            cv2.circle(overlay, (ax, ay), 5, box_color, -1)

            if inside:
                label = f"ID #{track_id} | {dwell:.1f}s / {self.loitering_threshold:.0f}s"
            else:
                label = f"ID #{track_id}"

            (text_w, text_h), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.55, 1)
            cv2.rectangle(overlay, (x1, y1 - text_h - 10), (x1 + text_w + 10, y1), box_color, -1)
            cv2.putText(
                overlay,
                label,
                (x1 + 5, y1 - 5),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.55,
                (255, 255, 255),
                1,
                cv2.LINE_AA,
            )

            if is_loiter:
                warn_label = "! LOITERING ALERT !" if mqtt_manager.is_armed else "LOITERING (DISARMED)"
                cv2.putText(
                    overlay,
                    warn_label,
                    (x1, min(y2 + 25, overlay.shape[0] - 10)),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.65,
                    (0, 0, 255) if mqtt_manager.is_armed else (0, 200, 255),
                    2,
                )

        # 3. Top Status Banner (HUD)
        banner_h = 36
        cv2.rectangle(overlay, (0, 0), (overlay.shape[1], banner_h), (25, 25, 25), -1)
        status_mode = "ARMED" if mqtt_manager.is_armed else "DISARMED"
        mode_color = (0, 255, 0) if mqtt_manager.is_armed else (180, 180, 180)

        cv2.putText(overlay, f"SYSTEM: {status_mode}", (15, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.58, mode_color, 2)

        alarm_str = "ALARM: ACTIVE" if mqtt_manager.alarm_active else "ALARM: QUIET"
        alarm_col = (0, 0, 255) if mqtt_manager.alarm_active else (180, 180, 180)
        cv2.putText(overlay, alarm_str, (215, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.58, alarm_col, 2)

        if settings.IOT_SOURCE == "disabled":
            cv2.putText(overlay, "MODE: M0 (CAM-ONLY)", (405, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.58, (255, 220, 100), 2)
        else:
            door_col = (0, 0, 255) if mqtt_manager.door_status == "OPEN" else (0, 255, 0)
            cv2.putText(overlay, f"DOOR: {mqtt_manager.door_status}", (405, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.58, door_col, 2)

            pir_col = (0, 165, 255) if mqtt_manager.pir_status == "MOTION" else (180, 180, 180)
            cv2.putText(overlay, f"PIR: {mqtt_manager.pir_status}", (575, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.58, pir_col, 2)

        dev_short = "GPU" if self.device.startswith("cuda") else "CPU"
        fps_str = f"FPS: {self.current_fps:.1f} ({dev_short})"
        cv2.putText(
            overlay,
            fps_str,
            (max(740, overlay.shape[1] - 300), 24),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.55,
            (255, 220, 100),
            2,
        )

        time_str = datetime.now().strftime("%H:%M:%S")
        cv2.putText(overlay, time_str, (overlay.shape[1] - 105, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.58, (255, 255, 255), 1)

        return overlay


loitering_engine = LoiteringEngine()
