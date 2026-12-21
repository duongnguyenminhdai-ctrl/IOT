import React, { useState } from 'react';
import { Trash2, Image as ImageIcon, UserX, AlertOctagon, AlertCircle, CheckCheck } from 'lucide-react';

const FILTERS = [
  { id: 'ALL', label: 'Tất cả' },
  { id: 'LOITERING', label: 'Lảng vảng' },
  { id: 'DOOR_BREACH', label: 'Mở cửa' },
  { id: 'MANUAL_ALARM', label: 'Khẩn cấp' },
];

export default function IncidentsView({
  incidents,
  seenIds = [],
  unreadCount = 0,
  onMarkRead,
  onMarkAllRead,
  onClearLogs,
  onOpenSnapshot,
}) {
  const [filter, setFilter] = useState('ALL');

  const filtered = (incidents || []).filter((item) =>
    filter === 'ALL' ? true : item.event_type === filter
  );

  const renderBadge = (type) => {
    switch (type) {
      case 'LOITERING':
        return (
          <span className="haven-event-badge is-loitering">
            <UserX className="w-3.5 h-3.5" />
            Lảng vảng
          </span>
        );
      case 'DOOR_BREACH':
        return (
          <span className="haven-event-badge is-door">
            <AlertOctagon className="w-3.5 h-3.5" />
            Mở cửa
          </span>
        );
      case 'MANUAL_ALARM':
        return (
          <span className="haven-event-badge is-manual">
            <AlertCircle className="w-3.5 h-3.5" />
            Khẩn cấp
          </span>
        );
      default:
        return <span className="haven-event-badge is-loitering">{type}</span>;
    }
  };

  return (
    <div className="haven-subview">
      <div className="haven-subview-header">
        <div>
          <h2 className="haven-subview-title">Nhật ký sự cố &amp; Bằng chứng</h2>
          <p className="haven-subview-sub">
            Lưu trữ cục bộ trong SQLite ({incidents?.length || 0} bản ghi
            {unreadCount > 0 ? ` · ${unreadCount} chưa xem` : ''})
          </p>
        </div>

        <div className="haven-filter-row">
          {FILTERS.map((f) => (
            <button
              key={f.id}
              type="button"
              onClick={() => setFilter(f.id)}
              className={`haven-pill-btn ${filter === f.id ? 'is-active' : ''}`}
            >
              {f.label}
            </button>
          ))}

          {unreadCount > 0 && (
            <button
              type="button"
              onClick={onMarkAllRead}
              className="haven-pill-btn"
            >
              <CheckCheck className="w-4 h-4" />
              <span>Đã xem tất cả</span>
            </button>
          )}

          {incidents && incidents.length > 0 && (
            <button
              type="button"
              onClick={onClearLogs}
              className="haven-pill-btn is-danger"
            >
              <Trash2 className="w-4 h-4" />
              <span>Xóa lịch sử</span>
            </button>
          )}
        </div>
      </div>

      <div className="haven-list-panel">
        <div className="haven-list-scroll">
          <div className="haven-log-row is-head">
            <span>Thời gian</span>
            <span>Loại sự kiện</span>
            <span>Nội dung chi tiết</span>
            <span>Lưu trú</span>
            <span>Bằng chứng</span>
          </div>

          {filtered.length === 0 ? (
            <div className="p-10 text-center" style={{ color: 'var(--muted)', fontSize: '1.4rem' }}>
              Chưa có sự cố nào thuộc bộ lọc hiện tại.
            </div>
          ) : (
            filtered.map((log) => {
              const isUnread = !seenIds.includes(log.id);
              return (
                <div
                  key={log.id}
                  role="button"
                  tabIndex={0}
                  title={isUnread ? 'Nhấp để đánh dấu đã xem sự cố này' : 'Đã xem'}
                  onClick={() => onMarkRead?.(log.id)}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter' || e.key === ' ') {
                      e.preventDefault();
                      onMarkRead?.(log.id);
                    }
                  }}
                  className={`haven-log-row ${isUnread ? 'is-unread' : 'is-read'}`}
                >
                  <span className="haven-log-time-cell tabular-nums" style={{ color: 'var(--muted)', fontSize: '1.2rem' }}>
                    {isUnread && <span className="haven-unread-dot" aria-label="Chưa xem" />}
                    <span>{log.timestamp}</span>
                  </span>
                  <span>{renderBadge(log.event_type)}</span>
                  <span className="haven-log-desc">{log.description}</span>
                  <span className="tabular-nums" style={{ color: 'var(--accent-text)', fontWeight: 600 }}>
                    {log.dwell_time ? `${log.dwell_time.toFixed(1)}s` : '—'}
                  </span>
                  <span>
                    {log.snapshot_url ? (
                      <button
                        type="button"
                        onClick={(e) => {
                          e.stopPropagation();
                          onMarkRead?.(log.id);
                          onOpenSnapshot(log);
                        }}
                        className="haven-pill-btn"
                        style={{ height: '3.2rem', padding: '0 1.2rem', fontSize: '1.15rem' }}
                      >
                        <ImageIcon className="w-3.5 h-3.5" />
                        <span>Xem ảnh</span>
                      </button>
                    ) : (
                      <span style={{ color: 'var(--muted)', fontSize: '1.2rem' }}>Không có</span>
                    )}
                  </span>
                </div>
              );
            })
          )}
        </div>
      </div>
    </div>
  );
}
