import hashlib
import json
import logging
import os
import time
from pathlib import Path
from unittest.mock import MagicMock, patch

import numpy as np
import pytest


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    h.update(path.read_bytes())
    return h.hexdigest()


def test_model_artifact_guard_enforces_manifest_provenance_and_checksums(tmp_path):
    """ModelArtifactGuard must reject smoke-test, bad checksum, wrong labels, wrong schema, or missing manifest."""
    from app.ai.model_manifest import ModelArtifactGuard, compute_file_sha256

    schema_file = tmp_path / "feature_schema.json"
    schema_file.write_text('{"schema_version": "2.0.0"}', encoding="utf-8")
    schema_hash = compute_file_sha256(schema_file)

    weights_file = tmp_path / "posture_mlp.pt"
    weights_file.write_bytes(b"FAKE_PYTORCH_WEIGHTS_V1")
    weights_hash = compute_file_sha256(weights_file)

    expected_labels = ["STANDING", "WALKING", "BENDING", "SQUATTING", "SITTING", "LYING", "OTHER"]

    valid_manifest = {
        "model_name": "PostureMLP",
        "model_version": "1.0.0",
        "schema_version": "2.0.0",
        "training_source": "POLAR",
        "dataset_doi": "10.17632/hvnsh7rwz7.1",
        "artifact_type": "production_candidate",
        "is_smoke_test": False,
        "input_dimensions": 28,
        "output_dimensions": 7,
        "labels": expected_labels,
        "feature_schema_sha256": schema_hash,
        "dataset_manifest_sha256": "abc123manifest",
        "weights_sha256": weights_hash,
        "scaler_sha256": None,
        "training_run_id": "run_001",
        "validation_status": "PASSED",
    }
    manifest_file = tmp_path / "posture_mlp.manifest.json"
    manifest_file.write_text(json.dumps(valid_manifest), encoding="utf-8")

    guard = ModelArtifactGuard(schema_path=schema_file, expected_schema_version="2.0.0")

    # 1. Valid artifact passes
    ok, reason = guard.verify_artifact(
        weights_path=weights_file,
        manifest_path=manifest_file,
        expected_model_name="PostureMLP",
        allowed_sources={"POLAR"},
        expected_input_dim=28,
        expected_output_dim=7,
        expected_labels=expected_labels,
    )
    assert ok is True and reason == "OK"

    # 2. Smoke-test artifact rejected
    bad = dict(valid_manifest, is_smoke_test=True)
    manifest_file.write_text(json.dumps(bad), encoding="utf-8")
    ok, reason = guard.verify_artifact(
        weights_file, manifest_file, "PostureMLP", {"POLAR"}, 28, 7, expected_labels
    )
    assert ok is False and "smoke_test" in reason.lower()

    # 3. Checksum mismatch (weights overwritten without updating manifest)
    manifest_file.write_text(json.dumps(valid_manifest), encoding="utf-8")
    weights_file.write_bytes(b"TAMPERED_WEIGHTS_BYTES")
    ok, reason = guard.verify_artifact(
        weights_file, manifest_file, "PostureMLP", {"POLAR"}, 28, 7, expected_labels
    )
    assert ok is False and "sha256" in reason.lower()

    # Restore weights, test wrong label ordering
    weights_file.write_bytes(b"FAKE_PYTORCH_WEIGHTS_V1")
    bad_labels = dict(valid_manifest, labels=list(reversed(expected_labels)))
    manifest_file.write_text(json.dumps(bad_labels), encoding="utf-8")
    ok, reason = guard.verify_artifact(
        weights_file, manifest_file, "PostureMLP", {"POLAR"}, 28, 7, expected_labels
    )
    assert ok is False and "label" in reason.lower()

    # 5. Wrong schema version
    bad_schema = dict(valid_manifest, schema_version="1.0.0")
    manifest_file.write_text(json.dumps(bad_schema), encoding="utf-8")
    ok, reason = guard.verify_artifact(
        weights_file, manifest_file, "PostureMLP", {"POLAR"}, 28, 7, expected_labels
    )
    assert ok is False and "schema" in reason.lower()

    # 6. Missing metadata
    manifest_file.unlink()
    ok, reason = guard.verify_artifact(
        weights_file, manifest_file, "PostureMLP", {"POLAR"}, 28, 7, expected_labels
    )
    assert ok is False and "manifest" in reason.lower()


