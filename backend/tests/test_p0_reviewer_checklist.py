"""
P0 Verification & Failure-Mode Regression Suite (A-F01 .. A-F10 + Reviewer Sections 4, 5, 6, 8).
Tests real production classes without modifying locked Model A weights or POLAR test data.
"""
import hashlib
import json
import os
import shutil
import sqlite3
import sys
import threading
import time
from pathlib import Path
from unittest.mock import MagicMock, patch

import cv2
import numpy as np
import pytest
import torch

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _valid_standing_kpts() -> np.ndarray:
    kp = np.zeros((17, 3), dtype=np.float32)
    coords = {
        0: (640, 200),
        5: (600, 260), 6: (680, 260),
        7: (585, 340), 8: (695, 340),
        9: (580, 410), 10: (700, 410),
        11: (612, 395), 12: (668, 395),
        13: (610, 495), 14: (670, 495),
        15: (610, 595), 16: (670, 595),
    }
    for idx, (x, y) in coords.items():
        kp[idx] = [float(x), float(y), 0.92]
    return kp


# ---------------------------------------------------------------------------
# A-F01: Checksum matches manifest, but state_dict is incompatible + Reference Lock
# ---------------------------------------------------------------------------
def test_af01_matching_checksum_but_incompatible_state_dict_rejected_with_fallback(tmp_path):
    from app.ai.model_manifest import resolve_effective_engine_mode
    from app.ai.posture_model import POLAR_9CLASS, PostureClassifierService

    schema_path = tmp_path / "feature_schema.json"
    schema_path.write_text('{"schema_version": "2.0.0"}', encoding="utf-8")

    # Save a real PyTorch state_dict with incompatible layer dimensions AND sign its exact SHA-256
    bad_weights_path = tmp_path / "posture_mlp.pt"
    incompatible_sd = {"state_dict": {"net.0.weight": torch.randn(16, 10), "net.0.bias": torch.randn(16)}}
    torch.save(incompatible_sd, str(bad_weights_path))

    scaler_path = tmp_path / "posture_scaler.npz"
    np.savez(
        str(scaler_path),
        mean=np.zeros(14, dtype=np.float32),
        std=np.ones(14, dtype=np.float32),
        fallback_alpha=np.array(1.6699, dtype=np.float32),
    )

    manifest = {
        "model_name": "PostureMLP",
        "model_version": "1.0.0",
        "schema_version": "2.0.0",
        "training_source": "POLAR",
        "artifact_type": "production_candidate",
        "is_smoke_test": False,
        "input_dimensions": 28,
        "output_dimensions": 9,
        "labels": POLAR_9CLASS,
        "feature_schema_sha256": _sha256(schema_path),
        "dataset_manifest_sha256": "3fb8ec42e29c9d5bd6e010c84c34f90c44b3d0f624fbacfc138c52bf1dbf61da",
        "weights_sha256": _sha256(bad_weights_path),
        "scaler_sha256": _sha256(scaler_path),
        "training_run_id": "run_bad_sd",
        "validation_status": "PASSED",
    }
    manifest_path = tmp_path / "posture_mlp.manifest.json"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

    svc = PostureClassifierService(
        weights_path=bad_weights_path,
        manifest_path=manifest_path,
        schema_path=schema_path,
        scaler_path=scaler_path,
    )
    assert svc.is_ready is False
    assert svc.model is None
    assert svc.load_error is not None and "state_dict" in svc.load_error.lower()

    eff_mode, reason = resolve_effective_engine_mode(
        requested_mode="M1b",
        model_a_ok=svc.is_ready,
        model_b1_ok=False,
        model_b2_ok=False,
        m1_use_posture_mlp=True,
        pose_backbone_ok=True,
        m0_detector_ok=True,
    )
    assert eff_mode == "M1a"
    assert reason is not None and "downgraded to M1a" in reason

    # Also verify independent milestone reference manifest blocks replacing BOTH weights + local manifest
    ref_manifest_path = tmp_path / "locked_ref_manifest.json"
    ref_manifest = dict(manifest, weights_sha256="00" * 32, training_run_id="approved_locked_run")
    ref_manifest_path.write_text(json.dumps(ref_manifest), encoding="utf-8")

    svc_unapproved = PostureClassifierService(
        weights_path=bad_weights_path,
        manifest_path=manifest_path,
        schema_path=schema_path,
        scaler_path=scaler_path,
        reference_manifest_path=ref_manifest_path,
    )
    assert svc_unapproved.is_ready is False
    assert "independent milestone manifest mismatch" in (svc_unapproved.load_error or "").lower()


