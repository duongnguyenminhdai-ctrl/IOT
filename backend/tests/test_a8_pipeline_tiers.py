import hashlib
import os
from pathlib import Path

import numpy as np
import pytest


def _snapshot_dir_hashes(folder: Path) -> dict:
    if not folder.exists():
        return {}
    out = {}
    for p in sorted(folder.rglob("*")):
        if p.is_file():
            out[str(p.relative_to(folder))] = hashlib.sha256(p.read_bytes()).hexdigest()
    return out


def test_connected_components_split_prevents_multi_session_and_multi_person_leakage():
    """
    Connected-components splitter must group videos sharing ANY subject_id OR session_id
    so P01 in S01, P01 in S02, and multi-person clip (P01;P02) NEVER land in different splits.
    """
    import sys
    root_dir = Path(__file__).resolve().parent.parent.parent
    if str(root_dir) not in sys.path:
        sys.path.insert(0, str(root_dir))

    from training.validate_and_split import assign_connected_component_splits

    rows = [
        {"video_id": "V01", "subject_id": "P01", "session_id": "S01", "scene_id": "SC_A", "label": "LOITERING"},
        {"video_id": "V02", "subject_id": "P01", "session_id": "S02", "scene_id": "SC_A", "label": "NORMAL_PASSING"},
        {"video_id": "V03", "subject_id": "P01;P02", "session_id": "S03", "scene_id": "SC_A", "label": "BRIEF_VISIT"},
        {"video_id": "V04", "subject_id": "P02", "session_id": "S04", "scene_id": "SC_A", "label": "PACING"},
        {"video_id": "V05", "subject_id": "P03", "session_id": "S05", "scene_id": "SC_A", "label": "LOITERING"},
        {"video_id": "V06", "subject_id": "P04", "session_id": "S06", "scene_id": "SC_A", "label": "BRIEF_VISIT"},
        {"video_id": "V07", "subject_id": "P05", "session_id": "S07", "scene_id": "SC_A", "label": "PACING"},
        {"video_id": "V08", "subject_id": "P06", "session_id": "S08", "scene_id": "SC_B", "label": "LOITERING"},
    ]

    split_map = assign_connected_component_splits(rows, locked_test_scene="SC_B", val_fraction=0.25, seed=42)

    # V01, V02, V03, V04 are transitively connected via P01 and P02 -> MUST share identical split!
    linked_splits = {split_map["V01"], split_map["V02"], split_map["V03"], split_map["V04"]}
    assert len(linked_splits) == 1

    # Verify zero subject, session, and video overlap across train / val / test
    by_split_subj = {"train": set(), "val": set(), "test": set()}
    by_split_sess = {"train": set(), "val": set(), "test": set()}
    for r in rows:
        sp = split_map[r["video_id"]]
        for subj in r["subject_id"].split(";"):
            by_split_subj[sp].add(subj.strip())
        by_split_sess[sp].add(r["session_id"])

    assert by_split_subj["train"].isdisjoint(by_split_subj["val"])
    assert by_split_subj["train"].isdisjoint(by_split_subj["test"])
    assert by_split_subj["val"].isdisjoint(by_split_subj["test"])
    assert by_split_sess["train"].isdisjoint(by_split_sess["val"])


def test_event_level_one_to_one_evaluator_metrics():
    """Multiple detections on one true event count as 1 TP; computes exact Event Recall, FA/H, and Delay."""
    import sys
    root_dir = Path(__file__).resolve().parent.parent.parent
    if str(root_dir) not in sys.path:
        sys.path.insert(0, str(root_dir))

    from training.evaluate_and_benchmark import evaluate_event_level_predictions

    gt_events = [
        {"video_id": "V1", "person_ref": "A", "event_type": "LOITERING", "eligible_sec": 20.0, "end_sec": 40.0},
        {"video_id": "V2", "person_ref": "A", "event_type": "PACING", "eligible_sec": 12.0, "end_sec": 25.0},
    ]
    pred_alerts = [
        # Two alerts during V1's single LOITERING event -> 1 TP (delay = 1.5s) + 1 duplicate (NOT 2 TPs, NOT FP!)
        {"video_id": "V1", "person_ref": "A", "event_type": "LOITERING", "alert_sec": 21.5},
        {"video_id": "V1", "person_ref": "A", "event_type": "LOITERING", "alert_sec": 28.0},
        # One false alarm on background video V_BG
        {"video_id": "V_BG", "person_ref": "B", "event_type": "LOITERING", "alert_sec": 110.0},
    ]

    metrics = evaluate_event_level_predictions(gt_events, pred_alerts, valid_monitoring_hours=2.0)
    assert metrics["tp_events"] == 1
    assert metrics["fn_events"] == 1
    assert abs(metrics["event_recall"] - 0.50) < 1e-6
    assert metrics["duplicate_alerts"] == 1
    assert metrics["false_alarms"] == 1
    assert abs(metrics["fa_per_hour"] - 0.50) < 1e-6
    assert abs(metrics["delay_p50_sec"] - 1.5) < 1e-6


