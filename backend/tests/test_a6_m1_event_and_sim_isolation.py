import numpy as np
import pytest


def test_m1_rule_risk_score_distinguishes_brief_parcel_drop_from_prolonged_interaction():
    """
    M1 Risk Engine must NOT map raw BENDING probability to high risk:
    - Shipper bending 2.0s inside door zone -> risk <= 35 (NORMAL)
    - Prolonged bending/squatting manipulation >= 5.2s inside door zone -> risk >= 80 (ALARM candidate)
    - Bending outside ROI (tying shoelace) -> risk <= 15 (NORMAL)
    """
    from app.services.event_manager import compute_m1_heuristic_risk

    # 1. Bending outside ROI (tying shoelace) -> low risk
    score_out, label_out = compute_m1_heuristic_risk(
        inside_roi=False,
        in_interaction_zone=False,
        continuous_dwell_sec=0.0,
        cumulative_dwell_60s_sec=0.0,
        reentry_count_60s=0,
        bent_in_zone_sec=0.0,
        pose_quality=0.95,
    )
    assert score_out <= 15.0
    assert label_out == "NORMAL_PASSING"

    # 2. Shipper bending 2.0s inside door zone -> BRIEF_VISIT, risk <= 35
    score_shipper, label_shipper = compute_m1_heuristic_risk(
        inside_roi=True,
        in_interaction_zone=True,
        continuous_dwell_sec=2.2,
        cumulative_dwell_60s_sec=2.2,
        reentry_count_60s=0,
        bent_in_zone_sec=2.0,
        pose_quality=0.92,
    )
    assert score_shipper <= 35.0
    assert label_shipper == "BRIEF_VISIT"

    # 3. Prolonged crouching/bending manipulation >= 5.2s inside door zone -> >= 80
    score_tamper, label_tamper = compute_m1_heuristic_risk(
        inside_roi=True,
        in_interaction_zone=True,
        continuous_dwell_sec=6.0,
        cumulative_dwell_60s_sec=6.0,
        reentry_count_60s=0,
        bent_in_zone_sec=5.2,
        pose_quality=0.92,
    )
    assert score_tamper >= 80.0
    assert label_tamper == "PROLONGED_DOOR_INTERACTION"


def test_event_state_machine_monotonic_durations_gap_reset_and_panic_bypass():
    """
    EventStateMachine transitions:
    - Risk >= 60 held >= 1.0s -> WARNING
    - Risk >= 80 held >= 1.5s -> ALARM
    - Missing data gap > 0.75s resets confirmation timer (no accumulation across blind gaps)
    - PANIC and UNEXPECTED_DOOR_OPEN (while ARMED) trigger ALARM immediately bypassing cooldown/warming
    """
    from app.services.event_manager import EventStateMachine

    fsm = EventStateMachine(cooldown_sec=30.0)

    # Hold 65 for 0.8s -> OBSERVATION, at 1.1s -> WARNING
    r1 = fsm.step(ts_mono=10.0, is_armed=True, risk_score=65.0, behavior_label="PACING", track_id=1)
    assert r1.alert_level == "OBSERVATION"
    r2 = fsm.step(ts_mono=10.6, is_armed=True, risk_score=65.0, behavior_label="PACING", track_id=1)
    assert r2.alert_level == "OBSERVATION"
    r3 = fsm.step(ts_mono=11.1, is_armed=True, risk_score=65.0, behavior_label="PACING", track_id=1)
    assert r3.alert_level == "WARNING"

    # Escalate to 85, but introduce a 2.0s blind gap -> timer must reset, NOT immediately fire ALARM!
    fsm.step(ts_mono=11.3, is_armed=True, risk_score=85.0, behavior_label="LOITERING", track_id=1)
    r_gap = fsm.step(ts_mono=13.5, is_armed=True, risk_score=85.0, behavior_label="LOITERING", track_id=1)
    assert r_gap.alert_level != "ALARM"

    # Continuous samples over 1.6s at 85 -> fires ALARM!
    for dt in (0.4, 0.8, 1.2, 1.6):
        r_alarm = fsm.step(ts_mono=13.5 + dt, is_armed=True, risk_score=85.0, behavior_label="LOITERING", track_id=1)
    assert r_alarm.alert_level == "ALARM"
    assert r_alarm.should_notify is True

    # Hardware PANIC bypasses cooldown and DISARMED state immediately
    r_panic = fsm.trigger_immediate_hardware_event(ts_mono=16.0, is_armed=False, hardware_event="PANIC")
    assert r_panic.alert_level == "ALARM"
    assert r_panic.event_type == "PANIC"
    assert r_panic.should_notify is True

    # Door open while DISARMED -> NORMAL (no intrusion alarm)
    r_door_disarmed = fsm.trigger_immediate_hardware_event(
        ts_mono=20.0, is_armed=False, hardware_event="DOOR_OPEN"
    )
    assert r_door_disarmed.alert_level == "NORMAL"


def test_iot_simulation_endpoint_strictly_isolated_by_default():
    """Simulation endpoint must be unmounted/blocked by default and mark simulated events is_simulated=True."""
    from unittest.mock import patch
    from fastapi.testclient import TestClient
    from app.main import app
    from app.config import settings
    from app.mqtt_client import mqtt_manager

    client = TestClient(app)
    resp = client.post("/api/system/simulate-iot", json={"event": "DOOR_OPEN"})
    assert resp.status_code in (403, 404)

    # When explicitly enabled in dev simulation mode with valid token, never publishes to real MQTT
    with patch.object(settings, "APP_ENV", "development"), \
         patch.object(settings, "ALLOW_IOT_SIMULATION", True), \
         patch.object(settings, "IOT_SOURCE", "simulation"), \
         patch.object(mqtt_manager.client, "publish") as mock_pub:
        mqtt_manager.is_armed = True
        bad_tok = client.post("/api/system/simulate-iot", json={"event": "DOOR_OPEN"})
        assert bad_tok.status_code == 403

        ok_sim = client.post(
            "/api/system/simulate-iot",
            json={"event": "DOOR_OPEN"},
            headers={"X-Sim-Token": settings.IOT_SIM_TOKEN},
        )
        assert ok_sim.status_code == 200
        assert ok_sim.json()["is_simulated"] is True
        mock_pub.assert_not_called()


def test_m1b_live_engine_loads_verified_polar_posture_mlp_and_processes_frame():
    """Milestone verification: BehaviorAnalysisEngine loads real POLAR PostureMLP in M1b mode and runs end-to-end."""
    from unittest.mock import patch
    from app.config import settings
    from app.services.behavior_engine import BehaviorAnalysisEngine

    eng = BehaviorAnalysisEngine()
    with patch.object(settings, "ENGINE_MODE", "M1b"), \
         patch.object(settings, "M1_USE_POSTURE_MLP", True):
        eff = eng.initialize_models()

    assert eff == "M1b"
    assert eng.model_a_active is True
    assert eng.fallback_reason is None

    dummy_frame = np.full((720, 1280, 3), 120, dtype=np.uint8)
    vis = eng.process_packet(dummy_frame, frame_id=1, capture_mono_ts=1.0, now_mono_ts=1.05, is_connected=True)
    assert vis.shape == (720, 1280, 3)

