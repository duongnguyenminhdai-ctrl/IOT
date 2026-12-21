import React from 'react';
import {
  DoorOpen,
  DoorClosed,
  Activity,
  ShieldCheck,
  ShieldAlert,
  BellRing,
  BellOff,
  Camera,
  Cpu,
} from 'lucide-react';

export default function DeviceStatus({ status }) {
  const isArmed = status?.is_armed ?? false;
  const isAlarm = status?.alarm_active ?? false;
  const doorOpen = status?.door_state === 'OPEN';
  const pirMotion = status?.pir_state === 'MOTION';
  const mqttOnline = status?.mqtt_connected ?? false;
  const iotSource = status?.iot_source ?? 'disabled';
  const isCameraOnly = iotSource === 'disabled';

  const cameraHealth = status?.camera_health ?? 'CAMERA_NORMAL';
  const isCamHealthy = cameraHealth === 'CAMERA_NORMAL';
  const aiFps = typeof status?.ai_fps === 'number' ? status.ai_fps.toFixed(1) : '--';
  const aiLatencyMs = typeof status?.ai_inference_ms === 'number' ? status.ai_inference_ms.toFixed(1) : '--';
  const engineMode = status?.engine_mode ?? 'M0';
  const scoreSource = status?.score_source ?? 'dwell_rule';
  const aiDevice = status?.ai_device ?? '--';
  const alertLevel = status?.active_alert_level ?? (isAlarm ? 'ALARM' : 'NORMAL');
  const riskScore = typeof status?.current_risk_score === 'number' ? Math.round(status.current_risk_score) : 0;

  if (isCameraOnly) {
    return (
      <div className="grid grid-cols-2 sm:grid-cols-4 gap-4">
        {/* System Arm Status */}
        <div className={`p-4 rounded-xl border transition-all ${
          isArmed
            ? 'bg-emerald-950/30 border-emerald-500/40 text-emerald-400'
            : 'bg-slate-900 border-slate-800 text-slate-400'
        }`}>
          <div className="flex items-center justify-between mb-2">
            <span className="text-xs uppercase tracking-wider font-semibold text-slate-400">Trạng thái bảo vệ</span>
            {isArmed ? <ShieldCheck className="w-5 h-5 text-emerald-400" /> : <ShieldAlert className="w-5 h-5 text-slate-400" />}
          </div>
          <div className="text-xl font-bold">
            {isArmed ? 'ĐÃ KÍCH HOẠT (ARMED)' : 'TẮT BẢO VỆ (DISARMED)'}
          </div>
          <p className="text-xs text-slate-500 mt-1">
            {isArmed ? 'Tự động cảnh báo khi phát hiện bất thường' : 'Chế độ giám sát tạm tắt'}
          </p>
        </div>

        {/* USB Camera Health */}
        <div className={`p-4 rounded-xl border transition-all ${
          isCamHealthy
            ? 'bg-slate-900 border-slate-800 text-emerald-400'
            : 'bg-amber-950/40 border-amber-500/60 text-amber-400'
        }`}>
          <div className="flex items-center justify-between mb-2">
            <span className="text-xs uppercase tracking-wider font-semibold text-slate-400">Camera USB (UVC)</span>
            <Camera className={`w-5 h-5 ${isCamHealthy ? 'text-emerald-400' : 'text-amber-400 animate-pulse'}`} />
          </div>
          <div className="text-xl font-bold">
            {isCamHealthy ? 'HOẠT ĐỘNG TỐT' : cameraHealth}
          </div>
          <p className="text-xs text-slate-500 mt-1 font-mono">
            FPS: {aiFps} • Latency: {aiLatencyMs} ms
          </p>
        </div>

        {/* Edge AI Engine */}
        <div className={`p-4 rounded-xl border transition-all ${
          engineMode === 'UNAVAILABLE'
            ? 'bg-rose-950/40 border-rose-500/60 text-rose-400'
            : 'bg-slate-900 border-slate-800 text-indigo-300'
        }`}>
          <div className="flex items-center justify-between mb-2">
            <span className="text-xs uppercase tracking-wider font-semibold text-slate-400">Edge AI Engine</span>
            <Cpu className={`w-5 h-5 ${engineMode === 'UNAVAILABLE' ? 'text-rose-400' : 'text-indigo-400'}`} />
          </div>
          <div className="text-xl font-bold font-mono">
            {engineMode}
          </div>
          <p className="text-xs text-slate-500 mt-1 font-mono truncate">
            {aiDevice} • {scoreSource}
          </p>
        </div>

        {/* Alert & Risk Status */}
        <div className={`p-4 rounded-xl border transition-all ${
          isAlarm || alertLevel === 'ALARM' || alertLevel === 'SYSTEM_FAULT'
            ? 'bg-rose-950/50 border-rose-500 text-rose-400 animate-pulse shadow-lg shadow-rose-950'
            : alertLevel === 'WARNING' || alertLevel === 'PRE_ALERT'
              ? 'bg-amber-950/40 border-amber-500/60 text-amber-400'
              : 'bg-slate-900 border-slate-800 text-slate-300'
        }`}>
          <div className="flex items-center justify-between mb-2">
            <span className="text-xs uppercase tracking-wider font-semibold text-slate-400">Cảnh báo hệ thống</span>
            {isAlarm ? <BellRing className="w-5 h-5 text-rose-400" /> : <BellOff className="w-5 h-5 text-slate-500" />}
          </div>
          <div className="text-xl font-bold">
            {isAlarm ? 'ĐANG BÁO ĐỘNG!' : alertLevel}
          </div>
          <p className="text-xs text-slate-500 mt-1 font-mono">
            Risk score: {riskScore}/100
          </p>
        </div>
      </div>
    );
  }

  return (
    <div className="grid grid-cols-2 sm:grid-cols-4 gap-4">
      {/* System Arm Status */}
      <div className={`p-4 rounded-xl border transition-all ${
        isArmed
          ? 'bg-emerald-950/30 border-emerald-500/40 text-emerald-400'
          : 'bg-slate-900 border-slate-800 text-slate-400'
      }`}>
        <div className="flex items-center justify-between mb-2">
          <span className="text-xs uppercase tracking-wider font-semibold text-slate-400">Trạng thái bảo vệ</span>
          {isArmed ? <ShieldCheck className="w-5 h-5 text-emerald-400" /> : <ShieldAlert className="w-5 h-5 text-slate-400" />}
        </div>
        <div className="text-xl font-bold">
          {isArmed ? 'ĐÃ KÍCH HOẠT (ARMED)' : 'TẮT BẢO VỆ (DISARMED)'}
        </div>
        <p className="text-xs text-slate-500 mt-1">
          {isArmed ? 'Tự động kích hoạt còi khi mở cửa' : 'Chế độ an toàn đang tắt'}
        </p>
      </div>

      {/* Door Status */}
      <div className={`p-4 rounded-xl border transition-all ${
        doorOpen
          ? 'bg-rose-950/40 border-rose-500/60 text-rose-400 shadow-rose-900/20 shadow-lg'
          : 'bg-slate-900 border-slate-800 text-slate-300'
      }`}>
        <div className="flex items-center justify-between mb-2">
          <span className="text-xs uppercase tracking-wider font-semibold text-slate-400">Cửa chính (MC-38)</span>
          {doorOpen ? <DoorOpen className="w-5 h-5 text-rose-400 animate-bounce" /> : <DoorClosed className="w-5 h-5 text-emerald-400" />}
        </div>
        <div className="text-xl font-bold">
          {doorOpen ? 'ĐANG MỞ' : 'ĐÃ ĐÓNG'}
        </div>
        <p className="text-xs text-slate-500 mt-1">
          GPIO 14 (Hardware Interrupt)
        </p>
      </div>

      {/* PIR Motion */}
      <div className={`p-4 rounded-xl border transition-all ${
        pirMotion
          ? 'bg-amber-950/40 border-amber-500/60 text-amber-400'
          : 'bg-slate-900 border-slate-800 text-slate-300'
      }`}>
        <div className="flex items-center justify-between mb-2">
          <span className="text-xs uppercase tracking-wider font-semibold text-slate-400">Chuyển động (PIR HC-SR501)</span>
          <Activity className={`w-5 h-5 ${pirMotion ? 'text-amber-400 animate-pulse' : 'text-slate-500'}`} />
        </div>
        <div className="text-xl font-bold">
          {pirMotion ? 'CÓ CHUYỂN ĐỘNG' : 'YÊN TĨNH'}
        </div>
        <p className="text-xs text-slate-500 mt-1">
          GPIO 13
        </p>
      </div>

      {/* Alarm & Buzzer */}
      <div className={`p-4 rounded-xl border transition-all ${
        isAlarm
          ? 'bg-rose-950/50 border-rose-500 text-rose-400 animate-pulse shadow-lg shadow-rose-950'
          : 'bg-slate-900 border-slate-800 text-slate-300'
      }`}>
        <div className="flex items-center justify-between mb-2">
          <span className="text-xs uppercase tracking-wider font-semibold text-slate-400">Còi & Rơ-le (Buzzer/Relay)</span>
          {isAlarm ? <BellRing className="w-5 h-5 text-rose-400" /> : <BellOff className="w-5 h-5 text-slate-500" />}
        </div>
        <div className="text-xl font-bold">
          {isAlarm ? 'ĐANG BÁO ĐỘNG!' : 'BÌNH THƯỜNG'}
        </div>
        <p className="text-xs text-slate-500 mt-1 flex items-center gap-1">
          MQTT: {mqttOnline ? <span className="text-emerald-400 font-medium">Đã kết nối</span> : <span className="text-rose-400 font-medium">Mất kết nối</span>}
        </p>
      </div>
    </div>
  );
}