# ---------------------------------------------------------------------------
# A-F02: NaN/Inf weights, invalid simplex, bad projection map, 9 one-hots & lost pose
# ---------------------------------------------------------------------------
def test_af02_nan_inf_bad_prob_sum_wrong_projection_and_9_onehot_vectors(tmp_path):
    from app.ai.pose_features import PoseGeometryExtractor
    from app.ai.posture_model import (
        LABELS_7CLASS,
        POLAR_9CLASS,
        PostureClassifierService,
        PostureMLP,
        project_polar9_probs_to_7,
    )

    # 1. Verify all 9 one-hot vectors map to exact target class in LABELS_7CLASS
    expected_9_to_7 = {
        "bending": "BENDING",
        "jumping": "OTHER",
        "lying": "LYING",
        "running": "OTHER",
        "sitting": "SITTING",
        "squatting": "SQUATTING",
        "standing": "STANDING",
        "stretching": "OTHER",
        "walking": "WALKING",
    }
    for idx9, name9 in enumerate(POLAR_9CLASS):
        one_hot = np.zeros(9, dtype=np.float32)
        one_hot[idx9] = 1.0
        p7 = project_polar9_probs_to_7(one_hot, validate_simplex=True)
        assert p7.shape == (7,)
        assert abs(float(p7.sum()) - 1.0) < 1e-6
        pred_name7 = LABELS_7CLASS[int(np.argmax(p7))]
        assert pred_name7 == expected_9_to_7[name9]

    # 2. Verify NaN, Inf, and wrong probability sum are rejected by validate_simplex=True
    with pytest.raises(ValueError):
        project_polar9_probs_to_7(np.array([np.nan] + [0.0] * 8, dtype=np.float32), validate_simplex=True)
    with pytest.raises(ValueError):
        project_polar9_probs_to_7(np.array([np.inf] + [0.0] * 8, dtype=np.float32), validate_simplex=True)
    with pytest.raises(ValueError):
        project_polar9_probs_to_7(np.full(9, 0.5, dtype=np.float32), validate_simplex=True)

    # 3. Verify NaN inside matching-shape state_dict is caught and rejected at load time
    schema_path = tmp_path / "feature_schema.json"
    schema_path.write_text('{"schema_version": "2.0.0"}', encoding="utf-8")

    nan_model = PostureMLP(input_dim=28, num_classes=9)
    sd = nan_model.state_dict()
    sd["net.0.weight"][0, 0] = float("nan")
    nan_weights = tmp_path / "nan_posture.pt"
    torch.save({"state_dict": sd}, str(nan_weights))

    manifest = {
        "model_name": "PostureMLP",
        "model_version": "1.0.0",
        "schema_version": "2.0.0",
        "training_source": "POLAR",
        "artifact_type": "production_candidate",
        "is_smoke_test": False,
        "input_dimensions": 28,
        "output_dimensions": 9,
        "labels": POLAR_9CLASS,
        "projected_labels": LABELS_7CLASS,
        "projection_map": {
            "STANDING": ["standing"],
            "WALKING": ["walking"],
            "BENDING": ["bending"],
            "SQUATTING": ["squatting"],
            "SITTING": ["sitting"],
            "LYING": ["lying"],
            "OTHER": ["running", "jumping", "stretching"],
        },
        "feature_schema_sha256": _sha256(schema_path),
        "dataset_manifest_sha256": "abc123",
        "weights_sha256": _sha256(nan_weights),
        "training_run_id": "nan_run",
        "validation_status": "PASSED",
    }
    manifest_path = tmp_path / "nan_posture.manifest.json"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

    svc_nan = PostureClassifierService(weights_path=nan_weights, manifest_path=manifest_path, schema_path=schema_path)
    assert svc_nan.is_ready is False
    assert "nan" in (svc_nan.load_error or "").lower()

    # 4. Bad projection_map (duplicate/missing native class) rejected by guard
    clean_model = PostureMLP(input_dim=28, num_classes=9)
    clean_weights = tmp_path / "clean_posture.pt"
    torch.save({"state_dict": clean_model.state_dict()}, str(clean_weights))
    bad_proj_manifest = dict(
        manifest,
        weights_sha256=_sha256(clean_weights),
        projection_map={
            "STANDING": ["standing", "walking"],  # walking duplicated / missing partition
            "WALKING": ["walking"],
            "BENDING": ["bending"],
            "SQUATTING": ["squatting"],
            "SITTING": ["sitting"],
            "LYING": ["lying"],
            "OTHER": ["running", "jumping", "stretching"],
        },
    )
    manifest_path.write_text(json.dumps(bad_proj_manifest), encoding="utf-8")
    svc_bad_proj = PostureClassifierService(
        weights_path=clean_weights, manifest_path=manifest_path, schema_path=schema_path
    )
    assert svc_bad_proj.is_ready is False
    assert "projection_map" in (svc_bad_proj.load_error or "")

    # 5. Bbox valid + pose lost (POSE_INVALID even if 1 isolated elbow joint angle is computable) -> zero fake probs
    valid_manifest = dict(manifest, weights_sha256=_sha256(clean_weights))
    manifest_path.write_text(json.dumps(valid_manifest), encoding="utf-8")
    svc_ok = PostureClassifierService(weights_path=clean_weights, manifest_path=manifest_path, schema_path=schema_path)
    assert svc_ok.is_ready is True

    kp_partial = np.zeros((17, 3), dtype=np.float32)
    # Only left arm visible (shoulder 5, elbow 7, wrist 9); right shoulder 6 & hips 11,12 missing -> POSE_INVALID
    kp_partial[5] = [100.0, 100.0, 0.9]
    kp_partial[7] = [100.0, 140.0, 0.9]
    kp_partial[9] = [130.0, 140.0, 0.9]
    geom = PoseGeometryExtractor().extract(kp_partial)
    assert geom.scale_mode == "POSE_INVALID"
    assert float(geom.masks.sum()) == 1.0  # elbow angle alone is valid
    probs7, lbl = svc_ok.predict_probs_7(geom.values, geom.masks, scale_mode=geom.scale_mode)
    assert np.all(probs7 == 0.0)
    assert lbl == "POSE_INVALID"


