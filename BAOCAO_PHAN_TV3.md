# NỘI DUNG BÁO CÁO PHẦN THÀNH VIÊN 3 (FULLSTACK, MQTT & TỔNG HỢP)
**Đề tài:** Hệ thống IoT giám sát và phát hiện xâm nhập trước cửa nhà dựa trên phân tích hành vi bất thường

> Tài liệu này chứa đầy đủ nội dung các phần do **Thành viên 3** phụ trách (đã được biên tập chuẩn văn phong đồ án và đồng bộ sang file Word [`BAOCAO_DO_AN_TEMPLATE_TV3.docx`](./BAOCAO_DO_AN_TEMPLATE_TV3.docx)).

---

## PHẦN ĐẦU: LỜI MỞ ĐẦU

Trong bối cảnh đô thị hóa ngày càng nhanh, nhu cầu đảm bảo an ninh cho nhà ở dân dụng ngày càng trở nên cấp thiết. Các hệ thống camera giám sát thông thường hiện nay chủ yếu hoạt động theo cơ chế **ghi hình thụ động** (chỉ xem lại sau khi sự cố đã xảy ra) hoặc phát hiện chuyển động đơn giản bằng thay đổi điểm ảnh (pixel motion), dẫn đến tỷ lệ báo động giả cao khi có vật nuôi, xe cộ đi qua hoặc thay đổi ánh sáng môi trường. Bên cạnh đó, các cảm biến cửa truyền thống thường chỉ phát tín hiệu khi cửa đã bị cạy mở, thiếu khả năng cảnh báo sớm các hành vi khả nghi bên ngoài cửa.

Xuất phát từ thực tế đó, nhóm thực hiện đề tài **"Hệ thống IoT giám sát và phát hiện xâm nhập trước cửa nhà dựa trên phân tích hành vi bất thường"** theo mô hình kiến trúc lai **Hybrid Edge-IoT**. Hệ thống kết hợp năng lực xử lý thị giác máy tính tại biên (Edge AI trên Laptop chạy YOLOv8n + ByteTrack) với độ tin cậy phản ứng thời gian thực của nút phần cứng IoT (ESP32 DevKit V1 gắn cảm biến cửa từ MC-38, cảm biến PIR HC-SR501, màn hình OLED, còi hú và rơ-le). Hệ thống không chỉ phát hiện ngay lập tức hành vi cạy mở cửa trái phép thông qua ngắt phần cứng, mà còn nhận diện và cảnh báo sớm hành vi lảng vảng bất thường (Loitering > 20 giây) ngay trước ngưỡng cửa, đồng thời gửi ảnh bằng chứng về điện thoại qua Telegram và cho phép giám sát, điều khiển tập trung trên giao diện Web Dashboard.

---

## CHƯƠNG 1: CƠ SỞ LÝ THUYẾT (PHẦN CỦA THÀNH VIÊN 3)

### 1.1. Tổng quan về Internet of Things (IoT) và Điện toán biên (Edge Computing)

#### 1.1.1. Khái niệm IoT trong nhà thông minh (Smart Home Security)
Internet of Things (IoT) là mạng lưới các thiết bị vật lý được tích hợp cảm biến, phần mềm và khả năng kết nối mạng để thu thập, trao đổi dữ liệu và thực thi điều khiển tự động. Trong lĩnh vực an ninh nhà thông minh, kiến trúc IoT điển hình gồm 3 tầng:
1. **Tầng cảm nhận (Perception Layer):** Bao gồm các cảm biến vật lý (cảm biến từ trường MC-38, cảm biến hồng ngoại thụ động PIR) và cơ cấu chấp hành (còi báo động, rơ-le đóng cắt, đèn báo, màn hình OLED).
2. **Tầng mạng và truyền thông (Network Layer):** Chịu trách nhiệm truyền tải trạng thái cảm biến và lệnh điều khiển qua mạng nội bộ WiFi LAN sử dụng các giao thức nhẹ như MQTT.
3. **Tầng ứng dụng (Application Layer):** Cung cấp giao diện giám sát trực quan trên trình duyệt web, lưu trữ nhật ký sự cố và đẩy thông báo tức thời tới thiết bị di động của người dùng.

#### 1.1.2. Mô hình Điện toán biên (Edge Computing) và Kiến trúc Hybrid Edge-IoT
Với các bài toán xử lý luồng video thời gian thực, việc đẩy toàn bộ khung hình từ camera lên máy chủ đám mây (Cloud AI) gặp ba rào cản lớn: độ trễ truyền tải cao, tiêu tốn băng thông Internet liên tục và rủi ro rò rỉ dữ liệu hình ảnh riêng tư của gia đình. Ngược lại, nếu chạy trực tiếp mô hình học sâu (Deep Learning) trên vi điều khiển giá rẻ như ESP32 thì bộ nhớ và năng lực tính toán không đáp ứng được tốc độ khung hình thực tế.