def test_fallback_chain_m3_to_m1_to_m0(tmp_path):
    """Engine mode resolver must downgrade M3 -> M1b -> M1a -> M0 safely when artifacts are absent."""
    from app.ai.model_manifest import resolve_effective_engine_mode

    mode, fallback_reason = resolve_effective_engine_mode(
        requested_mode="M3-Core",
        model_a_ok=True,
        model_b1_ok=False,
        model_b2_ok=False,
        m1_use_posture_mlp=True,
    )
    assert mode == "M1b"
    assert fallback_reason is not None and "B1" in fallback_reason

    mode2, reason2 = resolve_effective_engine_mode(
        requested_mode="M1b",
        model_a_ok=False,
        model_b1_ok=False,
        model_b2_ok=False,
        m1_use_posture_mlp=True,
        pose_backbone_ok=True,
    )
    assert mode2 == "M1a"
    assert reason2 is not None and "PostureMLP" in reason2

    mode3, reason3 = resolve_effective_engine_mode(
        requested_mode="M1b",
        model_a_ok=False,
        model_b1_ok=False,
        model_b2_ok=False,
        m1_use_posture_mlp=True,
        pose_backbone_ok=False,
        m0_detector_ok=True,
    )
    assert mode3 == "M0"
    assert reason3 is not None and "pose backbone" in reason3.lower()

    mode4, reason4 = resolve_effective_engine_mode(
        requested_mode="M1b",
        model_a_ok=False,
        model_b1_ok=False,
        model_b2_ok=False,
        m1_use_posture_mlp=True,
        pose_backbone_ok=False,
        m0_detector_ok=False,
    )
    assert mode4 == "UNAVAILABLE"
    assert reason4 is not None


def test_incidents_snapshot_blocks_path_traversal_and_hides_internal_paths():
    """Snapshot endpoint must reject traversal, bad extensions, and never leak absolute disk paths."""
    from fastapi.testclient import TestClient
    from app.main import app

    client = TestClient(app)

    malicious_names = [
        "..\\config.py",
        "..%2F.env",
        "../.env",
        "evil.py",
        "sub/photo.jpg",
        "C:\\Windows\\win.ini",
    ]
    for bad in malicious_names:
        resp = client.get(f"/api/incidents/snapshot/{bad}")
        assert resp.status_code in (400, 404), f"Unexpected status {resp.status_code} for {bad}"
        text = resp.text.lower()
        assert "d:\\" not in text and "ptit" not in text


def test_telegram_queue_non_blocking_when_full_and_redacts_bot_token(caplog):
    """TelegramNotifier queue must never block caller when full and must redact bot token in logs."""
    from app.telegram_notifier import TelegramNotifier

    secret_token = "99887766:AAH_SUPER_SECRET_BOT_TOKEN_XYZ"
    notifier = TelegramNotifier(queue_maxsize=4, start_worker=False)
    notifier.bot_token = secret_token
    notifier.chat_id = "12345"
    notifier.enabled = True

    t0 = time.perf_counter()
    for i in range(15):
        notifier.enqueue_alert(f"Alert #{i}", image_path=None, priority="WARNING")
    elapsed_ms = (time.perf_counter() - t0) * 1000.0

    assert elapsed_ms < 50.0
    assert notifier.dropped_notifications_count >= 11

    # Simulate HTTP failure containing token in exception message
    with caplog.at_level(logging.ERROR):
        with patch(
            "app.telegram_notifier.requests.post",
            side_effect=RuntimeError(f"HTTPSConnectionPool host=api.telegram.org url=/bot{secret_token}/sendMessage"),
        ):
            notifier._send_sync("Test", None, max_retries=1)

    combined_logs = "\n".join(rec.getMessage() for rec in caplog.records)
    assert secret_token not in combined_logs
    assert "<REDACTED_TOKEN>" in combined_logs


def test_camera_stream_atomic_packet_and_stale_frame_watchdog():
    """VideoCamera must not open hardware on lazy init and must clear stale person frame when capture stalls >2s."""
    from app.services.camera_stream import VideoCamera

    with patch("app.services.camera_stream.cv2.VideoCapture") as mock_vc:
        cam = VideoCamera(camera_index=0, auto_open=False)
        mock_vc.assert_not_called()

    # Inject a person-like bright frame captured 0.1s ago -> connected & returned intact
    person_frame = np.full((720, 1280, 3), 200, dtype=np.uint8)
    now_mono = time.monotonic()
    cam._inject_frame_for_test(person_frame, capture_mono_ts=now_mono - 0.1)

    pkt = cam.get_frame_packet()
    assert pkt.is_hardware_connected is True
    assert pkt.frame_id == 1
    assert int(pkt.frame.mean()) == 200

    # Now simulate cap.read() hanging for 2.5 seconds -> watchdog must invalidate stale person frame!
    cam._set_last_read_mono_for_test(now_mono - 2.5)
    stale_pkt = cam.get_frame_packet()
    assert stale_pkt.is_hardware_connected is False
    # Frame returned to M0 get_frame() must NOT be the stale person frame (mean 200)
    m0_frame = cam.get_frame()
    assert int(m0_frame.mean()) < 50