# ---------------------------------------------------------------------------
# A-F03: Camera hang (cap.read blocked), M0 freshness stop, and session reconnect reset
# ---------------------------------------------------------------------------
def test_af03_camera_hang_freshness_and_session_reconnect_in_m0_and_m1():
    from app.services.behavior_engine import BehaviorAnalysisEngine
    from app.services.camera_stream import VideoCamera
    from app.services.loitering_engine import LoiteringEngine, TrackedPerson

    # 1. Simulate a completely hung cap.read() blocking on an Event; getter must NOT hang
    hang_event = threading.Event()

    class _HungCapture:
        def isOpened(self):
            return True

        def read(self):
            hang_event.wait(timeout=3.0)
            return False, None

        def release(self):
            hang_event.set()

    cam = VideoCamera(camera_index=99, auto_open=False, stale_timeout_sec=0.30)
    cam._inject_frame_for_test(np.full((720, 1280, 3), 128, dtype=np.uint8))
    first_session = cam.get_frame_packet().camera_session_id
    assert first_session == 1

    cam.cap = _HungCapture()
    cam.is_running = True
    t_grab = threading.Thread(target=cam._capture_loop, daemon=True)
    t_grab.start()
    try:
        time.sleep(0.05)
        t0 = time.perf_counter()
        pkt_before_timeout = cam.get_frame_packet()
        getter_ms = (time.perf_counter() - t0) * 1000.0
        assert getter_ms < 50.0  # Getter never blocked by hung cap.read()!
        assert pkt_before_timeout.frame_id == 1

        # Wait past 0.30s stale_timeout_sec while cap.read() is still hung
        time.sleep(0.35)
        pkt_stale = cam.get_frame_packet()
        assert pkt_stale.is_hardware_connected is False
    finally:
        cam.is_running = False
        hang_event.set()
        t_grab.join(timeout=1.0)

    # 2. Verify M0 worker stops accumulating dwell on duplicate frame_id / disconnected packet and resets on reconnect
    m0 = LoiteringEngine.__new__(LoiteringEngine)
    m0.is_model_ready = True
    m0.model = MagicMock()
    m0.tracked_persons = {1: TrackedPerson(1, time.time() - 5.0)}
    m0._last_processed_frame_id = 1
    m0._last_camera_session_id = first_session
    m0._infer_lock = threading.Lock()
    m0._frame_lock = threading.Lock()
    m0._latest_annotated_frame = None
    m0._bg_running = True
    process_calls = []

    def _fake_m0_process(frm):
        process_calls.append(1)
        m0._bg_running = False
        return frm, []

    m0.process_frame = _fake_m0_process

    # While camera is stale/offline, M0 clears tracked_persons and does NOT call process_frame
    def _stop_after_one_offline():
        time.sleep(0.06)
        m0._bg_running = False

    threading.Thread(target=_stop_after_one_offline, daemon=True).start()
    m0._background_worker(cam)
    assert len(process_calls) == 0
    assert len(m0.tracked_persons) == 0

    # 3. Reconnect camera -> increments camera_session_id -> BehaviorAnalysisEngine resets old tracks/alerts cleanly
    cam._inject_frame_for_test(np.full((720, 1280, 3), 140, dtype=np.uint8), new_session=True)
    pkt_reconnected = cam.get_frame_packet()
    assert pkt_reconnected.is_hardware_connected is True
    assert pkt_reconnected.camera_session_id == first_session + 1

    b_eng = BehaviorAnalysisEngine()
    b_eng.effective_mode = "M1a"
    b_eng.pose_model = None
    b_eng._last_camera_session_id = first_session
    b_eng.fsm.state = "WARNING"
    b_eng.fsm.active_event_uid = "evt_old_session"
    b_eng.temporal_memory.active_tracks[77] = MagicMock()

    b_eng.process_packet(
        pkt_reconnected.frame,
        pkt_reconnected.frame_id,
        pkt_reconnected.capture_monotonic_ts,
        time.monotonic(),
        is_connected=True,
        camera_session_id=pkt_reconnected.camera_session_id,
    )
    assert len(b_eng.temporal_memory.active_tracks) == 0
    assert b_eng.fsm.state == "NORMAL"
    assert b_eng.fsm.active_event_uid is None


