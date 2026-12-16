"""
P1-03 (Section 9.2): Camera Angle & Height Calibration Evaluator (C1 vs C2 vs C3).
Evaluates stratified development posture samples across candidate camera mounts (e.g., C1 1.60m/10deg,
C2 1.80m/20deg, C3 2.00m/30deg) using locked YOLOv8n-Pose + POLAR PostureMLP v1.0, reporting:
  1. Pose coverage & valid shoulder+hip rate
  2. Median and IQR (p25, p75) of F14 (torso_width_length_ratio) on STANDING vs BENDING
  3. {BENDING, SQUATTING} recall
  4. {STANDING, WALKING} false assignment rate into {BENDING, SQUATTING}
  5. Conditional Macro-F1 across present classes

Expected directory structure for each config (60-80 independent stratified frames per config):
  datasets/door_behavior/camera_calibration/
    C1_160cm_10deg/
      STANDING/*.jpg
      WALKING/*.jpg
      BENDING/*.jpg
      SQUATTING/*.jpg
      SITTING/*.jpg
    C2_180cm_20deg/...
    C3_200cm_30deg/...
"""
import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path
from typing import Dict, List

import cv2
import numpy as np
import torch
from sklearn.metrics import f1_score
from ultralytics import YOLO

ROOT_DIR = Path(__file__).resolve().parent.parent
BACKEND_DIR = ROOT_DIR / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.ai.pose_features import PoseGeometryExtractor
from app.ai.posture_model import LABELS_7CLASS, PostureClassifierService


def evaluate_posture_samples_list(
    samples: List[Dict],
    geom_extractor: PoseGeometryExtractor,
    posture_service: PostureClassifierService,
) -> Dict:
    """
    Pure evaluation core (usable on real extracted keypoints AND deterministic unit tests):
    Each item in `samples`: {"true_label": str in LABELS_7CLASS, "kpts": Optional[np.ndarray (17,3)]}.
    """
    if not samples:
        raise ValueError("Empty samples list for camera angle evaluation")

    label_to_idx = {c: i for i, c in enumerate(LABELS_7CLASS)}
    total = len(samples)
    valid_pose_count = 0
    valid_sh_hip_count = 0
    f14_by_true = defaultdict(list)

    y_true_valid = []
    y_pred_valid = []

    for item in samples:
        true_lbl = item["true_label"].strip().upper()
        if true_lbl not in label_to_idx:
            raise ValueError(f"Unsupported posture label '{true_lbl}'")
        kp = item.get("kpts")
        if kp is None:
            continue

        geom = geom_extractor.extract(kp)
        if geom.masks[13] > 0.5:
            valid_sh_hip_count += 1
            f14_by_true[true_lbl].append(float(geom.values[13]))

        if geom.scale_mode == "POSE_INVALID" or float(geom.masks.sum()) < 4.0:
            continue

        probs7, pred_lbl = posture_service.predict_probs_7(geom.values, geom.masks, scale_mode=geom.scale_mode)
        if pred_lbl in label_to_idx and float(probs7.sum()) > 0.5:
            valid_pose_count += 1
            y_true_valid.append(label_to_idx[true_lbl])
            y_pred_valid.append(label_to_idx[pred_lbl])

    def _quantiles(vals: List[float]):
        if not vals:
            return {"count": 0, "p25": None, "median": None, "p75": None}
        arr = np.array(vals, dtype=np.float64)
        return {
            "count": len(vals),
            "p25": round(float(np.percentile(arr, 25)), 4),
            "median": round(float(np.percentile(arr, 50)), 4),
            "p75": round(float(np.percentile(arr, 75)), 4),
        }

    yt = np.array(y_true_valid, dtype=np.int64)
    yp = np.array(y_pred_valid, dtype=np.int64)

    low_mask = np.isin(yt, [2, 3])
    low_recall = float(np.mean(np.isin(yp[low_mask], [2, 3]))) if np.any(low_mask) else 0.0

    upright_mask = np.isin(yt, [0, 1])
    upright_false_low = float(np.mean(np.isin(yp[upright_mask], [2, 3]))) if np.any(upright_mask) else 0.0

    present_classes = sorted(set(y_true_valid))
    cond_macro_f1 = (
        float(f1_score(yt, yp, labels=present_classes, average="macro", zero_division=0))
        if present_classes
        else 0.0
    )

    return {
        "total_samples": total,
        "valid_pose_samples": valid_pose_count,
        "pose_coverage_pct": round(100.0 * valid_pose_count / total, 2),
        "valid_shoulder_and_hip_pct": round(100.0 * valid_sh_hip_count / total, 2),
        "f14_standing_stats": _quantiles(f14_by_true["STANDING"]),
        "f14_bending_stats": _quantiles(f14_by_true["BENDING"]),
        "low_posture_group_recall_pct": round(100.0 * low_recall, 2),
        "upright_to_low_false_rate_pct": round(100.0 * upright_false_low, 2),
        "conditional_macro_f1": round(cond_macro_f1, 4),
    }


