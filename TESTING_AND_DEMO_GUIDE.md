# HƯỚNG DẪN KIỂM THỬ HỆ THỐNG & KỊCH BẢN DEMO BẢO VỆ ĐỒ ÁN

**Đề tài:** Hệ thống IoT giám sát và phát hiện xâm nhập trước cửa nhà dựa trên phân tích hành vi bất thường  
**Kiến trúc:** Hybrid Edge-IoT (Laptop Edge AI Server + ESP32 DevKit V1 + Mosquitto MQTT + React Dashboard + Telegram Bot)

---

## I. CHECKLIST CHUẨN BỊ TRƯỚC KHI DEMO (10 PHÚT TRƯỚC GIỜ BẢO VỆ)

1. **Mạng LAN nội bộ (WiFi 2.4GHz):**
   - Bật Hotspot điện thoại ở băng tần **2.4GHz** (ESP32 không kết nối được 5GHz).
   - Kết nối Laptop Edge Server vào Hotspot, gõ `ipconfig` trên PowerShell để kiểm tra địa chỉ IPv4 LAN (đảm bảo trùng với `MQTT_SERVER` đã nạp trong `esp32_security_node.ino`).
   - Đảm bảo Windows Firewall đã mở Inbound Port `1883` (TCP) cho Mosquitto.
2. **Thiết bị ngoại vi & Phần cứng:**
   - Cắm USB Webcam vào Laptop, cố định góc chiếu thẳng vào mô hình cửa vật lý.
   - Đóng cánh cửa mô hình để 2 má từ cảm biến **MC-38** áp sát nhau (trạng thái ban đầu `CLOSED`).
   - Cấp nguồn Micro-USB cho **ESP32 DevKit V1**, quan sát màn hình **OLED 0.96"**:
     - `MODE: [ARMED]`
     - `IP: 192.168.x.x` (đã có IP)
     - `MQTT: ONLINE`
     - `D: CLOSED | PIR: STILL`
3. **Khởi chạy Phần mềm Edge Server:**
   - Chạy `start_all.bat` tại thư mục gốc `IOT/` (tự động bật 3 cửa sổ: Mosquitto Broker `1883`, FastAPI Edge AI `8000`, React Dashboard `5173`).
   - Mở trình duyệt vào `http://localhost:5173`, xác nhận:
     - Badge góc phải trên hiển thị **Mosquitto Broker: Kết nối**.
     - Khung **Camera Cửa Chính** lên hình mượt, góc trên hiển thị `SYSTEM: ARMED`, `FPS` thực tế và vùng đa giác xanh lá `DOOR ZONE (ROI)`.
   - Mở sẵn ứng dụng **Telegram** trên điện thoại (hoặc Telegram Desktop) để Hội đồng thấy thông báo đẩy tức thời.

---

## II. QUY TRÌNH KIỂM THỬ ĐƠN LẺ CHO THÀNH VIÊN 2 (BACKEND & EDGE AI)

Trước khi ghép mạch với cả nhóm, chạy bộ lệnh kiểm chứng tự động trong `IOT/backend`:

```powershell
cd IOT\backend

# 1. Chạy bộ Unit Tests kiểm tra logic AI, lưu trữ ROI, khoá DISARMED, độ trễ Telegram & MQTT
.\venv\Scripts\python.exe -m pytest -v

# 2. Kiểm tra kết nối Webcam DirectShow, độ phân giải & xuất ảnh chụp thử
.\venv\Scripts\python.exe scripts\check_camera.py

# 3. Cấu hình & gửi thử ảnh cảnh báo qua Telegram Bot (đo độ trễ thực tế)
.\venv\Scripts\python.exe scripts\setup_telegram.py --test

# 4. (Tuỳ chọn) Mở cửa sổ OpenCV click chuột cân chỉnh 4 góc ROI trực tiếp
.\venv\Scripts\python.exe scripts\calibrate_roi.py

# 5. Đo Benchmark FPS (CPU vs GPU RTX 5060 ở 720p & 1080p) và độ trễ hệ thống
.\venv\Scripts\python.exe scripts\benchmark_tv2.py
```