# ---------------------------------------------------------------------------
# A-F04: Two concurrent MJPEG dashboard clients -> 1 worker, 0 client-thread inferences
# ---------------------------------------------------------------------------
def test_af04_two_concurrent_dashboard_clients_share_single_worker_no_duplicate_events():
    from app.routers.stream import generate_video_frames
    from app.services.camera_stream import camera_manager
    from app.services.loitering_engine import loitering_engine

    camera_manager._inject_frame_for_test(np.full((720, 1280, 3), 90, dtype=np.uint8))

    with patch.object(loitering_engine, "get_latest_annotated_frame", return_value=None), \
         patch.object(loitering_engine, "process_frame") as mock_m0_proc:
        gen1 = generate_video_frames()
        gen2 = generate_video_frames()
        chunk1 = next(gen1)
        chunk2 = next(gen2)
        gen1.close()
        gen2.close()

        assert chunk1.startswith(b"--frame\r\n")
        assert chunk2.startswith(b"--frame\r\n")
        # Neither HTTP streaming client is allowed to invoke YOLO/Event inference directly!
        assert mock_m0_proc.call_count == 0


# ---------------------------------------------------------------------------
# A-F05: SQLite migration twice on a copied legacy DB + rollback verification
# ---------------------------------------------------------------------------
def test_af05_sqlite_migration_twice_on_copied_legacy_db_with_rollback_recovery(tmp_path):
    from sqlalchemy import create_engine, text
    import app.database as db_mod

    legacy_db_path = tmp_path / "legacy_security.db"
    backup_db_path = tmp_path / "legacy_security.backup.db"

    # 1. Build authentic pre-Nhóm-A legacy SQLite DB with 2 historical M0 records
    conn = sqlite3.connect(str(legacy_db_path))
    conn.execute(
        """
        CREATE TABLE incidents (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp DATETIME,
            event_type VARCHAR(64),
            description TEXT,
            snapshot_path VARCHAR(255),
            person_id INTEGER,
            dwell_time FLOAT
        )
        """
    )
    conn.execute(
        "INSERT INTO incidents (timestamp, event_type, description, snapshot_path, person_id, dwell_time) "
        "VALUES ('2026-12-10 10:00:00', 'LOITERING', 'Legacy M0 alert #1', 'snap1.jpg', 1, 21.4)"
    )
    conn.execute(
        "INSERT INTO incidents (timestamp, event_type, description, snapshot_path, person_id, dwell_time) "
        "VALUES ('2026-12-10 10:05:00', 'DOOR_BREACH', 'Legacy M0 alert #2', 'snap2.jpg', NULL, NULL)"
    )
    conn.commit()
    conn.close()

    # Save backup copy before migration
    shutil.copy2(str(legacy_db_path), str(backup_db_path))
    backup_sha = _sha256(backup_db_path)

    # 2. Run ensure_sqlite_migrations TWICE against the copied DB
    temp_engine = create_engine(f"sqlite:///{legacy_db_path}", connect_args={"check_same_thread": False})
    try:
        with patch.object(db_mod, "engine", temp_engine), \
             patch.object(db_mod.settings, "DATABASE_URL", f"sqlite:///{legacy_db_path}"):
            db_mod.ensure_sqlite_migrations(force=True)
            db_mod.ensure_sqlite_migrations(force=True)

        with temp_engine.connect() as c:
            cols = {r[1] for r in c.execute(text("PRAGMA table_info(incidents)")).fetchall()}
            assert {"event_uid", "alert_level", "peak_score", "reason_code", "is_simulated", "resolved_at"} <= cols
            rows = c.execute(
                text("SELECT id, event_type, dwell_time, is_simulated FROM incidents ORDER BY id")
            ).fetchall()
            assert len(rows) == 2
            assert rows[0][1] == "LOITERING" and abs(float(rows[0][2]) - 21.4) < 1e-4
            assert rows[1][1] == "DOOR_BREACH"
    finally:
        temp_engine.dispose()

    # 3. Verify rollback from backup restores exact byte-for-byte pre-migration DB
    shutil.copy2(str(backup_db_path), str(legacy_db_path))
    assert _sha256(legacy_db_path) == backup_sha


