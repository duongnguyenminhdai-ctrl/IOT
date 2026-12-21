"""
Task A8 & P1-03: Công cụ thu thập Video thực tế trước cửa chuẩn Nghiên cứu (Clean Raw Video + Frame Timestamps + Post-Verify).
Đáp ứng đầy đủ Mục 10.1 của Senior Reviewer:
  - Lưu video GỐC SẠCH 100% (không vẽ đè HUD/nhãn/ROI lên pixel dùng để train/evaluate).
  - Tách riêng cửa sổ Preview có vẽ ROI + đồng hồ đếm giây cho người điều khiển (--preview).
  - Hỗ trợ nạp tự động thông số kịch bản từ lịch quay (--schedule ... --video-id PILOT_001).
  - Khi chưa có mạch cảm biến thật, mặc định ghi `iot_source = "disabled"` (không sinh log cảm biến giả).
  - Ngay sau khi quay xong, tự động giải mã lại file MP4 để kiểm chứng `decoded_frames == csv_rows`,
    dấu thời gian tăng đơn điệu nghiêm ngặt và thống kê số khung hình bị rớt (dropped frames).

Cách dùng:
  cd IOT/backend
  # Cách 1 (Khuyên dùng - đọc thẳng theo mã clip trong lịch quay đã dry-run):
  .\\venv\\Scripts\\python.exe ..\\training\\record_door_sequences.py --schedule ..\\datasets\\door_behavior\\schedules\\pilot_schedule_24clips.csv --video-id PILOT_001 --preview

  # Cách 2 (Nhập trực tiếp tham số):
  .\\venv\\Scripts\\python.exe ..\\training\\record_door_sequences.py --subject P01 --session S01 --camera-config C2_180cm_20deg --label BRIEF_VISIT --duration 35 --preview
"""
import argparse
import csv
import json
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional

import cv2
import numpy as np
import paho.mqtt.client as mqtt

ROOT_DIR = Path(__file__).resolve().parent.parent
BACKEND_DIR = ROOT_DIR / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.ai.behavior_taxonomy import FULL_5_LABELS
from app.config import settings

ALLOWED_RECORDING_LABELS = set(FULL_5_LABELS) | {"BACKGROUND_NORMAL"}


def verify_recorded_clip_integrity(mp4_path: Path, timestamps_csv_path: Path) -> Dict:
    """
    Re-opens saved MP4 and timestamps CSV to verify:
      1. MP4 exists, opens cleanly, and decoded_frame_count == len(csv_rows)
      2. monotonic_sec timestamps are strictly increasing
      3. Counts frame timing drops (dt > 2.5 * median_dt)
    """
    if not mp4_path.is_file():
        return {"integrity_verified": False, "error": f"Missing video file: {mp4_path.name}"}
    if not timestamps_csv_path.is_file():
        return {"integrity_verified": False, "error": f"Missing timestamps CSV: {timestamps_csv_path.name}"}

    with timestamps_csv_path.open("r", encoding="utf-8") as cf:
        rows = list(csv.DictReader(cf))

    cap = cv2.VideoCapture(str(mp4_path))
    decoded_count = 0
    while cap.isOpened():
        ret, frm = cap.read()
        if not ret or frm is None:
            break
        decoded_count += 1
    cap.release()

    mono_ts = [float(r["monotonic_sec"]) for r in rows]
    strictly_increasing = all(mono_ts[i] > mono_ts[i - 1] for i in range(1, len(mono_ts)))

    dts = [mono_ts[i] - mono_ts[i - 1] for i in range(1, len(mono_ts))]
    median_dt = float(np.median(dts)) if dts else 0.0333
    dropped_intervals = sum(1 for dt in dts if dt > max(0.10, 2.5 * median_dt))

    ok = (len(rows) > 0) and (decoded_count == len(rows)) and strictly_increasing
    return {
        "integrity_verified": ok,
        "csv_frame_rows": len(rows),
        "decoded_mp4_frames": decoded_count,
        "timestamps_strictly_increasing": strictly_increasing,
        "median_frame_dt_ms": round(median_dt * 1000.0, 2),
        "dropped_frame_intervals": dropped_intervals,
    }


