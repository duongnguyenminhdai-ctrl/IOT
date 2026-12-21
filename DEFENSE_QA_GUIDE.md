# CẨM NANG CÂU HỎI & TRẢ LỜI PHẢN BIỆN BẢO VỆ ĐỒ ÁN (DEFENSE Q&A GUIDE)

Tài liệu tổng hợp các câu hỏi chuyên sâu Hội đồng thường hỏi nhất cho đề tài **Hệ thống IoT giám sát và phát hiện xâm nhập trước cửa nhà dựa trên phân tích hành vi bất thường**, chia theo đúng chuyên môn của 3 thành viên.

---

## PHẦN 1: DÀNH CHO THÀNH VIÊN 1 (PHẦN CỨNG & FIRMWARE ESP32)

### Câu 1.1: Tại sao cảm biến cửa từ MC-38 phải dùng ngắt ngoài (`attachInterrupt`) với từ khóa `IRAM_ATTR`, trong khi cảm biến PIR HC-SR501 chỉ đọc bằng `digitalRead()` mỗi 250ms?
* **Trả lời:**
  - **Cảm biến cửa từ MC-38** giám sát hành vi cạy/mở cửa — đây là sự kiện an ninh tới hạn hoặc có thể xảy ra chớp nhoáng (kẻ gian hé cửa rồi khép lại ngay). Sử dụng ngắt phần cứng `CHANGE` nạp hàm xử lý vào bộ nhớ RAM nội (`IRAM_ATTR`) giúp ESP32 bắt sự kiện trong **< 1 micro-giây đến < 1 mili-giây**, không bao giờ bị bỏ lỡ ngay cả khi CPU đang bận vẽ màn hình OLED I2C hay xử lý gói tin WiFi/MQTT.
  - Ngược lại, **PIR HC-SR501** bản chất phần cứng đã giữ mức logic `HIGH` tối thiểu 2–3 giây mỗi khi phát hiện bức xạ hồng ngoại thân nhiệt (do mạch xử lý BISS0001 trên module). Vì vậy, lấy mẫu định kỳ mỗi `250ms` bằng bộ định thời non-blocking `millis()` vừa hoàn toàn đủ chính xác, vừa tránh nhiễu ngắt liên tục không cần thiết.

### Câu 1.2: Nếu mất kết nối WiFi hoặc sập máy chủ Edge AI thì mạch ESP32 có bị treo hay mất khả năng chống trộm cửa không?
* **Trả lời:** **Không.** Firmware được thiết kế theo nguyên lý **Local Edge Reflex & Strictly Non-blocking**:
  1. Toàn bộ vòng lặp `loop()` không dùng `delay()`, việc thử kết nối lại MQTT được giãn cách mỗi `5000ms` (`MQTT_RECONNECT_INTERVAL`).
  2. Khi hệ thống đang `ARMED` và cửa bị mở (`currentDoor == "OPEN"`), ESP32 **kích hoạt ngay lập tức Buzzer, LED Đỏ và Relay tại chỗ** trước khi kiểm tra `mqttClient.connected()`. Do đó kẻ gian cắt WiFi hay rút nguồn máy chủ thì mở cửa còi vẫn hú ngay lập tức.

### Câu 1.3: Tại sao trong code cấu hình Relay mức tích cực là `LOW` (`RELAY_ACTIVE_LEVEL = LOW`) và MC-38 dùng `INPUT_PULLUP`?
* **Trả lời:**
  - Hầu hết module Relay 5V 1 kênh có **Optocoupler (cách ly quang)** kích dẫn khi chân `IN` được kéo xuống mức `LOW` — cấu hình mặc định chân GPIO ở mức `HIGH` lúc khởi động giúp Relay không bị đóng nhầm khi ESP32 vừa cấp nguồn.
  - Cảm biến từ **MC-38** là công tắc lưỡi gà (Reed switch) thường mở, một đầu nối `GND`, một đầu nối `GPIO 14` bật điện trở kéo lên nội `INPUT_PULLUP`. Khi cửa đóng (nam châm sát công tắc), tiếp điểm dẫn xuống `GND` đọc `LOW`; khi cửa mở hoặc **kẻ gian cắt đứt dây cảm biến**, mạch hở kéo lên `HIGH` &rarr; hệ thống lập tức báo động (thiết kế **Fail-Safe** chống cắt dây!).

