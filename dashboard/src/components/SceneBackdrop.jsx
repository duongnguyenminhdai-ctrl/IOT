import React, { useState } from 'react';

const HAVEN_BACKDROP_URL =
  'https://images.higgs.ai/?default=1&output=webp&url=https%3A%2F%2Fd8j0ntlcm91z4.cloudfront.net%2Fuser_38xzZboKViGWJOttwIXH07lWA1P%2Fhf_20261118_005657_e8371ddf-b918-4539-b7c2-07cd5010e4e6.png&w=1920&q=85';

export default function SceneBackdrop({
  roomRef,
  isArmed,
  alarmActive,
  threshold,
  isDraggingThreshold,
  introReady,
  theme = 'day',
}) {
  const [imgLoaded, setImgLoaded] = useState(false);
  const isDark = theme === 'dark';

  // Subtle ambient brightness shift mirroring Haven's room reaction
  const ratio = Math.min(1, Math.max(0, (threshold - 5) / 55));
  const dimOpacity = isDark
    ? isArmed
      ? 0.56 + (1 - ratio) * 0.08
      : 0.72
    : isArmed
      ? 0.14 + (1 - ratio) * 0.10
      : 0.34;
  const sunOpacity = isDark ? (isArmed ? 0.10 : 0.05) : isArmed ? 0.38 + ratio * 0.55 : 0.14;

  return (
    <div
      id="room"
      ref={roomRef}
      className={`haven-room ${introReady ? 'is-ready' : ''} ${isDark ? 'is-dark' : ''}`}
      aria-hidden="true"
    >
      <img
        src={HAVEN_BACKDROP_URL}
        alt=""
        referrerPolicy="no-referrer"
        onLoad={() => setImgLoaded(true)}
        onError={() => setImgLoaded(false)}
        className={`haven-room-media ${imgLoaded ? 'is-loaded' : ''}`}
      />

      <div
        className={`haven-room-sun ${isDraggingThreshold ? 'is-dragging' : ''}`}
        style={{ opacity: sunOpacity }}
      />
      {isDark && <div className="haven-room-night-glow" />}
      <div className="haven-room-vignette" />
      <div
        className="haven-room-dim"
        style={{ opacity: dimOpacity }}
      />
      <div className={`haven-room-alarm ${alarmActive ? 'is-active' : ''}`} />
    </div>
  );
}
