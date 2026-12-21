import React from 'react';
import { Check, AlertTriangle } from 'lucide-react';

export default function Toast({ message, visible, tone = 'success' }) {
  const isAlert = tone === 'alert';
  return (
    <div
      role="status"
      aria-live="polite"
      className={`haven-toast glass ${visible ? 'is-visible' : ''}`}
    >
      <span className={`haven-toast-check ${isAlert ? 'is-alert' : ''}`} aria-hidden="true">
        {isAlert ? <AlertTriangle strokeWidth={2.4} /> : <Check strokeWidth={2.5} />}
      </span>
      <span className="haven-toast-text">{message}</span>
    </div>
  );
}