---

## PHẦN 2: DÀNH CHO THÀNH VIÊN 2 (EDGE AI, THỊ GIÁC MÁY TÍNH & BACKEND — CHUYÊN SÂU)

### Câu 2.1: Tại sao nhóm chọn YOLOv8n (Nano) kết hợp ByteTrack mà không chỉ dùng YOLOv8 đơn thuần hoặc dùng các mô hình lớn hơn (YOLOv8m/l)?
* **Trả lời:**
  1. **Lý do chọn bản Nano (`yolov8n.pt`, ~3.2 triệu tham số):** Bài toán yêu cầu chạy **thời gian thực 24/7 trên thiết bị biên (Edge Laptop/Mini PC)**, chỉ cần phát hiện lớp `person` (`class 0`). YOLOv8n với kiến trúc **C2f Backbone + Anchor-free Decoupled Head** đạt tốc độ rất cao cả trên GPU lẫn CPU phổ thông mà độ chính xác với đối tượng người ở cự ly gần trước cửa (1–5m) gần tương đương các bản lớn hơn.
  2. **Tại sao bắt buộc phải có ByteTrack:** YOLOv8 đơn thuần chỉ là **Object Detector** trên từng khung hình độc lập — nó chỉ biết khung hình này có 1 người, không biết người ở frame thứ $t$ và frame thứ $t+1$ có phải là **cùng một người** hay không. Để tính chính xác **Dwell Time (thời gian lảng vảng $\Delta t = t_{\text{now}} - t_{\text{first\_seen}}$)** của từng cá nhân khi có nhiều người đi ngang qua cửa (ví dụ shipper giao hàng đứng cùng người đi đường), bắt buộc phải dùng thuật toán đa theo dõi **ByteTrack** để gán và duy trì `track_id` duy nhất cho từng đối tượng.
  3. **Ưu điểm cốt lõi của ByteTrack so với SORT/DeepSORT:** ByteTrack không cần mạng Re-ID nặng nề (tiết kiệm GPU/CPU) mà sử dụng **Kalman Filter + Hungarian Matching hai pha**: ghép các hộp giới hạn điểm tin cậy cao trước, sau đó tận dụng cả các hộp có điểm tin cậy thấp (khi đối tượng bị che khuất một phần bởi cánh cửa hoặc cúi người) để giữ liền mạch `track_id`, không bị đứt quãng bộ đếm 20 giây.

### Câu 2.2: Khi kiểm tra một người có đứng trong vùng cấm trước cửa (ROI) hay không, tại sao nhóm lại lấy điểm neo ở chính giữa cạnh đáy $\text{Anchor} = \left(\frac{x_1+x_2}{2}, y_2\right)$ thay vì lấy tâm của Bounding Box?
* **Trả lời:** *(Câu hỏi ăn điểm thực tế về hình học phối cảnh camera)*
  - Vùng đa giác **ROI (`DOOR ZONE`)** được vẽ tương ứng với **mặt sàn/thềm ngay trước cửa nhà** trên ảnh 2D.
  - Trong phép chiếu phối cảnh của camera đặt hướng từ trên xuống, **tâm Bounding Box** nằm ở vùng ngực/bụng của người. Một người chỉ đi ngang qua ngoài vỉa hè/hành lang (ngoài thềm cửa) nhưng thân trên của họ trên ảnh chiếu vẫn có thể đè vào phần trên của đa giác ROI &rarr; gây **báo động giả (False Positive)**.
  - Ngược lại, điểm chính giữa cạnh dưới $\left(\frac{x_1+x_2}{2}, y_2\right)$ đại diện chính xác cho **vị trí bàn chân tiếp đất** trên mặt phẳng sàn. Đưa tọa độ bàn chân này vào hàm hình học `cv2.pointPolygonTest(roi_polygon, (anchor_x, anchor_y), False) >= 0` giúp xác định chuẩn xác người đó thực sự đang **đứng trên thềm cửa**.

