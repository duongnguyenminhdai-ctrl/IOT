import React from 'react';
import { Home, Camera, Timer, Cpu, History } from 'lucide-react';

const RAIL_ITEMS = [
  { id: 'overview', label: 'Tổng quan cửa chính', Icon: Home },
  { id: 'camera', label: 'Camera & Cân chỉnh ROI', Icon: Camera },
  { id: 'dial', label: 'Ngưỡng lảng vảng AI', Icon: Timer },
  { id: 'hardware', label: 'Cảm biến ESP32 & MQTT', Icon: Cpu },
  { id: 'incidents', label: 'Nhật ký & Bằng chứng', Icon: History },
];

export default function IconRail({ activeRail, onSelectRail, introReady }) {
  return (
    <aside
      aria-label="Lối tắt chức năng"
      className={`haven-rail glass ${introReady ? 'is-ready' : ''}`}
    >
      {RAIL_ITEMS.map(({ id, label, Icon }, idx) => {
        const isActive = id === activeRail;
        return (
          <div
            key={id}
            className="haven-rail-slot"
            style={{ transitionDelay: introReady ? `${340 + idx * 55}ms` : '0ms' }}
          >
            <button
              type="button"
              onClick={() => onSelectRail(id)}
              aria-label={label}
              aria-pressed={isActive}
              className={`haven-rail-btn ${isActive ? 'is-active' : ''}`}
            >
              <Icon strokeWidth={1.85} aria-hidden="true" />
            </button>
            <span className="haven-rail-tooltip glass" role="tooltip">
              {label}
            </span>
          </div>
        );
      })}
    </aside>
  );
}