def main():
    parser = argparse.ArgumentParser(description="Đánh giá chọn góc camera C1/C2/C3 trên tập mẫu phân tầng")
    parser.add_argument(
        "--calib-root",
        default=str(ROOT_DIR / "datasets" / "door_behavior" / "camera_calibration"),
        help="Thư mục chứa các cấu hình C1/C2/C3",
    )
    parser.add_argument(
        "--output",
        default=str(ROOT_DIR / "datasets" / "door_behavior" / "camera_angle_report.json"),
    )
    args = parser.parse_args()

    calib_root = Path(args.calib_root)
    if not calib_root.is_dir():
        raise FileNotFoundError(f"Chưa có thư mục ảnh hiệu chỉnh góc máy tại {calib_root}")

    models_dir = BACKEND_DIR / "models"
    device = "cuda:0" if torch.cuda.is_available() else "cpu"
    pose_model = YOLO(str(models_dir / "yolov8n-pose.pt"))
    svc = PostureClassifierService(
        weights_path=models_dir / "posture_mlp.pt",
        manifest_path=models_dir / "posture_mlp.manifest.json",
        schema_path=models_dir / "feature_schema.json",
        scaler_path=models_dir / "posture_scaler.npz",
        backbone_path=models_dir / "yolov8n-pose.pt",
        reference_manifest_path=ROOT_DIR / "docs" / "milestones" / "nhom_a" / "model_manifest.json",
        device=device,
    )
    if not svc.is_ready:
        raise RuntimeError(f"PostureMLP not ready: {svc.load_error}")
    ext = PoseGeometryExtractor(fallback_alpha=svc.fallback_alpha)

    report = {"configs": {}}
    best_cfg = None
    best_utility = -1e9

    for cfg_dir in sorted(p for p in calib_root.iterdir() if p.is_dir()):
        samples = []
        for cls_dir in sorted(p for p in cfg_dir.iterdir() if p.is_dir()):
            lbl = cls_dir.name.strip().upper()
            if lbl not in LABELS_7CLASS:
                continue
            for img_p in sorted(cls_dir.glob("*")):
                if img_p.suffix.lower() not in (".jpg", ".jpeg", ".png"):
                    continue
                img = cv2.imread(str(img_p))
                if img is None:
                    continue
                res = pose_model.predict(source=img, classes=[0], conf=0.35, device=device, verbose=False)
                kp = None
                if res and res[0].keypoints is not None and len(res[0].keypoints.data) > 0:
                    kp = res[0].keypoints.data[0].cpu().numpy().astype(np.float32)
                samples.append({"true_label": lbl, "kpts": kp})

        if samples:
            metrics = evaluate_posture_samples_list(samples, ext, svc)
            report["configs"][cfg_dir.name] = metrics
            # Selection criterion: high coverage + high low-posture recall - penalty for upright false-low shift
            utility = (
                0.35 * metrics["pose_coverage_pct"]
                + 0.45 * metrics["low_posture_group_recall_pct"]
                - 1.20 * metrics["upright_to_low_false_rate_pct"]
            )
            if utility > best_utility:
                best_utility = utility
                best_cfg = cfg_dir.name

    report["recommended_camera_config"] = best_cfg
    out_p = Path(args.output)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(report, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
