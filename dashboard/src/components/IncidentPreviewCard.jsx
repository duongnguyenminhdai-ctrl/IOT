import React, { useEffect, useState } from 'react';
import { ShieldCheck, AlertTriangle, ChevronLeft, ChevronRight, History } from 'lucide-react';

function getEventMeta(type) {
  switch (type) {
    case 'LOITERING':
      return { label: 'Lảng vảng trước cửa', isAlert: true };
    case 'DOOR_BREACH':
      return { label: 'Cạy mở cửa trái phép', isAlert: true };
    case 'MANUAL_ALARM':
      return { label: 'Báo động khẩn cấp', isAlert: true };
    default:
      return { label: type || 'Sự cố an ninh', isAlert: true };
  }
}

export default function IncidentPreviewCard({
  incidents,
  alarmActive,
  onOpenAllLogs,
  onOpenSnapshot,
  onMarkRead,
  dipping,
  introReady,
}) {
  const [index, setIndex] = useState(0);
  const [transitionKey, setTransitionKey] = useState(0);
  const [imgError, setImgError] = useState(false);

  const total = incidents?.length || 0;
  const safeIdx = total > 0 ? Math.min(index, total - 1) : 0;
  const current = total > 0 ? incidents[safeIdx] : null;

  useEffect(() => {
    setIndex(0);
  }, [total]);

  useEffect(() => {
    setImgError(false);
  }, [current?.snapshot_url]);

  const handleStep = (delta) => {
    if (total <= 1) return;
    setIndex((prev) => (prev + delta + total) % total);
    setTransitionKey((k) => k + 1);
  };

  const progressPct = total > 0 ? ((safeIdx + 1) / total) * 100 : 100;
  const meta = current ? getEventMeta(current.event_type) : null;

  return (
    <section
      aria-label="Sự cố gần đây"
      className={[
        'haven-card',
        'haven-music-card',
        introReady ? 'is-ready' : '',
        dipping ? 'is-dipping' : '',
      ]
        .filter(Boolean)
        .join(' ')}
    >
      <div className="haven-incident-top-row">
        <button
          type="button"
          onClick={() => {
            if (current) onMarkRead?.(current.id);
            if (current?.snapshot_url) onOpenSnapshot(current);
          }}
          aria-label={current?.snapshot_url ? 'Mở ảnh bằng chứng sự cố' : 'Trạng thái an toàn'}
          className="haven-music-art-frame"
        >
          {current?.snapshot_url && !imgError ? (
            <img
              key={`snap-${current.id}-${transitionKey}`}
              src={current.snapshot_url}
              alt="Ảnh bằng chứng sự cố"
              onError={() => setImgError(true)}
              className={`haven-music-art ${transitionKey > 0 ? 'haven-art-wipe' : ''}`}
            />
          ) : (
            <div className={`haven-music-art-fallback ${current ? 'is-alert' : ''}`}>
              {current ? <AlertTriangle strokeWidth={2} /> : <ShieldCheck strokeWidth={2} />}
              <span>{current ? meta.label : 'An toàn'}</span>
            </div>
          )}
        </button>

        <div className="haven-incident-meta">
          <div className="haven-music-top">
            <span className="haven-now-chip">
              <span className={`haven-note-badge ${alarmActive || current ? 'is-alert' : ''}`} aria-hidden="true">
                {current ? <AlertTriangle strokeWidth={2.2} /> : <ShieldCheck strokeWidth={2.2} />}
              </span>
              <span>{alarmActive ? 'Báo động' : current ? 'Sự cố' : 'Ổn định'}</span>
              {alarmActive && (
                <span className="haven-eq is-playing" aria-hidden="true">
                  <i />
                  <i />
                  <i />
                </span>
              )}
            </span>
            <span className="haven-music-time tabular-nums">
              {current ? current.timestamp.slice(11) : `${total} bản ghi`}
            </span>
          </div>

          <div className="haven-music-info">
            <h3 key={`inc-title-${current?.id || 'none'}-${transitionKey}`} className="haven-music-title haven-roll-in">
              {current ? meta.label : 'Chưa có xâm nhập'}
            </h3>
            <p className="haven-music-artist">
              {current
                ? `${current.description || 'Cảnh báo tự động'}${current.dwell_time ? ` · ${current.dwell_time.toFixed(1)}s` : ''}`
                : 'Cảm biến & ROI hoạt động tốt'}
            </p>
          </div>
        </div>
      </div>

      <div className="haven-incident-bottom-row">
        <div className="haven-music-progress" aria-hidden="true">
          <div
            className={`haven-music-progress-fill ${current ? 'is-alert' : ''}`}
            style={{ width: `${progressPct}%` }}
          />
        </div>

        <div className="haven-music-controls">
          <button
            type="button"
            onClick={() => handleStep(-1)}
            disabled={total <= 1}
            aria-label="Sự cố trước"
            className="haven-music-btn"
          >
            <ChevronLeft />
          </button>

          <button
            type="button"
            onClick={onOpenAllLogs}
            className="haven-open-logs-btn"
          >
            <History className="w-4 h-4" strokeWidth={2.2} />
            <span>Xem nhật ký ({total})</span>
          </button>

          <button
            type="button"
            onClick={() => handleStep(1)}
            disabled={total <= 1}
            aria-label="Sự cố tiếp theo"
            className="haven-music-btn"
          >
            <ChevronRight />
          </button>
        </div>
      </div>
    </section>
  );
}