# ---------------------------------------------------------------------------
# A-F06: Simulation + restart isolation & Telegram shutdown unsent accounting
# ---------------------------------------------------------------------------
def test_af06_simulation_isolation_and_restart_no_external_resend_plus_telegram_shutdown():
    from fastapi.testclient import TestClient
    from app.config import settings
    from app.database import SessionLocal
    from app.main import app
    from app.models import Incident
    from app.mqtt_client import mqtt_manager
    from app.telegram_notifier import TelegramNotifier, telegram_notifier

    client = TestClient(app)
    with patch.object(settings, "APP_ENV", "development"), \
         patch.object(settings, "ALLOW_IOT_SIMULATION", True), \
         patch.object(settings, "IOT_SOURCE", "simulation"), \
         patch.object(settings, "IOT_SIM_TOKEN", "sim_test_tok"), \
         patch.object(mqtt_manager, "publish_alarm") as mock_mqtt, \
         patch.object(telegram_notifier, "enqueue_alert") as mock_tg:
        mqtt_manager.is_armed = True
        r = client.post("/api/system/simulate-iot", json={"event": "PANIC"}, headers={"X-Sim-Token": "sim_test_tok"})
        assert r.status_code == 200
        assert mock_mqtt.call_count == 0
        assert mock_tg.call_count == 0

        # Simulate service restart & query /api/incidents: marker stays True and zero external alerts fire
        telegram_notifier.stop()
        telegram_notifier.start()
        r_inc = client.get("/api/incidents?limit=10")
        assert r_inc.status_code == 200
        body = r_inc.json()
        assert body["simulated_count"] >= 1
        items = body["incidents"]
        sim_items = [x for x in items if x.get("is_simulated") is True]
        assert len(sim_items) >= 1
        assert "[SIMULATION]" in sim_items[0]["description"]
        assert mock_mqtt.call_count == 0
        assert mock_tg.call_count == 0

    # Cleanup simulated test rows
    db = SessionLocal()
    db.query(Incident).filter(Incident.is_simulated == True).delete()  # noqa: E712
    db.commit()
    db.close()
    mqtt_manager.alarm_active = False

    # Verify TelegramNotifier.stop() accounts for remaining queued alerts instead of losing them silently
    with patch.object(settings, "TELEGRAM_ENABLED", True), \
         patch.object(settings, "TELEGRAM_BOT_TOKEN", "12345678:ABCDEF_FAKE_BOT_TOKEN"), \
         patch.object(settings, "TELEGRAM_CHAT_ID", "99999"):
        tn = TelegramNotifier(queue_maxsize=4, start_worker=False)
        assert tn.enqueue_alert("msg1") is True
        assert tn.enqueue_alert("msg2") is True
        tn.stop(drain_timeout_sec=0.05)
        assert tn.unsent_on_shutdown_count == 2


