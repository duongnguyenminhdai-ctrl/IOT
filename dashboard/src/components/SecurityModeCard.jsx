import React from 'react';
import { ShieldCheck, ShieldOff, BellRing } from 'lucide-react';

export default function SecurityModeCard({
  isArmed,
  alarmActive,
  threshold,
  busy,
  onToggleArm,
  onMute,
  dipping,
  highlighted,
  introReady,
}) {
  const handleToggle = () => {
    if (busy) return;
    if (alarmActive) {
      onMute();
    } else {
      onToggleArm();
    }
  };

  const stateLabel = alarmActive ? 'Báo động' : isArmed ? 'Bật' : 'Tắt';
  const titleText = alarmActive ? 'Còi & Relay' : 'Bảo vệ cửa';
  const subText = alarmActive
    ? 'Bấm tắt còi ngay'
    : isArmed
      ? `ARMED · ${threshold}s ROI`
      : 'DISARMED · Nghỉ';

  return (
    <section
      aria-label="Chế độ bảo vệ cửa"
      className={[
        'haven-card',
        'haven-lights-card',
        introReady ? 'is-ready' : '',
        alarmActive ? 'is-alarm' : isArmed ? 'is-on' : 'is-off',
        dipping ? 'is-dipping' : '',
        highlighted ? 'is-highlighted' : '',
      ]
        .filter(Boolean)
        .join(' ')}
    >
      <div className="haven-card-top">
        <span className="haven-lights-orb" aria-hidden="true">
          {isArmed && !alarmActive && (
            <span
              className="haven-lights-glow"
              style={{
                opacity: 0.55 + Math.min(0.45, threshold / 120),
                transform: 'scale(1.05)',
              }}
            />
          )}
          {alarmActive ? (
            <BellRing strokeWidth={2} />
          ) : isArmed ? (
            <ShieldCheck strokeWidth={2} />
          ) : (
            <ShieldOff strokeWidth={2} />
          )}
        </span>
        <span className="haven-lights-state">{stateLabel}</span>
      </div>

      <div className="haven-card-bottom">
        <div className="haven-card-labels">
          <h3 className="haven-card-title">{titleText}</h3>
          <span className="haven-card-sub tabular-nums">{subText}</span>
        </div>
        <button
          type="button"
          role="switch"
          aria-checked={alarmActive ? true : isArmed}
          aria-label={alarmActive ? 'Tắt còi báo động' : 'Bật hoặc tắt chế độ bảo vệ'}
          disabled={busy}
          onClick={handleToggle}
          className={[
            'haven-toggle',
            alarmActive || isArmed ? 'is-on' : '',
            alarmActive ? 'is-alarm-track' : isArmed ? 'is-dark-track' : '',
          ]
            .filter(Boolean)
            .join(' ')}
        >
          <span className="haven-toggle-thumb" />
        </button>
      </div>
    </section>
  );
}
