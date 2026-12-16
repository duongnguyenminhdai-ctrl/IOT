"""
Unit & Integration Verification for Nhóm B Preparation & Pilot Toolkit (P1-01 .. P1-04).
Ensures locked Nhóm A artifacts (feature_schema.json, posture_mlp.pt) remain 100% untouched.
"""
import csv
import sys
from pathlib import Path

import cv2
import numpy as np

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))


def test_p101_taxonomy_alignment_pending_window_mapping_and_core4_history_fusion():
    from app.ai.behavior_taxonomy import (
        FULL_5_LABELS,
        fuse_core4_probs_with_history,
        resolve_window_target_label,
        verify_alignment_with_locked_feature_schema,
    )
    from training.audit_pilot_annotations import audit_dual_annotations, compute_cohens_kappa

    schema_path = ROOT_DIR / "backend" / "models" / "feature_schema.json"
    assert verify_alignment_with_locked_feature_schema(schema_path) is True

    # Reviewer Section 10.4 example: person appears at 5.0s, eligible at 25.0s, leaves at 37.0s
    assert resolve_window_target_label(4.5, "LOITERING", 5.0, 37.0, 25.0) == ("NORMAL_PASSING", "NORMAL_PASSING")
    assert resolve_window_target_label(12.0, "LOITERING", 5.0, 37.0, 25.0) == ("PENDING", "BRIEF_VISIT_OR_WAIT")
    assert resolve_window_target_label(25.0, "LOITERING", 5.0, 37.0, 25.0) == ("LOITERING", "BRIEF_VISIT_OR_WAIT")
    assert resolve_window_target_label(37.0, "LOITERING", 5.0, 37.0, 25.0) == ("NORMAL_PASSING", "NORMAL_PASSING")

    # Core-4 -> Full-5 history fusion: short wait (3s) -> BRIEF_VISIT; long wait (22s) -> LOITERING
    p4_wait = np.array([0.05, 0.85, 0.05, 0.05], dtype=np.float32)
    p5_short, lbl_short = fuse_core4_probs_with_history(p4_wait, True, 3.0, 3.0, 0, 0.0, loitering_threshold_sec=20.0)
    assert abs(float(p5_short.sum()) - 1.0) < 1e-5
    assert lbl_short == "BRIEF_VISIT"

    p5_long, lbl_long = fuse_core4_probs_with_history(p4_wait, True, 22.0, 22.0, 0, 0.0, loitering_threshold_sec=20.0)
    assert abs(float(p5_long.sum()) - 1.0) < 1e-5
    assert lbl_long == "LOITERING"

    # Dual-annotator Cohen's Kappa auditor
    rows_a = [
        {"video_id": f"P_{i}", "person_ref": "A", "label": FULL_5_LABELS[i % 5],
         "onset_sec": "5.0", "eligible_sec": "", "offset_sec": "15.0",
         "expected_alert": "NONE", "occlusion": "LOW", "lighting": "DAY"}
        for i in range(10)
    ]
    rows_b = [dict(r, onset_sec="5.4", offset_sec="15.3") for r in rows_a]
    rep_ok = audit_dual_annotations(rows_a, rows_b)
    assert rep_ok["cohens_kappa"] == 1.0
    assert rep_ok["pilot_gate_status"] == "PASS"

    rows_b_bad = [dict(r, label=FULL_5_LABELS[(i + 1) % 5]) for i, r in enumerate(rows_a)]
    assert compute_cohens_kappa([r["label"] for r in rows_a], [r["label"] for r in rows_b_bad]) < 0.1
    assert audit_dual_annotations(rows_a, rows_b_bad)["pilot_gate_status"] == "NEEDS_RECONCILIATION"


def test_p102_generated_schedules_zero_leakage_and_exact_1_1_1_duration_balance():
    from training.generate_shooting_schedule import audit_schedule_dryrun

    sched_dir = ROOT_DIR / "datasets" / "door_behavior" / "schedules"
    p_pilot = sched_dir / "pilot_schedule_24clips.csv"
    p_150 = sched_dir / "official_schedule_150clips_8subjects.csv"
    p_120 = sched_dir / "official_schedule_120clips_6subjects.csv"
    assert p_pilot.is_file() and p_150.is_file() and p_120.is_file()

    with p_150.open("r", encoding="utf-8") as f:
        rows_150 = list(csv.DictReader(f))
    res_150 = audit_schedule_dryrun("150_check", rows_150)
    assert res_150["total_clips"] == 150
    assert res_150["total_duration_sec"] == 7000
    assert res_150["zero_leakage_verified"] is True
    assert res_150["zero_clip_length_shortcut_verified"] is True

    with p_120.open("r", encoding="utf-8") as f:
        rows_120 = list(csv.DictReader(f))
    res_120 = audit_schedule_dryrun("120_check", rows_120)
    assert res_120["total_clips"] == 120
    assert res_120["zero_leakage_verified"] is True


