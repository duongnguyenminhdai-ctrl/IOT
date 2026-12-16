"""
P1-04 & Section 12.5: Automated M1b Live Webcam Endurance & Telemetry Monitor (60-120 min or quick probe).
- Runs real M1b (YOLOv8n-Pose + locked POLAR PostureMLP v1.0 + CameraHealthMonitor + 4Hz TemporalMemory
  + EventStateMachine) on live USB/Laptop webcam (or --mock-camera for automated CI verification).
- Logs telemetry every 5 seconds (configurable) with exact Reviewer Section 12.5 columns:
    timestamp,elapsed_sec,engine_mode,camera_health,camera_fps,pipeline_fps,ram_mb,vram_mb,
    pytorch_reserved_vram_mb,nvidia_smi_vram_mb,cpu_percent,gpu_percent,queue_size,
    dropped_frames,dropped_notifications,active_tracks,expired_tracks,camera_session_id,mqtt_connected
- Gracefully handles Ctrl+C and outputs an honest Endurance Summary JSON + Markdown report analyzing
  post-warmup RAM/VRAM drift, camera vs pipeline FPS stability, offline time, and session reconnects.

Cách chạy thực tế 60 phút trên laptop:
  cd IOT/backend
  .\\venv\\Scripts\\python.exe scripts\\run_m1b_endurance_monitor.py --duration-min 60 --interval-sec 5
"""
import argparse
import csv
import json
import os
import subprocess
import sys
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np
import psutil
import torch

BACKEND_DIR = Path(__file__).resolve().parent.parent
ROOT_DIR = BACKEND_DIR.parent
os.chdir(str(BACKEND_DIR))
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.config import settings
from app.mqtt_client import mqtt_manager
from app.services.behavior_engine import BehaviorAnalysisEngine
from app.services.camera_stream import VideoCamera
from app.telegram_notifier import telegram_notifier

TELEMETRY_COLUMNS = [
    "timestamp",
    "elapsed_sec",
    "engine_mode",
    "camera_health",
    "camera_fps",
    "pipeline_fps",
    "ram_mb",
    "vram_mb",
    "pytorch_reserved_vram_mb",
    "nvidia_smi_vram_mb",
    "cpu_percent",
    "gpu_percent",
    "queue_size",
    "dropped_frames",
    "dropped_notifications",
    "active_tracks",
    "expired_tracks",
    "camera_session_id",
    "mqtt_connected",
]


def query_gpu_telemetry() -> Tuple[Optional[float], Optional[float]]:
    """Returns (nvidia_smi_used_vram_mb, gpu_util_percent) if NVIDIA GPU is present."""
    if not torch.cuda.is_available():
        return None, None
    try:
        out = subprocess.check_output(
            ["nvidia-smi", "--query-gpu=memory.used,utilization.gpu", "--format=csv,noheader,nounits"],
            text=True,
            timeout=2.5,
        ).strip()
        first = out.splitlines()[0].split(",")
        return round(float(first[0].strip()), 2), round(float(first[1].strip()), 1)
    except Exception:
        return None, None