### Câu 2.3: Nếu đối tượng đứng trước cửa lảng vảng 15 giây, bước lùi ra mép ROI trong 0.3 giây do nhiễu Bounding Box rồi bước vào lại thì bộ đếm 20 giây có bị reset về 0 không? Và nếu họ đứng luôn 5 phút thì Telegram có bị spam hàng trăm tin nhắn không?
* **Trả lời:** Nhóm đã giải quyết triệt để cả 2 bài toán biên này trong `loitering_engine.py`:
  1. **Chống nhiễu nhấp nháy ranh giới (Boundary Hysteresis):** Mỗi đối tượng `TrackedPerson` có biến đếm `consecutive_outside_frames`. Nếu đối tượng chỉ lệch nhẹ ra ngoài mép đa giác dưới **30 frames liên tiếp (~1 giây)** rồi quay lại, hệ thống xem đó là dao động bounding box và **giữ nguyên mốc `first_seen_roi`**. Chỉ khi rời khỏi vùng ROI thực sự > 30 frames (hoặc biến mất khỏi khung hình > 5 giây) thì trạng thái lảng vảng mới được xoá.
  2. **Chống spam cảnh báo 2 tầng (Dual Anti-Spam Mechanism):**
     - *Tầng đối tượng:* Mỗi `TrackedPerson` có cờ boolean `alert_triggered = True` ngay sau lần phát báo động đầu tiên — cùng một `track_id` đứng tiếp 5 phút cũng không bắn lại cảnh báo trùng lặp.
     - *Tầng toàn cục:* Hệ thống áp dụng `ALARM_COOLDOWN_SECONDS = 30.0` giây giữa hai lần kích hoạt liên tiếp để bảo vệ băng thông Telegram API (tránh lỗi HTTP 429 Rate Limit) và tránh làm treo còi.

### Câu 2.4: Làm thế nào hệ thống xử lý luồng Webcam USB mà không bị trễ hình tích lũy (buffer lag) và điều gì xảy ra nếu người dùng đóng trình duyệt Web Dashboard hoặc mở nhiều tab cùng lúc?
* **Trả lời:**
  1. **Khử trễ thu hình (`camera_stream.py`):** Trên Windows, OpenCV được khởi tạo với backend **`cv2.CAP_DSHOW` (DirectShow)** và ép `CAP_PROP_BUFFERSIZE = 1`. Một luồng nền (`daemon thread`) liên tục đọc frame mới nhất ghi đè vào biến `self.frame` có khoá `threading.Lock()`, đảm bảo AI luôn lấy khung hình ở thời điểm hiện tại (độ trễ gần bằng 0) thay vì đọc frame cũ nằm chờ trong hàng đợi USB.
  2. **Kiến trúc Background Vision Loop độc lập với HTTP Stream:** Vòng lặp suy luận YOLOv8n + ByteTrack chạy trên một **luồng nền chuyên biệt** ngay khi FastAPI khởi động (`lifespan`), có khóa đồng bộ `_infer_lock` và lưu sẵn khung hình đã vẽ HUD mới nhất.
     - Khi **đóng hoàn toàn trình duyệt Web**: Luồng nền AI vẫn tiếp tục canh cửa 24/7, vẫn hú còi ESP32 và gửi ảnh Telegram bình thường.
     - Khi **mở 3–5 tab Dashboard cùng lúc**: Các kết nối MJPEG (`/api/stream/video_feed`) chỉ lấy khung hình đã suy luận sẵn từ bộ nhớ đệm để stream ra trình duyệt, **không gọi lặp lại mô hình YOLO**, giữ nguyên trạng thái Kalman Filter của ByteTrack và không làm tăng tải GPU/CPU.

### Câu 2.5: Tại sao nhóm lưu lịch sử bằng SQLite kết hợp lưu file ảnh trên ổ đĩa thay vì lưu ảnh dạng BLOB/Base64 trực tiếp trong Database?
* **Trả lời:** Lưu ảnh JPEG (100–300 KB/ảnh) trực tiếp dạng BLOB trong SQLite sẽ làm file `.db` phình to rất nhanh, gây chậm các truy vấn `SELECT` danh sách lịch sử trên Dashboard. Thay vào đó, nhóm lưu ảnh gốc đã vẽ Bounding Box + Watermark thời gian vào thư mục `backend/data/snapshots/`, còn bảng `incidents` trong SQLite chỉ lưu đường dẫn `snapshot_path` kèm metadata (`timestamp`, `event_type`, `person_id`, `dwell_time`) được đánh chỉ mục (`INDEX`). Cách thiết kế này giúp API `/api/incidents/` phản hồi dưới vài mili-giây và FastAPI phục vụ file ảnh trực tiếp qua `FileResponse`.