---

## III. 4 KỊCH BẢN KIỂM THỬ & TRÌNH DIỄN THỰC TẾ (END-TO-END SCENARIOS)

### Kịch bản 1: Phát hiện hành vi lảng vảng trước cửa > 20 giây (`LOITERING`)
* **Mục tiêu:** Chứng minh khả năng cảnh báo **chủ động (proactive)** của Edge AI trước khi kẻ gian kịp tác động vật lý vào ổ khóa.
* **Điều kiện đầu vào:** Hệ thống ở chế độ `ARMED`, cửa `CLOSED`.
* **Thao tác thực hiện:**
  1. Một thành viên đóng vai đối tượng khả nghi bước vào vùng đa giác trước cửa (`DOOR ZONE - ROI`).
  2. Đứng hoặc đi lại quanh khu vực trong vùng ROI liên tục vượt quá **20.0 giây** (khi demo nhanh có thể giảm `LOITERING_THRESHOLD_SECONDS=8.0` trong `.env` nếu Hội đồng yêu cầu tiết kiệm thời gian).
* **Kết quả kỳ vọng (Pass Criteria):**
  - **0s – 19.9s:** Vùng đa giác ROI chuyển từ màu xanh lá sang đỏ cảnh báo có người; Bounding Box màu **cam** kèm bộ đếm thời gian tăng dần `ID #1 | 12.4s / 20s`; điểm chấm tròn dưới chân (`anchor point`) nằm trong đa giác.
  - **Tại mốc ≥ 20.0s:**
    1. Bounding Box chuyển sang màu **đỏ** với nhãn `! LOITERING ALERT !`.
    2. Backend lưu ảnh bằng chứng có đóng dấu thời gian vào `backend/data/snapshots/` và ghi bản ghi `LOITERING` vào SQLite.
    3. Backend publish `{"alarm": "ON"}` (QoS 1) lên `home/actuator/alarm` &rarr; **Còi Buzzer trên ESP32 hú xung nhịp 300ms, LED Đỏ sáng, Relay đóng, OLED hiện `! ALARM TRIGGERED !`**.
    4. **Điện thoại nhận ngay tin nhắn Telegram** kèm ảnh chụp đối tượng, Track ID và thời gian lảng vảng.
    5. Bảng **Nhật Ký Sự Cố** trên Web Dashboard xuất hiện dòng `Lảng Vảng (LOITERING)` có nút **Xem ảnh**.

---

### Kịch bản 2: Đột nhập cạy/mở cửa trái phép (`DOOR_BREACH`)
* **Mục tiêu:** Chứng minh phản xạ tức thì ở tầng phần cứng (ngắt `IRAM_ATTR` < 1ms) kết hợp ghi nhận bằng chứng hình ảnh ở tầng Edge AI.
* **Điều kiện đầu vào:** Hệ thống ở chế độ `ARMED`, còi đang tắt (`QUIET`), cửa đang đóng (`CLOSED`).
* **Thao tác thực hiện:** Mở cánh cửa mô hình làm tách 2 cực cảm biến từ **MC-38** (`GPIO 14`).
* **Kết quả kỳ vọng (Pass Criteria):**
  1. **Tức thì tại chỗ (< 1ms):** ESP32 kích hoạt ngay Buzzer, LED Đỏ và Relay mà không cần chờ mạng hay Server phản hồi.
  2. ESP32 publish `"OPEN"` lên `home/sensor/door` và `{"alarm":"ON"}` lên `home/actuator/alarm`.
  3. Thẻ **Cửa chính (MC-38)** trên Dashboard chuyển sang màu đỏ nhấp nháy `ĐANG MỞ`.
  4. Backend tự động trích xuất khung hình Webcam ngay khoảnh khắc cửa mở, lưu sự kiện `DOOR_BREACH` vào SQLite và bắn ảnh bằng chứng về **Telegram**.

---

