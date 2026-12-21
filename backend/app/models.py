from datetime import datetime
from sqlalchemy import Column, Integer, String, Float, DateTime, Boolean
from app.database import Base


class Incident(Base):
    __tablename__ = "incidents"

    id = Column(Integer, primary_key=True, index=True)
    timestamp = Column(DateTime, default=datetime.now, index=True)
    event_type = Column(String(50), nullable=False, index=True)
    description = Column(String(255), nullable=True)
    snapshot_path = Column(String(255), nullable=True)
    person_id = Column(Integer, nullable=True)
    dwell_time = Column(Float, nullable=True)

    # V2 Event Lifecycle & Simulation Isolation fields (all nullable for backward compatibility)
    event_uid = Column(String(64), nullable=True, index=True)
    alert_level = Column(String(32), nullable=True)
    peak_score = Column(Float, nullable=True)
    reason_code = Column(String(120), nullable=True)
    is_simulated = Column(Boolean, default=False, nullable=True)
    resolved_at = Column(DateTime, nullable=True)


class DeviceState(Base):
    __tablename__ = "device_states"

    id = Column(Integer, primary_key=True, default=1)
    is_armed = Column(Boolean, default=True)
    is_alarm_active = Column(Boolean, default=False)
    door_state = Column(String(20), default="CLOSED")
    pir_state = Column(String(20), default="STILL")
    updated_at = Column(DateTime, default=datetime.now, onupdate=datetime.now)