Do đó, đề tài lựa chọn **kiến trúc lai Hybrid Edge-IoT**:
- **Thiết bị ngoại vi (Physical IoT Node - ESP32):** Chuyên trách đọc cảm biến nhạy thời gian thực (ngắt phần cứng < 1 ms) và kích hoạt cơ cấu chấp hành tại chỗ.
- **Máy chủ biên cục bộ (Local Edge AI Server - Laptop/PC):** Thực hiện suy luận AI (YOLOv8n + ByteTrack), quản lý cơ sở dữ liệu SQLite và phục vụ Web Dashboard ngay trong mạng LAN.

Ưu điểm nổi bật của kiến trúc này là tính **tự chủ cục bộ (Local Survivability)**: ngay cả khi mất kết nối Internet bên ngoài, toàn bộ chức năng phát hiện xâm nhập, hú còi tại chỗ và điều khiển qua Dashboard nội bộ vẫn hoạt động bình thường.

---

### 1.2. Giao thức truyền thông MQTT

#### 1.2.1. Mô hình Publish / Subscribe và Mosquitto Broker
MQTT (Message Queuing Telemetry Transport) là giao thức truyền thông nhẹ hoạt động trên nền TCP/IP theo mô hình **Publish / Subscribe** (Xuất bản / Đăng ký), được thiết kế tối ưu cho các thiết bị IoT có tài nguyên hạn chế và đường truyền không ổn định. Khác với mô hình Client–Server truyền thống, các thiết bị (Client) không giao tiếp trực tiếp với nhau mà thông qua một máy chủ trung gian gọi là **MQTT Broker** (trong đề tài sử dụng **Eclipse Mosquitto**).

Hệ thống quy định bộ **MQTT Topics Contract** gồm 4 kênh chính:
- `home/sensor/door` (*ESP32 → Server*): Xuất bản trạng thái đóng/mở của cảm biến từ MC-38 (`"OPEN"` / `"CLOSED"`).
- `home/sensor/pir` (*ESP32 → Server*): Xuất bản trạng thái phát hiện chuyển động (`"MOTION"` / `"STILL"`).
- `home/actuator/alarm` (*Hai chiều*): Điều phối trạng thái kích hoạt hoặc tắt báo động (`{"alarm": "ON"}` / `{"alarm": "OFF"}`).
- `home/system/mode` (*Hai chiều*): Đồng bộ chế độ bảo vệ toàn hệ thống (`"ARMED"` / `"DISARMED"`).

#### 1.2.2. Cơ chế chất lượng dịch vụ (QoS) và Retained Message
MQTT hỗ trợ 3 mức chất lượng dịch vụ (Quality of Service):
- **QoS 0 (At most once):** Gửi tối đa một lần, không xác nhận, tốc độ nhanh nhất.
- **QoS 1 (At least once):** Đảm bảo gói tin được giao ít nhất một lần thông qua gói xác nhận `PUBACK`.
- **QoS 2 (Exactly once):** Đảm bảo gói tin đến đúng một lần thông qua bắt tay 4 bước.

Trong hệ thống an ninh của đề tài, các bản tin điều khiển quan trọng như kích hoạt còi (`home/actuator/alarm`) và chuyển chế độ (`home/system/mode`) sử dụng **QoS 1** kết hợp với cờ **Retain (`retain = true`)** cho trạng thái chế độ. Nhờ đó, khi ESP32 khởi động lại hoặc kết nối lại sau sự cố WiFi, Broker sẽ lập tức gửi lại trạng thái `ARMED`/`DISARMED` gần nhất để đồng bộ tức thì mà không bị lệch trạng thái.

#### 1.2.3. So sánh MQTT với HTTP/REST trong bài toán IoT

| Tiêu chí | Giao thức MQTT | Giao thức HTTP/REST |
| :--- | :--- | :--- |
| **Mô hình giao tiếp** | Publish / Subscribe qua Broker trung tâm | Request / Response trực tiếp Client–Server |
| **Kích thước phần đầu (Header)** | Nhỏ gọn (tối thiểu 2 bytes) | Lớn (vài trăm bytes văn bản ASCII) |
| **Cơ chế đẩy dữ liệu tức thời** | Push hai chiều thời gian thực qua 1 kết nối TCP bền vững | Client phải liên tục hỏi vòng (Polling) gây tốn tài nguyên |
| **Khả năng mở rộng đa thiết bị** | Dễ dàng gắn thêm node cảm biến mới cùng subscribe topic | Phải quản lý địa chỉ IP/endpoint của từng thiết bị |