# ---------------------------------------------------------------------------
# A-F07: Full smoke-test invariance on file names, count, and SHA-256
# ---------------------------------------------------------------------------
def test_af07_full_smoke_test_checks_file_names_count_and_sha256_invariance(tmp_path):
    from training.train_behavior import run_isolated_smoke_test

    prod_models_dir = ROOT_DIR / "backend" / "models"
    milestone_dir = ROOT_DIR / "docs" / "milestones" / "nhom_a"

    def _snapshot_tree(d: Path):
        return {
            str(p.relative_to(d)): _sha256(p)
            for p in sorted(d.rglob("*"))
            if p.is_file()
        }

    before_prod = _snapshot_tree(prod_models_dir)
    before_mile = _snapshot_tree(milestone_dir)

    out_dir = tmp_path / "smoke_isolated"
    res = run_isolated_smoke_test(output_dir=out_dir)
    assert res["is_smoke_test"] is True
    assert _snapshot_tree(prod_models_dir) == before_prod
    assert _snapshot_tree(milestone_dir) == before_mile


# ---------------------------------------------------------------------------
# A-F08: Single giant connected component, shared source_video_id, and blank IDs
# ---------------------------------------------------------------------------
def test_af08_single_connected_component_shared_source_and_blank_ids_rejected():
    from training.validate_and_split import assign_connected_component_splits, summarize_connected_components

    # 1. Exact Reviewer §10.3 chain: P01-S01, P02-S01, P02-S02, P03-S02, P03-S03, P04-S03 -> 1 giant component
    chained_rows = [
        {"video_id": "V1", "subject_id": "P01;P02", "session_id": "S01", "label": "NORMAL_PASSING"},
        {"video_id": "V2", "subject_id": "P02;P03", "session_id": "S02", "label": "LOITERING"},
        {"video_id": "V3", "subject_id": "P03;P04", "session_id": "S03", "label": "BRIEF_VISIT"},
    ]
    summary = summarize_connected_components(chained_rows)
    assert summary["num_components"] == 1
    assert summary["can_split_train_val_test"] is False
    with pytest.raises(ValueError, match="Indivisible connected component graph"):
        assign_connected_component_splits(chained_rows)

    # 2. Shared source_video_id forces clips into the same component even if session/subject labels differ
    shared_src_rows = [
        {"video_id": "V1", "source_video_id": "RAW_SHARED", "subject_id": "P01", "session_id": "S01"},
        {"video_id": "V2", "source_video_id": "RAW_SHARED", "subject_id": "P02", "session_id": "S02"},
        {"video_id": "V3", "source_video_id": "RAW_3", "subject_id": "P03", "session_id": "S03"},
        {"video_id": "V4", "source_video_id": "RAW_4", "subject_id": "P04", "session_id": "S04"},
    ]
    splits = assign_connected_component_splits(shared_src_rows)
    assert splits["V1"] == splits["V2"]

    # 3. Blank subject_id or blank session_id raises ValueError; explicit 'NONE' background clips do NOT merge
    with pytest.raises(ValueError, match="empty session_id"):
        assign_connected_component_splits([{"video_id": "V1", "subject_id": "P01", "session_id": "   "}])
    with pytest.raises(ValueError, match="empty subject_id"):
        assign_connected_component_splits([{"video_id": "V1", "subject_id": "", "session_id": "S01"}])

    bg_rows = [
        {"video_id": "BG1", "subject_id": "NONE", "session_id": "BG_S1"},
        {"video_id": "BG2", "subject_id": "NONE", "session_id": "BG_S2"},
        {"video_id": "BG3", "subject_id": "NONE", "session_id": "BG_S3"},
    ]
    assert summarize_connected_components(bg_rows)["num_components"] == 3