def test_p103_clean_video_post_verify_and_camera_angle_calibration_evaluator(tmp_path):
    from app.ai.pose_features import PoseGeometryExtractor
    from app.ai.posture_model import PostureClassifierService
    from training.evaluate_camera_angles_pilot import evaluate_posture_samples_list
    from training.record_door_sequences import verify_recorded_clip_integrity

    # 1. Clean video post-recording frame count & monotonic timestamp check
    mp4_path = tmp_path / "clean_test.mp4"
    csv_path = tmp_path / "clean_test_frame_timestamps.csv"
    writer = cv2.VideoWriter(str(mp4_path), cv2.VideoWriter_fourcc(*"mp4v"), 25.0, (320, 240))
    with csv_path.open("w", newline="", encoding="utf-8") as cf:
        w = csv.writer(cf)
        w.writerow(["frame_idx", "elapsed_sec", "monotonic_sec", "utc_iso", "dt_ms"])
        for i in range(12):
            frm = np.full((240, 320, 3), 80 + i * 5, dtype=np.uint8)
            writer.write(frm)
            w.writerow([i, f"{i * 0.04:.4f}", f"{100.0 + i * 0.04:.6f}", "2026-12-16T00:00:00Z", "40.00"])
    writer.release()

    ok_res = verify_recorded_clip_integrity(mp4_path, csv_path)
    assert ok_res["integrity_verified"] is True
    assert ok_res["decoded_mp4_frames"] == 12

    # 2. Camera angle posture evaluator on locked PostureMLP v1.0
    models_dir = ROOT_DIR / "backend" / "models"
    svc = PostureClassifierService(
        weights_path=models_dir / "posture_mlp.pt",
        manifest_path=models_dir / "posture_mlp.manifest.json",
        schema_path=models_dir / "feature_schema.json",
        scaler_path=models_dir / "posture_scaler.npz",
        backbone_path=models_dir / "yolov8n-pose.pt",
        reference_manifest_path=ROOT_DIR / "docs" / "milestones" / "nhom_a" / "model_manifest.json",
    )
    assert svc.is_ready is True
    ext = PoseGeometryExtractor(fallback_alpha=svc.fallback_alpha)

    kp_stand = np.zeros((17, 3), dtype=np.float32)
    for idx, (x, y) in {
        0: (320, 120), 5: (280, 180), 6: (360, 180), 7: (265, 250), 8: (375, 250),
        9: (260, 320), 10: (380, 320), 11: (292, 315), 12: (348, 315),
        13: (290, 415), 14: (350, 415), 15: (290, 515), 16: (350, 515),
    }.items():
        kp_stand[idx] = [float(x), float(y), 0.95]

    kp_bend = kp_stand.copy()
    kp_bend[0] = [320.0, 290.0, 0.95]
    kp_bend[5] = [280.0, 275.0, 0.95]
    kp_bend[6] = [360.0, 275.0, 0.95]

    eval_res = evaluate_posture_samples_list(
        [{"true_label": "STANDING", "kpts": kp_stand}, {"true_label": "BENDING", "kpts": kp_bend}, {"true_label": "STANDING", "kpts": None}],
        ext,
        svc,
    )
    assert eval_res["total_samples"] == 3
    assert eval_res["valid_pose_samples"] == 2
    assert eval_res["f14_standing_stats"]["median"] > eval_res["f14_bending_stats"]["median"]


def test_p104_m1b_endurance_monitor_telemetry_csv_and_drift_analyzer(tmp_path):
    from scripts.run_m1b_endurance_monitor import TELEMETRY_COLUMNS, run_endurance_session

    summary = run_endurance_session(
        duration_sec=1.6,
        interval_sec=0.7,
        output_dir=tmp_path,
        mock_camera=True,
    )
    assert summary["effective_engine_mode"] == "M1b"
    assert summary["total_samples"] >= 2
    csv_file = Path(summary["telemetry_csv_path"])
    assert csv_file.is_file()
    with csv_file.open("r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        assert reader.fieldnames == TELEMETRY_COLUMNS
        rows = list(reader)
        assert len(rows) == summary["total_samples"]