def _load_schedule_entry(schedule_csv: Path, video_id: str) -> Dict:
    with schedule_csv.open("r", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            if row["video_id"].strip() == video_id.strip():
                return row
    raise ValueError(f"Không tìm thấy video_id='{video_id}' trong lịch quay {schedule_csv}")


def _load_active_roi_percent() -> List[List[float]]:
    roi_path = Path(settings.ROI_CONFIG_PATH)
    if not roi_path.is_absolute():
        roi_path = BACKEND_DIR / roi_path
    if roi_path.is_file():
        try:
            pts = json.loads(roi_path.read_text(encoding="utf-8")).get("points", [])
            if len(pts) >= 3:
                return [[float(p[0]), float(p[1])] for p in pts]
        except Exception:
            pass
    return [list(p) for p in settings.DEFAULT_ROI_PERCENT]


def main():
    parser = argparse.ArgumentParser(description="Quay video cửa 720p sạch (không dính HUD) + hậu kiểm frame timestamps")
    parser.add_argument("--schedule", default=None, help="Đường dẫn CSV lịch quay (pilot hoặc official)")
    parser.add_argument("--video-id", default=None, help="Mã video_id cần quay trong file --schedule (VD: PILOT_001)")
    parser.add_argument("--subject", default=None, help="Mã người tham gia ẩn danh (VD: P01 hoặc NONE cho video nền)")
    parser.add_argument("--session", default=None, help="Mã phiên quay thật (VD: S01)")
    parser.add_argument("--scene", default="DOOR_A", help="Mã bối cảnh cửa")
    parser.add_argument("--camera-config", default="C2_180cm_20deg", help="Mã cấu hình góc lắp camera")
    parser.add_argument("--height-cm", type=float, default=180.0, help="Độ cao đặt webcam (cm)")
    parser.add_argument("--tilt-deg", type=float, default=20.0, help="Góc chúc webcam xuống (độ)")
    parser.add_argument("--lighting", default="DAY", choices=["DAY", "NIGHT", "MIXED"])
    parser.add_argument("--label", default=None, help="Nhãn mục tiêu của kịch bản quay")
    parser.add_argument("--duration", type=float, default=35.0, help="Thời lượng quay (giây)")
    parser.add_argument("--camera", type=int, default=settings.CAMERA_INDEX)
    parser.add_argument("--iot-source", default="disabled", choices=["disabled", "mqtt"])
    parser.add_argument("--preview", action="store_true", help="Mở cửa sổ xem trực tiếp có ROI (không ghi vào file MP4)")
    args = parser.parse_args()

    sched_row: Optional[Dict] = None
    if args.schedule:
        if not args.video_id:
            raise ValueError("Khi dùng --schedule, bắt buộc truyền --video-id (VD: --video-id PILOT_001)")
        sched_row = _load_schedule_entry(Path(args.schedule), args.video_id)
        subject = sched_row["subject_id"].strip()
        session = sched_row["session_id"].strip()
        scene = sched_row["scene_id"].strip()
        cam_cfg = sched_row["camera_config_id"].strip()
        label = sched_row["label"].strip()
        duration = float(sched_row["clip_duration_sec"])
        lighting = sched_row["lighting"].strip()
        video_id = sched_row["video_id"].strip()
        source_video_id = sched_row["source_video_id"].strip()
    else:
        if not (args.subject and args.session and args.label):
            raise ValueError("Cần truyền đủ --subject, --session, --label (hoặc dùng --schedule + --video-id)")
        subject = args.subject.strip()
        session = args.session.strip()
        scene = args.scene.strip()
        cam_cfg = args.camera_config.strip()
        label = args.label.strip()
        duration = float(args.duration)
        lighting = args.lighting.strip()
        ts_tag = datetime.now().strftime("%Y%m%d_%H%M%S")
        video_id = args.video_id.strip() if args.video_id else f"V_{scene}_{subject.replace(';', '-')}_{session}_{ts_tag}"
        source_video_id = f"RAW_{video_id}"

    if label not in ALLOWED_RECORDING_LABELS:
        raise ValueError(f"Nhãn '{label}' không thuộc bộ chuẩn Nhóm B: {sorted(ALLOWED_RECORDING_LABELS)}")

    out_root = ROOT_DIR / "datasets" / "door_behavior"
    vid_dir = out_root / "raw_videos"
    log_dir = out_root / "sensor_logs"
    vid_dir.mkdir(parents=True, exist_ok=True)
    log_dir.mkdir(parents=True, exist_ok=True)

    mp4_path = vid_dir / f"{video_id}.mp4"
    bg_jpg_path = log_dir / f"{video_id}_clean_first_frame.jpg"
    pts_csv_path = log_dir / f"{video_id}_frame_timestamps.csv"
    sensor_jsonl_path = log_dir / f"{video_id}_sensor_events.jsonl"
    meta_json_path = log_dir / f"{video_id}_meta.json"
    roi_pct = _load_active_roi_percent()

    if sched_row is not None:
        print("=" * 72)
        print(f" [KỊCH BẢN QUAY] {video_id} | Người đóng: {subject} | Phiên: {session} | {duration:.0f}s ({lighting})")
        print(f" * Hành vi mục tiêu : {label}")
        print(f" * Gợi ý vào khung  : Đợi ~{sched_row['actor_entry_delay_hint_sec']} giây sau khi bấm máy mới bước vào")
        print(f" * Hướng dẫn diễn   : {sched_row['scenario_prompt_vi']}")
        print("=" * 72)

    # Chỉ mở MQTT khi người dùng chỉ định rõ --iot-source mqtt (tuyệt đối không ghi dữ liệu cảm biến giả)
    mqtt_ok = False
    mqtt_client = None
    sensor_file = None
    sensor_lock = threading.Lock()
    if args.iot_source == "mqtt":
        sensor_file = sensor_jsonl_path.open("w", encoding="utf-8")
        mqtt_client = mqtt.Client(client_id=f"rec_{video_id}", clean_session=True)

        def _on_msg(_c, _u, msg):
            rec = {
                "monotonic_sec": round(time.monotonic(), 6),
                "utc_iso": datetime.now(timezone.utc).isoformat(),
                "topic": msg.topic,
                "payload": msg.payload.decode("utf-8", errors="replace").strip(),
            }
            with sensor_lock:
                sensor_file.write(json.dumps(rec, ensure_ascii=False) + "\n")
                sensor_file.flush()

        try:
            mqtt_client.on_message = _on_msg
            mqtt_client.connect(settings.MQTT_BROKER_HOST, settings.MQTT_BROKER_PORT, keepalive=30)
            mqtt_client.subscribe("home/#")
            mqtt_client.loop_start()
            mqtt_ok = True
        except Exception as exc:
            print(f"[WARN] Không kết nối được MQTT Broker ({exc}) -> tự chuyển iot_source='disabled'.")
            sensor_file.close()
            sensor_file = None

    cap = cv2.VideoCapture(args.camera, cv2.CAP_DSHOW)
    if not cap.isOpened():
        cap = cv2.VideoCapture(args.camera)
    if not cap.isOpened():
        raise RuntimeError(f"Không thể mở Camera #{args.camera} (hãy tắt backend FastAPI nếu đang chiếm webcam).")

    cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, settings.FRAME_WIDTH)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, settings.FRAME_HEIGHT)
    cap.set(cv2.CAP_PROP_FPS, 30)

    # Warm-up 15 frames để ổn định phơi sáng tự động và ước lượng FPS phần cứng thực tế
    warmup_ts = []
    first_frame = None
    for _ in range(15):
        ret, frm = cap.read()
        if ret and frm is not None:
            first_frame = frm
            warmup_ts.append(time.monotonic())

    if first_frame is None:
        cap.release()
        raise RuntimeError("Không đọc được khung hình nào từ webcam trong pha warm-up.")

    if len(warmup_ts) >= 4 and (warmup_ts[-1] - warmup_ts[0]) > 0.05:
        est_fps = (len(warmup_ts) - 1) / (warmup_ts[-1] - warmup_ts[0])
        writer_fps = float(np.clip(round(est_fps, 2), 10.0, 60.0))
    else:
        writer_fps = 25.0

    h, w = first_frame.shape[:2]
    cv2.imwrite(str(bg_jpg_path), first_frame)
    roi_poly = np.array([[int(p[0] * w), int(p[1] * h)] for p in roi_pct], dtype=np.int32)
    writer = cv2.VideoWriter(str(mp4_path), cv2.VideoWriter_fourcc(*"mp4v"), writer_fps, (w, h))

    session_start_utc = datetime.now(timezone.utc).isoformat()
    t_start = time.monotonic()
    prev_mono = None
    frame_idx = 0

    with pts_csv_path.open("w", newline="", encoding="utf-8") as cf:
        csv_w = csv.writer(cf)
        csv_w.writerow(["frame_idx", "elapsed_sec", "monotonic_sec", "utc_iso", "dt_ms"])

        while (time.monotonic() - t_start) < duration:
            ret, frm = cap.read()
            now_mono = time.monotonic()
            if not ret or frm is None:
                continue
            if prev_mono is not None and now_mono <= prev_mono:
                now_mono = prev_mono + 1e-6
            dt_ms = 0.0 if prev_mono is None else (now_mono - prev_mono) * 1000.0
            prev_mono = now_mono

            utc_now = datetime.now(timezone.utc).isoformat()
            elapsed = now_mono - t_start

            # GHI KHUNG HÌNH GỐC SẠCH 100% VÀO MP4 (KHÔNG HUD / KHÔNG CHỮ)
            writer.write(frm)
            csv_w.writerow([frame_idx, f"{elapsed:.4f}", f"{now_mono:.6f}", utc_now, f"{dt_ms:.2f}"])
            frame_idx += 1

            if args.preview:
                vis = frm.copy()
                cv2.polylines(vis, [roi_poly], True, (0, 220, 100), 2)
                cv2.rectangle(vis, (0, 0), (w, 40), (20, 20, 25), -1)
                cv2.putText(
                    vis,
                    f"CLEAN REC [{video_id}] {label} | {elapsed:.1f}/{duration:.0f}s (Q=Stop)",
                    (16, 26),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.60,
                    (80, 240, 160),
                    2,
                )
                cv2.imshow("Clean Door Recorder Preview (Overlay NOT saved to MP4)", vis)
                if (cv2.waitKey(1) & 0xFF) in (27, ord("q"), ord("Q")):
                    break

    total_sec = time.monotonic() - t_start
    writer.release()
    cap.release()
    if args.preview:
        cv2.destroyAllWindows()
    if mqtt_ok and mqtt_client is not None:
        mqtt_client.loop_stop()
        mqtt_client.disconnect()
    if sensor_file is not None:
        sensor_file.close()

    integrity = verify_recorded_clip_integrity(mp4_path, pts_csv_path)
    meta = {
        "video_id": video_id,
        "source_video_id": source_video_id,
        "subject_id": subject,
        "session_id": session,
        "scene_id": scene,
        "camera_config_id": cam_cfg,
        "camera_height_cm": args.height_cm,
        "camera_tilt_deg": args.tilt_deg,
        "lighting": lighting,
        "intended_label": label,
        "clean_video_no_hud": True,
        "session_start_utc": session_start_utc,
        "session_start_monotonic_sec": round(t_start, 6),
        "resolution": f"{w}x{h}",
        "writer_header_fps": writer_fps,
        "frames_recorded": frame_idx,
        "duration_sec": round(total_sec, 3),
        "measured_effective_fps": round(frame_idx / max(0.1, total_sec), 2),
        "iot_source": "mqtt" if mqtt_ok else "disabled",
        "roi_percent": roi_pct,
        "post_verify": integrity,
    }
    meta_json_path.write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")
    status_str = "PASS" if integrity["integrity_verified"] else f"FAIL ({integrity})"
    print(f"[{status_str}] Đã ghi video sạch {frame_idx} frames ({meta['measured_effective_fps']} FPS) -> {mp4_path}")


if __name__ == "__main__":
    main()
