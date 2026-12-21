import time
from typing import Optional
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from app.config import settings
from app.mqtt_client import mqtt_manager
from app.services.behavior_engine import behavior_engine
from app.services.camera_stream import camera_manager
from app.services.loitering_engine import loitering_engine
from app.telegram_notifier import telegram_notifier

router = APIRouter(prefix="/api/system", tags=["System"])


class ThresholdPayload(BaseModel):
    seconds: float


class SimulatedIoTPayload(BaseModel):
    event: str  # DOOR_OPEN | DOOR_CLOSED | PIR_MOTION | PIR_STILL | PANIC


def is_m0_active() -> bool:
    req = (settings.ENGINE_MODE or "M0").strip().upper()
    if req == "M0":
        return True
    return behavior_engine.effective_mode == "M0" and not behavior_engine._bg_running


def get_active_engine():
    return loitering_engine if is_m0_active() else behavior_engine


@router.get("/status")
def get_system_status():
    """Returns real-time states of sensors, actuators, Camera Health, and Edge AI mode."""
    m0 = is_m0_active()
    vision = loitering_engine.get_metrics() if m0 else behavior_engine.get_metrics()
    is_sim = settings.IOT_SOURCE == "simulation"

    if m0 and not loitering_engine.is_model_ready:
        eff_mode = "UNAVAILABLE"
        score_src = "unavailable"
        alert_lvl = "SYSTEM_FAULT"
        fb_reason = loitering_engine.load_error or "M0 detector unavailable"
    elif not m0 and vision.get("engine_mode") == "UNAVAILABLE":
        eff_mode = "UNAVAILABLE"
        score_src = "unavailable"
        alert_lvl = "SYSTEM_FAULT"
        fb_reason = behavior_engine.fallback_reason or "All vision models unavailable"
    else:
        eff_mode = "M0" if m0 else vision.get("engine_mode", "M0")
        score_src = "dwell_rule" if m0 else vision.get("score_source", "heuristic_rules")
        alert_lvl = vision.get("active_alert_level", "ALARM" if mqtt_manager.alarm_active else "NORMAL")
        fb_reason = behavior_engine.fallback_reason

    return {
        "is_armed": mqtt_manager.is_armed,
        "alarm_active": mqtt_manager.alarm_active,
        "door_state": mqtt_manager.door_status,
        "pir_state": mqtt_manager.pir_status,
        "mqtt_connected": mqtt_manager.is_connected,
        "ai_fps": vision["fps"],
        "ai_inference_ms": vision["inference_ms"],
        "ai_device": vision["device"],
        "ai_device_name": vision["device_name"],
        "engine_mode": eff_mode,
        "score_source": score_src,
        "model_a_active": False if (m0 or eff_mode == "UNAVAILABLE") else vision.get("model_a_active", False),
        "model_b1_active": False if (m0 or eff_mode == "UNAVAILABLE") else vision.get("model_b1_active", False),
        "model_b2_active": False if (m0 or eff_mode == "UNAVAILABLE") else vision.get("model_b2_active", False),
        "iot_source": settings.IOT_SOURCE,
        "is_simulated": is_sim,
        "people": vision.get("people", []),
        "camera_moving": vision.get("camera_moving", False),
        "preview_only": settings.CAMERA_PREVIEW_ONLY,
        "preview_history": behavior_engine.preview_history.snapshot() if settings.CAMERA_PREVIEW_ONLY else [],
        "tcn_preview": vision.get("tcn_preview", False),
        "lock_zone": vision.get("lock_zone", []),
        "loitering_seconds": settings.LOITERING_THRESHOLD_SECONDS,
        "camera_frame_id": behavior_engine._last_processed_frame_id if not m0 else None,
        "camera_health": vision.get("camera_health", "CAMERA_NORMAL"),
        "active_alert_level": alert_lvl,
        "current_risk_score": vision.get("current_risk_score", 0.0),
        "fallback_reason": fb_reason,
        "loitering_threshold": loitering_engine.loitering_threshold,
    }


@router.post("/threshold")
def set_loitering_threshold(payload: ThresholdPayload):
    """Updates live loitering dwell-time threshold in seconds (5s - 60s) across engines."""
    if payload.seconds < 5 or payload.seconds > 60:
        raise HTTPException(status_code=400, detail="Ngưỡng lảng vảng phải nằm trong khoảng 5 đến 60 giây.")
    loitering_engine.loitering_threshold = float(payload.seconds)
    settings.LOITERING_THRESHOLD_SECONDS = float(payload.seconds)
    return {"status": "success", "loitering_threshold": loitering_engine.loitering_threshold}