---

## CHƯƠNG 2: MÔ HÌNH ĐỀ XUẤT (PHẦN CỦA THÀNH VIÊN 3)

### 2.1. Sơ đồ tổng quan hệ thống

Hệ thống được tổ chức thành 3 khối chức năng phối hợp chặt chẽ qua mạng LAN nội bộ:
1. **Khối ngoại vi IoT (ESP32 DevKit V1):** Thu thập tín hiệu từ cảm biến cửa từ MC-38 (GPIO 14, ngắt phần cứng), cảm biến chuyển động PIR HC-SR501 (GPIO 13), nút nhấn khẩn cấp Panic (GPIO 15); hiển thị thông tin trên màn hình OLED SSD1306 (I2C GPIO 21/22); và điều khiển Active Buzzer 5V (GPIO 27), Module Relay 5V (GPIO 26), LED Xanh/Đỏ (GPIO 4/2).
2. **Khối máy chủ biên Edge AI & Broker (Laptop Windows):** Chạy Mosquitto MQTT Broker trên cổng `1883`; chạy FastAPI Backend nhận luồng hình ảnh từ Camera USB qua OpenCV, thực thi YOLOv8n + ByteTrack phân tích hành vi lảng vảng trong vùng đa giác ROI trước cửa; lưu vết sự cố và ảnh bằng chứng vào SQLite; gửi cảnh báo tức thời qua Telegram Bot API.
3. **Khối giao diện giám sát (Web Dashboard React 18):** Giao tiếp với Backend qua HTTP REST API và luồng MJPEG Stream, cho phép người dùng theo dõi trực tiếp camera có lớp phủ AI, xem trạng thái cảm biến theo thời gian thực, bật/tắt chế độ bảo vệ, tắt còi, vẽ lại vùng ranh giới ROI và tra cứu nhật ký sự cố.

```mermaid
flowchart LR
    subgraph IoT_Node ["1. KHỐI NGOẠI VI IOT (ESP32 DevKit V1)"]
        MC38["MC-38 Cửa từ (GPIO 14 - Interrupt)"]
        PIR["PIR HC-SR501 (GPIO 13)"]
        BTN["Nút Panic (GPIO 15)"]
        ESP["ESP32 DevKit V1<br>(Non-blocking Firmware)"]
        OLED["OLED SSD1306 (I2C 21/22)"]
        ACT["Buzzer (27) + Relay (26) + LEDs (4,2)"]
        MC38 --> ESP
        PIR --> ESP
        BTN --> ESP
        ESP --> OLED
        ESP --> ACT
    end

    subgraph Edge_Server ["2. KHỐI EDGE AI SERVER & BROKER (LAPTOP)"]
        CAM["Webcam USB / Camera"]
        MQTT["Mosquitto MQTT Broker<br>(Port 1883 - LAN)"]
        FAST["FastAPI + YOLOv8n + ByteTrack<br>(Loitering Engine ROI > 20s)"]
        DB[("SQLite DB & Snapshots")]
        CAM -->|DirectShow Zero-Lag| FAST
        ESP <-->|Pub/Sub WiFi LAN| MQTT
        MQTT <-->|Paho MQTT Client| FAST
        FAST --> DB
    end

    subgraph Client_UI ["3. GIÁM SÁT & CẢNH BÁO"]
        WEB["React 18 + Vite Dashboard<br>(Live MJPEG, Status, ROI Tool, Logs)"]
        TELE["Telegram Bot API<br>(Ảnh Snapshot + Cảnh báo)"]
        FAST <-->|REST API & MJPEG| WEB
        FAST -->|HTTPS Photo Alert| TELE
    end
```

---

### 2.5. Thiết kế Giao diện Giám sát Web Dashboard (React 18 + Vite)

Giao diện Web Dashboard được xây dựng bằng thư viện **React 18**, đóng gói bằng **Vite** và tạo kiểu với **Tailwind CSS** theo phong cách bảng điều khiển an ninh Dark Mode. Ứng dụng giao tiếp với FastAPI Backend qua proxy `/api` (cấu hình trong `vite.config.js`), gồm 4 thành phần chính:

