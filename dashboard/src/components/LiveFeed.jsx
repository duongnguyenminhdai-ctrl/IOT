import React, { useState, useRef, useEffect } from 'react';
import { Camera, RefreshCw, Crosshair, Check, Undo2, AlertCircle } from 'lucide-react';
import { computeContainedImageRect, mapClickToNormalizedROI } from '../utils/roiGeometry';

const labels = {
  UNCONFIRMED: 'Chưa xác định vị trí chân',
  NORMAL_PASSING: 'Đi ngang', BRIEF_VISIT: 'Ghé ngắn', LOITERING: 'Nán lại',
  PACING: 'Đi qua lại', PROLONGED_DOOR_INTERACTION: 'Thao tác cửa kéo dài',
};

export default function LiveFeed({ status }) {
  const [lockMode, setLockMode] = useState(false);
  const poseMode = ['M1a', 'M1b'].includes(status?.engine_mode);
  const [streamKey, setStreamKey] = useState(Date.now());
  const [hasError, setHasError] = useState(false);

  // Interactive ROI Calibration states
  const [isCalibratingROI, setIsCalibratingROI] = useState(false);
  const [roiPoints, setRoiPoints] = useState([]);
  const [savingROI, setSavingROI] = useState(false);
  const [roiMessage, setRoiMessage] = useState(null);
  const [renderedBox, setRenderedBox] = useState(null);

  const videoContainerRef = useRef(null);
  const imgRef = useRef(null);

  const syncRenderedBox = () => {
    const img = imgRef.current;
    if (!img || !img.naturalWidth || !img.naturalHeight) {
      setRenderedBox(null);
      return;
    }
    const rect = img.getBoundingClientRect();
    const box = computeContainedImageRect(img.naturalWidth, img.naturalHeight, rect.width, rect.height);
    const container = videoContainerRef.current.getBoundingClientRect();
    setRenderedBox({
      ...box,
      offsetX: box.offsetX + rect.left - container.left,
      offsetY: box.offsetY + rect.top - container.top,
    });
  };

  useEffect(() => {
    window.addEventListener('resize', syncRenderedBox);
    return () => window.removeEventListener('resize', syncRenderedBox);
  }, []);

  const handleRefresh = () => {
    setHasError(false);
    setStreamKey(Date.now());
  };

  const handleContainerClick = (e) => {
    if (!isCalibratingROI || roiPoints.length >= 8) return;
    const img = imgRef.current;
    if (!img || !img.naturalWidth || !img.naturalHeight) {
      setRoiMessage('Đang tải khung hình camera, vui lòng chờ ảnh hiển thị rồi chọn điểm.');
      return;
    }

    const imgRect = img.getBoundingClientRect();
    const clickX = e.clientX - imgRect.left;
    const clickY = e.clientY - imgRect.top;

    const pt = mapClickToNormalizedROI(
      clickX,
      clickY,
      img.naturalWidth,
      img.naturalHeight,
      imgRect.width,
      imgRect.height
    );

    if (!pt) {
      setRoiMessage('Vui lòng click bên trong vùng hình ảnh video (không click vào viền đen).');
      return;
    }

    setRoiMessage(null);
    syncRenderedBox();
    setRoiPoints([...roiPoints, pt]);
  };

  const handleSaveROI = async () => {
    if (roiPoints.length < 3) {
      setRoiMessage('Cần chọn ít nhất 3 điểm để tạo thành đa giác ROI.');
      return;
    }

    try {
      setSavingROI(true);
      const res = await fetch(lockMode ? '/api/stream/lock_zone' : '/api/stream/roi', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ points: roiPoints }),
      });
      if (res.ok) {
        setRoiMessage(lockMode ? 'Đã lưu vùng ổ khóa' : 'Đã lưu vùng cửa');
        setTimeout(() => {
          setIsCalibratingROI(false);
          setRoiPoints([]);
          setRoiMessage(null);
          handleRefresh();
        }, 1200);
      } else {
        setRoiMessage('Lỗi máy chủ khi cập nhật ROI.');
      }
    } catch (err) {
      console.error(err);
      setRoiMessage('Lỗi kết nối tới Backend.');
    } finally {
      setSavingROI(false);
    }
  };

  const handleCancelROI = () => {
    setIsCalibratingROI(false);
    setRoiPoints([]);
    setRoiMessage(null);
  };

  return (
    <div className="bg-slate-900 border border-slate-800 rounded-xl overflow-hidden shadow-xl flex flex-col">
      {/* Header */}
      <div className="bg-slate-800/80 px-4 py-3 border-b border-slate-700/60 flex flex-wrap gap-2 items-center justify-between">
        <div className="flex items-center gap-2">
          <Camera className="w-5 h-5 text-indigo-400" />
          <h2 className="font-semibold text-slate-200">Camera Cửa Chính (YOLOv8 Edge AI)</h2>
          <span className="flex h-2 w-2 relative ml-2">
            <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-emerald-400 opacity-75"></span>
            <span className="relative inline-flex rounded-full h-2 w-2 bg-emerald-500"></span>
          </span>
          <span className="text-xs text-emerald-400 uppercase font-mono tracking-wider ml-1">LIVE</span>
        </div>

        <div className="flex items-center gap-2">
          {!isCalibratingROI && poseMode && (
            <button className="px-2.5 py-1 rounded-lg bg-amber-400/10 text-amber-300 text-xs hover:bg-amber-400/20"
              onClick={() => { syncRenderedBox(); setLockMode(true); setIsCalibratingROI(true); setRoiPoints([]); }}>
              Vẽ vùng ổ khóa
            </button>
          )}
          {!isCalibratingROI ? (
            <button
              onClick={() => {
                setLockMode(false);
                syncRenderedBox();
                setIsCalibratingROI(true);
                setRoiPoints([]);
              }}
              className="flex items-center gap-1.5 px-2.5 py-1 text-xs font-medium bg-slate-700 hover:bg-slate-600 text-slate-200 rounded-lg transition"
              title="Vẽ lại vùng ranh giới ROI cửa"
            >
              <Crosshair className="w-3.5 h-3.5 text-indigo-400" />
              Cân chỉnh ROI
            </button>
          ) : (
            <div className="flex items-center gap-1.5">
              <button
                onClick={handleSaveROI}
                disabled={savingROI || roiPoints.length < 3}
                className="flex items-center gap-1 px-2.5 py-1 text-xs font-medium bg-emerald-600 hover:bg-emerald-500 text-white rounded-lg transition disabled:opacity-50"
              >
                <Check className="w-3.5 h-3.5" />
                Lưu ({roiPoints.length})
              </button>
              <button
                onClick={handleCancelROI}
                className="flex items-center gap-1 px-2 py-1 text-xs font-medium bg-slate-700 hover:bg-slate-600 text-slate-300 rounded-lg transition"
              >
                <Undo2 className="w-3.5 h-3.5" />
                Hủy
              </button>
            </div>
          )}

          <button
            onClick={handleRefresh}
            className="p-1.5 text-slate-400 hover:text-white hover:bg-slate-700 rounded-lg transition-colors"
            title="Làm mới luồng video"
          >
            <RefreshCw className="w-4 h-4" />
          </button>
        </div>
      </div>

      {/* Video Stream + Letterbox-Exact Calibration Overlay */}
      <div
        ref={videoContainerRef}
        onClick={handleContainerClick}
        className={`relative bg-black flex-1 min-h-[420px] flex items-center justify-center select-none overflow-hidden ${
          isCalibratingROI ? 'cursor-crosshair' : ''
        }`}
      >
        {hasError ? (
          <div className="text-center p-6">
            <p className="text-rose-400 font-medium mb-2">Không thể tải luồng video từ Edge AI Server</p>
            <p className="text-xs text-slate-400 mb-4">Vui lòng kiểm tra lại webcam USB và FastAPI Backend</p>
            <button
              onClick={handleRefresh}
              className="px-4 py-2 bg-indigo-600 hover:bg-indigo-700 text-white rounded-lg text-sm font-medium transition"
            >
              Thử lại
            </button>
          </div>
        ) : (
          <>
            <img
              ref={imgRef}
              key={streamKey}
              src={`/api/stream/video_feed?t=${streamKey}`}
              alt="AI Security Stream"
              onLoad={syncRenderedBox}
              className="w-full h-full object-contain max-h-[600px] pointer-events-none"
              onError={() => setHasError(true)}
            />

            {isCalibratingROI && renderedBox && (
              <div
                className="absolute pointer-events-none"
                style={{
                  left: `${renderedBox.offsetX}px`,
                  top: `${renderedBox.offsetY}px`,
                  width: `${renderedBox.renderedWidth}px`,
                  height: `${renderedBox.renderedHeight}px`,
                }}
              >
                {roiPoints.length >= 2 && (
                  <svg className="w-full h-full absolute inset-0">
                    <polygon
                      points={roiPoints
                        .map((p) => `${p[0] * renderedBox.renderedWidth},${p[1] * renderedBox.renderedHeight}`)
                        .join(' ')}
                      fill="rgba(99, 102, 241, 0.25)"
                      stroke="#818cf8"
                      strokeWidth="2"
                      strokeDasharray="4"
                    />
                  </svg>
                )}
                {roiPoints.map((pt, idx) => (
                  <div
                    key={idx}
                    className="absolute w-4 h-4 -ml-2 -mt-2 bg-indigo-500 border-2 border-white rounded-full flex items-center justify-center text-[10px] font-bold text-white shadow"
                    style={{ left: `${pt[0] * 100}%`, top: `${pt[1] * 100}%` }}
                  >
                    {idx + 1}
                  </div>
                ))}
              </div>
            )}
          </>
        )}

        {isCalibratingROI && (
          <div className="absolute top-3 left-3 bg-indigo-950/90 border border-indigo-700/80 px-3 py-1.5 rounded-lg text-xs text-indigo-200 backdrop-blur-sm pointer-events-none shadow-lg">
            Chọn 3–8 góc quanh {lockMode ? 'ổ khóa hoặc tay nắm' : 'vùng đứng trước cửa'} · {roiPoints.length} điểm
          </div>
        )}

        {roiMessage && (
          <div className="absolute bottom-4 bg-slate-900 border border-slate-700 text-white text-xs px-4 py-2 rounded-lg shadow-xl flex items-center gap-2">
            <AlertCircle className="w-4 h-4 text-amber-400" />
            {roiMessage}
          </div>
        )}
      </div>

      {poseMode && (
        <section className="px-4 py-3 text-sm bg-slate-900 space-y-2">
          <div className="flex flex-wrap justify-between gap-2 text-xs">
            <b className="text-slate-200">Hành vi theo luật · {status.people?.length ?? 0} người</b>
            <span className={status.lock_zone?.length ? 'text-emerald-300' : 'text-amber-300'}>
              {status.lock_zone?.length ? 'Đã đặt vùng ổ khóa' : 'Chưa đặt vùng ổ khóa'}
            </span>
          </div>
          {status.camera_moving && <p className="text-xs text-amber-300">Camera đang di chuyển. Tạm dừng phân tích hành vi.</p>}
          {!status.camera_moving && !status.people?.length && <p className="text-xs text-slate-400">
            {status.camera_health === 'CAMERA_OFFLINE' ? 'Đang chờ tín hiệu camera' : 'Chưa phát hiện người trong khung hình'}
          </p>}
          {status.people?.map(p => (
            <article key={p.id} className="border-l-2 border-indigo-400 pl-3 space-y-1">
              <div className="flex justify-between gap-2 text-slate-100">
                <b>#{p.id} · {labels[p.behavior] ?? p.behavior}</b>
                <span className={p.risk >= 60 ? 'text-amber-300' : 'text-emerald-300'}>Rủi ro {Math.round(p.risk)}/100</span>
              </div>
              <div className="text-xs text-slate-300">{p.posture} · Trong vùng {p.dwell.toFixed(1)}s · Đảo hướng {p.turns} lần · Tay gần khóa {p.wrist_seconds.toFixed(1)}s</div>
              {['POSE_INVALID', 'UNKNOWN'].includes(p.posture) && <p className="text-xs text-amber-300">
                Chưa rõ tư thế. Lùi ra để camera thấy vai, hông và bàn chân.
              </p>}
              {status.tcn_preview && <div className="text-xs text-indigo-300">
                TCN thử nghiệm · {p.tcn ? (p.tcn.action === 'walk_through_doorway' ? 'Đi qua cửa' : 'Thao tác cửa') + ' · ' + Math.round(p.tcn.score * 100) + '%' : 'Chưa đủ bằng chứng'}
              </div>}
            </article>
          ))}
          {status.tcn_preview && <p className="text-xs text-slate-400">TCN chỉ so sánh hai hành động, không kích hoạt cảnh báo.</p>}
          {status.preview_only && <p className="text-xs text-amber-300">Chạy thử camera · Không gửi cảnh báo hoặc bật còi.</p>}
          {status.preview_only && (
            <details className="border-t border-slate-700 pt-2">
              <summary className="cursor-pointer text-indigo-200">Kết quả chạy thử · {status.preview_history?.length ?? 0} lượt theo dõi</summary>
              <p className="my-2 text-xs text-slate-400">Tối đa 100 ID, tự xóa sau 30 phút không thấy lại hoặc khi tắt máy chủ. Các nhãn là dự đoán của hệ thống.</p>
              <div className="max-h-64 overflow-y-auto divide-y divide-slate-800">
                {status.preview_history?.map(row => (
                  <div key={row.id} className="py-2 text-xs text-slate-300 space-y-1">
                    <p className="text-slate-100">#{row.id} · {row.start} · {row.behaviors.map(b => labels[b] ?? b).join(', ')}</p>
                    <p>Ở trong vùng lâu nhất {row.peak_dwell.toFixed(1)}s · Đảo hướng tối đa {row.peak_turns} lần/60s · Rủi ro cao nhất {Math.round(row.peak_risk)}/100</p>
                    <p>{row.postures.join(', ')} · TCN {row.actions.map(a => a === 'walk_through_doorway' ? 'đi qua cửa' : 'thao tác cửa').join(', ') || 'chưa kết luận'}</p>
                  </div>
                ))}
              </div>
            </details>
          )}
        </section>
      )}
      <div className="px-4 py-2 bg-slate-950 text-xs text-slate-400 border-t border-slate-800/80 flex justify-between items-center">
        <span>Vùng giám sát ROI: <b>Đa giác bảo vệ cửa</b> | Mô hình: <b>YOLOv8 + ByteTrack</b></span>
        <span>Ngưỡng lảng vảng: <b>{status?.loitering_seconds ?? 20}s</b></span>
      </div>
    </div>
  );
}
