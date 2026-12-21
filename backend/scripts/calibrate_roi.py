"""
Công cụ cân chỉnh tọa độ đa giác vùng cửa (ROI Calibration Tool).
Phục vụ Nhiệm vụ 2 của Thành viên 2:
- Lưu tọa độ chuẩn hóa [x, y] vào backend/data/roi_config.json
- Đồng bộ ngược DEFAULT_ROI_PERCENT vào backend/app/config.py (khi có cờ --sync-config hoặc lưu từ GUI)
- Xuất ảnh minh họa đa giác ROI ra backend/data/roi_calibrated_preview.jpg để chèn vào Báo cáo.

Cách chạy:
  1) Mở giao diện chuột trực quan trên Webcam:
     .\\venv\\Scripts\\python.exe scripts\\calibrate_roi.py

  2) Hoặc cập nhật bằng tọa độ phần trăm qua dòng lệnh & chụp ảnh preview:
     .\\venv\\Scripts\\python.exe scripts\\calibrate_roi.py --points "0.20,0.25 0.80,0.25 0.90,0.95 0.10,0.95" --sync-config
"""
import argparse
import os
import re
import sys
from typing import List, Tuple

import cv2
import numpy as np

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from app.config import settings
from app.services.loitering_engine import LoiteringEngine


def sync_default_roi_in_config_py(points: List[Tuple[float, float]]) -> str:
    """Cập nhật hằng số DEFAULT_ROI_PERCENT trong backend/app/config.py."""
    config_path = os.path.join(BACKEND_DIR, "app", "config.py")
    with open(config_path, "r", encoding="utf-8") as f:
        content = f.read()

    formatted_lines = ["    DEFAULT_ROI_PERCENT: List[Tuple[float, float]] = ["]
    for i, (x, y) in enumerate(points):
        comma = "," if i < len(points) - 1 else ""
        formatted_lines.append(f"        ({x:.3f}, {y:.3f}){comma}")
    formatted_lines.append("    ]")
    replacement = "\n".join(formatted_lines)

    pattern = r"    DEFAULT_ROI_PERCENT:\s*List\[Tuple\[float,\s*float\]\]\s*=\s*\[[\s\S]*?\]"
    if not re.search(pattern, content):
        raise RuntimeError("Không tìm thấy khối DEFAULT_ROI_PERCENT trong app/config.py")

    updated = re.sub(pattern, replacement, content, count=1)
    with open(config_path, "w", encoding="utf-8") as f:
        f.write(updated)
    return config_path


def save_roi_preview_image(points: List[Tuple[float, float]], camera_index: int) -> str:
    """Chụp một khung hình thực tế (hoặc khung nền mô phỏng) có vẽ các đỉnh đa giác ROI V1..Vn."""
    cap = cv2.VideoCapture(camera_index, cv2.CAP_DSHOW)
    if not cap.isOpened():
        cap = cv2.VideoCapture(camera_index)

    frame = None
    if cap.isOpened():
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, settings.FRAME_WIDTH)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, settings.FRAME_HEIGHT)
        for _ in range(5):
            ret, frm = cap.read()
            if ret and frm is not None:
                frame = frm
        cap.release()

    if frame is None:
        frame = np.zeros((settings.FRAME_HEIGHT, settings.FRAME_WIDTH, 3), dtype=np.uint8)
        frame[:] = (35, 35, 35)

    h, w = frame.shape[:2]
    poly = np.array([[int(px * w), int(py * h)] for px, py in points], dtype=np.int32)

    vis = frame.copy()
    mask = np.zeros_like(vis)
    cv2.fillPoly(mask, [poly], (0, 200, 0))
    cv2.addWeighted(mask, 0.22, vis, 0.78, 0, vis)
    cv2.polylines(vis, [poly], isClosed=True, color=(0, 255, 0), thickness=2)

    for idx, ((px, py), (vx, vy)) in enumerate(zip(points, poly), start=1):
        cv2.circle(vis, (int(vx), int(vy)), 7, (0, 165, 255), -1)
        cv2.circle(vis, (int(vx), int(vy)), 9, (255, 255, 255), 2)
        label = f"V{idx}({px:.2f}, {py:.2f})"
        cv2.putText(
            vis,
            label,
            (min(int(vx) + 12, w - 180), max(int(vy) - 10, 25)),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.55,
            (255, 255, 255),
            2,
            cv2.LINE_AA,
        )

    cv2.rectangle(vis, (0, 0), (w, 38), (20, 20, 20), -1)
    cv2.putText(
        vis,
        f"CALIBRATED DOOR ROI POLYGON ({len(points)} vertices | {w}x{h})",
        (16, 25),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.65,
        (0, 255, 180),
        2,
    )

    out_dir = os.path.dirname(settings.ROI_CONFIG_PATH) or "./data"
    os.makedirs(out_dir, exist_ok=True)
    out_path = os.path.abspath(os.path.join(out_dir, "roi_calibrated_preview.jpg"))
    cv2.imwrite(out_path, vis)
    return out_path


def parse_points_arg(raw: str) -> List[Tuple[float, float]]:
    pts: List[Tuple[float, float]] = []
    for token in raw.strip().split():
        x_str, y_str = token.split(",")
        x, y = float(x_str), float(y_str)
        if not (0.0 <= x <= 1.0 and 0.0 <= y <= 1.0):
            raise ValueError(f"Tọa độ ({x}, {y}) phải nằm trong đoạn [0.0, 1.0]")
        pts.append((round(x, 3), round(y, 3)))
    if len(pts) < 3:
        raise ValueError("Đa giác ROI cần tối thiểu 3 điểm.")
    return pts