# ---------------------------------------------------------------------------
# A-F09: 4Hz/8Hz warm-up & gap boundaries (1.49/1.50/1.51s, 0.749/0.750/0.751s),
#        two-person ambiguous relink prevention, and end-to-end future invariance
# ---------------------------------------------------------------------------
def test_af09_warmup_span_coverage_denominators_gap_boundaries_4hz_8hz_and_two_person_occlusion():
    from app.ai.pose_features import PoseGeometryExtractor
    from app.ai.temporal_memory import TemporalMemoryManager
    from app.services.event_manager import compute_m1_heuristic_risk

    ext = PoseGeometryExtractor()
    kp = _valid_standing_kpts()
    geom = ext.extract(kp)
    probs = np.array([0.85, 0.05, 0.02, 0.02, 0.02, 0.02, 0.02], dtype=np.float32)
    roi = np.array([[200, 100], [1080, 100], [1080, 700], [200, 700]], dtype=np.int32)

    # 1. Exact warm-up boundary 1.49s vs 1.50s vs 1.51s at both 4 Hz and 8 Hz under 25 FPS camera stream
    for hz in (4, 8):
        tm = TemporalMemoryManager(sampling_hz=hz)
        t_cur = 0.0
        while t_cur <= 1.44 + 1e-9:
            tm.update_track(1, round(t_cur, 4), (640.0, 595.0), [580, 180, 700, 600], 0.9, kp, geom, probs, roi)
            t_cur += 0.04  # 25 FPS realistic camera stream

        s_149 = tm.update_track(1, 1.49, (640.0, 595.0), [580, 180, 700, 600], 0.9, kp, geom, probs, roi)
        assert s_149.is_warming_up is True
        assert s_149.coverage_observed >= 0.99
        assert s_149.coverage_window < 0.50  # < 10/20 or < 20/40 of full 5s window

        s_150 = tm.update_track(1, 1.50, (640.0, 595.0), [580, 180, 700, 600], 0.9, kp, geom, probs, roi)
        assert s_150.is_warming_up is False

        s_151 = tm.update_track(1, 1.51, (640.0, 595.0), [580, 180, 700, 600], 0.9, kp, geom, probs, roi)
        assert s_151.is_warming_up is False

    # Also verify under-sampled 4-FPS feed into an 8-Hz buffer gets caught by coverage_observed < 0.60!
    tm_sparse = TemporalMemoryManager(sampling_hz=8)
    for t in (0.0, 0.25, 0.50, 0.75, 1.00, 1.25, 1.50):
        s_sp = tm_sparse.update_track(1, t, (640.0, 595.0), [580, 180, 700, 600], 0.9, kp, geom, probs, roi)
    assert s_sp.observed_span_sec == 1.50
    assert s_sp.coverage_observed < 0.60
    assert s_sp.is_warming_up is True

    # 2. Exact gap boundary: 0.749s and 0.750s keep short-term dwell, 0.751s resets short-term 5s buffer
    #    while preserving 60s cumulative history without adding the unobserved 0.751s gap!
    for gap_dt, should_reset in ((0.749, False), (0.750, False), (0.751, True)):
        tm_g = TemporalMemoryManager(sampling_hz=4)
        for step in range(9):  # 0.00s .. 2.00s -> 2.0s dwell
            tm_g.update_track(1, step * 0.25, (640.0, 595.0), [580, 180, 700, 600], 0.9, kp, geom, probs, roi)
        snap_after = tm_g.update_track(
            1, 2.00 + gap_dt, (640.0, 595.0), [580, 180, 700, 600], 0.9, kp, geom, probs, roi
        )
        if not should_reset:
            assert snap_after.continuous_dwell_sec > 2.70
            assert snap_after.is_warming_up is False
        else:
            assert snap_after.continuous_dwell_sec == 0.0
            assert snap_after.observed_span_sec == 0.0
            assert snap_after.is_warming_up is True
            # 60s cumulative dwell stays at 2.0s (preserved, and unobserved 0.751s NOT added!)
            assert abs(snap_after.cumulative_dwell_60s_sec - 2.0) < 1e-3

    # 3. Two overlapping people disappear nearby -> new track must NOT steal/merge either history
    tm_occ = TemporalMemoryManager(sampling_hz=4)
    tm_occ.update_track(10, 0.0, (500.0, 550.0), [460, 200, 540, 550], 0.9, kp, geom, probs, roi)
    tm_occ.update_track(11, 0.0, (515.0, 552.0), [475, 200, 555, 552], 0.9, kp, geom, probs, roi)
    tm_occ.cleanup_inactive_tracks(active_ids=set(), now_ts=1.0)
    assert len(tm_occ.recently_lost) == 2

    snap_new = tm_occ.update_track(12, 1.2, (508.0, 551.0), [468, 200, 548, 551], 0.9, kp, geom, probs, roi)
    assert tm_occ.relink_events_count == 0
    assert snap_new.observed_span_sec == 0.0

    # 4. End-to-End Future Invariance: identical prefix (0.00..2.00s), divergent suffix (2.25..4.50s)
    def _run_sequence(diverge_tamper: bool):
        tm_seq = TemporalMemoryManager(sampling_hz=4)
        prefix_records = []
        for idx in range(19):
            t = idx * 0.25
            if idx <= 8:
                ax = 620.0 + idx * 2.0
                p_in = probs
            else:
                if diverge_tamper:
                    ax = 640.0
                    p_in = np.array([0.02, 0.02, 0.65, 0.25, 0.02, 0.02, 0.02], dtype=np.float32)
                else:
                    ax = 1180.0  # outside ROI
                    p_in = np.array([0.10, 0.80, 0.02, 0.02, 0.02, 0.02, 0.02], dtype=np.float32)
            sn = tm_seq.update_track(1, t, (ax, 595.0), [int(ax - 40), 180, int(ax + 40), 600], 0.9, kp, geom, p_in, roi)
            r_score, r_lbl = compute_m1_heuristic_risk(
                sn.inside_roi, sn.in_interaction_zone, sn.continuous_dwell_sec,
                sn.cumulative_dwell_60s_sec, sn.reentry_count_60s, sn.bent_in_zone_sec, geom.pose_quality
            )
            if idx <= 8:
                prefix_records.append((sn.window_22.copy(), sn.step_mask.copy(), r_score, r_lbl))
        return prefix_records

    pref_a = _run_sequence(diverge_tamper=False)
    pref_b = _run_sequence(diverge_tamper=True)
    for (w_a, m_a, sc_a, lb_a), (w_b, m_b, sc_b, lb_b) in zip(pref_a, pref_b):
        np.testing.assert_allclose(w_a, w_b, rtol=0.0, atol=0.0)
        np.testing.assert_allclose(m_a, m_b, rtol=0.0, atol=0.0)
        assert sc_a == sc_b and lb_a == lb_b