---

## PHẦN 3: DÀNH CHO THÀNH VIÊN 3 (KIẾN TRÚC HỆ THỐNG, MQTT & WEB DASHBOARD)

### Câu 3.1: Tại sao hệ thống chọn giao thức MQTT thay vì để ESP32 gọi trực tiếp REST API (HTTP POST) lên FastAPI Server?
* **Trả lời:**
  - **Độ trễ & Overhead cực thấp:** Header gói tin MQTT chỉ tốn tối thiểu **2 bytes** trên kết nối TCP giữ sẵn (persistent connection), độ trễ truyền lệnh còi hú qua mạng LAN chỉ khoảng **2–15 ms**. Nếu dùng HTTP trên ESP32, mỗi lần gửi trạng thái hoặc hỏi lệnh còi phải bắt tay TCP mới hoặc ESP32 phải mở HTTP Server / polling liên tục, gây trễ hàng trăm mili-giây và tốn điện năng.
  - **Mô hình Publish/Subscribe phi tập trung:** ESP32 và FastAPI không cần biết IP trực tiếp của nhau theo kiểu ghép cứng 1-1 mà giao tiếp qua Mosquitto Broker trung tâm, rất dễ mở rộng thêm nhiều node cửa sau, cửa sổ hoặc còi phụ mà không phải sửa code Backend.

### Câu 3.2: Ý nghĩa của `QoS 1` và cờ `Retain = True` được nhóm sử dụng trong các topic MQTT của dự án là gì?
* **Trả lời:**
  - **`QoS 1` (At least once):** Dùng cho các lệnh quan trọng như kích hoạt báo động (`home/actuator/alarm`) và chuyển chế độ bảo vệ (`home/system/mode`), bắt buộc bên nhận phản hồi gói `PUBACK` để đảm bảo lệnh hú còi hoặc tắt bảo vệ không bị rớt gói trên sóng WiFi.
  - **`Retain = True`:** Dùng trên `home/system/mode`, `home/sensor/door` và `home/sensor/pir`. Broker sẽ lưu lại bản tin trạng thái cuối cùng; nhờ vậy nếu ESP32 hoặc Backend vừa khởi động lại sau khi mất điện, ngay khoảnh khắc `subscribe` nó sẽ nhận ngay trạng thái `ARMED`/`DISARMED` và trạng thái cửa hiện hành mà không phải chờ lần thay đổi tiếp theo.

### Câu 3.3: Cơ chế truyền video lên React Dashboard dùng chuẩn gì và công cụ "Cân chỉnh ROI" trên giao diện Web hoạt động như thế nào để khớp với mọi kích thước màn hình?
* **Trả lời:**
  - Luồng video sử dụng giao thức **MJPEG over HTTP (`multipart/x-mixed-replace; boundary=frame`)**, tương thích trực tiếp với thẻ `<img>` trên mọi trình duyệt mà không cần giải mã phức tạp, độ trễ hiển thị nội mạng LAN rất thấp (< 50 ms).
  - Công cụ **Cân chỉnh ROI** trong `LiveFeed.jsx` không gửi tọa độ pixel cố định (vì màn hình laptop, điện thoại có kích thước hiển thị khác nhau) mà chuẩn hóa tọa độ click chuột về **tỷ lệ phần trăm `[xPct, yPct]` trong đoạn `[0.0, 1.0]`** theo khung chứa video, sau đó gửi `POST /api/stream/roi`. Backend nhân tỷ lệ này với độ phân giải thực của khung hình camera (`1280x720` hoặc `1920x1080`) và lưu bền vững vào `roi_config.json`, đảm bảo vùng đa giác luôn khớp chính xác tuyệt đối ở mọi độ phân giải.
