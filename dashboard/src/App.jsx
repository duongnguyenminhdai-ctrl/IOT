import React, { useCallback, useEffect, useRef, useState } from 'react';
import { X } from 'lucide-react';
import SceneBackdrop from './components/SceneBackdrop';
import TabBar from './components/TabBar';
import IconRail from './components/IconRail';
import CameraCard from './components/CameraCard';
import SecurityDialCard from './components/SecurityDialCard';
import SecurityModeCard from './components/SecurityModeCard';
import ThresholdSliderPill from './components/ThresholdSliderPill';
import AlarmPillCard from './components/AlarmPillCard';
import SensorStatusCard from './components/SensorStatusCard';
import IncidentPreviewCard from './components/IncidentPreviewCard';
import IncidentsView from './components/IncidentsView';
import HardwareView from './components/HardwareView';
import Toast from './components/Toast';

export default function App() {
  const [status, setStatus] = useState({
    is_armed: true,
    alarm_active: false,
    door_state: 'CLOSED',
    pir_state: 'STILL',
    mqtt_connected: false,
    loitering_threshold: 20,
  });
  const [incidents, setIncidents] = useState([]);
  const [seenIncidentIds, setSeenIncidentIds] = useState(() => {
    try {
      const raw = window.localStorage.getItem('haven_seen_incidents');
      const parsed = raw ? JSON.parse(raw) : [];
      return Array.isArray(parsed) ? parsed : [];
    } catch {
      return [];
    }
  });
  const [threshold, setThreshold] = useState(8); // Intro sweep start value
  const [isDraggingThreshold, setIsDraggingThreshold] = useState(false);

  const [activeTab, setActiveTab] = useState('overview');
  const [activeRail, setActiveRail] = useState('overview');
  const [highlightedCard, setHighlightedCard] = useState(null);
  const [cameraExpanded, setCameraExpanded] = useState(false);
  const [isCalibratingROI, setIsCalibratingROI] = useState(false);
  const [cameraWipePhase, setCameraWipePhase] = useState('idle');
  const [cardsDipping, setCardsDipping] = useState(false);
  const [introReady, setIntroReady] = useState(false);
  const [streamKey, setStreamKey] = useState(() => Date.now());
  const [isRefreshing, setIsRefreshing] = useState(false);
  const [busyAction, setBusyAction] = useState(false);
  const [lightboxItem, setLightboxItem] = useState(null);

  const [theme, setTheme] = useState(() => {
    try {
      return window.localStorage.getItem('haven_theme') === 'dark' ? 'dark' : 'day';
    } catch {
      return 'day';
    }
  });
  const [toast, setToast] = useState({ msg: '', visible: false, tone: 'success' });
  const toastTimerRef = useRef(null);
  const highlightTimerRef = useRef(null);
  const isDraggingRef = useRef(false);
  const pauseParallaxRef = useRef(false);
  const introSweptRef = useRef(false);
  const roomBackdropRef = useRef(null);
  const spatialLayerRef = useRef(null);

  useEffect(() => {
    isDraggingRef.current = isDraggingThreshold;
  }, [isDraggingThreshold]);

  useEffect(() => {
    pauseParallaxRef.current = isCalibratingROI || cameraExpanded;
  }, [isCalibratingROI, cameraExpanded]);

  useEffect(() => {
    document.documentElement.setAttribute('data-theme', theme);
    try {
      window.localStorage.setItem('haven_theme', theme);
    } catch {
      // Ignore storage quota/privacy mode errors
    }
    const metaTheme = document.querySelector('meta[name="theme-color"]');
    if (metaTheme) {
      metaTheme.setAttribute('content', theme === 'dark' ? '#0a0f14' : '#232018');
    }
  }, [theme]);

  useEffect(() => {
    try {
      window.localStorage.setItem('haven_seen_incidents', JSON.stringify(seenIncidentIds));
    } catch {
      // Ignore storage quota/privacy mode errors
    }
  }, [seenIncidentIds]);

  const showToast = useCallback((msg, tone = 'success') => {
    setToast({ msg, visible: true, tone });
    if (toastTimerRef.current) window.clearTimeout(toastTimerRef.current);
    toastTimerRef.current = window.setTimeout(() => {
      setToast((prev) => ({ ...prev, visible: false }));
    }, 2600);
  }, []);

  const flashHighlight = useCallback((cardId) => {
    setHighlightedCard(cardId);
    if (highlightTimerRef.current) window.clearTimeout(highlightTimerRef.current);
    highlightTimerRef.current = window.setTimeout(() => {
      setHighlightedCard(null);
    }, 1500);
  }, []);

  const fetchStatus = useCallback(async () => {
    try {
      const res = await fetch('/api/system/status');
      if (!res.ok) return;
      const data = await res.json();
      setStatus(data);
      if (
        typeof data.loitering_threshold === 'number' &&
        !isDraggingRef.current &&
        introSweptRef.current
      ) {
        setThreshold(Math.round(data.loitering_threshold));
      }
    } catch {
      setStatus((prev) => ({ ...prev, mqtt_connected: false }));
    }
  }, []);

  const fetchIncidents = useCallback(async () => {
    try {
      const res = await fetch('/api/incidents/');
      if (!res.ok) return;
      const data = await res.json();
      setIncidents(data.incidents || []);
    } catch {
      // Keep last known incidents on temporary network hiccup
    }
  }, []);

  // Intro choreography matching Haven
  useEffect(() => {
    const t1 = window.setTimeout(() => setIntroReady(true), 60);
    const t2 = window.setTimeout(async () => {
      introSweptRef.current = true;
      try {
        const res = await fetch('/api/system/status');
        if (res.ok) {
          const data = await res.json();
          setStatus(data);
          setThreshold(Math.round(data.loitering_threshold ?? 20));
          return;
        }
      } catch {
        // Fallback default sweep
      }
      setThreshold(20);
    }, 500);

    return () => {
      window.clearTimeout(t1);
      window.clearTimeout(t2);
    };
  }, []);

  // Live polling
  useEffect(() => {
    fetchStatus();
    fetchIncidents();
    const statusInterval = window.setInterval(fetchStatus, 1000);
    const incidentsInterval = window.setInterval(fetchIncidents, 3000);
    return () => {
      window.clearInterval(statusInterval);
      window.clearInterval(incidentsInterval);
    };
  }, [fetchStatus, fetchIncidents]);

  // 60fps 3D mouse parallax (lerp 0.05, zero React re-renders)
  useEffect(() => {
    const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    let targetX = 0;
    let targetY = 0;
    let smoothX = 0;
    let smoothY = 0;
    let lastX = Number.NaN;
    let lastY = Number.NaN;
    let rafId = 0;

    const onPointerMove = (e) => {
      if (window.innerWidth <= 900 || reducedMotion) return;
      if (pauseParallaxRef.current) {
        targetX = 0;
        targetY = 0;
        return;
      }
      targetX = Math.max(-1, Math.min(1, (e.clientX / window.innerWidth) * 2 - 1));
      targetY = Math.max(-1, Math.min(1, (e.clientY / window.innerHeight) * 2 - 1));
    };

    const onPointerLeave = () => {
      targetX = 0;
      targetY = 0;
    };

    window.addEventListener('pointermove', onPointerMove, { passive: true });
    document.addEventListener('mouseleave', onPointerLeave);

    const frame = () => {
      if (window.innerWidth <= 900 || reducedMotion) {
        if (roomBackdropRef.current) roomBackdropRef.current.style.transform = '';
      } else {
        if (pauseParallaxRef.current) {
          targetX = 0;
          targetY = 0;
        }
        const dx = targetX - smoothX;
        const dy = targetY - smoothY;
        smoothX = Math.abs(dx) < 0.0015 ? targetX : smoothX + dx * (pauseParallaxRef.current ? 0.18 : 0.05);
        smoothY = Math.abs(dy) < 0.0015 ? targetY : smoothY + dy * (pauseParallaxRef.current ? 0.18 : 0.05);
        if (smoothX !== lastX || smoothY !== lastY) {
          lastX = smoothX;
          lastY = smoothY;
          if (roomBackdropRef.current) {
            roomBackdropRef.current.style.transform = `scale(1.04) translate3d(${(
              smoothX * 16
            ).toFixed(2)}px, ${(smoothY * 11).toFixed(2)}px, 0)`;
          }
        }
      }
      if (spatialLayerRef.current && spatialLayerRef.current.style.transform) {
        spatialLayerRef.current.style.transform = '';
      }
      rafId = requestAnimationFrame(frame);
    };

    rafId = requestAnimationFrame(frame);
    return () => {
      cancelAnimationFrame(rafId);
      window.removeEventListener('pointermove', onPointerMove);
      document.removeEventListener('mouseleave', onPointerLeave);
    };
  }, []);

  // Escape key closes lightbox or docks expanded camera
  useEffect(() => {
    const onKeyDown = (e) => {
      if (e.key === 'Escape') {
        if (lightboxItem) {
          setLightboxItem(null);
        } else if (cameraExpanded) {
          setCameraExpanded(false);
          setIsCalibratingROI(false);
        }
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [lightboxItem, cameraExpanded]);

  const handleSelectTab = (nextTab) => {
    if (nextTab === activeTab) return;
    setCameraExpanded(false);
    setIsCalibratingROI(false);
    setCardsDipping(true);
    setCameraWipePhase('in');

    window.setTimeout(() => {
      setActiveTab(nextTab);
      if (nextTab === 'overview') setActiveRail('overview');
      if (nextTab === 'incidents') setActiveRail('incidents');
      if (nextTab === 'hardware') setActiveRail('hardware');
      setCameraWipePhase('out');
      setCardsDipping(false);
    }, 180);

    window.setTimeout(() => {
      setCameraWipePhase('idle');
    }, 520);
  };

  const handleSelectRail = (railId) => {
    setActiveRail(railId);
    if (railId === 'overview') {
      handleSelectTab('overview');
    } else if (railId === 'camera') {
      if (activeTab !== 'overview') {
        handleSelectTab('overview');
        window.setTimeout(() => flashHighlight('camera'), 260);
      } else {
        flashHighlight('camera');
      }
    } else if (railId === 'dial') {
      if (activeTab !== 'overview') {
        handleSelectTab('overview');
        window.setTimeout(() => flashHighlight('dial'), 260);
      } else {
        flashHighlight('dial');
      }
    } else if (railId === 'hardware') {
      handleSelectTab('hardware');
    } else if (railId === 'incidents') {
      handleSelectTab('incidents');
    }
  };

  const handleToggleTheme = () => {
    setTheme((prev) => {
      const next = prev === 'dark' ? 'day' : 'dark';
      showToast(
        next === 'dark'
          ? 'Đã bật chế độ Tối (Dark Mode).'
          : 'Đã bật chế độ Sáng (Day Mode).'
      );
      return next;
    });
  };

  const handleRefreshAll = async () => {
    setIsRefreshing(true);
    setStreamKey(Date.now());
    await Promise.all([fetchStatus(), fetchIncidents()]);
    window.setTimeout(() => setIsRefreshing(false), 600);
    showToast('Đã làm mới dữ liệu và luồng camera.');
  };

  const handleCommitThreshold = async (seconds) => {
    const clamped = Math.max(5, Math.min(60, Math.round(seconds)));
    try {
      const res = await fetch('/api/system/threshold', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ seconds: clamped }),
      });
      if (res.ok) {
        const data = await res.json();
        setThreshold(Math.round(data.loitering_threshold));
        showToast(`Đã cập nhật ngưỡng lảng vảng: ${Math.round(data.loitering_threshold)} giây.`);
      } else {
        showToast('Không thể cập nhật ngưỡng lảng vảng.', 'alert');
      }
    } catch {
      showToast('Mất kết nối tới máy chủ FastAPI.', 'alert');
    }
  };

  const runSystemAction = async (endpoint, successMsg, tone = 'success') => {
    try {
      setBusyAction(true);
      const res = await fetch(`/api/system/${endpoint}`, { method: 'POST' });
      if (res.ok) {
        await fetchStatus();
        await fetchIncidents();
        showToast(successMsg, tone);
      } else {
        showToast('Thao tác không thành công trên Backend.', 'alert');
      }
    } catch {
      showToast('Mất kết nối tới Backend cổng 8000.', 'alert');
    } finally {
      setBusyAction(false);
    }
  };

  const handleToggleArm = () => {
    if (status.is_armed) {
      runSystemAction('disarm', 'Đã tắt chế độ bảo vệ (DISARMED).');
    } else {
      runSystemAction('arm', 'Đã kích hoạt bảo vệ cửa (ARMED).');
    }
  };

  const handleMuteAlarm = () => {
    runSystemAction('mute-alarm', 'Đã tắt còi báo động và reset rơ-le.');
  };

  const handlePanicAlarm = () => {
    runSystemAction('trigger-alarm', 'Đã kích hoạt báo động khẩn cấp!', 'alert');
  };

  const handleMarkIncidentRead = useCallback((id) => {
    if (id == null) return;
    setSeenIncidentIds((prev) => (prev.includes(id) ? prev : [...prev, id]));
  }, []);

  const handleMarkAllRead = useCallback(() => {
    setSeenIncidentIds(incidents.map((item) => item.id));
  }, [incidents]);

  const handleOpenSnapshot = useCallback(
    (item) => {
      if (item?.id != null) {
        handleMarkIncidentRead(item.id);
      }
      setLightboxItem(item);
    },
    [handleMarkIncidentRead]
  );

  const handleClearLogs = async () => {
    try {
      const res = await fetch('/api/incidents/clear', { method: 'DELETE' });
      if (res.ok) {
        setIncidents([]);
        setSeenIncidentIds([]);
        showToast('Đã xóa toàn bộ nhật ký sự cố.');
      }
    } catch {
      showToast('Không thể xóa nhật ký sự cố.', 'alert');
    }
  };

  const unreadCount = incidents.filter((item) => !seenIncidentIds.includes(item.id)).length;
  const isArmed = Boolean(status?.is_armed);
  const alarmActive = Boolean(status?.alarm_active);

  return (
    <div className="haven-root">
      <SceneBackdrop
        roomRef={roomBackdropRef}
        isArmed={isArmed}
        alarmActive={alarmActive}
        threshold={threshold}
        isDraggingThreshold={isDraggingThreshold}
        introReady={introReady}
        theme={theme}
      />

      <main className="haven-stage">
        <div ref={spatialLayerRef} className="haven-spatial-layer">
          <TabBar
            activeTab={activeTab}
            onSelectTab={handleSelectTab}
            incidentCount={unreadCount}
            onRefresh={handleRefreshAll}
            isRefreshing={isRefreshing}
            introReady={introReady}
            theme={theme}
            onToggleTheme={handleToggleTheme}
          />

          <div className="haven-workspace">
            <IconRail
              activeRail={activeRail}
              onSelectRail={handleSelectRail}
              introReady={introReady}
            />

            <div
              className={[
                'haven-window',
                'glass',
                introReady ? 'is-ready' : '',
                alarmActive ? 'is-alarm' : '',
              ]
                .filter(Boolean)
                .join(' ')}
            >
              {activeTab === 'overview' && (
                <div className="haven-bento-grid">
                  <div className="haven-col-left">
                    <CameraCard
                      status={status}
                      streamKey={streamKey}
                      onRefreshStream={() => setStreamKey(Date.now())}
                      alarmActive={alarmActive}
                      engineMode={status?.engine_mode}
                      isSimulated={Boolean(status?.is_simulated)}
                      cameraHealth={status?.camera_health}
                      expanded={cameraExpanded}
                      onToggleExpand={setCameraExpanded}
                      isCalibratingROI={isCalibratingROI}
                      onChangeCalibratingROI={setIsCalibratingROI}
                      onNotify={showToast}
                      wipePhase={cameraWipePhase}
                      dipping={cardsDipping}
                      highlighted={highlightedCard === 'camera'}
                      introReady={introReady}
                    />

                    <div className="haven-bottom-strip">
                      <SecurityModeCard
                        isArmed={isArmed}
                        alarmActive={alarmActive}
                        threshold={Math.round(threshold)}
                        busy={busyAction}
                        onToggleArm={handleToggleArm}
                        onMute={handleMuteAlarm}
                        dipping={cardsDipping}
                        highlighted={highlightedCard === 'mode'}
                        introReady={introReady}
                      />

                      <SensorStatusCard
                        status={status}
                        dipping={cardsDipping}
                        highlighted={highlightedCard === 'sensors'}
                        introReady={introReady}
                      />

                      <div className="haven-pill-stack">
                        <AlarmPillCard
                          alarmActive={alarmActive}
                          busy={busyAction}
                          onMute={handleMuteAlarm}
                          onPanic={handlePanicAlarm}
                          dipping={cardsDipping}
                          highlighted={highlightedCard === 'alarm'}
                          introReady={introReady}
                        />

                        <ThresholdSliderPill
                          threshold={threshold}
                          isArmed={isArmed}
                          onChange={setThreshold}
                          onCommit={handleCommitThreshold}
                          onDragStateChange={setIsDraggingThreshold}
                          dipping={cardsDipping}
                          highlighted={highlightedCard === 'dial'}
                          introReady={introReady}
                        />
                      </div>
                    </div>
                  </div>

                  <div className="haven-col-right">
                    <SecurityDialCard
                      threshold={threshold}
                      isArmed={isArmed}
                      alarmActive={alarmActive}
                      onChangeThreshold={setThreshold}
                      onCommitThreshold={handleCommitThreshold}
                      onToggleArm={handleToggleArm}
                      onOpenSettings={() => handleSelectTab('hardware')}
                      onDragStateChange={setIsDraggingThreshold}
                      dipping={cardsDipping}
                      highlighted={highlightedCard === 'dial'}
                      introReady={introReady}
                    />

                    <IncidentPreviewCard
                      incidents={incidents}
                      alarmActive={alarmActive}
                      onOpenAllLogs={() => handleSelectTab('incidents')}
                      onOpenSnapshot={handleOpenSnapshot}
                      onMarkRead={handleMarkIncidentRead}
                      dipping={cardsDipping}
                      introReady={introReady}
                    />
                  </div>
                </div>
              )}

              {activeTab === 'incidents' && (
                <IncidentsView
                  incidents={incidents}
                  seenIds={seenIncidentIds}
                  unreadCount={unreadCount}
                  onMarkRead={handleMarkIncidentRead}
                  onMarkAllRead={handleMarkAllRead}
                  onClearLogs={handleClearLogs}
                  onOpenSnapshot={handleOpenSnapshot}
                />
              )}

              {activeTab === 'hardware' && <HardwareView status={status} />}
            </div>
          </div>
        </div>
      </main>

      {lightboxItem && (
        <div
          className="haven-lightbox"
          role="dialog"
          aria-modal="true"
          aria-label="Xem ảnh bằng chứng sự cố"
          onClick={() => setLightboxItem(null)}
        >
          <div
            className="haven-lightbox-panel glass"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="haven-lightbox-head">
              <div>
                <h3 className="haven-hw-name">
                  Bằng chứng: {lightboxItem.event_type} · {lightboxItem.timestamp}
                </h3>
                <p className="haven-hw-desc">{lightboxItem.description}</p>
              </div>
              <button
                type="button"
                onClick={() => setLightboxItem(null)}
                aria-label="Đóng cửa sổ ảnh"
                className="haven-cam-icon-btn"
              >
                <X />
              </button>
            </div>
            <img
              src={lightboxItem.snapshot_url}
              alt="Ảnh bằng chứng sự cố từ Edge AI"
              className="haven-lightbox-img"
            />
          </div>
        </div>
      )}

      <Toast message={toast.msg} visible={toast.visible} tone={toast.tone} />
    </div>
  );
}