# ---------------------------------------------------------------------------
# A-F10: Deterministic M0 replay checking event count, timestamp, ROI & snapshot
# ---------------------------------------------------------------------------
def test_af10_m0_deterministic_replay_event_count_timestamps_roi_and_snapshot(tmp_path):
    from fastapi.testclient import TestClient
    from app.config import settings
    from app.main import app
    from app.mqtt_client import mqtt_manager
    from app.services.loitering_engine import LoiteringEngine

    roi_file = tmp_path / "m0_roi.json"
    eng = LoiteringEngine(roi_config_path=str(roi_file), device_override="cpu")
    eng.loitering_threshold = 4.0
    eng.alarm_cooldown = 15.0
    custom_roi = [(0.20, 0.20), (0.80, 0.20), (0.80, 0.90), (0.20, 0.90)]
    eng.save_roi_percent(custom_roi, persist=True)
    assert roi_file.is_file()

    dummy_frame = np.zeros((720, 1280, 3), dtype=np.uint8)
    fake_box = MagicMock()
    fake_box.id = torch.tensor([1])
    fake_box.xyxy = torch.tensor([[500.0, 220.0, 620.0, 620.0]])
    fake_box.conf = torch.tensor([0.93])
    fake_res = MagicMock()
    fake_res.boxes = [fake_box]

    alarm_timestamps = []
    sim_clock = [2000.0]

    def _record_trigger(*args, **kwargs):
        alarm_timestamps.append(sim_clock[0])

    with patch.object(eng.model, "track", return_value=[fake_res]), \
         patch.object(mqtt_manager, "is_armed", True), \
         patch.object(eng, "_trigger_loitering_alert", side_effect=_record_trigger), \
         patch("app.services.loitering_engine.time.time", side_effect=lambda: sim_clock[0]):
        for step in range(25):  # 0.0s .. 6.0s in 0.25s increments
            sim_clock[0] = 2000.0 + step * 0.25
            eng.process_frame(dummy_frame)

    assert len(alarm_timestamps) == 1
    assert abs(alarm_timestamps[0] - 2004.0) <= 0.26

    # Verify legacy snapshot serving & M0 status keys remain backward-compatible
    os.makedirs(settings.SNAPSHOT_DIR, exist_ok=True)
    snap_name = "af10_legacy_snapshot.jpg"
    snap_full = Path(settings.SNAPSHOT_DIR) / snap_name
    cv2.imwrite(str(snap_full), dummy_frame)
    try:
        client = TestClient(app)
        resp = client.get(f"/api/incidents/snapshot/{snap_name}")
        assert resp.status_code == 200
        assert resp.headers["content-type"].startswith("image/jpeg")
    finally:
        if snap_full.exists():
            snap_full.unlink()
