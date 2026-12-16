/**
 * Exact letterbox/pillarbox geometry mapping for CSS `object-contain` video streams.
 * Prevents ROI calibration coordinate drift when container aspect ratio differs from camera frame.
 */

export function computeContainedImageRect(naturalWidth, naturalHeight, boxWidth, boxHeight) {
  if (
    !Number.isFinite(naturalWidth) ||
    !Number.isFinite(naturalHeight) ||
    !Number.isFinite(boxWidth) ||
    !Number.isFinite(boxHeight) ||
    naturalWidth <= 0 ||
    naturalHeight <= 0 ||
    boxWidth <= 0 ||
    boxHeight <= 0
  ) {
    return null;
  }

  const scale = Math.min(boxWidth / naturalWidth, boxHeight / naturalHeight);
  const renderedWidth = naturalWidth * scale;
  const renderedHeight = naturalHeight * scale;
  const offsetX = (boxWidth - renderedWidth) / 2;
  const offsetY = (boxHeight - renderedHeight) / 2;

  return {
    scale,
    renderedWidth,
    renderedHeight,
    offsetX,
    offsetY,
  };
}

export function mapClickToNormalizedROI(clickX, clickY, naturalWidth, naturalHeight, boxWidth, boxHeight) {
  const rect = computeContainedImageRect(naturalWidth, naturalHeight, boxWidth, boxHeight);
  if (!rect) {
    return null;
  }

  const localX = clickX - rect.offsetX;
  const localY = clickY - rect.offsetY;

  // Reject clicks falling outside the actual rendered video area (inside black letterbox/pillarbox bars)
  const eps = 1e-6;
  if (
    localX < -eps ||
    localY < -eps ||
    localX > rect.renderedWidth + eps ||
    localY > rect.renderedHeight + eps
  ) {
    return null;
  }

  const xPct = Math.max(0, Math.min(1, localX / rect.renderedWidth));
  const yPct = Math.max(0, Math.min(1, localY / rect.renderedHeight));

  return [Number(xPct.toFixed(4)), Number(yPct.toFixed(4))];
}

export function mapNormalizedROIToContainerPx(xPct, yPct, naturalWidth, naturalHeight, boxWidth, boxHeight) {
  const rect = computeContainedImageRect(naturalWidth, naturalHeight, boxWidth, boxHeight);
  if (!rect || !Number.isFinite(xPct) || !Number.isFinite(yPct)) {
    return null;
  }
  const clampedX = Math.max(0, Math.min(1, xPct));
  const clampedY = Math.max(0, Math.min(1, yPct));
  return [
    rect.offsetX + clampedX * rect.renderedWidth,
    rect.offsetY + clampedY * rect.renderedHeight,
  ];
}

export function normalizeSystemStatusPayload(raw) {
  const payload = raw && typeof raw === 'object' ? raw : {};
  return {
    is_armed: Boolean(payload.is_armed),
    alarm_active: Boolean(payload.alarm_active),
    door_state: payload.door_state ?? 'UNKNOWN',
    pir_state: payload.pir_state ?? 'UNKNOWN',
    mqtt_connected: Boolean(payload.mqtt_connected),
    ai_fps: Number.isFinite(payload.ai_fps) ? payload.ai_fps : 0,
    ai_inference_ms: Number.isFinite(payload.ai_inference_ms) ? payload.ai_inference_ms : 0,
    engine_mode: payload.engine_mode ?? 'M0',
    score_source: payload.score_source ?? 'dwell_rule',
    camera_health: payload.camera_health ?? 'CAMERA_NORMAL',
    active_alert_level: payload.active_alert_level ?? (payload.alarm_active ? 'ALARM' : 'NORMAL'),
    current_risk_score: Number.isFinite(payload.current_risk_score) ? payload.current_risk_score : 0,
    is_simulated: Boolean(payload.is_simulated),
    fallback_reason: payload.fallback_reason ?? null,
  };
}
