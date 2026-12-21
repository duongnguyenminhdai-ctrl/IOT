# HƯỚNG DẪN KIỂM THỬ & KỊCH BẢN DEMO BẢO VỆ ĐỒ ÁN

Tài liệu này cung cấp các bước chuẩn bị và 4 kịch bản kiểm thử chuẩn (End-to-End Test Cases) cho nhóm 3 thành viên trước và trong buổi bảo vệ đồ án.

---

## 1. CHUẨN BỊ MÔI TRƯỜNG TRƯỚC KHI CHẠY DEMO

1. **Mạng LAN chung (WiFi 2.4GHz):**
   - Kết nối Laptop và ESP32 vào cùng một mạng WiFi 2.4GHz (hoặc phát Hotspot 4G từ điện thoại).
   - Chạy `ipconfig` trên Laptop lấy `IPv4 Address` Wi-Fi và cập nhật vào `MQTT_SERVER` trong `firmware/esp32_security_node/esp32_security_node.ino`.
2. **Khởi động phần mềm trên Laptop:**
   - Nhấp đúp [`start_all.bat`](./start_all.bat) (tự kiểm tra Mosquitto service cổng `1883`, chạy FastAPI cổng `8000` và Vite Dashboard cổng `5173`).
   - Mở trình duyệt tại `http://localhost:5173`.
3. **Kiểm tra ESP32 (hoặc chạy giả lập khi chưa có mạch):**
   - *Với mạch thật:* Cắm nguồn ESP32, kiểm tra OLED hiện đúng IP WiFi, `MQTT: ONLINE`, `MODE: [ARMED]`.
   - *Khi test không cần mạch:* Chạy `.\simulate_esp32.ps1` trên PowerShell để bắn tín hiệu MQTT giả lập.

---

## 2. KỊCH BẢN 1: PHÁT HIỆN HÀNH VI LẢNG VẢNG TRƯỚC CỬA (`LOITERING > 20s`)

| Bước | Thao tác | Kết quả mong đợi |
| :---: | :--- | :--- |
| **1** | Đảm bảo hệ thống ở chế độ **ARMED** trên Dashboard. | Badge trạng thái xanh `ĐÃ KÍCH HOẠT (ARMED)`, LED Xanh sáng. |
| **2** | Người thử nghiệm bước vào đa giác xanh (ROI) trước camera. | Khung nhận diện hiển thị `ID #x \| [s]s / 20s`, viền đa giác chuyển đỏ. |
| **3** | Đứng trong vùng ROI quá **20 giây** (có thể chỉnh `LOITERING_THRESHOLD_SECONDS` trong `backend/.env` xuống `10` để demo nhanh). | - Khung chuyển đỏ kèm cảnh báo `LOITERING ALERT!`.<br>- Lưu ảnh snapshot vào `backend/data/snapshots/`.<br>- Gửi ảnh + tin nhắn về Telegram Bot.<br>- Xuất MQTT `{"alarm":"ON"}` $\rightarrow$ Còi ESP32 hú, Relay đóng.<br>- Bảng **Incident Logs** trên Dashboard thêm dòng `LOITERING` có nút **Xem ảnh**. |
| **4** | Bấm **"Tắt Còi / Reset Báo Động"** trên Dashboard. | Còi ESP32 ngắt ngay lập tức, trạng thái còi trở về `BÌNH THƯỜNG`. |

---

## 3. KỊCH BẢN 2: PHÁT HIỆN CẠY / MỞ CỬA TRÁI PHÉP (`DOOR_BREACH`)

| Bước | Thao tác | Kết quả mong đợi |
| :---: | :--- | :--- |
| **1** | Cửa đóng (2 má cảm biến từ MC-38 chạm nhau), hệ thống đang **ARMED**. | OLED hiển thị `D: CLOSED`, Dashboard hiển thị `ĐÃ ĐÓNG`. |
| **2** | Tách 2 má cảm biến MC-38 cách nhau $> 15$ mm *(hoặc chọn phím `1` trong `simulate_esp32.ps1`)*. | - Ngắt phần cứng GPIO 14 phản ứng ngay ($< 10$ ms): Còi ESP32 kêu, LED Đỏ sáng, Relay đóng.<br>- OLED báo `! ALARM TRIGGERED !`.<br>- Dashboard đổi thẻ cửa sang đỏ `ĐANG MỞ` và ghi dòng `DOOR_BREACH` vào Incident Logs.<br>- Telegram nhận cảnh báo cửa mở trái phép. |
| **3** | Khép cửa lại (2 má MC-38 chạm nhau). | Trạng thái cửa trở về `ĐÃ ĐÓNG`, nhưng còi **vẫn giữ báo động** cho đến khi chủ nhà xác nhận tắt trên Dashboard. |
| **4** | Bấm **"Tắt Bảo Vệ (Disarm)"** trên Dashboard. | Hệ thống chuyển `DISARMED`, còi tắt, LED Xanh tắt, OLED hiện `[DISARMED]`. |

---

## 4. KỊCH BẢN 3: NÚT BÁO ĐỘNG KHẨN CẤP TẠI CHỖ (`PANIC_BUTTON`)

| Bước | Thao tác | Kết quả mong đợi |
| :---: | :--- | :--- |
| **1** | Nhấn nút khẩn cấp GPIO 15 trên mạch ESP32 *(hoặc phím `5` trong `simulate_esp32.ps1`)*. | Còi ESP32 hú ngay tại chỗ, xuất MQTT `{"alarm":"ON","reason":"PANIC_BUTTON"}`, thanh tiêu đề Dashboard nhấp nháy cảnh báo đỏ, OLED tăng bộ đếm `Alarms`. |
| **2** | Bấm **"Tắt Còi / Reset Báo Động"** trên Dashboard. | Còi tắt và Dashboard trở về trạng thái bình thường. |

---

## 5. KỊCH BẢN 4: HIỆU CHỈNH VÙNG ROI TRỰC QUAN TRÊN WEB

| Bước | Thao tác | Kết quả mong đợi |
| :---: | :--- | :--- |
| **1** | Trên khung LiveFeed của Dashboard, bấm **"Cân chỉnh ROI"**. | Con trỏ chuyển thành dấu cộng (`crosshair`), hiện thanh hướng dẫn. |
| **2** | Nhấp chuột 4 góc quanh khu vực trước cửa trên khung hình video. | Hiện đa giác nét đứt và đánh số các đỉnh `1, 2, 3, 4`. |
| **3** | Bấm **"Lưu (4)"**. | Backend cập nhật đa giác ROI mới qua `POST /api/stream/roi` và áp dụng ngay lập tức không cần khởi động lại server. |