def analyze_endurance_records(records: List[Dict], warmup_ignore_samples: int = 2) -> Dict:
    if not records:
        return {"status": "NO_DATA", "samples": 0}

    steady = records[warmup_ignore_samples:] if len(records) > warmup_ignore_samples else records
    t_arr = np.array([float(r["elapsed_sec"]) for r in steady], dtype=np.float64)
    ram_arr = np.array([float(r["ram_mb"]) for r in steady], dtype=np.float64)
    vram_arr = np.array([float(r["vram_mb"]) for r in steady], dtype=np.float64)
    cam_fps_arr = np.array([float(r["camera_fps"]) for r in steady], dtype=np.float64)
    pipe_fps_arr = np.array([float(r["pipeline_fps"]) for r in steady], dtype=np.float64)

    span_sec = max(1e-3, float(t_arr[-1] - t_arr[0])) if len(t_arr) > 1 else 0.0
    if len(t_arr) >= 2 and span_sec > 1.0:
        slope_per_sec = float(np.polyfit(t_arr, ram_arr, 1)[0])
        ram_slope_mb_per_hour = slope_per_sec * 3600.0
    else:
        ram_slope_mb_per_hour = 0.0

    ram_drift_mb = float(ram_arr[-1] - ram_arr[0])
    vram_drift_mb = float(vram_arr[-1] - vram_arr[0])
    sessions = sorted({int(r["camera_session_id"]) for r in records})
    reconnects = max(0, len(sessions) - 1)
    offline_samples = sum(1 for r in records if r["camera_health"] == "CAMERA_OFFLINE")
    total_elapsed = float(records[-1]["elapsed_sec"])

    # Flag potential memory leak (> 150 MB absolute growth after warmup) or severe camera failure
    has_issue = (
        abs(ram_drift_mb) > 150.0
        or abs(vram_drift_mb) > 100.0
        or offline_samples == len(records)
        or float(np.mean(pipe_fps_arr)) < 5.0
    )

    return {
        "total_samples": len(records),
        "steady_state_samples": len(steady),
        "total_elapsed_sec": round(total_elapsed, 2),
        "total_elapsed_min": round(total_elapsed / 60.0, 2),
        "effective_engine_mode": records[-1]["engine_mode"],
        "camera_fps": {
            "mean": round(float(cam_fps_arr.mean()), 2),
            "p5": round(float(np.percentile(cam_fps_arr, 5)), 2),
            "p50": round(float(np.percentile(cam_fps_arr, 50)), 2),
            "p95": round(float(np.percentile(cam_fps_arr, 95)), 2),
        },
        "pipeline_fps": {
            "mean": round(float(pipe_fps_arr.mean()), 2),
            "p5": round(float(np.percentile(pipe_fps_arr, 5)), 2),
            "p50": round(float(np.percentile(pipe_fps_arr, 50)), 2),
            "p95": round(float(np.percentile(pipe_fps_arr, 95)), 2),
        },
        "memory_stability": {
            "post_warmup_start_ram_mb": round(float(ram_arr[0]), 2),
            "end_ram_mb": round(float(ram_arr[-1]), 2),
            "ram_drift_mb": round(ram_drift_mb, 2),
            "ram_linear_slope_mb_per_hour": round(ram_slope_mb_per_hour, 2),
            "post_warmup_start_pytorch_vram_mb": round(float(vram_arr[0]), 2),
            "end_pytorch_vram_mb": round(float(vram_arr[-1]), 2),
            "pytorch_vram_drift_mb": round(vram_drift_mb, 2),
        },
        "reliability": {
            "total_dropped_frames": int(records[-1]["dropped_frames"]),
            "total_dropped_notifications": int(records[-1]["dropped_notifications"]),
            "offline_telemetry_samples": offline_samples,
            "camera_session_reconnects": reconnects,
        },
        "endurance_verdict": "NEEDS_INVESTIGATION" if has_issue else "STABLE_IN_MEASURED_WINDOW",
    }