def run_interactive_gui(camera_index: int, sync_config: bool):
    cap = cv2.VideoCapture(camera_index, cv2.CAP_DSHOW)
    if not cap.isOpened():
        cap = cv2.VideoCapture(camera_index)
    if not cap.isOpened():
        print(f"[ERROR] Không thể mở Camera #{camera_index}.")
        return 1

    cap.set(cv2.CAP_PROP_FRAME_WIDTH, settings.FRAME_WIDTH)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, settings.FRAME_HEIGHT)

    clicked: List[Tuple[float, float]] = []
    win_name = "ROI Calibration - Click 3-8 diem | [S] Luu | [R] Reset | [Q] Thoat"

    def on_mouse(event, x, y, flags, param):
        frame_wh = param
        if event == cv2.EVENT_LBUTTONDOWN and len(clicked) < 8:
            fw, fh = frame_wh
            clicked.append((round(x / fw, 3), round(y / fh, 3)))

    cv2.namedWindow(win_name)
    print("[INFO] Hướng dẫn cân chỉnh ROI:")
    print("  - Click chuột trái lần lượt vào các góc thềm trước cửa (3 - 8 điểm)")
    print("  - Nhấn 'R' để xóa chọn lại | Nhấn 'S' hoặc ENTER để Lưu | Nhấn 'Q'/ESC để thoát")

    while True:
        ret, frame = cap.read()
        if not ret or frame is None:
            continue
        h, w = frame.shape[:2]
        cv2.setMouseCallback(win_name, on_mouse, (w, h))

        vis = frame.copy()
        if len(clicked) >= 2:
            poly = np.array([[int(px * w), int(py * h)] for px, py in clicked], dtype=np.int32)
            cv2.polylines(vis, [poly], isClosed=(len(clicked) >= 3), color=(0, 255, 0), thickness=2)
        for i, (px, py) in enumerate(clicked, start=1):
            cv2.circle(vis, (int(px * w), int(py * h)), 6, (0, 165, 255), -1)
            cv2.putText(vis, f"V{i}", (int(px * w) + 8, int(py * h) - 8), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2)

        cv2.rectangle(vis, (0, 0), (w, 36), (20, 20, 20), -1)
        cv2.putText(
            vis,
            f"Points: {len(clicked)} | Left-Click: Add | [S/Enter]: Save | [R]: Reset | [Q]: Quit",
            (15, 24),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.58,
            (0, 255, 200),
            2,
        )
        cv2.imshow(win_name, vis)

        key = cv2.waitKey(15) & 0xFF
        if key in (ord("r"), ord("R")):
            clicked.clear()
        elif key in (13, ord("s"), ord("S")):
            if len(clicked) < 3:
                print("[WARN] Cần chọn ít nhất 3 điểm!")
                continue
            engine = LoiteringEngine()
            engine.save_roi_percent(clicked, persist=True)
            print(f"[OK] Đã lưu ROI vào {os.path.abspath(settings.ROI_CONFIG_PATH)}: {clicked}")
            if sync_config:
                cfg_file = sync_default_roi_in_config_py(clicked)
                print(f"[OK] Đã đồng bộ DEFAULT_ROI_PERCENT vào {cfg_file}")
            break
        elif key in (27, ord("q"), ord("Q")):
            break

    cap.release()
    cv2.destroyAllWindows()
    if len(clicked) >= 3:
        preview = save_roi_preview_image(clicked, camera_index)
        print(f"[OK] Đã xuất ảnh minh họa ROI: {preview}")
    return 0


def main():
    parser = argparse.ArgumentParser(description="Công cụ cân chỉnh tọa độ đa giác ROI cửa")
    parser.add_argument("--index", type=int, default=settings.CAMERA_INDEX, help="Chỉ số camera")
    parser.add_argument("--points", type=str, default="", help='Chuỗi tọa độ VD: "0.22,0.24 0.78,0.24 0.88,0.95 0.12,0.95"')
    parser.add_argument("--sync-config", action="store_true", help="Đồng bộ trực tiếp vào DEFAULT_ROI_PERCENT trong app/config.py")
    parser.add_argument("--show", action="store_true", help="Hiển thị cấu hình ROI hiện hành và xuất ảnh preview")
    args = parser.parse_args()

    if args.points:
        pts = parse_points_arg(args.points)
        engine = LoiteringEngine()
        engine.save_roi_percent(pts, persist=True)
        print(f"[OK] Đã lưu tọa độ ROI mới vào {os.path.abspath(settings.ROI_CONFIG_PATH)}:")
        for i, p in enumerate(pts, 1):
            print(f"     Đỉnh V{i}: x={p[0]:.3f}, y={p[1]:.3f}")
        if args.sync_config:
            cfg = sync_default_roi_in_config_py(pts)
            print(f"[OK] Đã cập nhật DEFAULT_ROI_PERCENT trong: {cfg}")
        preview = save_roi_preview_image(pts, args.index)
        print(f"[OK] Ảnh preview vùng ROI đã lưu tại: {preview}")
        return

    if args.show:
        engine = LoiteringEngine()
        pts = [tuple(p) for p in engine.current_roi_percent]
        print(f"[INFO] Vùng ROI đang áp dụng ({len(pts)} đỉnh): {pts}")
        preview = save_roi_preview_image(pts, args.index)
        print(f"[OK] Ảnh preview vùng ROI đã lưu tại: {preview}")
        return

    sys.exit(run_interactive_gui(args.index, sync_config=True))


if __name__ == "__main__":
    main()