1. **Thanh trạng thái thiết bị (`DeviceStatus.jsx`):** Cập nhật định kỳ mỗi 1 giây từ API `GET /api/system/status`, hiển thị trực quan 4 thẻ trạng thái: Chế độ bảo vệ (`ARMED` / `DISARMED`), Trạng thái cửa từ MC-38 (`ĐANG MỞ` / `ĐÃ ĐÓNG`), Trạng thái chuyển động PIR (`CÓ CHUYỂN ĐỘNG` / `YÊN TĨNH`) và Trạng thái còi báo động cùng kết nối Mosquitto Broker.
2. **Khung video giám sát AI & Cân chỉnh ROI (`LiveFeed.jsx`):** Hiển thị luồng video trực tiếp `/api/stream/video_feed` có vẽ sẵn vùng đa giác ROI, khung nhận diện người, Track ID và bộ đếm thời gian lảng vảng. Tích hợp sẵn công cụ **Cân chỉnh ROI** cho phép người dùng nhấp chuột trực tiếp 3–8 điểm lên khung hình để gửi tọa độ mới về API `POST /api/stream/roi` mà không cần chỉnh sửa mã nguồn Backend.
3. **Bảng điều khiển nhanh (`QuickActions.jsx`):** Cung cấp 3 nút thao tác tức thời gọi tới các endpoint của Backend:
   - *Kích hoạt / Tắt bảo vệ* (`POST /api/system/arm` và `POST /api/system/disarm`).
   - *Tắt còi / Reset báo động* (`POST /api/system/mute-alarm`).
   - *Báo động khẩn cấp (Panic)* (`POST /api/system/trigger-alarm`).
4. **Bảng nhật ký sự cố (`IncidentLogs.jsx`):** Tự động đồng bộ mỗi 3 giây từ `GET /api/incidents/`, phân loại rõ nhãn sự kiện (`LOITERING`, `DOOR_BREACH`, `MANUAL_ALARM`), hiển thị thời gian lưu trú (`dwell_time`) và hỗ trợ hộp thoại xem phóng to ảnh bằng chứng snapshot lưu trên Edge Server.

---

## CHƯƠNG 3: KHUNG KẾT QUẢ THỰC NGHIỆM & THẢO LUẬN (CHUẨN BỊ SẴN ĐỂ ĐIỀN ẢNH + SỐ LIỆU)

### 3.2. Kết quả thử nghiệm theo 4 kịch bản thực tế

*(Ghi chú cho Thành viên 3: Chụp ảnh màn hình thực tế khi test xong và chèn vào từng mục bên dưới)*

1. **Kịch bản 1 — Phát hiện hành vi lảng vảng trước cửa (`LOITERING > 20s`):**
   - Thao tác: Hệ thống ở chế độ `ARMED`, người thử nghiệm đứng trong vùng đa giác ROI quá 20 giây.
   - Kết quả quan sát: Khung bounding box trên Dashboard chuyển màu đỏ kèm nhãn cảnh báo; ảnh snapshot tự động lưu vào `backend/data/snapshots/`; Telegram nhận ảnh kèm thông báo; còi Buzzer trên ESP32 kêu ngắt quãng và LED Đỏ sáng.
2. **Kịch bản 2 — Phát hiện cạy/mở cửa trái phép (`DOOR_BREACH`):**
   - Thao tác: Hệ thống ở chế độ `ARMED`, tách hai nửa cảm biến từ MC-38 cách nhau > 15 mm.
   - Kết quả quan sát: Ngắt phần cứng GPIO 14 kích hoạt báo động ngay lập tức; OLED hiển thị `! ALARM TRIGGERED !`; Dashboard chuyển thẻ cửa sang `ĐANG MỞ`; SQLite ghi nhận sự cố `DOOR_BREACH`.
3. **Kịch bản 3 — Kích hoạt báo động khẩn cấp tại chỗ (`PANIC_BUTTON`):**
   - Thao tác: Nhấn nút khẩn cấp nối GPIO 15 trên breadboard.
   - Kết quả quan sát: Còi Buzzer hú ngay tại chỗ, bản tin `{"alarm":"ON","reason":"PANIC_BUTTON"}` được đẩy lên MQTT, thanh tiêu đề Dashboard hiển thị cảnh báo đỏ.
4. **Kịch bản 4 — Điều khiển từ xa & Cân chỉnh ROI trực quan:**
   - Thao tác: Bấm nút `Tắt Còi / Reset Báo Động`, `Tắt Bảo Vệ (Disarm)` và vẽ lại 4 điểm ROI trên giao diện web.
   - Kết quả quan sát: Còi tắt và OLED cập nhật `[DISARMED]` gần như tức thời; khung đa giác xanh trên video cập nhật theo tọa độ mới ngay không cần khởi động lại server.

