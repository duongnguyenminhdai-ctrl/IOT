import React from 'react';
import { DoorOpen, DoorClosed, Activity } from 'lucide-react';

export default function SensorStatusCard({ status, dipping, highlighted, introReady }) {
  const doorOpen = status?.door_state === 'OPEN';
  const pirMotion = status?.pir_state === 'MOTION';
  const mqttOnline = status?.mqtt_connected ?? false;
  const cameraOnly = status?.iot_source === 'disabled';
  const hasSensors = mqttOnline || status?.is_simulated;

  return (
    <section
      aria-label="Trạng thái cảm biến ESP32"
      className={[
        'haven-card',
        'haven-appliance-card',
        introReady ? 'is-ready' : '',
        doorOpen ? 'is-door-open' : '',
        dipping ? 'is-dipping' : '',
        highlighted ? 'is-highlighted' : '',
      ]
        .filter(Boolean)
        .join(' ')}
    >
      <div className="haven-card-top">
        <div className="haven-appliance-icons">
          <span
            className={`haven-circle-icon ${doorOpen ? 'is-alert' : 'is-mint'}`}
            title="Cảm biến cửa từ MC-38 (GPIO 14)"
          >
            {doorOpen ? (
              <DoorOpen className="animate-bounce" strokeWidth={2} />
            ) : (
              <DoorClosed strokeWidth={2} />
            )}
          </span>
          <span
            className={`haven-circle-icon ${pirMotion ? 'is-amber' : ''}`}
            title="Cảm biến chuyển động PIR HC-SR501 (GPIO 13)"
          >
            <Activity className={pirMotion ? 'animate-pulse' : ''} strokeWidth={2} />
          </span>
        </div>

        <span className={`haven-mqtt-chip ${mqttOnline ? 'is-online' : 'is-offline'}`}>
          <span className="haven-mqtt-dot" aria-hidden="true" />
          {cameraOnly ? 'Camera' : status?.is_simulated ? 'Mô phỏng' : mqttOnline ? 'MQTT' : 'Offline'}
        </span>
      </div>

      <div className="haven-sensor-bars">
        <div className="haven-sensor-row">
          <span>MC-38 (GPIO 14)</span>
          <strong className={doorOpen ? 'val-alert' : 'val-ok'}>
            {hasSensors ? (doorOpen ? 'ĐANG MỞ' : 'ĐÃ ĐÓNG') : '—'}
          </strong>
        </div>
        <div className="haven-sensor-row">
          <span>PIR (GPIO 13)</span>
          <strong className={pirMotion ? 'val-warn' : 'val-ok'}>
            {hasSensors ? (pirMotion ? 'CHUYỂN ĐỘNG' : 'YÊN TĨNH') : '—'}
          </strong>
        </div>
      </div>

      <div className="haven-card-bottom">
        <div className="haven-card-labels">
          <h3 className="haven-card-title">
            {cameraOnly ? 'Chỉ dùng camera' : hasSensors && doorOpen ? 'Cửa đang mở!' : 'Cảm biến ESP32'}
          </h3>
          <span className="haven-card-sub">
            {cameraOnly ? 'Cảm biến đang tắt' : status?.is_simulated ? 'Dữ liệu mô phỏng' : mqttOnline ? 'Đồng bộ LAN · Cổng 1883' : 'Chưa nối Mosquitto Broker'}
          </span>
        </div>
      </div>
    </section>
  );
}