### Kịch bản 3: Kích hoạt nút nhấn báo động khẩn cấp tại chỗ & từ xa (`PANIC_BUTTON` / `MANUAL_ALARM`)
* **Mục tiêu:** Kiểm chứng cơ chế cầu cứu khẩn cấp hai chiều khi chủ nhà phát hiện nguy hiểm.
* **Thao tác thực hiện:**
  - *Bước 3A (Vật lý):* Nhấn nút cứng **Panic** (`GPIO 15` trên mạch ESP32).
  - *Bước 3B (Từ xa):* Sau khi tắt còi, nhấn nút đỏ **Báo Động Khẩn Cấp (Panic)** trên Web Dashboard.
* **Kết quả kỳ vọng (Pass Criteria):**
  - Cả hai trường hợp đều kích hoạt còi Buzzer + Relay trên ESP32 ngay lập tức, cập nhật cảnh báo đỏ trên Dashboard, chụp snapshot từ Webcam lưu vào lịch sử sự cố và gửi thông báo khẩn về Telegram.

---

### Kịch bản 4: Cân chỉnh đa giác ROI trực quan & Điều khiển `Mute` / `Disarm`
* **Mục tiêu:** Chứng minh tính linh hoạt khi lắp đặt ở các góc camera khác nhau và khả năng kiểm soát hoàn toàn từ giao diện người dùng.
* **Thao tác thực hiện:**
  1. Khi còi đang hú, bấm **Tắt Còi / Reset Báo Động (Mute)** trên Dashboard &rarr; Còi ESP32 im ngay lập tức nhưng chế độ vẫn giữ `ARMED`.
  2. Bấm **Cân chỉnh ROI** trên góc khung hình Live Feed &rarr; Click 4 điểm bao quanh chân cánh cửa mô hình &rarr; Bấm **Lưu (4)**.
  3. Bấm **Tắt Bảo Vệ (Disarm)** trên Dashboard &rarr; Cho người đứng trong vùng ROI quá 20s và mở thử cửa MC-38.
* **Kết quả kỳ vọng (Pass Criteria):**
  - Đa giác ROI trên luồng video cập nhật ngay sang 4 đỉnh mới và được lưu bền vững vào `backend/data/roi_config.json` (khởi động lại Backend vẫn giữ nguyên vùng ROI đã vẽ).
  - Khi ở chế độ `DISARMED`: LED Xanh trên ESP32 tắt, OLED hiện `MODE: [DISARMED]`; mở cửa hoặc đứng trong vùng ROI quá 20s **hệ thống vẫn nhận diện/hiển thị trạng thái nhưng tuyệt đối không hú còi và không bắn cảnh báo giả**.

---

## IV. XỬ LÝ SỰ CỐ NHANH TẠI BÀN BẢO VỆ (TROUBLESHOOTING)

| Hiện tượng | Nguyên nhân phổ biến | Cách khắc phục trong 30 giây |
| :--- | :--- | :--- |
| ESP32 OLED báo `MQTT: OFFLINE` | IP Laptop trên Hotspot bị đổi hoặc Firewall Windows chặn cổng `1883` | Kiểm tra `ipconfig`, mở rule TCP `1883` hoặc tắt tạm Firewall mạng Private khi demo |
| Mở webcam nhận nhầm cam laptop thay vì cam USB rời | Laptop có sẵn cam tích hợp ở `index 0`, cam USB ở `index 1` | Đổi `CAMERA_INDEX=1` trong `IOT/backend/.env` rồi khởi động lại FastAPI |
| Demo cần rút ngắn thời gian chờ 20s | Thời gian bảo vệ giới hạn (5–7 phút demo) | Sửa `LOITERING_THRESHOLD_SECONDS=8.0` trong `IOT/backend/.env` để demo nhanh |
| Mất Internet trường học nên Telegram không gửi được | Sóng 4G trong phòng kín yếu | Kiến trúc **Hybrid Edge-IoT** vẫn chạy 100% qua LAN (AI, còi ESP32, Web, SQLite đều hoạt động độc lập không phụ thuộc Internet — điểm cộng lớn để giải thích với Hội đồng!) |
