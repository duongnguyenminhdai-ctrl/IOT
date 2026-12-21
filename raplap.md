# HƯỚNG DẪN CHI TIẾT LẮP RÁP PHẦN CỨNG & HOÀN THIỆN ĐỒ ÁN IOT
## Đề tài: Hệ Thống IoT Giám Sát và Phát Hiện Xâm Nhập Trước Cửa Nhà Dựa Trên Phân Tích Hành Vi Bất Thường (Edge-AI & Physical IoT Node)

> **Mục tiêu:** Tài liệu này hướng dẫn chi tiết từng bước (Step-by-Step) từ khâu bóc hộp linh kiện, cắm mạch trên Testboard (Breadboard), đấu nối dây tín hiệu, cấu hình phần cứng, tinh chỉnh cảm biến, nạp firmware ESP32 cho đến liên kết với Edge AI Server (Laptop + Webcam) và Web Dashboard để hoàn thành 100% đồ án nghiệm thu.

---

## MỤC LỤC
1. [Danh Sách Linh Kiện Đã Mua & Vai Trò Trong Hệ Thống](#1-danh-sách-linh-kiện-đã-mua--vai-trò-trong-hệ-thống)
2. [Bảng Đấu Nối Dây Chi Tiết (Pinout Mapping Table)](#2-bảng-đấu-nối-dây-chi-tiết-pinout-mapping-table)
3. [Sơ Đồ Nguyên Lý Mạch Điện (Circuit Diagram)](#3-sơ-đồ-nguyên-lý-mạch-điện-circuit-diagram)
4. [Hướng Dẫn Lắp Ráp Từng Bước Trên Breadboard MB-102](#4-hướng-dẫn-lắp-ráp-từng-bước-trên-breadboard-mb-102)
   - [Bước 1: Cố định ESP32 38 chân lên Breadboard](#bước-1-cố-định-esp32-38-chân-lên-breadboard)
   - [Bước 2: Thiết lập 2 đường ray cấp nguồn (Power Rails)](#bước-2-thiết-lập-2-đường-ray-cấp-nguồn-power-rails)
   - [Bước 3: Lắp đặt Màn hình OLED 0.96" SSD1306 (I2C)](#bước-3-lắp-đặt-màn-hình-oled-096-ssd1306-i2c)
   - [Bước 4: Đấu nối Cảm biến cửa từ MC-38 (Ngắt phần cứng GPIO 14)](#bước-4-đấu-nối-cảm-biến-cửa-từ-mc-38-ngắt-phần-cứng-gpio-14)
   - [Bước 5: Đấu nối & Tinh chỉnh Cảm biến chuyển động PIR HC-SR501](#bước-5-đấu-nối--tinh-chỉnh-cảm-biến-chuyển-động-pir-hc-sr501)
   - [Bước 6: Đấu nối 2 Đèn LED trạng thái & Điện trở 220Ω](#bước-6-đấu-nối-2-đèn-led-trạng-thái--điện-trở-220ω)
   - [Bước 7: Đấu nối Còi báo Active Buzzer & Module Rơ-le 5V](#bước-7-đấu-nối-còi-báo-active-buzzer--module-rơ-le-5v)
   - [Bước 8: Đấu nối Nút nhấn khẩn cấp (Panic Button)](#bước-8-đấu-nối-nút-nhấn-khẩn-cấp-panic-button)
   - [Bước 9: Gắn cảm biến lên mô hình cửa & Bố trí Webcam USB](#bước-9-gắn-cảm-biến-lên-mô-hình-cửa--bố-trí-webcam-usb)
5. [Kiểm Tra An Toàn Trước Khi Cấp Nguồn (Pre-Power Smoke Test)](#5-kiểm-tra-an-toàn-trước-khi-cấp-nguồn-pre-power-smoke-test)
6. [Cài Đặt Môi Trường & Nạp Firmware ESP32 (Arduino IDE)](#6-cài-đặt-môi-trường--nạp-firmware-esp32-arduino-ide)
7. [Khởi Động Toàn Bộ Hệ Thống (End-to-End System Run)](#7-khởi-động-toàn-bộ-hệ-thống-end-to-end-system-run)
8. [Kịch Bản Kiểm Thử & Nghiệm Thu Đồ Án (Demo Checklist)](#8-kịch-bản-kiểm-thử--nghiệm-thu-đồ-án-demo-checklist)
9. [Bảng Xử Lý Sự Cố Thường Gặp (Troubleshooting Guide)](#9-bảng-xử-lý-sự-cố-thường-gặp-troubleshooting-guide)

---

## 1. DANH SÁCH LINH KIỆN ĐÃ MUA & VAI TRÒ TRONG HỆ THỐNG

| STT | Tên linh kiện đã mua | Mã SP Thegioiic | Vai trò kỹ thuật trong hệ thống đồ án |
| :---: | :--- | :---: | :--- |
| **1** | **ESP32 NodeMCU LuaNode32 (38 chân)** | `IC15781` | **Khối vi điều khiển trung tâm (Node IoT ngoại vi):** Đọc cảm biến cửa từ, PIR, nút bấm, xuất tín hiệu còi, relay, LED và kết nối WiFi gửi/nhận dữ liệu qua giao thức MQTT với Laptop. |
| **2** | **Cảm biến từ MC-38 NC** | `IC8046` | **Giám sát cửa:** Gồm 2 nửa (1 nửa có dây chứa công tắc lưỡi gà Reed switch, 1 nửa là nam châm vĩnh cửu). Khi đóng cửa (<15mm) tiếp điểm đóng; khi mở cửa hở mạch kích hoạt ngắt phần cứng (`CHANGE` interrupt). |
| **3** | **Cảm biến chuyển động PIR HC-SR501** | `IC3003` | **Phát hiện thân nhiệt di chuyển trước cửa:** Góc quét 120°, cự ly 3–7m. Báo tín hiệu mức cao (HIGH) khi có người bước vào khu vực giám sát. |
| **4** | **Màn hình OLED 0.96" SSD1306 (I2C 4 chân)** | `IC15276` | **Giao diện giám sát tại chỗ (Local HMI):** Hiển thị trực tiếp địa chỉ IP WiFi, trạng thái kết nối MQTT Broker, chế độ an ninh (ARMED/DISARMED), trạng thái cửa (OPEN/CLOSED) và số lần báo động. |
| **5** | **Còi chip Active Buzzer 3.3-5V** | `IC8484` | **Báo động âm thanh:** Tự phát tiếng còi hú bíp bíp tần số cao khi nhận xung kích từ GPIO 27 mà không cần code tạo sóng PWM phức tạp. |
| **6** | **Module 1 Relay 5V có Opto cách ly** | `IC5059` | **Cơ cấu chấp hành công suất:** Đóng/ngắt đèn chiếu sáng khẩn cấp ngoài cửa hoặc chốt khóa điện tử cửa tự động khi có xâm nhập (kích mức LOW). |
| **7** | **Nút nhấn 4 chân B3F-4055 (12x12mm)** | — | **Nút báo động khẩn cấp (Panic Button):** Đặt bên trong nhà, người dùng bấm giữ để kích hoạt còi và gửi cảnh báo đỏ tức thì lên Server/Telegram. |
| **8** | **LED Đỏ + LED Xanh Lá 5mm** | — | **Chỉ báo trực quan:**<br>- **LED Xanh:** Báo hệ thống đang bật cảnh giới (`ARMED`).<br>- **LED Đỏ:** Báo động nguy hiểm / có xâm nhập (`ALARM`). |
| **9** | **Điện trở 220 Ohm (1/4W)** | `IC918` | **Bảo vệ linh kiện:** Mắc nối tiếp hạn chế dòng điện chạy qua 2 đèn LED, chống cháy LED và bảo vệ chân GPIO của ESP32. |
| **10**| **Breadboard MB-102 (830 lỗ)** | — | **Bảng mạch cắm thử nghiệm:** Kết nối toàn bộ linh kiện an toàn, chắc chắn, không cần dùng mỏ hàn. |
| **11**| **Dây cắm Breadboard (Đực-Cái, Đực-Đực)** | `IC39043` | **Dây dẫn:** Đực-Đực cắm trên breadboard; Đực-Cái cắm từ module rời (OLED, PIR, Relay, Buzzer) vào breadboard. |
| **12**| **Cáp Micro-USB 4 lõi truyền data** | `IC10567` | **Cấp nguồn & Nạp code:** Nối từ cổng USB Laptop sang ESP32 để nạp chương trình và cấp nguồn 5V. |
| **13**| **Webcam USB 1080p cắm Laptop** | Mua ngoài | **Camera AI quan sát:** Thu hình trực tiếp trước cửa, đưa vào mô hình YOLOv8n + ByteTrack trên Laptop để phát hiện người lảng vảng (Loitering). |

---

## 2. BẢNG ĐẤU NỐI DÂY CHI TIẾT (PINOUT MAPPING TABLE)

> [!IMPORTANT]
> Tất cả các linh kiện đều dùng chung đường nối đất (**GND chung**) trên thanh ray âm của Breadboard. Tuyệt đối không cắm nhầm chân **VIN (5V)** vào chân **3V3** để tránh làm hỏng chip ESP32!

| Linh kiện | Chân trên linh kiện | Chân nối trên ESP32 (38 pins) | Chế độ cổng GPIO trong Code | Màu dây khuyến nghị | Chức năng chi tiết |
| :--- | :---: | :---: | :---: | :---: | :--- |
| **Cảm biến từ MC-38** | Dây 1 | **GPIO 14** | `INPUT_PULLUP` | Dây Vàng / Trắng | Đọc tiếp điểm từ; dùng ngắt Hardware Interrupt `CHANGE`. |
| | Dây 2 | **GND** | Nối đất | Dây Đen | Đóng cửa: chập về GND (LOW); Mở cửa: hở mạch (HIGH). |
| **Cảm biến PIR HC-SR501** | **VCC** | **VIN (hoặc chân 5V)** | Nguồn 5V | Dây Đỏ | Cảm biến PIR hoạt động ổn định nhất ở nguồn 5V. |
| | **GND** | **GND** | Nối đất | Dây Đen | Nối vào thanh ray GND của breadboard. |
| | **OUT** | **GPIO 13** | `INPUT` | Dây Cam | Mức HIGH (3.3V) khi có người di chuyển; LOW khi yên tĩnh. |
| **Màn hình OLED 0.96"** | **VCC** | **3V3** (hoặc 5V) | Nguồn 3.3V | Dây Đỏ | Màn hình OLED SSD1306 chạy chuẩn 3.3V. |
| | **GND** | **GND** | Nối đất | Dây Đen | Cực âm nguồn màn hình. |
| | **SCL** | **GPIO 22** | Hardware I2C Clock | Dây Xanh Dương | Chân xung đồng hồ I2C. |
| | **SDA** | **GPIO 21** | Hardware I2C Data | Dây Xanh Lá | Chân dữ liệu I2C. |
| **Còi Active Buzzer** | **VCC / Pin (+)** | **GPIO 27** | `OUTPUT` | Dây Vàng | Xuất mức HIGH (3.3V/5V) để phát tiếng còi kêu liên tục. |
| | **GND / Pin (-)** | **GND** | Nối đất | Dây Đen | Cực âm của còi chíp. |
| | *(Nếu là loại 3 chân)* **I/O** | **GPIO 27** | `OUTPUT` | Dây Vàng | Chân điều khiển tín hiệu còi. |
| **Module Rơ-le 5V (Relay)** | **VCC** | **VIN (5V)** | Nguồn 5V | Dây Đỏ | Cuộn hút rơ-le cần đủ 5V để đóng tiếp điểm dứt khoát. |
| | **GND** | **GND** | Nối đất | Dây Đen | Cực âm nuôi module rơ-le. |
| | **IN** | **GPIO 26** | `OUTPUT` | Dây Tím | Tín hiệu điều khiển kích rơ-le (Active LOW: mức 0 bật). |
| **Nút bấm khẩn cấp (Panic)** | Chân A | **GPIO 15** | `INPUT_PULLUP` | Dây Trắng | Khi nhấn nút sẽ chập chân 15 xuống GND. |
| | Chân B | **GND** | Nối đất | Dây Đen | Cực nối đất của nút nhấn. |
| **LED Xanh (Báo ARMED)** | Anode (+) chân dài | **GPIO 4** | `OUTPUT` | Dây Xanh Lá | Mắc qua 1 điện trở **220Ω** rồi mới vào Anode LED. |
| | Cathode (-) chân ngắn| **GND** | Nối đất | Dây Đen | Chân dẹt / chân ngắn nối trực tiếp về đường GND. |
| **LED Đỏ (Báo ALARM)** | Anode (+) chân dài | **GPIO 2** | `OUTPUT` | Dây Đỏ | Mắc qua 1 điện trở **220Ω** rồi mới vào Anode LED. |
| | Cathode (-) chân ngắn| **GND** | Nối đất | Dây Đen | Chân dẹt / chân ngắn nối trực tiếp về đường GND. |

---

## 3. SƠ ĐỒ NGUYÊN LÝ MẠCH ĐIỆN (CIRCUIT DIAGRAM)

```mermaid
flowchart TD
    subgraph ESP32_Node ["ESP32 DevKit V1 (38 Pins)"]
        VIN["VIN (5V Out/In)"]
        V33["3V3 Power"]
        GND["GND (Ground)"]
        G14["GPIO 14 (Interrupt)"]
        G13["GPIO 13 (Digital In)"]
        G21["GPIO 21 (SDA)"]
        G22["GPIO 22 (SCL)"]
        G27["GPIO 27 (Digital Out)"]
        G26["GPIO 26 (Digital Out)"]
        G15["GPIO 15 (Pullup In)"]
        G4["GPIO 4 (Digital Out)"]
        G2["GPIO 2 (Digital Out)"]
    end

    subgraph Power_Rails ["Breadboard Bus Nguồn"]
        BUS_5V["Thanh Ray Dương (+) 5V"]
        BUS_GND["Thanh Ray Âm (-) GND"]
    end

    subgraph Sensors ["Khối Cảm Biến Giám Sát Cửa"]
        MC38["Cảm biến cửa từ MC-38\n(Reed Switch)"]
        PIR["Cảm biến chuyển động PIR\n(HC-SR501)"]
    end

    subgraph Display_HMI ["Khối Hiển Thị & Khẩn Cấp"]
        OLED["Màn hình OLED 0.96 inch\n(SSD1306 128x64 I2C)"]
        BTN["Nút bấm khẩn cấp Panic\n(B3F 12x12mm)"]
    end

    subgraph Actuators ["Khối Báo Động & Chấp Hành"]
        BUZ["Còi Active Buzzer 5V"]
        RELAY["Module Relay 5V 1-Kênh\n(Đèn pha / Khóa từ)"]
        LED_G["LED Xanh (Trở 220Ω) - ARMED"]
        LED_R["LED Đỏ (Trở 220Ω) - ALARM"]
    end

    %% Nguồn
    VIN --> BUS_5V
    GND --> BUS_GND

    %% Cảm biến từ MC-38
    G14 --- MC38
    MC38 --- BUS_GND

    %% Cảm biến PIR
    BUS_5V --- PIR
    BUS_GND --- PIR
    G13 --- PIR

    %% OLED
    V33 --- OLED
    BUS_GND --- OLED
    G21 --- OLED
    G22 --- OLED

    %% Buzzer & Relay
    G27 --- BUZ
    BUS_GND --- BUZ
    BUS_5V --- RELAY
    BUS_GND --- RELAY
    G26 --- RELAY

    %% Nút khẩn cấp
    G15 --- BTN
    BTN --- BUS_GND

    %% LED
    G4 --- LED_G
    LED_G --- BUS_GND
    G2 --- LED_R
    LED_R --- BUS_GND
```

---

## 4. HƯỚNG DẪN LẮP RÁP TỪNG BƯỚC TRÊN BREADBOARD MB-102

### Hiểu cấu tạo Breadboard MB-102 trước khi cắm:
- **Hai dải nguồn ngoài cùng (Power Rails):** Dải có vạch **Đỏ (+)** và vạch **Xanh (-)** chạy dọc theo chiều dài bo mạch. Toàn bộ lỗ trên cùng một dải được nối thông với nhau.
- **Khu vực cắm linh kiện ở giữa:** Gồm 2 nửa (cột a-b-c-d-e và f-g-h-i-j) ngăn cách bởi một **rãnh thụt ở giữa**. Mỗi hàng ngang gồm 5 lỗ nối thông với nhau, nhưng không nối qua rãnh giữa.

---

### Bước 1: Cố định ESP32 38 chân lên Breadboard
1. Đặt Breadboard nằm ngang, rãnh phân cách ở chính giữa.
2. Cầm bo mạch ESP32 DevKit V1 38 chân, căn chỉnh sao cho 2 hàng chân cắm của ESP32 nằm **bắc cầu qua rãnh thụt ở giữa**:
   - Một hàng chân cắm vào cột `e`.
   - Một hàng chân cắm vào cột `f`.
   - Cổng cắm cáp Micro-USB quay ra phía mép ngoài của breadboard để dễ dàng cắm dây nạp từ Laptop.
3. Dùng 2 ngón tay cái ấn đều và dứt khoát vào 2 bên mép bo mạch ESP32 cho đến khi các chân ghim ngập sâu vào breadboard, không bị nghiêng hay lỏng lẻo.

---

### Bước 2: Thiết lập 2 đường ray cấp nguồn (Power Rails)
1. Dùng 1 sợi dây cắm Đực-Đực màu Đỏ: Cắm từ chân **VIN** của ESP32 xuống thanh ray **Dương (+)** màu đỏ của Breadboard.
2. Dùng 1 sợi dây cắm Đực-Đực màu Đen: Cắm từ chân **GND** của ESP32 xuống thanh ray **Âm (-)** màu xanh của Breadboard.
> *Từ thời điểm này, toàn bộ hàng ray (+) sẽ là nguồn 5V (lấy trực tiếp từ cổng USB), và toàn bộ hàng ray (-) là cực GND chung của cả hệ thống.*

---

### Bước 3: Lắp đặt Màn hình OLED 0.96" SSD1306 (I2C)
Module OLED có 4 chân theo thứ tự: `GND - VCC - SCL - SDA` (hoặc `VCC - GND - SCL - SDA` tùy đợt hàng, bạn hãy nhìn chữ in lụa trên mạch):
1. **Chân GND:** Nối dây Đực-Cái màu đen về thanh ray **GND (-)** của breadboard.
2. **Chân VCC:** Nối dây Đực-Cái màu đỏ về chân **3V3** của ESP32 (OLED dùng nguồn 3.3V sáng đẹp và bền nhất).
3. **Chân SCL (Xung Clock):** Nối dây Đực-Cái màu xanh dương về chân **GPIO 22** của ESP32.
4. **Chân SDA (Dữ liệu Data):** Nối dây Đực-Cái màu xanh lá về chân **GPIO 21** của ESP32.

---

### Bước 4: Đấu nối Cảm biến cửa từ MC-38 (Ngắt phần cứng GPIO 14)
Cảm biến MC-38 có 2 nửa: Nửa có dây dẫn gắn công tắc từ, nửa không có dây là nam châm:
1. Tuốt nhẹ lớp vỏ cách điện ở đầu 2 dây của nửa có dây, để lộ lõi đồng khoảng 5mm.
2. Dùng 2 sợi dây nối Đực-Cái hoặc kẹp cá sấu (hoặc gắn 2 đầu đực của dây jumper vào lõi đồng):
   - **Dây thứ 1:** Nối vào chân **GPIO 14** của ESP32.
   - **Dây thứ 2:** Nối vào thanh ray **GND (-)** của breadboard.
3. *Nguyên lý trong code:* Chân GPIO 14 được cấu hình chế độ `INPUT_PULLUP` và kích hoạt ngắt `attachInterrupt(digitalPinToInterrupt(14), handleDoorInterrupt, CHANGE)`. Khi 2 nửa nam châm đặt sát nhau (cửa đóng), chân 14 đọc mức `LOW`. Khi kéo nửa nam châm ra xa > 15mm (cửa mở), chân 14 bị kéo lên `HIGH`, kích hoạt ngắt gửi gói tin MQTT tức thì trong chưa đầy 10ms.

---

### Bước 5: Đấu nối & Tinh chỉnh Cảm biến chuyển động PIR HC-SR501
Nhấc nắp chụp vòm màu trắng (thấu kính Fresnel) ra xem hoặc lật mặt sau cảm biến có 3 chân cắm: `VCC - OUT - GND`:
1. **Chân VCC:** Nối dây Đực-Cái màu đỏ vào thanh ray **5V (+)** của breadboard (Cảm biến PIR cần nguồn 4.5V - 5V để IC BISS0001 hoạt động chính xác).
2. **Chân GND:** Nối dây Đực-Cái màu đen vào thanh ray **GND (-)**.
3. **Chân OUT:** Nối dây Đực-Cái màu cam vào chân **GPIO 13** của ESP32.
4. **Tinh chỉnh 2 biến trở (chiết áp xoay màu cam trên lưng PIR):**
   - **Biến trở cự ly nhạy (Sensitivity):** Vặn ngược chiều kim đồng hồ để giảm cự ly quét xuống khoảng 2–3 mét (phù hợp với mô hình trước cửa sa bàn, tránh bị quét trúng người đi lại lung tung trong phòng gây báo động giả).
   - **Biến trở thời gian trễ (Time Delay):** Vặn hết cỡ **ngược chiều kim đồng hồ** để đặt thời gian trễ về mức ngắn nhất (~2.5 giây - 3 giây). Điều này giúp cảm biến phản hồi nhanh và reset trạng thái về `STILL` ngay sau khi người đi qua.
   - **Jumper chọn chế độ kích hoạt:** Cắm ở vị trí **H** (Repeatable Trigger - Kích hoạt lặp lại) để khi có người chuyển động liên tục trước cửa, tín hiệu OUT luôn giữ ở mức HIGH.

---

### Bước 6: Đấu nối 2 Đèn LED trạng thái & Điện trở 220Ω
> [!TIP]
> Phân biệt cực của đèn LED 5mm: Chân **dài hơn** là Cực dương (Anode +), chân **ngắn hơn** (phía thân bóng bị vát phẳng) là Cực âm (Cathode -).

1. **LED Xanh Lá (Báo chế độ ARMED - Chân GPIO 4):**
   - Cắm chân ngắn (Cathode -) của LED Xanh vào thanh ray **GND (-)**.
   - Cắm chân dài (Anode +) vào 1 lỗ trống trên breadboard (ví dụ hàng số 10).
   - Lấy 1 con điện trở **220Ω** (vòng màu: Đỏ - Đỏ - Nâu - Vàng kim): Cắm 1 chân vào hàng số 10 (chân dài LED), chân còn lại cắm vào chân **GPIO 4** của ESP32.
2. **LED Đỏ (Báo động ALARM - Chân GPIO 2):**
   - Cắm chân ngắn (Cathode -) của LED Đỏ vào thanh ray **GND (-)**.
   - Cắm chân dài (Anode +) vào 1 lỗ trống trên breadboard (ví dụ hàng số 12).
   - Lấy 1 con điện trở **220Ω**: Cắm 1 chân vào hàng số 12 (chân dài LED), chân còn lại cắm vào chân **GPIO 2** của ESP32.

---

### Bước 7: Đấu nối Còi báo Active Buzzer & Module Rơ-le 5V
1. **Còi Active Buzzer (Còi chíp):**
   - Nếu là dạng module 3 chân: Chân `VCC` nối **5V (+)**, chân `GND` nối **GND (-)`, chân `I/O` (hoặc `S`) nối vào **GPIO 27** của ESP32.
   - Nếu là còi rời 2 chân hình trụ tròn: Chân có dấu `(+)` nối vào chân **GPIO 27**, chân `(-)` nối về thanh ray **GND (-)`.
2. **Module Rơ-le 5V (Relay):**
   - **Chân VCC:** Nối dây Đực-Cái vào thanh ray **5V (+)**.
   - **Chân GND:** Nối dây Đực-Cái vào thanh ray **GND (-)`.
   - **Chân IN:** Nối dây Đực-Cái vào chân **GPIO 26** của ESP32.
   - *Ghi chú:* Module rơ-le mặc định trong code được cấu hình kích hoạt mức thấp `Active LOW` (`RELAY_ACTIVE_LEVEL = LOW`). Khi có báo động, rơ-le sẽ đóng tiếp điểm `COM - NO` phát ra tiếng kêu "tạch" giòn giã và đèn LED đỏ trên module rơ-le sáng rực.

---

### Bước 8: Đấu nối Nút nhấn khẩn cấp (Panic Button)
Nút nhấn 4 chân B3F cắm trực tiếp lên breadboard:
1. Đặt nút nhấn bắc ngang qua rãnh giữa của breadboard (hàng 20): 2 chân bên trái ở cột `e`, 2 chân bên phải ở cột `f`. Ấn nhẹ để chân nút ngập vào lỗ.
2. Dùng 1 sợi dây Đực-Đực: Cắm từ 1 chân của nút nhấn vào chân **GPIO 15** của ESP32.
3. Dùng 1 sợi dây Đực-Đực: Cắm từ chân chéo phía đối diện của nút nhấn về thanh ray **GND (-)`.
4. *Cơ chế hoạt động:* GPIO 15 bật điện trở kéo lên nội (`INPUT_PULLUP`). Bình thường đọc `HIGH`. Khi nhấn nút, chân 15 chập về GND đọc `LOW` -> ESP32 phát hiện sự kiện kích hoạt còi và gửi cảnh báo `PANIC` khẩn cấp lên Server.

---

### Bước 9: Gắn cảm biến lên mô hình cửa & Bố trí Webcam USB
Để đồ án chấm điểm cao và thuyết phục hội đồng giám khảo:
1. **Lắp ráp cánh cửa mô hình (Sa bàn Fomex/Gỗ ép mini):**
   - Dùng tấm Fomex dày 5mm cắt 1 khung cửa chữ U và 1 cánh cửa chữ nhật.
   - Dùng 1 bản lề kim loại mini bắt vít hoặc dán keo 502/keo nến nối cánh cửa với khung cửa để cửa đóng/mở trơn tru.
2. **Gắn Cảm biến từ MC-38:**
   - Dán nửa **có dây** lên phần **khung cửa cố định** bằng băng dính xốp 2 mặt.
   - Dán nửa **nam châm (không dây)** lên mép **cánh cửa di động**, sao cho khi khép cửa lại, 2 nửa nằm song song đối đầu nhau với khoảng cách khe hở nhỏ hơn 10mm.
3. **Gắn Cảm biến PIR:**
   - Đặt cảm biến PIR trên đỉnh khung cửa, mặt vòm bán cầu hướng chếch xuống khu vực khoảng sân trước cửa để đón luồng di chuyển.
4. **Bố trí Webcam USB:**
   - Cắm cáp USB của Webcam vào Laptop.
   - Đặt Webcam trên giá đỡ hoặc cạnh màn hình máy tính hướng thẳng vào khu vực sa bàn cửa, đảm bảo thấy rõ toàn bộ lối đi vào cửa để thuật toán YOLOv8n phân tích khung hình không bị góc chết.

---

## 5. KIỂM TRA AN TOÀN TRƯỚC KHI CẤP NGUỒN (PRE-POWER SMOKE TEST)

> [!CAUTION]
> Dành 2 phút kiểm tra các mục dưới đây trước khi cắm cáp USB vào máy tính. 90% lỗi cháy chip hoặc hỏng cổng USB máy tính là do ngắn mạch nguồn 5V về GND!

- [ ] **Kiểm tra ngắn mạch (Short-circuit check):** Nhìn kỹ hai thanh ray đỏ (+) và xanh (-) trên breadboard, đảm bảo không có bất kỳ chân linh kiện thừa nào bị cắm chéo từ ray (+) sang ray (-).
- [ ] **Kiểm tra chân VIN vs 3V3:**
  - Chân **VIN** (5V) chỉ đi tới: Thanh ray 5V, chân VCC của PIR, chân VCC của Relay.
  - Chân **3V3** chỉ đi tới: Chân VCC của Màn hình OLED. Tuyệt đối không cắm chung 3V3 vào thanh ray 5V!
- [ ] **Kiểm tra chân phân cực của LED:** Đảm bảo chân ngắn của cả 2 LED đã nối đúng về thanh ray GND (-), và chân dài đã đi qua điện trở 220Ω trước khi vào GPIO 2 và GPIO 4.
- [ ] **Kiểm tra độ chắc chắn:** Rung nhẹ các dây cắm đực-cái xem có bị tuột hoặc lỏng chân hay không.

---

## 6. CÀI ĐẶT MÔI TRƯỜNG & NẠP FIRMWARE ESP32 (ARDUINO IDE)

### Bước 6.1: Cài đặt Arduino IDE & Driver ESP32
1. Tải và cài đặt **Arduino IDE 2.x** (từ trang chủ [arduino.cc](https://www.arduino.cc/en/software)).
2. Nếu máy tính Windows chưa nhận cổng COM khi cắm ESP32:
   - Thường ESP32 dùng chip nạp **CP2102** hoặc **CH340**.
   - Cài driver CP210x có sẵn tại thư mục máy bạn: `D:\aKTS\CP210x_Universal_Windows_Driver\silabser.inf` (Chuột phải chọn **Install**).
3. Trong Arduino IDE, vào `File` -> `Preferences` -> dán URL sau vào ô *Additional boards manager URLs*:
   ```
   https://raw.githubusercontent.com/espressif/arduino-esp32/gh-pages/package_esp32_index.json
   ```
4. Vào `Tools` -> `Board` -> `Boards Manager...` -> Tìm từ khóa **esp32** (bởi Espressif Systems) và bấm **Install**.

---

### Bước 6.2: Cài đặt các thư viện Arduino cần thiết
Vào `Tools` -> `Manage Libraries...` (hoặc phím tắt `Ctrl + Shift + I`), tìm và bấm **Install** các thư viện sau:
1. **PubSubClient** (bởi *Nick O'Leary*) - Dành cho kết nối MQTT.
2. **Adafruit SSD1306** (bởi *Adafruit*) - Điều khiển màn hình OLED 128x64.
3. **Adafruit GFX Library** (bởi *Adafruit*) - Thư viện đồ họa lõi.

---

### Bước 6.3: Cấu hình thông số mạng trong file Code
1. Mở file mã nguồn: `D:\aKTS\IOT\camera_an_ninh\firmware\esp32_security_node\esp32_security_node.ino`.
2. Tìm đến các dòng khai báo cấu hình mạng từ dòng 54 đến 60:
   ```cpp
   // ---------------------- NETWORK CONFIGURATION ----------------
   const char* WIFI_SSID     = "Ten_WiFi_Cua_Ban";        // Tên WiFi 2.4GHz
   const char* WIFI_PASSWORD = "Mat_Khau_WiFi";           // Mật khẩu WiFi

   const char* MQTT_SERVER   = "192.168.1.xxx";           // Địa chỉ IP LAN của Laptop chạy Mosquitto Broker
   const int   MQTT_PORT     = 1883;                      // Cổng MQTT mặc định
   ```
> [!TIP]
> **Cách xem địa chỉ IP LAN của Laptop:**
> Mở Command Prompt (cmd) trên Laptop gõ `ipconfig` -> Tìm dòng `IPv4 Address` của card WiFi (Ví dụ: `192.168.1.15`). Điền chính xác IP này vào biến `MQTT_SERVER`.

---

### Bước 6.4: Biên dịch và Nạp chương trình vào ESP32
1. Cắm cáp Micro-USB nối ESP32 với Laptop.
2. Trong Arduino IDE:
   - Vào `Tools` -> `Board` -> chọn **ESP32 Dev Module** (hoặc *DOIT ESP32 DEVKIT V1*).
   - Vào `Tools` -> `Port` -> chọn cổng COM tương ứng (ví dụ: `COM3`, `COM4`...).
   - Vào `Tools` -> `Upload Speed` -> chọn **921600** hoặc **115200**.
3. Bấm nút **Upload** (mũi tên hướng sang phải).
4. *Mẹo khi nạp:* Khi màn hình Output hiển thị dòng chữ `Connecting........_____.....`:
   - Dùng ngón tay ấn giữ nút **BOOT** trên bo mạch ESP32 khoảng 2 giây rồi thả ra để đưa chip vào chế độ nạp flash.
5. Khi nạp xong 100%, màn hình sẽ báo `Leaving... Hard resetting via RTS pin...`.
6. Quan sát màn hình OLED SSD1306:
   - OLED sáng lên hiển thị:
     ```
     MODE: [ARMED]
     IP: 192.168.1.xxx
     MQTT: ONLINE
     D: CLOSED | PIR: STILL
     ```
   - Đèn LED Xanh trên breadboard sáng lên báo hiệu hệ thống đã sẵn sàng phòng vệ an ninh!

---

## 7. KHỞI ĐỘNG TOÀN BỘ HỆ THỐNG (END-TO-END SYSTEM RUN)

Chỉ cần mở 3 cửa sổ Terminal trên Laptop theo thứ tự sau (hoặc chạy file `D:\aKTS\IOT\camera_an_ninh\start_all.bat`):

### Cửa sổ 1: Khởi động Mosquitto MQTT Broker
```powershell
mosquitto -v
# Broker lắng nghe trên cổng 1883
```

### Cửa sổ 2: Khởi động Edge AI Backend (FastAPI + YOLOv8 + Camera)
```powershell
cd D:\aKTS\IOT\camera_an_ninh\backend
.\venv\Scripts\activate
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```
*Backend sẽ tự động:*
- Khởi chạy luồng đọc Webcam USB không độ trễ.
- Nạp model `yolov8n.pt` + ByteTrack nhận diện người và tính dwell time trong vùng ROI đa giác trước cửa.
- Kết nối MQTT Broker đồng bộ trạng thái cửa, PIR với ESP32.

### Cửa sổ 3: Khởi động Web Dashboard (React + Vite)
```powershell
cd D:\aKTS\IOT\camera_an_ninh\dashboard
npm run dev
```
Mở trình duyệt truy cập: `http://localhost:5173`. Giao diện Dashboard hiện đại sẽ hiển thị luồng video AI, trạng thái thiết bị và các nút điều khiển.

---

## 8. KỊCH BẢN KIỂM THỬ & NGHIỆM THU ĐỒ ÁN (DEMO CHECKLIST)

Khi biểu diễn trước giảng viên hướng dẫn hoặc hội đồng bảo vệ, thực hiện lần lượt 4 kịch bản chuẩn mực sau:

### Kịch bản 1: Kiểm thử Cảm biến cửa từ MC-38 (Phát hiện mở cửa trái phép)
1. Để 2 nửa MC-38 chạm sát nhau (Cửa đóng):
   - Màn hình OLED hiển thị `D: CLOSED`.
   - Web Dashboard hiển thị thẻ Cửa màu xanh `Bình thường (Đóng)`.
2. Dùng tay nhấc nửa nam châm ra xa > 15mm (Mô phỏng kẻ gian cạy cửa):
   - **Phần cứng:** Màn hình OLED đổi ngay thành `D: OPEN` trong < 10ms.
   - **Báo động tức thời:** Còi Buzzer hú bíp bíp liên tục, Module Relay đóng tiếp điểm (đèn LED đỏ relay bật), LED Đỏ trên breadboard nhấp nháy báo động.
   - **Hệ thống Server:** MQTT nhận gói tin `OPEN` trên topic `home/sensor/door` -> Backend ghi nhận sự cố `DOOR_BREACH` vào SQLite -> Gửi thông báo kèm ảnh cảnh báo tức thì qua Telegram Bot về điện thoại -> Web Dashboard nhấp nháy đỏ cảnh báo.
3. Khép cửa lại: Còi tự động tắt hoặc bấm nút "Tắt còi báo" trên Web Dashboard.

### Kịch bản 2: Kiểm thử Cảm biến chuyển động PIR HC-SR501
1. Không có người trước cửa: OLED hiện `PIR: STILL`.
2. Đưa bàn tay vẫy qua lại trước thấu kính vòm PIR:
   - OLED lập tức chuyển sang `PIR: MOTION`.
   - Web Dashboard cập nhật nhãn PIR chuyển sang màu vàng cam báo `Có chuyển động`.

### Kịch bản 3: Kiểm thử Edge AI phân tích hành vi lảng vảng (Loitering Detection)
1. Người bước qua cửa thật nhanh (< 3 giây):
   - Webcam AI phát hiện bounding box `Person`, hiển thị Dwell Time đếm giây tăng từ 1s -> 3s. Vì người rời đi ngay nên KHÔNG kích hoạt báo động.
2. Người đứng dừng lại lảng vảng trước vùng cửa vẽ ROI > 10 giây:
   - Dwell Time vượt ngưỡng 10s -> Thuật toán AI kích hoạt sự cố `LOITERING_DETECTED`.
   - Chụp ngay 1 ảnh snapshot bằng chứng lưu vào `backend/data/snapshots/`.
   - Backend tự động publish gói tin `{"alarm": "ON"}` lên topic `home/actuator/alarm`.
   - **ESP32 nhận lệnh qua MQTT:** Kích hoạt còi hú Buzzer và bật Relay để cảnh cáo kẻ lảng vảng ngay tại hiện trường.

### Kịch bản 4: Kiểm thử Nút bấm khẩn cấp (Panic Button)
1. Người trong nhà phát hiện tình huống nguy cấp:
2. Nhấn và giữ nút bấm B3F trên breadboard khoảng 1 giây:
   - ESP32 kích hoạt còi hú ngay lập tức tại chỗ.
   - Xuất thông điệp khẩn cấp lên Server để kích hoạt chuông toàn hệ thống.

---

## 9. BẢNG XỬ LÝ SỰ CỐ THƯỜNG GẶP (TROUBLESHOOTING GUIDE)

| Hiện tượng lỗi | Nguyên nhân cốt lõi | Cách khắc phục tức thì |
| :--- | :--- | :--- |
| **Cắm USB vào máy tính nhưng không hiện cổng COM** | Cáp Micro-USB bạn mua là cáp chỉ sạc (2 lõi) chứ không phải cáp truyền dữ liệu (Data cable), hoặc máy thiếu driver CP2102/CH340. | 1. Đổi sang cáp Micro-USB khác (loại dùng nạp điện thoại Android cũ truyền được file sang máy tính).<br>2. Cài driver `silabser.inf` trong thư mục `D:\aKTS\CP210x_Universal_Windows_Driver`. |
| **Arduino IDE báo lỗi `A fatal error occurred: Failed to connect to ESP32: Timed out waiting for packet header`** | ESP32 chưa kịp chuyển sang chế độ Bootloader khi nạp. | Khi IDE vừa hiện dòng chữ `Connecting........_____`, hãy **nhấn giữ nút BOOT** trên ESP32 trong 2 giây rồi thả tay ra. |
| **Màn hình OLED 0.96" tối đen, không hiển thị chữ** | 1. Cắm nhầm chân SDA/SCL.<br>2. Địa chỉ I2C không phải 0x3C (một số màn hình dùng 0x3D).<br>3. Chân cắm trên breadboard bị lỏng. | 1. Kiểm tra lại: SDA cắm GPIO 21, SCL cắm GPIO 22.<br>2. Chạy thử code quét địa chỉ I2C (`I2C Scanner`) để xác định đúng địa chỉ của màn hình.<br>3. Rút dây cắm lại lỗ bên cạnh trên breadboard. |
| **ESP32 liên tục tự khởi động lại (Reboot loop)** | Nguồn cổng USB máy tính yếu, khi bật đồng thời WiFi + Còi Buzzer + Relay làm tụt áp (< 3.0V). | Cắm cáp USB sang cổng USB 3.0 (cổng màu xanh dương trên laptop) hoặc dùng củ sạc điện thoại 5V-2A cắm thêm vào chân VIN/GND. |
| **Cảm biến PIR HC-SR501 liên tục báo `MOTION` dù không có người** | Biến trở thời gian trễ đang vặn ở mức quá cao (lên tới 300 giây) hoặc biến trở cự ly quá nhạy. | Dùng tuốc-nơ-vít nhỏ vặn biến trở trễ **ngược chiều kim đồng hồ hết cỡ** (về mức 2.5s) và giảm bớt biến trở độ nhạy. Đảm bảo cấp nguồn cho PIR bằng chân **5V/VIN** thay vì 3.3V. |
| **ESP32 báo `No WiFi` hoặc `MQTT: OFFLINE`** | 1. WiFi phát ra là băng tần 5GHz (ESP32 chỉ nhận WiFi 2.4GHz).<br>2. Sai địa chỉ IP của Laptop.<br>3. Tường lửa (Windows Firewall) chặn cổng 1883. | 1. Bật điểm phát sóng di động (Hotspot) trên điện thoại chọn chuẩn 2.4GHz.<br>2. Gõ `ipconfig` trên máy tính để lấy đúng IP LAN điền vào `MQTT_SERVER`.<br>3. Tắt tạm Windows Firewall hoặc mở Rule cho phép cổng TCP 1883. |
| **Webcam AI không nhận khung hình** | Cổng camera index 0 đang bị phần mềm khác chiếm dụng (Zoom, Camera App). | Đóng các ứng dụng đang dùng camera, hoặc sửa `CAMERA_INDEX = 1` trong file `backend/app/config.py`. |

---

> **LỜI KHUYÊN DÀNH CHO HỘI ĐỒNG BẢO VỆ:**  
> Đồ án này có điểm số vượt trội nhờ sự kết hợp hài hòa giữa **Xử lý Biên AI (Edge Computing)** và **Phần cứng IoT thực tế (Physical Node)**. Hãy nhấn mạnh vào cơ chế **ngắt phần cứng (Hardware Interrupt)** của cảm biến từ MC-38 và cơ chế **đồng bộ trạng thái hai chiều qua MQTT Broker**. Chúc bạn và nhóm hoàn thành xuất sắc đồ án!

