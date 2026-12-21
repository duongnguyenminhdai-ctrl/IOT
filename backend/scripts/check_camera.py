"""
Script kiểm tra kết nối Webcam USB / Integrated Camera & nhận diện thử YOLOv8n.
Phục vụ Nhiệm vụ 1 của Thành viên 2 (Edge AI & Backend).

Cách chạy:
  cd IOT/backend
  .\\venv\\Scripts\\python.exe scripts\\check_camera.py
  .\\venv\\Scripts\\python.exe scripts\\check_camera.py --preview   # Mở cửa sổ xem trực tiếp
"""
import argparse
import os
import sys
import time

import cv2
import numpy as np

# Đảm bảo import được package app.*
BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from app.config import settings


def scan_cameras(max_index: int = 3):
    print("=" * 68)
    print(" [1/3] QUÉT DANH SÁCH CAMERA KẾT NỐI TRÊN WINDOWS (CAP_DSHOW)")
    print("=" * 68)
    found = []
    for idx in range(max_index + 1):
        t0 = time.perf_counter()
        cap = cv2.VideoCapture(idx, cv2.CAP_DSHOW)
        if not cap.isOpened():
            cap = cv2.VideoCapture(idx)
        if cap.isOpened():
            cap.set(cv2.CAP_PROP_FRAME_WIDTH, settings.FRAME_WIDTH)
            cap.set(cv2.CAP_PROP_FRAME_HEIGHT, settings.FRAME_HEIGHT)
            ret, frame = cap.read()
            dt_ms = (time.perf_counter() - t0) * 1000.0
            if ret and frame is not None:
                h, w = frame.shape[:2]
                backend_name = cap.getBackendName()
                print(f"  [OK] Camera Index #{idx}: {w}x{h} | Backend: {backend_name} | Init: {dt_ms:.1f} ms")
                found.append((idx, w, h, backend_name))
            else:
                print(f"  [WARN] Camera Index #{idx}: Mở được nhưng không đọc được frame.")
            cap.release()
        else:
            print(f"  [--] Camera Index #{idx}: Không có thiết bị")
    return found


def verify_capture_and_yolo(camera_index: int, show_preview: bool = False):
    print("\n" + "=" * 68)
    print(f" [2/3] ĐO TỐC ĐỘ THU HÌNH WEBCAM INDEX #{camera_index}")
    print("=" * 68)

    cap = cv2.VideoCapture(camera_index, cv2.CAP_DSHOW)
    if not cap.isOpened():
        cap = cv2.VideoCapture(camera_index)

    if not cap.isOpened():
        print(f"  [ERROR] Không thể mở Camera Index #{camera_index}!")
        return 1

    cap.set(cv2.CAP_PROP_FRAME_WIDTH, settings.FRAME_WIDTH)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, settings.FRAME_HEIGHT)
    cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)

    # Warm-up 5 frames
    last_frame = None
    for _ in range(5):
        ret, frm = cap.read()
        if ret and frm is not None:
            last_frame = frm

    if last_frame is None:
        print("  [ERROR] Camera không trả về khung hình hợp lệ!")
        cap.release()
        return 1

    # Đo FPS đọc thô 30 frames
    n_frames = 30
    t_start = time.perf_counter()
    read_ok = 0
    for _ in range(n_frames):
        ret, frm = cap.read()
        if ret and frm is not None:
            last_frame = frm
            read_ok += 1
    elapsed = time.perf_counter() - t_start
    raw_fps = read_ok / elapsed if elapsed > 0 else 0.0
    h, w = last_frame.shape[:2]
    print(f"  [OK] Độ phân giải thực tế : {w}x{h}")
    print(f"  [OK] Đọc thành công       : {read_ok}/{n_frames} frames trong {elapsed:.2f}s ({raw_fps:.1f} FPS)")

    print("\n" + "=" * 68)
    print(" [3/3] KIỂM TRA SUY LUẬN YOLOv8n + VÙNG ROI TRÊN KHUNG HÌNH THỰC")
    print("=" * 68)
    from app.services.loitering_engine import LoiteringEngine

    engine = LoiteringEngine()
    t0 = time.perf_counter()
    annotated, detections = engine.process_frame(last_frame)
    infer_ms = (time.perf_counter() - t0) * 1000.0

    os.makedirs(settings.SNAPSHOT_DIR, exist_ok=True)
    out_dir = os.path.dirname(settings.SNAPSHOT_DIR) or "./data"
    os.makedirs(out_dir, exist_ok=True)
    preview_path = os.path.abspath(os.path.join(out_dir, "camera_check_preview.jpg"))
    cv2.imwrite(preview_path, annotated)

    metrics = engine.get_metrics()
    print(f"  [OK] Thiết bị suy luận AI : {metrics['device']} ({metrics['device_name']})")
    print(f"  [OK] Thời gian xử lý đầu  : {infer_ms:.1f} ms")
    print(f"  [OK] Số người phát hiện   : {len(detections)}")
    print(f"  [OK] Ảnh kiểm tra đã lưu  : {preview_path}")

    if show_preview:
        print("\n  [INFO] Đang mở cửa sổ Live Preview (nhấn 'Q' hoặc ESC để đóng)...")
        while True:
            ret, frm = cap.read()
            if not ret or frm is None:
                break
            vis, _ = engine.process_frame(frm)
            cv2.imshow("Edge AI Camera Check (Press Q to Exit)", vis)
            key = cv2.waitKey(1) & 0xFF
            if key in (27, ord("q"), ord("Q")):
                break
        cv2.destroyAllWindows()

    cap.release()
    print("\n==> KẾT LUẬN: Webcam & YOLOv8n sẵn sàng hoạt động 100%!")
    return 0


def main():
    parser = argparse.ArgumentParser(description="Kiểm tra USB Webcam & YOLOv8n cho Thành viên 2")
    parser.add_argument("--index", type=int, default=settings.CAMERA_INDEX, help="Chỉ số camera (mặc định từ .env)")
    parser.add_argument("--preview", action="store_true", help="Mở cửa sổ xem video trực tiếp")
    args = parser.parse_args()

    scan_cameras(max_index=3)
    sys.exit(verify_capture_and_yolo(args.index, show_preview=args.preview))


if __name__ == "__main__":
    main()
