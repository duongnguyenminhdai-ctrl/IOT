export const DIAL_START_DEG = -135;
export const DIAL_END_DEG = 135;
export const DIAL_SWEEP_DEG = 270;
export const DIAL_TICK_COUNT = 31;
export const DIAL_CENTER = 130;
export const DIAL_RADIUS = 104;

export const THRESHOLD_MIN = 5;
export const THRESHOLD_MAX = 60;

export function clamp(val, min, max) {
  return Math.min(max, Math.max(min, val));
}

export function valueToRatio(value, min, max) {
  if (max <= min) return 0;
  return clamp((value - min) / (max - min), 0, 1);
}

export function valueToAngleDeg(value, min, max) {
  return DIAL_START_DEG + valueToRatio(value, min, max) * DIAL_SWEEP_DEG;
}

export function polarToCartesian(cx, cy, radius, angleDeg) {
  const rad = ((angleDeg - 90) * Math.PI) / 180;
  return {
    x: cx + radius * Math.cos(rad),
    y: cy + radius * Math.sin(rad),
  };
}

export function pointerOffsetToValue(dx, dy, min, max) {
  const rawDeg = (Math.atan2(dy, dx) * 180) / Math.PI + 90;
  const normalizedDeg = rawDeg > 180 ? rawDeg - 360 : rawDeg;

  if (normalizedDeg > DIAL_END_DEG) return max;
  if (normalizedDeg < DIAL_START_DEG) return min;

  const ratio = (normalizedDeg - DIAL_START_DEG) / DIAL_SWEEP_DEG;
  const rawValue = min + ratio * (max - min);
  return Math.round(clamp(rawValue, min, max));
}

export function describeArcPath(cx, cy, radius, startAngleDeg, endAngleDeg) {
  const sweep = endAngleDeg - startAngleDeg;
  if (sweep <= 0.01) {
    const p = polarToCartesian(cx, cy, radius, startAngleDeg);
    return `M ${p.x.toFixed(2)} ${p.y.toFixed(2)} L ${(p.x + 0.01).toFixed(2)} ${p.y.toFixed(2)}`;
  }
  const start = polarToCartesian(cx, cy, radius, startAngleDeg);
  const end = polarToCartesian(cx, cy, radius, endAngleDeg);
  const largeArcFlag = sweep > 180 ? 1 : 0;
  return `M ${start.x.toFixed(2)} ${start.y.toFixed(2)} A ${radius} ${radius} 0 ${largeArcFlag} 1 ${end.x.toFixed(2)} ${end.y.toFixed(2)}`;
}

export function generateDialTicks(ratio, isActive, count = DIAL_TICK_COUNT) {
  const ticks = [];
  const activeLimit = ratio * (count - 1);

  for (let i = 0; i < count; i++) {
    const t = i / (count - 1);
    const angleDeg = DIAL_START_DEG + t * DIAL_SWEEP_DEG;
    const isMajor = i % 5 === 0;
    const outerR = 83;
    const innerR = isMajor ? 73 : 77;
    const p1 = polarToCartesian(DIAL_CENTER, DIAL_CENTER, innerR, angleDeg);
    const p2 = polarToCartesian(DIAL_CENTER, DIAL_CENTER, outerR, angleDeg);

    ticks.push({
      index: i,
      angleDeg,
      isMajor,
      x1: p1.x,
      y1: p1.y,
      x2: p2.x,
      y2: p2.y,
      active: isActive && i <= activeLimit + 0.001,
    });
  }

  return ticks;
}

export function easeOutCubic(t) {
  return 1 - Math.pow(1 - clamp(t, 0, 1), 3);
}

export function computeSliderFillPercent(value, min = THRESHOLD_MIN, max = THRESHOLD_MAX) {
  const ratio = valueToRatio(value, min, max);
  // Keep rounded pill icon visible on the left even near minimum
  return Math.max(24, ratio * 100);
}

export function formatClock(date) {
  const pad = (n) => String(n).padStart(2, '0');
  return `${pad(date.getHours())}:${pad(date.getMinutes())}:${pad(date.getSeconds())}`;
}