def run_endurance_session(
    duration_sec: float,
    interval_sec: float = 5.0,
    output_dir: Optional[Path] = None,
    camera_index: Optional[int] = None,
    mock_camera: bool = False,
) -> Dict:
    out_dir = output_dir or (ROOT_DIR / "experiments" / "endurance_m1b")
    out_dir.mkdir(parents=True, exist_ok=True)
    run_tag = datetime.now().strftime("%Y%m%d_%H%M%S")
    csv_path = out_dir / f"m1b_endurance_{run_tag}_telemetry.csv"
    json_path = out_dir / f"m1b_endurance_{run_tag}_summary.json"
    md_path = out_dir / f"m1b_endurance_{run_tag}_summary.md"

    orig_mode, orig_mlp = settings.ENGINE_MODE, settings.M1_USE_POSTURE_MLP
    settings.ENGINE_MODE = "M1b"
    settings.M1_USE_POSTURE_MLP = True

    cam = VideoCamera(camera_index=camera_index, auto_open=False)
    eng = BehaviorAnalysisEngine()
    eff_mode = eng.initialize_models()

    mock_stop = threading.Event()
    mock_thread = None

    if mock_camera:
        def _feed_mock():
            idx = 0
            while not mock_stop.is_set():
                frm = np.full((720, 1280, 3), 110 + (idx % 15), dtype=np.uint8)
                cam._inject_frame_for_test(frm)
                idx += 1
                time.sleep(0.033)

        mock_thread = threading.Thread(target=_feed_mock, daemon=True)
        mock_thread.start()
    else:
        cam.start()

    # Count every frame actually processed by BehaviorAnalysisEngine
    processed_counter = [0]
    orig_process_packet = eng.process_packet

    def _counted_process_packet(*args, **kwargs):
        res = orig_process_packet(*args, **kwargs)
        processed_counter[0] += 1
        return res

    eng.process_packet = _counted_process_packet
    eng.start_background_loop(cam)

    proc = psutil.Process(os.getpid())
    proc.cpu_percent(interval=None)  # prime CPU delta counter

    t_start = time.monotonic()
    last_sample_mono = t_start
    prev_cam_frame_id = cam.get_frame_packet().frame_id
    prev_proc_count = processed_counter[0]
    cumulative_dropped_frames = 0
    records: List[Dict] = []

    try:
        with csv_path.open("w", newline="", encoding="utf-8") as cf:
            writer = csv.DictWriter(cf, fieldnames=TELEMETRY_COLUMNS)
            writer.writeheader()

            while (time.monotonic() - t_start) < duration_sec:
                sleep_rem = min(interval_sec, max(0.05, duration_sec - (time.monotonic() - t_start)))
                time.sleep(sleep_rem)

                now_mono = time.monotonic()
                dt = max(1e-3, now_mono - last_sample_mono)
                last_sample_mono = now_mono
                elapsed = now_mono - t_start

                pkt = cam.get_frame_packet()
                cur_cam_id = pkt.frame_id
                cur_proc = processed_counter[0]

                cam_delta = max(0, cur_cam_id - prev_cam_frame_id)
                proc_delta = max(0, cur_proc - prev_proc_count)
                prev_cam_frame_id = cur_cam_id
                prev_proc_count = cur_proc

                if pkt.is_hardware_connected and cam_delta > proc_delta:
                    cumulative_dropped_frames += (cam_delta - proc_delta)

                cam_fps = round(cam_delta / dt, 2) if pkt.is_hardware_connected else 0.0
                pipe_fps = round(proc_delta / dt, 2)
                ram_mb = round(proc.memory_info().rss / (1024 ** 2), 2)
                cpu_pct = round(proc.cpu_percent(interval=None) / max(1, psutil.cpu_count(logical=True) or 1), 1)

                if torch.cuda.is_available():
                    alloc_mb = round(torch.cuda.memory_allocated() / (1024 ** 2), 2)
                    resv_mb = round(torch.cuda.memory_reserved() / (1024 ** 2), 2)
                else:
                    alloc_mb, resv_mb = 0.0, 0.0

                smi_vram, gpu_pct = query_gpu_telemetry()

                row = {
                    "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                    "elapsed_sec": round(elapsed, 2),
                    "engine_mode": eng.effective_mode,
                    "camera_health": eng.camera_health_status,
                    "camera_fps": cam_fps,
                    "pipeline_fps": pipe_fps,
                    "ram_mb": ram_mb,
                    "vram_mb": alloc_mb,
                    "pytorch_reserved_vram_mb": resv_mb,
                    "nvidia_smi_vram_mb": smi_vram if smi_vram is not None else "",
                    "cpu_percent": cpu_pct,
                    "gpu_percent": gpu_pct if gpu_pct is not None else "",
                    "queue_size": telegram_notifier._queue.qsize(),
                    "dropped_frames": cumulative_dropped_frames,
                    "dropped_notifications": telegram_notifier.dropped_notifications_count,
                    "active_tracks": len(eng.temporal_memory.active_tracks),
                    "expired_tracks": eng.temporal_memory.expired_tracks_count,
                    "camera_session_id": pkt.camera_session_id,
                    "mqtt_connected": mqtt_manager.is_connected,
                }
                records.append(row)
                writer.writerow(row)
                cf.flush()
                print(
                    f"  [{row['elapsed_sec']:6.1f}s] Mode={row['engine_mode']} | Health={row['camera_health']} | "
                    f"CamFPS={cam_fps:5.2f} | PipeFPS={pipe_fps:5.2f} | RAM={ram_mb:.1f}MB | VRAM={alloc_mb:.1f}MB"
                )
    except KeyboardInterrupt:
        print("\n[INFO] Người dùng dừng sớm phiên đo Endurance -> đang xuất báo cáo tổng kết...")
    finally:
        eng.stop_background_loop()
        if mock_camera:
            mock_stop.set()
            if mock_thread is not None:
                mock_thread.join(timeout=1.0)
        else:
            cam.stop()
        settings.ENGINE_MODE = orig_mode
        settings.M1_USE_POSTURE_MLP = orig_mlp

    summary = analyze_endurance_records(records)
    summary["is_mock_camera"] = mock_camera
    summary["requested_duration_sec"] = duration_sec
    summary["telemetry_csv_path"] = str(csv_path)
    json_path.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")

    md_lines = [
        f"# Báo cáo Đo Độ Bền Vận Hành `M1b` (`{run_tag}`)",
        "",
        f"- **Nguồn hình ảnh:** `{'Mock Camera (CI Test)' if mock_camera else f'Live USB/Laptop Webcam #{cam.camera_index}'}`",
        f"- **Chế độ thực thi:** `{eff_mode}` (`total_elapsed_min = {summary.get('total_elapsed_min', 0)} phút`, `{summary.get('total_samples', 0)}` mẫu telemetry)",
        f"- **Kết luận ổn định:** **`{summary.get('endurance_verdict', 'NO_DATA')}`**",
        "",
    ]
    if summary.get("total_samples", 0) > 0:
        cfps = summary["camera_fps"]
        pfps = summary["pipeline_fps"]
        mem = summary["memory_stability"]
        rel = summary["reliability"]
        md_lines.extend([
            "## Tổng hợp chỉ số vận hành sau Warm-up",
            f"- **Camera Capture FPS:** `mean = {cfps['mean']} FPS` (`p5 = {cfps['p5']}`, `p50 = {cfps['p50']}`, `p95 = {cfps['p95']}`)",
            f"- **AI Pipeline FPS (`M1b`):** `mean = {pfps['mean']} FPS` (`p5 = {pfps['p5']}`, `p50 = {pfps['p50']}`, `p95 = {pfps['p95']}`)",
            f"- **Độ trôi RAM tiến trình:** `{mem['post_warmup_start_ram_mb']} MB -> {mem['end_ram_mb']} MB` (`drift = {mem['ram_drift_mb']} MB`, độ dốc `{mem['ram_linear_slope_mb_per_hour']} MB/giờ`)",
            f"- **Độ trôi PyTorch Tensor VRAM:** `{mem['post_warmup_start_pytorch_vram_mb']} MB -> {mem['end_pytorch_vram_mb']} MB` (`drift = {mem['pytorch_vram_drift_mb']} MB`)",
            f"- **Độ tin cậy luồng:** `dropped_frames = {rel['total_dropped_frames']}`, `camera_reconnects = {rel['camera_session_reconnects']}`, `offline_samples = {rel['offline_telemetry_samples']}`",
        ])
    md_path.write_text("\n".join(md_lines) + "\n", encoding="utf-8")
    return summary


