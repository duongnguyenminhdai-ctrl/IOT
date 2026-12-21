import React, { useEffect, useRef, useState } from 'react';
import { Crosshair, Check, Undo2, RotateCcw, RefreshCw, Maximize2, Minimize2, KeyRound } from 'lucide-react';
import BehaviorPanel from './BehaviorPanel';
import { formatClock } from '../utils/dialMath';

const DEFAULT_ROI_FALLBACK = [
  [0.2, 0.25],
  [0.8, 0.25],
  [0.9, 0.95],
  [0.1, 0.95],
];

export default function CameraCard({
  status,
  streamKey,
  onRefreshStream,
  alarmActive,
  engineMode,
  isSimulated,
  cameraHealth,
  expanded,
  onToggleExpand,
  isCalibratingROI,
  onChangeCalibratingROI,
  onNotify,
  wipePhase,
  dipping,
  highlighted,
  introReady,
}) {
  const [clock, setClock] = useState(() => formatClock(new Date()));
  const [hasError, setHasError] = useState(false);
  const [roiPoints, setRoiPoints] = useState([]);
  const [defaultRoi, setDefaultRoi] = useState(DEFAULT_ROI_FALLBACK);
  const [savingROI, setSavingROI] = useState(false);
  const [lockMode, setLockMode] = useState(false);
  const [showAI, setShowAI] = useState(false);
  const poseMode = ['M1a', 'M1b'].includes(engineMode);
  const endpoint = lockMode ? '/api/stream/lock_zone' : '/api/stream/roi';
  const [videoAspect, setVideoAspect] = useState(16 / 9);
  const videoBoxRef = useRef(null);
  const imgRef = useRef(null);

  useEffect(() => {
    setHasError(false);
  }, [streamKey]);

  useEffect(() => {
    const id = window.setInterval(() => {
      setClock(formatClock(new Date()));
    }, 1000);
    return () => window.clearInterval(id);
  }, []);

  const handleImageLoad = () => {
    setHasError(false);
    const img = imgRef.current;
    if (img && img.naturalWidth > 0 && img.naturalHeight > 0) {
      setVideoAspect(img.naturalWidth / img.naturalHeight);
    }
  };

  const handleStartROI = async (e, lock = false) => {
    e.stopPropagation();
    setLockMode(lock);
    setShowAI(false);
    setRoiPoints([]);
    onChangeCalibratingROI(true);
    if (lock) return;
    try {
      const res = await fetch('/api/stream/roi');
      if (res.ok) {
        const data = await res.json();
        if (Array.isArray(data.default_points) && data.default_points.length >= 3) {
          setDefaultRoi(data.default_points);
        }
      }
    } catch {
      // Keep local fallback preset if GET fails
    }
  };

  const handleCancelROI = (e) => {
    e.stopPropagation();
    onChangeCalibratingROI(false);
    setRoiPoints([]);
  };

  const handleUndoPoint = (e) => {
    e.stopPropagation();
    setRoiPoints((prev) => prev.slice(0, -1));
  };

  const handleResetDefaultROI = async (e) => {
    e.stopPropagation();
    try {
      setSavingROI(true);
      const res = await fetch(endpoint, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ points: lockMode ? [] : defaultRoi }),
      });
      if (res.ok) {
        onNotify?.(lockMode ? 'Đã xóa vùng ổ khóa.' : 'Đã khôi phục vùng giám sát ROI mặc định.', 'success');
        onChangeCalibratingROI(false);
        setRoiPoints([]);
      } else {
        onNotify?.('Không thể khôi phục ROI mặc định.', 'alert');
      }
    } catch {
      onNotify?.('Mất kết nối tới máy chủ FastAPI khi đặt lại ROI.', 'alert');
    } finally {
      setSavingROI(false);
    }
  };

  const handleCanvasClick = (e) => {
    if (!isCalibratingROI || hasError) return;
    if (roiPoints.length >= 8) {
      onNotify?.('Tối đa 8 đỉnh cho vùng đa giác ROI.', 'alert');
      return;
    }
    const rect = videoBoxRef.current?.getBoundingClientRect();
    if (!rect || rect.width === 0 || rect.height === 0) return;
    const xPct = Math.max(0, Math.min(1, (e.clientX - rect.left) / rect.width));
    const yPct = Math.max(0, Math.min(1, (e.clientY - rect.top) / rect.height));
    setRoiPoints((prev) => [
      ...prev,
      [parseFloat(xPct.toFixed(3)), parseFloat(yPct.toFixed(3))],
    ]);
  };

  const handleSaveROI = async (e) => {
    e.stopPropagation();
    if (roiPoints.length < 3) {
      onNotify?.('Cần chọn ít nhất 3 điểm để tạo đa giác ROI.', 'alert');
      return;
    }
    try {
      setSavingROI(true);
      const res = await fetch(endpoint, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ points: roiPoints }),
      });
      if (res.ok) {
        onNotify?.(lockMode ? 'Đã lưu vùng ổ khóa.' : 'Đã cập nhật vùng giám sát ROI thành công.', 'success');
        onChangeCalibratingROI(false);
        setRoiPoints([]);
        // Do NOT call onRefreshStream() here — backend renders new ROI on the live MJPEG feed immediately
      } else {
        onNotify?.('Không thể lưu tọa độ ROI lên Backend.', 'alert');
      }
    } catch {
      onNotify?.('Mất kết nối tới máy chủ FastAPI khi lưu ROI.', 'alert');
    } finally {
      setSavingROI(false);
    }
  };

  const handleRefreshClick = (e) => {
    e.stopPropagation();
    setHasError(false);
    onRefreshStream();
  };

  const handleExpandClick = (e) => {
    e.stopPropagation();
    onToggleExpand(!expanded);
  };

  return (
    <section
      aria-label="Luồng camera AI cửa chính"
      className={[
        'haven-card',
        'haven-camera',
        introReady ? 'is-ready' : '',
        expanded ? 'is-expanded' : '',
        dipping && !expanded ? 'is-dipping' : '',
        highlighted ? 'is-highlighted' : '',
      ]
        .filter(Boolean)
        .join(' ')}
    >
      <div className={`haven-camera-media-wrap ${isCalibratingROI ? 'is-calibrating' : ''}`}>
        {hasError ? (
          <div className="haven-camera-fallback">
            <span className="haven-camera-fallback-title">
              Chưa nhận được luồng video từ Edge AI Server
            </span>
            <span className="haven-camera-fallback-sub">
              Kiểm tra Webcam USB và dịch vụ FastAPI tại cổng 8000
            </span>
            <button
              type="button"
              onClick={handleRefreshClick}
              className="haven-cam-chip-btn is-primary"
            >
              <RefreshCw />
              <span>Thử kết nối lại</span>
            </button>
          </div>
        ) : (
          <div
            ref={videoBoxRef}
            onClick={handleCanvasClick}
            className={`haven-camera-video-box ${isCalibratingROI ? 'is-calibrating' : ''}`}
            style={{ '--vid-aspect': String(videoAspect) }}
          >
            <img
              ref={imgRef}
              key={streamKey}
              src={`/api/stream/video_feed?t=${streamKey}`}
              alt="Luồng camera cửa chính có nhận diện YOLOv8n và ByteTrack"
              className="haven-camera-stream"
              onLoad={handleImageLoad}
              onError={() => setHasError(true)}
            />

            {/* Interactive ROI Polygon Preview locked 1:1 to exact video frame */}
            {isCalibratingROI && (
              <div className="haven-roi-overlay">
                {roiPoints.length >= 2 && (
                  <svg
                    className="w-full h-full absolute inset-0"
                    viewBox="0 0 100 100"
                    preserveAspectRatio="none"
                  >
                    <polygon
                      points={roiPoints.map((p) => `${p[0] * 100},${p[1] * 100}`).join(' ')}
                      fill="rgba(126, 232, 208, 0.24)"
                      stroke="#7ee8d0"
                      strokeWidth="0.45"
                      strokeDasharray="1.5 1"
                    />
                  </svg>
                )}
                {roiPoints.map((pt, idx) => (
                  <span
                    key={idx}
                    className="haven-roi-marker"
                    style={{ left: `${pt[0] * 100}%`, top: `${pt[1] * 100}%` }}
                  >
                    {idx + 1}
                  </span>
                ))}
              </div>
            )}
          </div>
        )}

        <div className="haven-camera-scanlines" aria-hidden="true" />
        <div className="haven-camera-scrim" aria-hidden="true" />
        <div
          className={`haven-camera-curtain ${
            wipePhase === 'in' ? 'is-covering' : wipePhase === 'out' ? 'is-revealing' : ''
          }`}
          aria-hidden="true"
        />
      </div>

      {/* Top overlay */}
      <div className="haven-camera-top">
        <span className={`haven-live-chip ${alarmActive ? 'is-alarm' : ''}`}>
          <span className="haven-live-dot" aria-hidden="true" />
          <span>{alarmActive ? 'Báo động' : status.preview_only ? 'Chạy thử' : 'Live'}</span>
        </span>

        <div className="haven-camera-top-actions">
          {isSimulated && (
            <span className="haven-rec-clock" style={{ color: '#fcd34d', borderColor: 'rgba(252, 211, 77, 0.45)' }}>
              SIM
            </span>
          )}
          {cameraHealth && cameraHealth !== 'CAMERA_NORMAL' && (
            <span className="haven-rec-clock" style={{ color: '#fda4af', borderColor: 'rgba(251, 113, 133, 0.45)' }}>
              {cameraHealth}
            </span>
          )}
          {engineMode && (
            <span className="haven-rec-clock" title="Chế độ suy luận Edge AI hiện hành">
              {engineMode}
            </span>
          )}
          <span className="haven-rec-clock tabular-nums">{clock}</span>
        </div>
      </div>

      {isCalibratingROI && (
        <div className="haven-roi-banner">
          {hasError
            ? 'Không có hình camera — bấm "Thử kết nối lại" hoặc "Mặc định"'
            : `Chọn 3–8 đỉnh bao quanh ${lockMode ? 'ổ khóa hoặc tay nắm' : 'vùng cửa'} (${roiPoints.length} điểm)`}
        </div>
      )}

      {poseMode && showAI && !isCalibratingROI && (
        <div className="haven-behavior-panel" id="behavior-panel">
          <BehaviorPanel status={status} />
        </div>
      )}
      <div className="haven-camera-bottom">
        <div className="haven-camera-titles">
          <span className="haven-camera-title">Cửa chính</span>
          <span className="haven-camera-sub">{status.ai_fps?.toFixed(1)} FPS · {status.active_alert_level ?? engineMode}</span>
        </div>

        <div className="haven-camera-bottom-actions">
          {poseMode && !isCalibratingROI && <>
            <button type="button" className="haven-cam-chip-btn" aria-expanded={showAI}
              aria-controls="behavior-panel" onClick={() => setShowAI(!showAI)}>
              {showAI ? 'Ẩn AI' : 'Hành vi AI'}
            </button>
            <button type="button" className="haven-cam-icon-btn" title="Vẽ vùng ổ khóa"
              aria-label="Vẽ vùng ổ khóa" onClick={e => handleStartROI(e, true)}>
              <KeyRound />
            </button>
          </>}
          {!isCalibratingROI ? (
            <button
              type="button"
              onClick={handleStartROI}
              className="haven-cam-chip-btn"
              title="Vẽ lại ranh giới vùng ROI trực tiếp trên video"
            >
              <Crosshair />
              <span>Cân chỉnh ROI</span>
            </button>
          ) : (
            <>
              <button
                type="button"
                onClick={handleSaveROI}
                disabled={savingROI || roiPoints.length < 3}
                className="haven-cam-chip-btn is-primary"
              >
                <Check />
                <span>Lưu ({roiPoints.length})</span>
              </button>
              <button
                type="button"
                onClick={handleUndoPoint}
                disabled={savingROI || roiPoints.length === 0}
                className="haven-cam-chip-btn"
                title="Xóa điểm vừa chọn"
              >
                <Undo2 />
                <span>Xóa điểm</span>
              </button>
              <button
                type="button"
                onClick={handleResetDefaultROI}
                disabled={savingROI}
                className="haven-cam-chip-btn"
                title={lockMode ? 'Xóa vùng ổ khóa' : 'Khôi phục đa giác ROI mặc định'}
              >
                <RotateCcw />
                <span>{lockMode ? 'Xóa vùng' : 'Mặc định'}</span>
              </button>
              <button
                type="button"
                onClick={handleCancelROI}
                className="haven-cam-chip-btn"
              >
                <span>Hủy</span>
              </button>
            </>
          )}

          <button
            type="button"
            onClick={handleRefreshClick}
            aria-label="Làm mới luồng camera"
            title="Làm mới luồng camera"
            className="haven-cam-icon-btn"
          >
            <RefreshCw />
          </button>

          <button
            type="button"
            onClick={handleExpandClick}
            aria-label={expanded ? 'Thu nhỏ khung camera' : 'Phóng to khung camera'}
            title={expanded ? 'Thu nhỏ (Esc)' : 'Phóng to camera'}
            className="haven-cam-icon-btn"
          >
            {expanded ? <Minimize2 /> : <Maximize2 />}
          </button>
        </div>
      </div>
    </section>
  );
}
