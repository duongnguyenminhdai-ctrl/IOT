# NGÂN HÀNG CÂU HỎI VẤN ĐÁP BẢO VỆ ĐỒ ÁN (DEFENSE Q&A GUIDE)
**Dành cho nhóm 3 thành viên chuẩn bị trả lời phản biện trước Hội đồng**

---

### PHẦN 1: PHẦN CỨNG & FIRMWARE ESP32 (Thành viên 1)

#### Q1: Tại sao chọn kiến trúc Hybrid Edge thay vì chạy AI trực tiếp trên ESP32 / ESP32-CAM?
> **Trả lời:** ESP32 có RAM ~520KB và CPU 240MHz, không đủ bộ nhớ và năng lực tính toán cho YOLOv8 + ByteTrack ở tốc độ thực. Ngoài ra ESP32-CAM bị chiếm gần hết chân GPIO cho module camera và stream WiFi dễ lag. Mô hình Hybrid tách biệt rõ: **ESP32 DevKit V1 (38 chân)** đảm nhiệm cảm biến nhạy thời gian thực + đủ chân cho MC-38, PIR, OLED, Buzzer, Relay, Panic, còn **Laptop (Edge Server)** nhận Webcam USB xử lý AI mượt mà.

#### Q2: Tại sao dùng Ngắt phần cứng (Hardware Interrupt) cho cảm biến cửa MC-38 thay vì đọc tuần tự trong `loop()`?
> **Trả lời:** Nếu chỉ dùng `digitalRead()` tuần tự trong `loop()`, khi ESP32 đang bận gửi MQTT hoặc vẽ màn hình OLED, thao tác mở cửa chớp nhoáng có thể bị trễ hoặc bỏ sót. Gắn ngắt `attachInterrupt(..., CHANGE)` trên **GPIO 14** giúp chip ghi nhận biến cố trong mili-giây và phản ứng còi hú ngay tại chỗ.

#### Q3: Firmware xử lý đa nhiệm không dùng `delay()` bằng cách nào?
> **Trả lời:** Toàn bộ vòng lặp trong `esp32_security_node.ino` dùng kỹ thuật **Non-blocking timer với `millis()`**: quét PIR (250ms), tạo xung bíp còi (300ms), cập nhật OLED (1000ms), tự động nối lại MQTT (5000ms) và chống rung phím Panic (50ms). CPU không bao giờ bị treo nên `mqttClient.loop()` luôn chạy liên tục.

---

### PHẦN 2: EDGE AI, THỊ GIÁC MÁY TÍNH & BACKEND (Thành viên 2)

#### Q1: Nhóm có phải tự thu thập dữ liệu train lại model hành vi không?
> **Trả lời:** Không cần train lại từ đầu. Hệ thống kết hợp **mô hình tiền huấn luyện (Pre-trained) YOLOv8n** (đã được huấn luyện trên bộ dữ liệu COCO cực lớn cho lớp `person`) với **luật phân tích không gian – thời gian (Spatio-temporal Rule)** qua ByteTrack + vùng đa giác ROI + thời gian lưu trú (`dwell_time > 20s`). Cách này chính xác, chạy real-time nhẹ trên Laptop và chỉnh được ngưỡng linh hoạt.

#### Q2: Tại sao phải kết hợp ByteTrack và lấy điểm chân làm điểm neo (Anchor Point)?
> **Trả lời:** YOLOv8 chỉ nhận diện từng khung hình rời rạc; **ByteTrack** giúp giữ cố định `Track ID` xuyên suốt để đếm đúng thời gian đứng của từng người. Lấy điểm chân `((x1+x2)/2, y2)` để kiểm tra bằng `cv2.pointPolygonTest` giúp xác định chính xác người đó có thực sự đứng trong khu vực trước cửa hay chỉ nghiêng thân/đi ngang qua phía xa.

#### Q3: Khắc phục hiện tượng trễ hình (Video Lag) khi đọc Webcam bằng OpenCV như thế nào?
> **Trả lời:** Lớp `VideoCamera` trong `camera_stream.py` chạy trên một **luồng nền độc lập (Worker Thread)** dùng backend DirectShow (`cv2.CAP_DSHOW`) với `CAP_PROP_BUFFERSIZE = 1`, liên tục đọc đè khung hình mới nhất để AI luôn xử lý hình ảnh tức thời, không bị dồn hàng đợi khung hình cũ.

---

### PHẦN 3: HỆ THỐNG MQTT, DASHBOARD & TÍCH HỢP (Thành viên 3)

#### Q1: Tại sao dùng giao thức MQTT thay vì HTTP REST để giao tiếp giữa ESP32 và Backend?
> **Trả lời:** MQTT có phần đầu gói tin rất nhỏ (tối thiểu 2 bytes), hoạt động theo mô hình Publish/Subscribe hai chiều thời gian thực trên một kết nối TCP duy trì liên tục, giúp Backend đẩy lệnh tắt/bật còi hoặc chuyển chế độ xuống ESP32 tức thì mà ESP32 không cần hỏi vòng (polling) tốn tài nguyên.

#### Q2: Hệ thống cấu hình QoS và Retain như thế nào?
> **Trả lời:** Các lệnh quan trọng (`home/actuator/alarm`, `home/system/mode`) dùng **QoS 1 (At least once)** để đảm bảo gói tin được giao nhận chắc chắn. Riêng topic `home/system/mode` bật cờ **`retain = true`** để khi ESP32 khởi động lại hoặc nối lại WiFi sẽ tự đồng bộ đúng chế độ `ARMED`/`DISARMED`.

#### Q3: Khi mạng Internet bị mất thì hệ thống còn hoạt động không?
> **Trả lời:** Vẫn hoạt động bình thường tại mạng nội bộ (**Local Survivability**). Do Mosquitto Broker, FastAPI Edge Server, Webcam và Web Dashboard đều vận hành trong mạng LAN, chỉ tính năng gửi tin nhắn Telegram tạm gián đoạn; còn phát hiện xâm nhập, còi hú, rơ-le, lưu SQLite và điều khiển trên Dashboard vẫn chạy 100%.

