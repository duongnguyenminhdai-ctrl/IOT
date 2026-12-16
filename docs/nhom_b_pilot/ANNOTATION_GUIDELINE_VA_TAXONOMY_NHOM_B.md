# QUY CHUẨN TAXONOMY & HƯỚNG DẪN GÁN NHÃN VIDEO CỬA NHÀ — NHÓM B (`v2.1.0-nhom-b`)

Tài liệu này là **bản định nghĩa duy nhất (Single Source of Truth)** xuyên suốt toàn bộ file cấu hình (`feature_schema.json`), module `backend/app/ai/behavior_taxonomy.py`, `M1a/M1b`, `M2 (RF)`, `M3-Core (19 kênh)`, `M3-Full (22 kênh)`, bảng CSV gán nhãn và giao diện `React Dashboard` (`P1-01`).

> **Nguyên tắc vàng khi gán nhãn:** Chỉ gán nhãn dựa trên **hành vi hình học & chuyển động quan sát được trên video**, tuyệt đối không suy đoán "ý định phạm tội" hay "ánh mắt liếc nhìn" khi độ phân giải khớp xương 2D không thể đo được. Tách bạch rõ **Nhãn hành vi (`label`)** với **Mức cảnh báo kỳ vọng (`expected_alert`)**.

---

## 1. Bảng Định Nghĩa 5 Lớp Hành Vi Hệ Thống (`FULL_5_LABELS` — 22 Kênh)

| ID | Tên nhãn chuẩn (`label`) | Nhãn ngắn hạn tương ứng ở `B1-Core` (19 kênh, cửa sổ 5s) | Định nghĩa quan sát thực tế | Quy tắc `onset_sec` $\to$ `eligible_sec` $\to$ `offset_sec` | `expected_alert` điển hình |
| :---: | :--- | :--- | :--- | :--- | :---: |
| **0** | **`NORMAL_PASSING`** | `NORMAL_PASSING` | Người đi bộ ngang qua hành lang / lướt qua trước cửa, không dừng lại tương tác đáng kể (`dwell < 2s` nếu sượt mép ROI). | • `onset`: Bước vào khung hình khu vực trước cửa.<br>• `eligible`: Để trống (hoặc `onset + 1.5s` nếu chấm nhận diện lớp).<br>• `offset`: Rời khỏi khu vực quan sát. | `NONE` |
| **1** | **`BRIEF_VISIT`** | `BRIEF_VISIT_OR_WAIT` | Ghé vào vùng ROI cửa trong thời gian ngắn (`< 15s`), ví dụ: shipper đặt/giao hàng nhanh (`<= 2.5s` cúi đặt đồ rồi rời đi), bấm chuông/gõ cửa ngắn rồi đi, kiểm tra số nhà nhanh. | • `onset`: Bước chân vào vùng ROI cửa.<br>• `eligible`: Để trống (quyết định chỉ dựa trên quan sát hiện tại, không nhìn trước tương lai lúc rời đi).<br>• `offset`: Bước hẳn ra ngoài vùng ROI `>= 0.6s`. | `NONE` hoặc `OBSERVATION` |
| **2** | **`LOITERING`** | `BRIEF_VISIT_OR_WAIT` *(hợp nhất lịch sử 60s $\to$ `LOITERING`)* | Đứng chờ, nán lại liên tục trong vùng ROI cửa đạt hoặc vượt ngưỡng quy ước (`>= 20.0s`), không có thao tác cạy/tác động sát ổ khóa kéo dài. | • `onset`: Thời điểm bắt đầu đứng/lưu lại trong ROI.<br>• `eligible`: `onset + 20.0s` (thời điểm đủ bằng chứng quy ước).<br>• `offset`: Rời khỏi vùng ROI `>= 0.6s`. | `WARNING` (hoặc `ALARM` nếu kéo dài `> 35s` khi `ARMED`) |
| **3** | **`PACING`** | `PACING_SCANNING` *(hợp nhất lịch sử 60s $\to$ `PACING`)* | Đi qua đi lại nhiều lần hoặc rời ROI rồi quay lại vùng cửa từ **2 lần trở lên** (`reentry_count_60s >= 2`, tổng lưu lại `>= 10s`) hoặc đổi hướng liên tục trước cửa (`>= 3` lần đảo chiều rõ rệt). | • `onset`: Bắt đầu lượt tiếp cận đầu tiên.<br>• `eligible`: Thời điểm hoàn tất lần quay lại thứ 2 (hoặc lần đảo hướng thứ 3).<br>• `offset`: Rời hẳn vùng cửa kết thúc chuỗi qua lại. | `WARNING` |
| **4** | **`PROLONGED_DOOR_INTERACTION`** | `ACTIVE_DOOR_INTERACTION` | Tiếp cận sát vùng tương tác cửa/ổ khóa (`interaction_zone`) kèm tư thế cúi gập (`BENDING`), ngồi xổm (`SQUATTING`) hoặc thao tác tay liên tục sát ổ khóa/khe cửa duy trì **`>= 3.5 – 5.0 giây`**. | • `onset`: Bắt đầu cúi/ngồi xổm hoặc đưa tay thao tác sát vùng khóa/cửa.<br>• `eligible`: Khi thao tác liên tục đạt `3.5s` (tách biệt với shipper đặt hàng `<= 2.5s`).<br>• `offset`: Đứng dậy / rút tay rời vùng tương tác cửa. | `ALARM` (khi `ARMED`) |

