# BÁO CÁO KẾT QUẢ ĐO ĐẠC THỰC NGHIỆM PHÂN HỆ EDGE AI & BACKEND (THÀNH VIÊN 2)

- **Thời điểm đo:** `2026-12-10 16:54:08`
- **Môi trường phần mềm:** Python `3.13.5`, PyTorch `2.11.0+cu128`, Ultralytics `8.4.231`, OpenCV `5.1.0`
- **Phần cứng GPU:** `NVIDIA GeForce RTX 5060 Laptop GPU` (CUDA `12.8`)

## 1. Bảng đo tốc độ xử lý YOLOv8n + ByteTrack + Kiểm tra đa giác ROI + Vẽ HUD

| Thiết bị suy luận | Độ phân giải | AI + ByteTrack (ms) | ROI + Vẽ HUD (ms) | Tổng độ trễ/Frame (ms) | P95 (ms) | FPS Trung bình |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **CPU** | `1280x720` | 20.19 | 2.15 | **22.34 ± 1.16** | 23.80 | **44.77 FPS** |
| **CPU** | `1920x1080` | 20.58 | 3.71 | **24.29 ± 0.91** | 24.79 | **41.18 FPS** |
| **GPU (NVIDIA GeForce RTX 5060 Laptop GPU)** | `1280x720` | 11.14 | 2.03 | **13.17 ± 3.85** | 19.26 | **75.95 FPS** |
| **GPU (NVIDIA GeForce RTX 5060 Laptop GPU)** | `1920x1080` | 11.42 | 3.64 | **15.06 ± 3.78** | 20.73 | **66.38 FPS** |

## 2. Bảng đo độ trễ chuỗi phản ứng cảnh báo (Alert Dispatch Latency Breakdown)

| Công đoạn trong luồng cảnh báo | Phương thức đo | Độ trễ trung bình (ms) | P95 / Ghi chú |
| :--- | :--- | :---: | :--- |
| **1. Kết xuất & Lưu ảnh Snapshot JPEG (720p)** | `cv2.imwrite` có vẽ BBox + Watermark | **2.97 ms** | P95: 3.17 ms |
| **2. Ghi nhận sự cố vào CSDL SQLite** | SQLAlchemy `INSERT` + `COMMIT` | **7.39 ms** | P95: 8.08 ms |
| **3. Phát lệnh kích hoạt còi MQTT (QoS 1)** | Local MQTT v3.1.1 QoS 1 Loopback (127.0.0.1) | **0.21 ms** | P95: 0.36 ms |
| **4. Kết nối HTTPS tới Telegram Cloud API** | Đo HTTPS RTT thực tế tới api.telegram.org (chưa điền BOT_TOKEN) | **2527.3 ms** (RTT) | Ước tính gửi ảnh 720p: ~6065 ms |
