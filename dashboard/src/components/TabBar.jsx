import React, { useEffect, useLayoutEffect, useRef, useState } from 'react';
import { Shield, History, Cpu, RefreshCw, Moon, Sun } from 'lucide-react';

const TABS = [
  { id: 'overview', label: 'Cửa chính', shortLabel: 'Cửa chính', Icon: Shield },
  { id: 'incidents', label: 'Nhật ký sự cố', shortLabel: 'Nhật ký', Icon: History },
  { id: 'hardware', label: 'Phần cứng ESP32', shortLabel: 'ESP32', Icon: Cpu },
];

export default function TabBar({
  activeTab,
  onSelectTab,
  incidentCount,
  onRefresh,
  isRefreshing,
  introReady,
  theme = 'day',
  onToggleTheme,
}) {
  const btnRefs = useRef({});
  const [indicator, setIndicator] = useState({ left: 0, width: 0, ready: false });

  const measureIndicator = () => {
    const activeBtn = btnRefs.current[activeTab];
    if (!activeBtn) return;
    setIndicator({
      left: activeBtn.offsetLeft,
      width: activeBtn.offsetWidth,
      ready: true,
    });
  };

  useLayoutEffect(() => {
    measureIndicator();
    const raf = window.requestAnimationFrame(measureIndicator);
    return () => window.cancelAnimationFrame(raf);
  }, [activeTab, incidentCount, theme]);

  useEffect(() => {
    const handleResize = () => {
      measureIndicator();
      window.setTimeout(measureIndicator, 120);
    };
    window.addEventListener('resize', handleResize);
    window.addEventListener('orientationchange', handleResize);
    document.fonts?.ready?.then(measureIndicator);
    const timer = window.setTimeout(measureIndicator, 150);
    return () => {
      window.removeEventListener('resize', handleResize);
      window.removeEventListener('orientationchange', handleResize);
      window.clearTimeout(timer);
    };
  }, [activeTab, incidentCount, theme]);

  return (
    <nav
      aria-label="Điều hướng chính"
      className={`haven-tabbar glass ${introReady ? 'is-ready' : ''}`}
    >
      <div className="haven-tabbar-track" role="tablist" aria-label="Khu vực giám sát">
        <div
          className="haven-tab-indicator"
          aria-hidden="true"
          style={{
            left: `${indicator.left}px`,
            width: `${indicator.width}px`,
            opacity: indicator.ready ? 1 : 0,
          }}
        />
        {TABS.map(({ id, label, shortLabel, Icon }) => {
          const isActive = id === activeTab;
          return (
            <button
              key={id}
              ref={(el) => {
                btnRefs.current[id] = el;
              }}
              type="button"
              role="tab"
              aria-selected={isActive}
              onClick={() => onSelectTab(id)}
              className={`haven-tab-btn ${isActive ? 'is-active' : ''}`}
            >
              <Icon className="haven-tab-icon" strokeWidth={1.9} aria-hidden="true" />
              <span className="haven-tab-label-full">{label}</span>
              <span className="haven-tab-label-short">{shortLabel}</span>
              {id === 'incidents' && incidentCount > 0 && (
                <span className="haven-tab-badge tabular-nums">{incidentCount}</span>
              )}
            </button>
          );
        })}

        <button
          type="button"
          onClick={onToggleTheme}
          aria-label={theme === 'dark' ? 'Chuyển sang giao diện Sáng' : 'Chuyển sang giao diện Tối'}
          title={theme === 'dark' ? 'Chế độ Sáng (Day Mode)' : 'Chế độ Tối (Dark Mode)'}
          className={`haven-tab-theme ${theme === 'dark' ? 'is-dark' : ''}`}
        >
          {theme === 'dark' ? (
            <Sun strokeWidth={2} aria-hidden="true" />
          ) : (
            <Moon strokeWidth={2} aria-hidden="true" />
          )}
        </button>

        <button
          type="button"
          onClick={onRefresh}
          aria-label="Làm mới dữ liệu và luồng camera"
          title="Làm mới dữ liệu và camera"
          className={`haven-tab-refresh ${isRefreshing ? 'is-spinning' : ''}`}
        >
          <RefreshCw strokeWidth={2} aria-hidden="true" />
        </button>
      </div>
    </nav>
  );
}
