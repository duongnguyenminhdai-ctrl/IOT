import React from 'react';
import { DoorClosed, Activity, Monitor, Volume2, Zap, AlertTriangle, Radio } from 'lucide-react';

const PINOUT_LIST = [
  {
    name: 'Cảm biến cửa từ MC-38',
    pin: 'GPIO 14',
    mode: 'INPUT_PULLUP · Interrupt CHANGE',
    desc: 'Phát hiện đóng/mở cánh cửa tức thời (< 10ms).',
    Icon: DoorClosed,
  },
  {
    name: 'Cảm biến PIR HC-SR501',
    pin: 'GPIO 13',
    mode: 'INPUT · 5V VIN',
    desc: 'Phát hiện chuyển động thân nhiệt ngoài cửa.',
    Icon: Activity,
  },
  {
    name: 'OLED 0.96" SSD1306',
    pin: 'GPIO 21 / 22',
    mode: 'I2C Bus (0x3C)',
    desc: 'Hiển thị IP WiFi, MQTT, Mode và bộ đếm báo động.',
    Icon: Monitor,
  },
  {
    name: 'Active Buzzer 5V',
    pin: 'GPIO 27',
    mode: 'OUTPUT',
    desc: 'Phát âm thanh báo động ngắt quãng không blocking.',
    Icon: Volume2,
  },
  {
    name: 'Module Relay 5V 1-Kênh',
    pin: 'GPIO 26',
    mode: 'OUTPUT (Active LOW)',
    desc: 'Đóng ngắt đèn cảnh báo phụ hoặc chốt khóa điện.',
    Icon: Zap,
  },
  {
    name: 'Nút nhấn khẩn Panic',
    pin: 'GPIO 15',
    mode: 'INPUT_PULLUP · Debounce 50ms',
    desc: 'Kích hoạt báo động khẩn cấp tại chỗ từ trong nhà.',
    Icon: AlertTriangle,
  },
];

const MQTT_TOPICS = [
  { topic: 'home/sensor/door', dir: 'ESP32 → Server', sample: '"OPEN" / "CLOSED"' },
  { topic: 'home/sensor/pir', dir: 'ESP32 → Server', sample: '"MOTION" / "STILL"' },
  { topic: 'home/actuator/alarm', dir: 'Hai chiều · QoS 1', sample: '{"alarm":"ON" | "OFF"}' },
  { topic: 'home/system/mode', dir: 'Hai chiều · Retain', sample: '"ARMED" / "DISARMED"' },
];

export default function HardwareView({ status }) {
  const mqttOnline = status?.mqtt_connected ?? false;

  return (
    <div className="haven-subview">
      <div className="haven-subview-header">
        <div>
          <h2 className="haven-subview-title">Phần cứng ESP32 DevKit V1 &amp; MQTT</h2>
          <p className="haven-subview-sub">
            Ánh xạ chân GPIO (bản 38 chân) và hợp đồng giao tiếp qua Mosquitto Broker cổng 1883
          </p>
        </div>

        <span className={`haven-mqtt-chip ${mqttOnline ? 'is-online' : 'is-offline'}`} style={{ fontSize: '1.25rem', padding: '0.55rem 1.3rem' }}>
          <Radio className="w-4 h-4" />
          <span>Mosquitto: {mqttOnline ? 'Đang kết nối' : 'Ngắt kết nối'}</span>
        </span>
      </div>

      <div className="haven-hw-grid">
        {PINOUT_LIST.map(({ name, pin, mode, desc, Icon }) => (
          <div key={pin} className="haven-hw-tile">
            <div className="haven-hw-tile-top">
              <span className="haven-circle-icon is-mint" style={{ width: '3.8rem', height: '3.8rem' }}>
                <Icon className="w-5 h-5" />
              </span>
              <span className="haven-hw-pin">{pin}</span>
            </div>
            <h3 className="haven-hw-name">{name}</h3>
            <p className="haven-hw-mode">{mode}</p>
            <p className="haven-hw-desc">{desc}</p>
          </div>
        ))}
      </div>

      <div>
        <h3 className="haven-hw-name" style={{ marginBottom: '1rem', fontSize: '1.65rem' }}>
          Hợp đồng MQTT Topics Contract
        </h3>
        <div className="haven-mqtt-grid">
          {MQTT_TOPICS.map((t) => (
            <div key={t.topic} className="haven-topic-card">
              <div>
                <div className="haven-topic-name">{t.topic}</div>
                <div className="haven-topic-meta">{t.dir}</div>
              </div>
              <span className="haven-hw-pin haven-topic-sample">{t.sample}</span>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
