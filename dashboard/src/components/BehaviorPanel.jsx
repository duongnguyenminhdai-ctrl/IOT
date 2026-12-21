const labels = {
  UNCONFIRMED: 'Chưa xác định vị trí chân',
  NORMAL_PASSING: 'Đi ngang', BRIEF_VISIT: 'Ghé ngắn', LOITERING: 'Nán lại',
  PACING: 'Đi qua lại', PROLONGED_DOOR_INTERACTION: 'Thao tác cửa kéo dài',
};

export default function BehaviorPanel({ status }) {
  return (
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
  );
}