def main():
    parser = argparse.ArgumentParser(description="Chạy đo độ bền thực tế M1b trên webcam laptop (mặc định 60 phút)")
    parser.add_argument("--duration-min", type=float, default=60.0, help="Thời lượng chạy tính bằng phút (mặc định 60)")
    parser.add_argument("--duration-sec", type=float, default=None, help="Ghi đè thời lượng bằng giây (để chạy thử nhanh)")
    parser.add_argument("--interval-sec", type=float, default=5.0, help="Chu kỳ ghi CSV telemetry (mặc định 5s)")
    parser.add_argument("--camera", type=int, default=settings.CAMERA_INDEX)
    parser.add_argument("--mock-camera", action="store_true", help="Dùng luồng frame giả lập cho kiểm thử phần mềm")
    args = parser.parse_args()

    dur_sec = float(args.duration_sec) if args.duration_sec is not None else float(args.duration_min) * 60.0
    print("=" * 76)
    print(f" [P1-04 ENDURANCE] BẮT ĐẦU GIÁM SÁT ĐỘ BỀN M1b ({dur_sec:.0f}s | chu kỳ {args.interval_sec}s)")
    print("=" * 76)
    summary = run_endurance_session(
        duration_sec=dur_sec,
        interval_sec=args.interval_sec,
        camera_index=args.camera,
        mock_camera=args.mock_camera,
    )
    print("-" * 76)
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    print("=" * 76)


if __name__ == "__main__":
    main()