def test_isolated_multi_video_smoke_pipeline_leaves_production_models_untouched(tmp_path):
    """
    Running multi-video smoke training for M2 (RF) and B1 (TCN) must:
    - Write all artifacts inside isolated smoke output dir with is_smoke_test=True
    - Be REJECTED by ModelArtifactGuard for live runtime
    - Leave backend/models/ 100% byte-for-byte unchanged!
    """
    import sys
    root_dir = Path(__file__).resolve().parent.parent.parent
    if str(root_dir) not in sys.path:
        sys.path.insert(0, str(root_dir))

    from app.ai.model_manifest import ModelArtifactGuard
    from training.train_behavior import run_isolated_smoke_test

    prod_models_dir = root_dir / "backend" / "models"
    before_hashes = _snapshot_dir_hashes(prod_models_dir)

    smoke_out = tmp_path / "smoke_run_01"
    report = run_isolated_smoke_test(output_dir=smoke_out)
    assert report["is_smoke_test"] is True
    assert (smoke_out / "behavior_tcn_core.pt").is_file()
    assert (smoke_out / "random_forest.joblib").is_file()

    # ModelArtifactGuard MUST reject loading smoke-test weights into live production
    guard = ModelArtifactGuard(prod_models_dir / "feature_schema.json")
    ok, reason = guard.verify_artifact(
        weights_path=smoke_out / "behavior_tcn_core.pt",
        manifest_path=smoke_out / "behavior_tcn_core.manifest.json",
        expected_model_name="CausalDilatedTCN",
        allowed_sources={"real_door_video"},
        expected_input_dim=19,
        expected_output_dim=4,
        expected_labels=[
            "NORMAL_PASSING",
            "BRIEF_VISIT_OR_WAIT",
            "PACING_SCANNING",
            "ACTIVE_DOOR_INTERACTION",
        ],
    )
    assert ok is False

    after_hashes = _snapshot_dir_hashes(prod_models_dir)
    assert before_hashes == after_hashes, "Smoke-test modified production backend/models/ directory!"


def test_tier3_real_human_image_pose_posture_mlp_integration():
    """
    Tier-3 Integration Test: Runs real YOLOv8n-Pose + ByteTrack + PoseGeometry + real POLAR PostureMLP
    + TemporalMemory + BehaviorAnalysisEngine (M1b) on real multi-person photograph (ultralytics bus.jpg).
    """
    from unittest.mock import patch
    import cv2
    import ultralytics
    from app.config import settings
    from app.services.behavior_engine import BehaviorAnalysisEngine

    bus_path = Path(ultralytics.__file__).parent / "assets" / "bus.jpg"
    assert bus_path.is_file()
    img = cv2.imread(str(bus_path))
    img_720p = cv2.resize(img, (1280, 720))

    eng = BehaviorAnalysisEngine()
    with patch.object(settings, "ENGINE_MODE", "M1b"), \
         patch.object(settings, "M1_USE_POSTURE_MLP", True):
        eff = eng.initialize_models()

    assert eff == "M1b"
    assert eng.model_a_active is True

    for step in range(4):
        vis = eng.process_packet(
            img_720p,
            frame_id=step + 1,
            capture_mono_ts=1.0 + step * 0.25,
            now_mono_ts=1.02 + step * 0.25,
            is_connected=True,
        )
    assert vis.shape == (720, 1280, 3)
    metrics = eng.get_metrics()
    assert metrics["active_tracks"] >= 1
    assert metrics["camera_health"] == "CAMERA_NORMAL"

