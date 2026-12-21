import React, { useRef, useState } from 'react';
import { Timer } from 'lucide-react';
import { clamp, computeSliderFillPercent, THRESHOLD_MIN, THRESHOLD_MAX } from '../utils/dialMath';

export default function ThresholdSliderPill({
  threshold,
  isArmed,
  onChange,
  onCommit,
  onDragStateChange,
  dipping,
  highlighted,
  introReady,
}) {
  const trackRef = useRef(null);
  const draggingRef = useRef(false);
  const latestValRef = useRef(threshold);
  const [isDragging, setIsDragging] = useState(false);

  const computeFromClientX = (clientX) => {
    const el = trackRef.current;
    if (!el) return threshold;
    const rect = el.getBoundingClientRect();
    const ratio = clamp((clientX - rect.left) / rect.width, 0, 1);
    const next = Math.round(THRESHOLD_MIN + ratio * (THRESHOLD_MAX - THRESHOLD_MIN));
    latestValRef.current = next;
    onChange(next);
    return next;
  };

  const handlePointerDown = (e) => {
    draggingRef.current = true;
    setIsDragging(true);
    onDragStateChange(true);
    e.currentTarget.setPointerCapture(e.pointerId);
    computeFromClientX(e.clientX);
  };

  const handlePointerMove = (e) => {
    if (!draggingRef.current) return;
    computeFromClientX(e.clientX);
  };

  const handlePointerUp = (e) => {
    if (!draggingRef.current) return;
    draggingRef.current = false;
    setIsDragging(false);
    onDragStateChange(false);
    if (e.currentTarget.hasPointerCapture(e.pointerId)) {
      e.currentTarget.releasePointerCapture(e.pointerId);
    }
    onCommit(latestValRef.current);
  };

  const handleKeyDown = (e) => {
    let next = threshold;
    if (e.key === 'ArrowRight' || e.key === 'ArrowUp') {
      e.preventDefault();
      next = clamp(threshold + 1, THRESHOLD_MIN, THRESHOLD_MAX);
    } else if (e.key === 'ArrowLeft' || e.key === 'ArrowDown') {
      e.preventDefault();
      next = clamp(threshold - 1, THRESHOLD_MIN, THRESHOLD_MAX);
    } else {
      return;
    }
    onChange(next);
    onCommit(next);
  };

  const visualFill = computeSliderFillPercent(threshold);

  return (
    <div
      ref={trackRef}
      role="slider"
      tabIndex={0}
      aria-label="Ngưỡng thời gian lảng vảng"
      aria-valuemin={THRESHOLD_MIN}
      aria-valuemax={THRESHOLD_MAX}
      aria-valuenow={Math.round(threshold)}
      title="Kéo để chỉnh nhanh ngưỡng lảng vảng (5s - 60s)"
      onPointerDown={handlePointerDown}
      onPointerMove={handlePointerMove}
      onPointerUp={handlePointerUp}
      onPointerCancel={handlePointerUp}
      onKeyDown={handleKeyDown}
      className={[
        'haven-card',
        'haven-slider-pill',
        introReady ? 'is-ready' : '',
        !isArmed ? 'is-disabled' : '',
        isDragging ? 'is-dragging' : '',
        visualFill >= 74 ? 'is-high-fill' : '',
        dipping ? 'is-dipping' : '',
        highlighted ? 'is-highlighted' : '',
      ]
        .filter(Boolean)
        .join(' ')}
    >
      <div
        className="haven-slider-fill"
        style={{ width: `${visualFill}%` }}
        aria-hidden="true"
      />
      <div className="haven-slider-content">
        <span
          className="haven-slider-sun"
          aria-hidden="true"
        >
          <Timer strokeWidth={2.2} />
        </span>
        <span className="haven-slider-value tabular-nums">{Math.round(threshold)}s ROI</span>
      </div>
    </div>
  );
}
