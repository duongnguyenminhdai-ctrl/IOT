import json
import os
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import numpy as np
import pytest


class FakeTensor:
    def __init__(self, values):
        self._arr = np.array(values, dtype=np.float32)

    def cpu(self):
        return self

    def numpy(self):
        return self._arr

    def item(self):
        return float(self._arr.reshape(-1)[0])

    def __getitem__(self, idx):
        return FakeTensor(self._arr[idx])


class FakeBox:
    def __init__(self, track_id: int, xyxy, conf: float = 0.88):
        self.id = FakeTensor([track_id])
        self.xyxy = FakeTensor([xyxy])
        self.conf = FakeTensor([conf])


class FakeResult:
    def __init__(self, boxes):
        self.boxes = boxes


def test_roi_persistence_saves_and_reloads_across_restarts(tmp_path):
    """Calibrated ROI polygon must persist to disk and survive resolution changes."""
    from app.services.loitering_engine import LoiteringEngine

    roi_file = tmp_path / "roi_config.json"
    custom_points = [(0.15, 0.20), (0.85, 0.20), (0.90, 0.92), (0.10, 0.92)]

    with patch("app.services.loitering_engine.YOLO") as mock_yolo:
        mock_yolo.return_value = MagicMock()
        engine1 = LoiteringEngine(roi_config_path=str(roi_file))
        engine1.save_roi_percent(custom_points, persist=True)

        assert roi_file.exists()
        saved_data = json.loads(roi_file.read_text(encoding="utf-8"))
        assert [tuple(p) for p in saved_data["points"]] == custom_points

        # New engine instance loads persisted ROI automatically
        engine2 = LoiteringEngine(roi_config_path=str(roi_file))
        assert [tuple(p) for p in engine2.current_roi_percent] == custom_points

        # Resolution change preserves custom ROI instead of resetting to DEFAULT_ROI_PERCENT
        engine2.model.track.return_value = [FakeResult([])]
        frame_1080p = np.zeros((1080, 1920, 3), dtype=np.uint8)
        engine2.process_frame(frame_1080p)
        assert [tuple(p) for p in engine2.current_roi_percent] == custom_points
        assert engine2.roi_polygon[0].tolist() == [int(0.15 * 1920), int(0.20 * 1080)]


def test_loitering_does_not_trigger_alarm_when_disarmed(tmp_path):
    """Standing inside ROI > threshold must NOT trigger alarm while system is DISARMED."""
    from app.services.loitering_engine import LoiteringEngine

    roi_file = tmp_path / "roi_config.json"
    with patch("app.services.loitering_engine.YOLO") as mock_yolo, \
         patch("app.services.loitering_engine.mqtt_manager") as mock_mqtt:
        mock_model = MagicMock()
        # Person standing at center bottom inside ROI (x=640, y2=600 on 1280x720)
        mock_model.track.return_value = [FakeResult([FakeBox(1, [580, 300, 700, 600])])]
        mock_yolo.return_value = mock_model

        engine = LoiteringEngine(roi_config_path=str(roi_file))
        engine.loitering_threshold = 5.0
        engine.alarm_cooldown = 1.0
        frame = np.zeros((720, 1280, 3), dtype=np.uint8)

        # System is DISARMED
        mock_mqtt.is_armed = False
        mock_mqtt.alarm_active = False
        mock_mqtt.door_status = "CLOSED"
        mock_mqtt.pir_status = "STILL"

        with patch("app.services.loitering_engine.time.time", side_effect=[100.0, 106.5]):
            engine.process_frame(frame)
            engine.process_frame(frame)

        mock_mqtt.trigger_alarm.assert_not_called()

        # Once ARMED, continuing to loiter triggers the alarm immediately
        mock_mqtt.is_armed = True
        with patch("app.services.loitering_engine.time.time", return_value=107.0), \
             patch("app.services.loitering_engine.cv2.imwrite", return_value=True):
            engine.process_frame(frame)

        mock_mqtt.trigger_alarm.assert_called_once()
        kwargs = mock_mqtt.trigger_alarm.call_args.kwargs
        assert kwargs["event_type"] == "LOITERING"
        assert kwargs["person_id"] == 1
        assert kwargs["dwell_time"] >= 5.0


