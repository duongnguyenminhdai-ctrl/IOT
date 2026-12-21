import React, { useEffect, useId, useRef, useState } from 'react';
import { Settings, Power } from 'lucide-react';
import {
  DIAL_CENTER,
  DIAL_END_DEG,
  DIAL_RADIUS,
  DIAL_START_DEG,
  THRESHOLD_MIN,
  THRESHOLD_MAX,
  describeArcPath,
  easeOutCubic,
  generateDialTicks,
  pointerOffsetToValue,
  polarToCartesian,
  valueToAngleDeg,
  valueToRatio,
} from '../utils/dialMath';

export default function SecurityDialCard({
  threshold,
  isArmed,
  alarmActive,
  onChangeThreshold,
  onCommitThreshold,
  onToggleArm,
  onOpenSettings,
  onDragStateChange,
  dipping,
  highlighted,
  introReady,
}) {
  const uid = useId().replace(/:/g, '');
  const svgRef = useRef(null);
  const draggingRef = useRef(false);
  const latestValRef = useRef(threshold);

  const [displayVal, setDisplayVal] = useState(threshold);
  const displayValRef = useRef(threshold);
  const animFrameRef = useRef(null);

  useEffect(() => {
    if (draggingRef.current) {
      displayValRef.current = threshold;
      setDisplayVal(threshold);
      return;
    }

    const from = displayValRef.current;
    const to = threshold;
    if (Math.abs(from - to) < 0.05) {
      displayValRef.current = to;
      setDisplayVal(to);
      return;
    }

    if (animFrameRef.current !== null) {
      cancelAnimationFrame(animFrameRef.current);
    }

    const duration = 680;
    const startTime = performance.now();

    const step = (now) => {
      const t = Math.min(1, (now - startTime) / duration);
      const next = from + (to - from) * easeOutCubic(t);
      displayValRef.current = next;
      setDisplayVal(next);
      if (t < 1) {
        animFrameRef.current = requestAnimationFrame(step);
      } else {
        animFrameRef.current = null;
      }
    };

    animFrameRef.current = requestAnimationFrame(step);
    return () => {
      if (animFrameRef.current !== null) {
        cancelAnimationFrame(animFrameRef.current);
      }
    };
  }, [threshold]);

  const updateFromPointer = (clientX, clientY) => {
    const svg = svgRef.current;
    if (!svg) return;
    const rect = svg.getBoundingClientRect();
    const cx = rect.left + rect.width / 2;
    const cy = rect.top + rect.height / 2;
    const nextVal = pointerOffsetToValue(
      clientX - cx,
      clientY - cy,
      THRESHOLD_MIN,
      THRESHOLD_MAX
    );
    latestValRef.current = nextVal;
    displayValRef.current = nextVal;
    setDisplayVal(nextVal);
    onChangeThreshold(nextVal);
  };

  const handlePointerDown = (e) => {
    const svg = svgRef.current;
    if (!svg) return;
    const rect = svg.getBoundingClientRect();
    const dx = e.clientX - (rect.left + rect.width / 2);
    const dy = e.clientY - (rect.top + rect.height / 2);
    if (Math.hypot(dx, dy) < rect.width * 0.16) return;

    draggingRef.current = true;
    onDragStateChange?.(true);
    e.currentTarget.setPointerCapture(e.pointerId);
    updateFromPointer(e.clientX, e.clientY);
  };

  const handlePointerMove = (e) => {
    if (!draggingRef.current) return;
    updateFromPointer(e.clientX, e.clientY);
  };

  const handlePointerUp = (e) => {
    if (!draggingRef.current) return;
    draggingRef.current = false;
    onDragStateChange?.(false);
    if (e.currentTarget.hasPointerCapture(e.pointerId)) {
      e.currentTarget.releasePointerCapture(e.pointerId);
    }
    onCommitThreshold(latestValRef.current);
  };

  const handleKeyDown = (e) => {
    let next = threshold;
    if (e.key === 'ArrowRight' || e.key === 'ArrowUp') {
      e.preventDefault();
      next = Math.min(THRESHOLD_MAX, threshold + 1);
    } else if (e.key === 'ArrowLeft' || e.key === 'ArrowDown') {
      e.preventDefault();
      next = Math.max(THRESHOLD_MIN, threshold - 1);
    } else {
      return;
    }
    onChangeThreshold(next);
    onCommitThreshold(next);
  };

  const roundedDisplay = Math.round(displayVal);
  const ratio = valueToRatio(displayVal, THRESHOLD_MIN, THRESHOLD_MAX);
  const valueAngle = valueToAngleDeg(displayVal, THRESHOLD_MIN, THRESHOLD_MAX);
  const trackPath = describeArcPath(DIAL_CENTER, DIAL_CENTER, DIAL_RADIUS, DIAL_START_DEG, DIAL_END_DEG);
  const valuePath = describeArcPath(DIAL_CENTER, DIAL_CENTER, DIAL_RADIUS, DIAL_START_DEG, valueAngle);
  const knobPos = polarToCartesian(DIAL_CENTER, DIAL_CENTER, DIAL_RADIUS, valueAngle);
  const ticks = generateDialTicks(ratio, isArmed || alarmActive);

  const statusTone = alarmActive ? 'is-alarm' : isArmed ? 'is-armed' : 'is-off';
  const statusLabel = alarmActive
    ? 'BÁO ĐỘNG ĐANG HÚ'
    : isArmed
      ? 'Đang cảnh giới'
      : 'Tạm tắt bảo vệ';

  const gradId = alarmActive ? `dial-alert-${uid}` : `dial-mint-${uid}`;

  return (
    <section
      aria-label="Điều chỉnh ngưỡng lảng vảng AI"
      className={[
        'haven-card',
        'haven-dial-card',
        introReady ? 'is-ready' : '',
        !isArmed && !alarmActive ? 'is-off' : '',
        dipping ? 'is-dipping' : '',
        highlighted ? 'is-highlighted' : '',
      ]
        .filter(Boolean)
        .join(' ')}
    >
      <div className="haven-dial-header">
        <div className="haven-dial-heading-group">
          <h2 className="haven-dial-title tabular-nums">
            Ngưỡng lảng vảng · {roundedDisplay}s
          </h2>
          <div className={`haven-status-chip ${statusTone}`}>
            <span className="haven-status-dot" aria-hidden="true" />
            <span>{statusLabel}</span>
          </div>
        </div>
        <button
          type="button"
          onClick={onOpenSettings}
          aria-label="Mở cấu hình phần cứng ESP32 và MQTT"
          title="Xem sơ đồ chân ESP32 & MQTT"
          className="haven-dial-gear"
        >
          <Settings strokeWidth={1.85} aria-hidden="true" />
        </button>
      </div>

      <div className="haven-dial-stage">
        <svg
          ref={svgRef}
          viewBox="0 0 260 260"
          role="slider"
          tabIndex={0}
          aria-label="Ngưỡng thời gian đứng trong vùng ROI (giây)"
          aria-valuemin={THRESHOLD_MIN}
          aria-valuemax={THRESHOLD_MAX}
          aria-valuenow={roundedDisplay}
          aria-valuetext={`${roundedDisplay} giây`}
          onPointerDown={handlePointerDown}
          onPointerMove={handlePointerMove}
          onPointerUp={handlePointerUp}
          onPointerCancel={handlePointerUp}
          onKeyDown={handleKeyDown}
          className={`haven-dial-svg ${!isArmed && !alarmActive ? 'is-off' : ''}`}
        >
          <defs>
            <linearGradient id={`dial-mint-${uid}`} x1="0%" y1="100%" x2="100%" y2="0%">
              <stop offset="0%" stopColor="#3cc4b4" />
              <stop offset="52%" stopColor="#8ef0d6" />
              <stop offset="100%" stopColor="#e3fbb0" />
            </linearGradient>
            <linearGradient id={`dial-alert-${uid}`} x1="0%" y1="100%" x2="100%" y2="0%">
              <stop offset="0%" stopColor="#e11d48" />
              <stop offset="52%" stopColor="#fb7185" />
              <stop offset="100%" stopColor="#ffd1c7" />
            </linearGradient>
            <filter id={`dial-glow-${uid}`} x="-25%" y="-25%" width="150%" height="150%">
              <feGaussianBlur stdDeviation="7" />
            </filter>
          </defs>

          <path
            d={trackPath}
            fill="none"
            className="haven-dial-track"
            strokeWidth="22"
            strokeLinecap="round"
          />

          {(isArmed || alarmActive) && (
            <path
              d={valuePath}
              fill="none"
              stroke={`url(#${gradId})`}
              strokeWidth="22"
              strokeLinecap="round"
              opacity="0.52"
              filter={`url(#dial-glow-${uid})`}
            />
          )}

          <path
            d={valuePath}
            fill="none"
            stroke={isArmed || alarmActive ? `url(#${gradId})` : 'var(--dial-off-arc)'}
            strokeWidth="22"
            strokeLinecap="round"
          />

          <g>
            {ticks.map((tick) => (
              <line
                key={tick.index}
                x1={tick.x1}
                y1={tick.y1}
                x2={tick.x2}
                y2={tick.y2}
                className={tick.active ? 'haven-dial-tick is-active' : 'haven-dial-tick'}
                strokeWidth={tick.isMajor ? 2 : 1.35}
                strokeLinecap="round"
              />
            ))}
          </g>

          <circle
            cx={knobPos.x}
            cy={knobPos.y}
            r="9.5"
            fill={isArmed || alarmActive ? '#ffffff' : 'rgba(255,255,255,0.65)'}
            stroke="rgba(15, 33, 28, 0.16)"
            strokeWidth="1.5"
            className="haven-dial-knob"
          />
        </svg>

        <button
          type="button"
          onClick={onToggleArm}
          aria-pressed={isArmed}
          aria-label={isArmed ? 'Tắt chế độ bảo vệ' : 'Kích hoạt chế độ bảo vệ'}
          title={isArmed ? 'Nhấn để Tắt bảo vệ (DISARM)' : 'Nhấn để Bật bảo vệ (ARM)'}
          className={`haven-dial-power ${alarmActive ? 'is-alarm' : isArmed ? 'is-on' : ''}`}
        >
          <Power strokeWidth={2.2} aria-hidden="true" />
        </button>

        <div className="haven-dial-readout" aria-hidden="true">
          <span className="haven-dial-big tabular-nums">{roundedDisplay}s</span>
          <span className="haven-dial-sub">Thời gian đứng trong vùng ROI</span>
        </div>
      </div>
    </section>
  );
}
