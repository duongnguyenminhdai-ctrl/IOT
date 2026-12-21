import React, { useRef, useState } from 'react';
import { BellRing, VolumeX, Loader2 } from 'lucide-react';

export default function AlarmPillCard({
  alarmActive,
  busy,
  onMute,
  onPanic,
  dipping,
  highlighted,
  introReady,
}) {
  const pillRef = useRef(null);
  const [ripple, setRipple] = useState(null);

  const handlePress = (e) => {
    if (busy) return;
    const rect = pillRef.current?.getBoundingClientRect();
    if (rect) {
      const x = e.clientX ? e.clientX - rect.left : rect.width - 28;
      const y = e.clientY ? e.clientY - rect.top : rect.height / 2;
      setRipple({ id: Date.now(), x, y, mint: alarmActive });
    }
    if (alarmActive) {
      onMute();
    } else {
      onPanic();
    }
  };

  return (
    <div
      ref={pillRef}
      className={[
        'haven-card',
        'haven-scene-pill',
        introReady ? 'is-ready' : '',
        alarmActive ? 'is-alarm' : '',
        dipping ? 'is-dipping' : '',
        highlighted ? 'is-highlighted' : '',
      ]
        .filter(Boolean)
        .join(' ')}
    >
      {ripple && (
        <span
          key={ripple.id}
          className={`haven-scene-ripple ${ripple.mint ? 'is-mint' : ''}`}
          style={{ left: `${ripple.x}px`, top: `${ripple.y}px` }}
          aria-hidden="true"
        />
      )}

      <div className={`haven-scene-orb ${alarmActive ? 'is-mint' : ''}`} aria-hidden="true">
        {alarmActive ? <VolumeX strokeWidth={2.1} /> : <BellRing strokeWidth={2.1} />}
      </div>

      <div className="haven-scene-meta">
        <span className="haven-scene-title">
          {alarmActive ? 'Tắt còi báo động' : 'Báo động khẩn'}
        </span>
        <span className="haven-scene-sub">
          {alarmActive ? 'Reset Buzzer & Relay' : 'Kích hoạt Panic'}
        </span>
      </div>

      <button
        type="button"
        onClick={handlePress}
        disabled={busy}
        aria-label={alarmActive ? 'Tắt còi báo động' : 'Kích hoạt báo động khẩn cấp'}
        className="haven-scene-play"
      >
        {busy ? (
          <Loader2 className="animate-spin" strokeWidth={2.2} />
        ) : alarmActive ? (
          <VolumeX strokeWidth={2.1} />
        ) : (
          <BellRing strokeWidth={2.1} />
        )}
      </button>
    </div>
  );
}
