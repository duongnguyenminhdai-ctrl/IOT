from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session
from app.database import get_db
from app.models import DeviceState
from app.mqtt_client import mqtt_manager
from app.services.loitering_engine import loitering_engine

router = APIRouter(prefix="/api/system", tags=["System"])

class ThresholdPayload(BaseModel):
    seconds: float

@router.get("/status")
def get_system_status():
    """Returns real-time states of sensors, actuators, and AI threshold."""
    return {
        "is_armed": mqtt_manager.is_armed,
        "alarm_active": mqtt_manager.alarm_active,
        "door_state": mqtt_manager.door_status,
        "pir_state": mqtt_manager.pir_status,
        "mqtt_connected": mqtt_manager.is_connected,
        "loitering_threshold": loitering_engine.loitering_threshold
    }

@router.post("/threshold")
def set_loitering_threshold(payload: ThresholdPayload):
    """Updates live YOLOv8 loitering dwell-time threshold in seconds (5s - 60s)."""
    if payload.seconds < 5 or payload.seconds > 60:
        raise HTTPException(status_code=400, detail="Ngưỡng lảng vảng phải nằm trong khoảng 5 đến 60 giây.")
    loitering_engine.loitering_threshold = float(payload.seconds)
    return {"status": "success", "loitering_threshold": loitering_engine.loitering_threshold}

@router.post("/arm")
def arm_system():
    """Sets system into ARMED mode."""
    mqtt_manager.publish_mode(armed=True)
    return {"status": "success", "mode": "ARMED"}

@router.post("/disarm")
def disarm_system():
    """Disarms system and silences any active alarm."""
    mqtt_manager.publish_mode(armed=False)
    mqtt_manager.publish_alarm("OFF")
    return {"status": "success", "mode": "DISARMED"}

@router.post("/mute-alarm")
def mute_alarm():
    """Mutes the active alarm buzzer and relay."""
    mqtt_manager.publish_alarm("OFF")
    return {"status": "success", "alarm": "OFF"}

@router.post("/trigger-alarm")
def manual_trigger_alarm():
    """Manually sounds the alarm."""
    mqtt_manager.trigger_alarm(
        event_type="MANUAL_ALARM",
        description="Báo động được kích hoạt thủ công từ Dashboard!"
    )
    return {"status": "success", "alarm": "ON"}