def test_engine_metrics_and_ascii_safe_overlay(tmp_path):
    """LoiteringEngine exposes FPS, inference_ms, device info and avoids non-ASCII OpenCV text."""
    import inspect
    from app.services.loitering_engine import LoiteringEngine

    source = inspect.getsource(LoiteringEngine._render_overlays)
    assert "⚠️" not in source, "OpenCV cv2.putText cannot render Unicode warning emoji"

    roi_file = tmp_path / "roi_config.json"
    with patch("app.services.loitering_engine.YOLO") as mock_yolo:
        mock_model = MagicMock()
        mock_model.track.return_value = [FakeResult([])]
        mock_yolo.return_value = mock_model

        engine = LoiteringEngine(roi_config_path=str(roi_file))
        frame = np.zeros((720, 1280, 3), dtype=np.uint8)
        engine.process_frame(frame)

        metrics = engine.get_metrics()
        assert "fps" in metrics and metrics["fps"] >= 0.0
        assert "inference_ms" in metrics and metrics["inference_ms"] >= 0.0
        assert "device" in metrics
        assert "roi_points" in metrics


def test_telegram_notifier_records_latency_ms(tmp_path):
    """TelegramNotifier measures HTTP round-trip latency in milliseconds."""
    from app.telegram_notifier import TelegramNotifier

    snap = tmp_path / "snap.jpg"
    snap.write_bytes(b"\xff\xd8\xff\xd9")

    notifier = TelegramNotifier()
    notifier.enabled = True
    notifier.bot_token = "123456:TEST_TOKEN"
    notifier.chat_id = "-100999999"

    fake_resp = SimpleNamespace(status_code=200, text='{"ok":true}')
    with patch("app.telegram_notifier.requests.post", return_value=fake_resp):
        result = notifier.send_alert("Test alert", str(snap))

    assert result is True
    assert notifier.last_latency_ms is not None
    assert notifier.last_latency_ms >= 0.0


def test_hardware_panic_button_logs_incident_and_captures_snapshot(tmp_path):
    """ESP32 hardware PANIC_BUTTON MQTT payload logs an Incident with webcam snapshot without re-publishing loop."""
    from app.mqtt_client import MQTTManager

    manager = MQTTManager()
    dummy_frame = np.zeros((480, 640, 3), dtype=np.uint8)

    msg = SimpleNamespace(
        topic="home/actuator/alarm",
        payload=b'{"alarm":"ON","reason":"PANIC_BUTTON"}'
    )

    with patch.object(manager, "_update_db_state"), \
         patch.object(manager, "record_incident_and_notify") as mock_record:
        manager._on_message(None, None, msg)

    assert manager.alarm_active is True
    mock_record.assert_called_once()
    call_kwargs = mock_record.call_args.kwargs
    assert call_kwargs["event_type"] == "PANIC_BUTTON"


def test_api_roi_and_system_metrics_endpoints():
    """FastAPI exposes GET /api/stream/roi, GET /api/system/metrics, and AI telemetry in /api/system/status."""
    from fastapi.testclient import TestClient
    from app.main import app

    client = TestClient(app, raise_server_exceptions=True)

    res_roi = client.get("/api/stream/roi")
    assert res_roi.status_code == 200
    body_roi = res_roi.json()
    assert "points" in body_roi and len(body_roi["points"]) >= 3

    res_status = client.get("/api/system/status")
    assert res_status.status_code == 200
    body_status = res_status.json()
    assert "ai_fps" in body_status
    assert "ai_device" in body_status

    res_metrics = client.get("/api/system/metrics")
    assert res_metrics.status_code == 200
    body_metrics = res_metrics.json()
    assert "vision" in body_metrics
    assert "telegram_last_latency_ms" in body_metrics


def test_trigger_alarm_does_not_block_video_loop_on_slow_telegram():
    """Slow Telegram network (e.g. 2-5s RTT) must NOT block trigger_alarm / video inference thread."""
    import time
    from app.mqtt_client import MQTTManager

    manager = MQTTManager()

    def slow_send(*args, **kwargs):
        time.sleep(0.5)
        return True

    with patch.object(manager, "publish_alarm"), \
         patch.object(manager, "_capture_event_snapshot", return_value=None), \
         patch("app.mqtt_client.SessionLocal") as mock_db_cls, \
         patch("app.mqtt_client.telegram_notifier.send_alert", side_effect=slow_send):
        mock_db_cls.return_value = MagicMock()
        t0 = time.perf_counter()
        manager.trigger_alarm(event_type="LOITERING", description="Test non-blocking")
        elapsed_ms = (time.perf_counter() - t0) * 1000.0

    # Must return in well under 150ms even though Telegram takes 500ms
    assert elapsed_ms < 150.0, f"trigger_alarm blocked for {elapsed_ms:.1f}ms!"