### 3.3. Bảng đo đạc hiệu năng hệ thống *(Mẫu bảng điền số liệu thực tế khi chạy máy)*

| Chỉ số đo đạc | Điều kiện thử nghiệm | Giá trị đo thực tế | Đánh giá |
| :--- | :--- | :---: | :--- |
| Tốc độ khung hình xử lý AI (FPS) | YOLOv8n + ByteTrack trên Laptop | *[Điền số thực tế, vd: ... FPS]* | Đáp ứng thời gian thực |
| Độ trễ kích hoạt ngắt cửa MC-38 | Tách nam châm trên ESP32 GPIO 14 | *[Điền số thực tế, vd: < 10 ms]* | Phản ứng tức thời |
| Độ trễ truyền tin MQTT qua LAN | ESP32 ↔ Mosquitto Port 1883 | *[Điền số thực tế, vd: ... ms]* | Ổn định trong mạng nội bộ |
| Thời gian gửi cảnh báo Telegram | Từ lúc đủ 20s đến lúc nhận ảnh | *[Điền số thực tế, vd: ... giây]* | Kịp thời qua Internet |

---

## KẾT LUẬN VÀ HƯỚNG PHÁT TRIỂN

### 1. Kết luận
Đồ án đã thiết kế và hiện thực hóa thành công hệ thống IoT giám sát và phát hiện xâm nhập trước cửa nhà dựa trên phân tích hành vi bất thường theo mô hình **Hybrid Edge-IoT**:
- Tích hợp hoàn chỉnh phần cứng trên ESP32 DevKit V1 (38 chân) với kiến trúc lập trình non-blocking dùng `millis()` và ngắt phần cứng cho cảm biến cửa từ MC-38.
- Xây dựng thành công bộ xử lý thị giác biên sử dụng YOLOv8n + ByteTrack và kiểm tra đa giác ROI để phát hiện hành vi lảng vảng, giảm thiểu báo động giả so với cảm biến chuyển động đơn thuần.
- Hoàn thiện kênh truyền thông MQTT hai chiều qua Mosquitto Broker, lưu trữ lịch sử bằng chứng SQLite, cảnh báo từ xa qua Telegram Bot và giao diện Web Dashboard React 18 trực quan.

### 2. Hướng phát triển
Trong tương lai, hệ thống có thể được nâng cấp theo các hướng sau:
1. **Nhận diện khuôn mặt người quen / người lạ (Face Recognition):** Bổ sung tập ảnh thành viên gia đình để tự động bỏ qua cảnh báo khi người nhà đứng trước cửa lâu.
2. **Mở rộng nhận diện hành vi phức tạp:** Thu thập dữ liệu và tinh chỉnh mô hình để nhận diện các dấu hiệu nguy hiểm đặc thù như người che mặt, mang vật dụng cạy khóa hoặc hành vi leo trèo.
3. **Nâng cao độ tin cậy nguồn và phần cứng:** Tích hợp mạch sạc pin dự phòng (UPS 18650) cho nút IoT ESP32 và thiết kế vỏ in 3D hoàn chỉnh để chống nước, chống bụi khi lắp đặt ngoài trời.

---

## TÀI LIỆU THAM KHẢO (CHUẨN IEEE)

[1] Espressif Systems, *ESP32 Series Datasheet*, Version 4.3, 2023.  
[2] OASIS Standard, *MQTT Version 3.1.1 / 5.0 Specification*, Organization for the Advancement of Structured Information Standards, 2019.  
[3] G. Jocher, A. Chaurasia, and J. Qiu, *Ultralytics YOLOv8 Documentation*, Ultralytics, 2023. [Online]. Available: https://docs.ultralytics.com/  
[4] Y. Zhang et al., "ByteTrack: Multi-Object Tracking by Associating Every Detection Box," in *Proceedings of the European Conference on Computer Vision (ECCV)*, pp. 1–21, 2022.  
[5] R. A. Light, "Mosquitto: server and client implementation of the MQTT protocol," *Journal of Open Source Software*, vol. 2, no. 13, p. 265, May 2017.  
[6] S. Ramírez, *FastAPI Framework Documentation*, 2024. [Online]. Available: https://fastapi.tiangolo.com/  
[7] G. Bradski, "The OpenCV Library," *Dr. Dobb's Journal of Software Tools*, 2000.  
[8] Meta Open Source, *React 18 Documentation*, 2024. [Online]. Available: https://react.dev/

