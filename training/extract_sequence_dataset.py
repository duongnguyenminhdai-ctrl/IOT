"""
Task A8: Trích xuất chuỗi đặc trưng thời gian 4Hz / 8Hz theo đúng trình tự thời gian từ video cửa thật
sử dụng YOLOv8n-Pose + ByteTrack + Model A (PostureMLP đã khóa) + TemporalMemoryManager.
"""
import csv
import json
import sys
from pathlib import Path
from typing import Dict, List

import cv2
import numpy as np
import torch
from ultralytics import YOLO

ROOT_DIR = Path(__file__).resolve().parent.parent
BACKEND_DIR = ROOT_DIR / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.ai.pose_features import PoseGeometryExtractor
from app.ai.posture_model import PostureClassifierService
from app.ai.temporal_memory import TemporalMemoryManager
from app.config import settings


def extract_sequences_from_video(
    video_path: Path,
    frame_timestamps_csv: Path,
    roi_points_pct: List[List[float]],
    sampling_hz: int = 4,
) -> List[Dict]:
    """Runs chronological pose + tracking + Model A + TemporalMemory on a recorded video clip."""
    models_dir = BACKEND_DIR / "models"
    device = "cuda:0" if torch.cuda.is_available() else "cpu"
    pose_model = YOLO(str(models_dir / "yolov8n-pose.pt"))
    posture_svc = PostureClassifierService(
        weights_path=models_dir / "posture_mlp.pt",
        manifest_path=models_dir / "posture_mlp.manifest.json",
        schema_path=models_dir / "feature_schema.json",
        scaler_path=models_dir / "posture_scaler.npz",
        device=device,
    )
    geom_ext = PoseGeometryExtractor(
        conf_threshold=settings.YOLO_CONF_THRESHOLD,
        fallback_alpha=posture_svc.fallback_alpha if posture_svc.is_ready else 1.45,
    )
    mem = TemporalMemoryManager(sampling_hz=sampling_hz)

    pts_map: Dict[int, float] = {}
    if frame_timestamps_csv.is_file():
        with frame_timestamps_csv.open("r", encoding="utf-8") as cf:
            for row in csv.DictReader(cf):
                pts_map[int(row["frame_idx"])] = float(row["elapsed_sec"])

    cap = cv2.VideoCapture(str(video_path))
    fps = cap.get(cv2.CAP_PROP_FPS) or 20.0
    snapshots_out = []
    f_idx = 0

    while True:
        ret, frame = cap.read()
        if not ret or frame is None:
            break
        h, w = frame.shape[:2]
        roi_poly = np.array([[int(p[0] * w), int(p[1] * h)] for p in roi_points_pct], dtype=np.int32)
        ts_sec = pts_map.get(f_idx, f_idx / fps)

        results = pose_model.track(
            source=frame, classes=[0], persist=True, tracker="bytetrack.yaml", verbose=False, device=device
        )
        if results and results[0].boxes is not None and results[0].keypoints is not None:
            boxes = results[0].boxes
            kpts_b = results[0].keypoints.data.cpu().numpy()
            for i, box in enumerate(boxes):
                if box.id is None:
                    continue
                tid = int(box.id[0].item())
                x1, y1, x2, y2 = map(float, box.xyxy[0].cpu().numpy())
                conf = float(box.conf[0].item())
                kp = kpts_b[i] if i < len(kpts_b) else np.zeros((17, 3), dtype=np.float32)
                geom = geom_ext.extract(kp)
                probs7, _ = posture_svc.predict_probs_7(geom.values, geom.masks)
                snap = mem.update_track(
                    tid, ts_sec, ((x1 + x2) * 0.5, y2), [x1, y1, x2, y2], conf, kp, geom, probs7, roi_poly
                )
                if not snap.is_warming_up:
                    snapshots_out.append({
                        "frame_idx": f_idx,
                        "ts_sec": round(ts_sec, 3),
                        "track_id": tid,
                        "window_22": snap.window_22.copy(),
                        "step_mask": snap.step_mask.copy(),
                    })
        f_idx += 1

    cap.release()
    return snapshots_out