---

## 2. Xử Lý Các Tình Huống Biên, Hard Negatives & Cửa Sổ Trước `eligible_sec`

1. **Quy ước khoảng thời gian nửa mở `[onset_sec, offset_sec)` & Trạng thái `PENDING`:**
   - Ví dụ clip dài `45 giây`: người xuất hiện ở `t = 5.0s`, đứng chờ đủ 20 giây ở `t = 25.0s`, rời đi ở `t = 37.0s`.
   - **Tuyệt đối KHÔNG gán toàn bộ 45 giây của clip là `LOITERING`!**
   - Các cửa sổ 5 giây kết thúc trong khoảng `[5.0s, 25.0s)` mang trạng thái **`PENDING`** đối với bài toán 5 lớp dài hạn (loại khỏi hàm loss 5 lớp của `B1-Full` để không ép mạng đoán bừa 20 giây từ 5 giây đầu), trong khi ở bài toán 4 lớp ngắn hạn (`B1-Core`) chúng mang nhãn quan sát thật tại thời điểm đó là **`BRIEF_VISIT_OR_WAIT`**.
2. **Thứ tự ưu tiên khi hành vi chuyển tiếp / chồng lấn trên cùng một người:**
   - `PROLONGED_DOOR_INTERACTION (4)` > `LOITERING (3)` > `PACING (2)` > `BRIEF_VISIT (1)` > `NORMAL_PASSING (0)`.
   - Nếu một người đứng lảng vảng 22 giây (`LOITERING`) rồi sau đó ngồi xổm thao tác ổ khóa 8 giây (`PROLONGED_DOOR_INTERACTION`), ghi **2 dòng sự kiện riêng biệt** cho cùng `person_ref = A` với hai khoảng `[onset, offset)` kế tiếp nhau.
3. **Danh mục Hard Negatives bắt buộc quay trong bộ dữ liệu (Tránh học vẹt tư thế cúi = trộm):**
   - **Cúi buộc dây giày 2 giây ngoài mép hoặc vừa bước vào cửa rồi đi ngay:** `BRIEF_VISIT`, `expected_alert = NONE`, `is_hard_negative = true`.
   - **Shipper cúi đặt thùng hàng xuống thềm cửa (`<= 2.5s`) rồi quay lưng đi:** `BRIEF_VISIT`, `expected_alert = NONE`, `is_hard_negative = true`.
   - **Người quen đứng bấm điện thoại chờ chủ nhà mở cửa 25 giây:** Vẫn gán `label = LOITERING` (vì hành vi quan sát khách quan là lưu lại > 20s!), nhưng ghi `expected_alert = WARNING`, `is_hard_negative = true`.
   - **Chủ nhà lục túi tìm chìa khóa sát cửa 6 giây khi hệ thống đang `ARMED`:** Gán `PROLONGED_DOOR_INTERACTION`, `is_hard_negative = true`.

---

## 3. Quy Trình Kiểm Định Pilot 24–30 Clips Trước Khi Quay Chính Thức (`P1-03`)

1. Quay `24 – 30` clip pilot theo lịch `datasets/door_behavior/schedules/pilot_schedule_24clips.csv` bằng `record_door_sequences.py`.
2. Hai thành viên trong nhóm điền độc lập 2 file `pilot_annotator_A.csv` và `pilot_annotator_B.csv` (theo đúng 21 cột trong `ANNOTATION_CSV_COLUMNS`).
3. Chạy công cụ kiểm toán đồng thuận:
   ```powershell
   cd "d:\PTIT D23 N23-091\YEAR 4\IOT_CUOI_KY\IOT\backend"
   .\venv\Scripts\python.exe ..\training\audit_pilot_annotations.py --annotator-a ..\datasets\door_behavior\pilot_annotator_A.csv --annotator-b ..\datasets\door_behavior\pilot_annotator_B.csv
   ```
4. **Điều kiện vượt cổng Pilot để quay bộ 120–150 clip chính thức:** `Cohen's Kappa >= 0.80`, trung vị sai lệch `|onset_A - onset_B| <= 1.0s`, `|offset_A - offset_B| <= 1.0s`, và `0` lỗi schema.