@router.get("/metrics")
def get_system_metrics():
    """Returns detailed Edge AI FPS, inference latency, and alert dispatch latencies."""
    active_eng = get_active_engine()
    return {
        "vision": active_eng.get_metrics(),
        "telegram_enabled": telegram_notifier.enabled,
        "telegram_last_latency_ms": telegram_notifier.last_latency_ms,
        "telegram_dropped_count": telegram_notifier.dropped_notifications_count,
        "telegram_latency_history_ms": telegram_notifier.latency_history_ms,
        "dispatch_history": mqtt_manager.dispatch_history,
    }


@router.post("/arm")
def arm_system():
    if settings.IOT_SOURCE == "mqtt_hardware":
        mqtt_manager.publish_mode(armed=True)
    else:
        mqtt_manager.is_armed = True
        mqtt_manager._update_db_state()
    return {"status": "success", "mode": "ARMED"}


@router.post("/disarm")
def disarm_system():
    behavior_engine.fsm.resolve_all()
    if settings.IOT_SOURCE == "mqtt_hardware":
        mqtt_manager.publish_mode(armed=False)
        mqtt_manager.publish_alarm("OFF")
    else:
        mqtt_manager.is_armed = False
        mqtt_manager.alarm_active = False
        mqtt_manager._update_db_state()
    return {"status": "success", "mode": "DISARMED"}


@router.post("/mute-alarm")
def mute_alarm():
    behavior_engine.fsm.acknowledge_or_mute(time.monotonic())
    if settings.IOT_SOURCE == "mqtt_hardware":
        mqtt_manager.publish_alarm("OFF")
    else:
        mqtt_manager.alarm_active = False
        mqtt_manager._update_db_state()
    return {"status": "success", "alarm": "OFF"}


@router.post("/trigger-alarm")
def manual_trigger_alarm():
    if settings.IOT_SOURCE == "simulation":
        mqtt_manager.alarm_active = True
        dec = behavior_engine.fsm.trigger_immediate_hardware_event(time.monotonic(), mqtt_manager.is_armed, "PANIC")
        behavior_engine._dispatch_decision(camera_manager.get_frame(), dec, None, None, is_simulated_override=True)
    else:
        mqtt_manager.trigger_alarm(
            event_type="MANUAL_ALARM",
            description="Báo động được kích hoạt thủ công từ Dashboard!",
        )
    return {"status": "success", "alarm": "ON"}


@router.post("/simulate-iot")
def simulate_iot_event(payload: SimulatedIoTPayload, request: Request):
    """
    Isolated development-only Software IoT Simulator.
    Blocked unless APP_ENV=='development', ALLOW_IOT_SIMULATION==True, and IOT_SOURCE=='simulation'.
    """
    if not (
        settings.APP_ENV == "development"
        and settings.ALLOW_IOT_SIMULATION
        and settings.IOT_SOURCE == "simulation"
    ):
        raise HTTPException(status_code=404, detail="Not Found")

    client_host = request.client.host if request.client else ""
    if client_host not in ("127.0.0.1", "::1", "localhost", "testclient"):
        raise HTTPException(status_code=403, detail="Loopback access only")

    token = request.headers.get("X-Sim-Token", "")
    if token != settings.IOT_SIM_TOKEN:
        raise HTTPException(status_code=403, detail="Invalid simulation token")

    ev = payload.event.strip().upper()
    now_mono = time.monotonic()

    if ev == "DOOR_OPEN":
        mqtt_manager.door_status = "OPEN"
        dec = behavior_engine.fsm.trigger_immediate_hardware_event(now_mono, mqtt_manager.is_armed, "DOOR_OPEN")
        if dec.should_sound_siren:
            mqtt_manager.alarm_active = True
        if dec.should_notify:
            behavior_engine._dispatch_decision(camera_manager.get_frame(), dec, None, None, is_simulated_override=True)
    elif ev == "DOOR_CLOSED":
        mqtt_manager.door_status = "CLOSED"
    elif ev == "PIR_MOTION":
        mqtt_manager.pir_status = "MOTION"
    elif ev == "PIR_STILL":
        mqtt_manager.pir_status = "STILL"
    elif ev == "PANIC":
        mqtt_manager.alarm_active = True
        dec = behavior_engine.fsm.trigger_immediate_hardware_event(now_mono, mqtt_manager.is_armed, "PANIC")
        behavior_engine._dispatch_decision(camera_manager.get_frame(), dec, None, None, is_simulated_override=True)
    else:
        raise HTTPException(status_code=400, detail="Unsupported simulated IoT event")

    return {
        "status": "simulated",
        "is_simulated": True,
        "event": ev,
        "door_state": mqtt_manager.door_status,
        "pir_state": mqtt_manager.pir_status,
        "alarm_active": mqtt_manager.alarm_active,
    }
