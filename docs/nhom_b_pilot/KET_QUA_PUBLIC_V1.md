# Nhóm B – Thực nghiệm ngoại tuyến với dữ liệu công khai

## Phạm vi

Mục tiêu của lần chạy này là kiểm tra khả năng phân biệt hai nhóm hành động trong video có sẵn và nhận dạng quỹ đạo nán lại. Nhãn của hai nguồn khác nhau nên kết quả được báo cáo riêng. Không dùng các trọng số này để phát cảnh báo. Chưa nghiệm thu Pilot thực địa hay M2–M5.

## Charades

Từ 2.663 video với 4.612 khoảng nhãn, mỗi video lấy tối đa một cửa sổ 5 giây. Lưới 4 Hz có 20 điểm. Chọn cửa sổ có nhiều điểm thuộc một nhóm nhất, tối thiểu 14 điểm và không có điểm thuộc nhóm đối diện. Khi bằng nhau, ưu tiên nhóm 0 rồi thời điểm sớm hơn. Việc chọn cửa sổ dựa vào nhãn thật nên thí nghiệm chỉ đánh giá phân loại đoạn đã định vị.

- Nhóm 0 gồm c097, đi qua cửa.
- Nhóm 1 gồm c006, c007, c008, c140 và c141, đóng, sửa, mở cửa hoặc thao tác tay nắm. Đây đều có thể là hành vi hợp lệ.
- 466 video không có đoạn thỏa mãn. Trong 2.197 đoạn còn lại, 729 thiếu tư thế hợp lệ ở ít nhất 12/20 điểm và 149 có thêm người hoặc đoạn theo dõi thứ hai đạt từ 6 điểm. Còn 1.319 đoạn, tương ứng 49,5% số video ban đầu. Dữ liệu có thể thiên về cảnh ít người và tư thế dễ quan sát.
- YOLOv8n-Pose ở 416, ByteTrack khởi tạo riêng từng đoạn, PostureMLP và TemporalMemoryManager. Đầu vào gồm 7 xác suất tư thế, tốc độ theo đường chéo khung hình, thay đổi hướng và chuyển động cổ tay. Không có vùng cửa thật. Các kênh khoảng cách cửa và lưu trú không vào mô hình.
- Giữ nguyên tập test gốc. Chia validation từ train theo mã người, seed 42. Kiểm tra trùng ID nguồn và mã người. Không có thông tin đầy đủ để kiểm tra trùng phiên quay thực địa. Chuẩn hóa chỉ trên bước hợp lệ của train.

| Tập | Đi qua | Thao tác | Tổng | Mã người |
|---|---:|---:|---:|---:|
| Train | 398 | 403 | 801 | 96 |
| Val | 72 | 99 | 171 | 22 |
| Test | 153 | 194 | 347 | 34 |

| Mô hình | Macro-F1 val | Macro-F1 test |
|---|---:|---:|
| Random Forest | 0,553 | 0,681 |
| Causal TCN | 0,625 | 0,730 |
| Autoencoder | 0,357 | 0,421 |

Autoencoder học từ đoạn đi qua, lấy phân vị 95 của lỗi trên validation đi qua làm ngưỡng thử. Chỉ 26/194 đoạn thao tác vượt ngưỡng trên test. Không dùng lỗi này để kết luận có xâm nhập.

| Nhãn thật trên test | TCN đoán đi qua | TCN đoán thao tác |
|---|---:|---:|
| Đi qua | 105 | 48 |
| Thao tác | 44 | 150 |

Đã nạp lại ba mô hình và tái tạo đúng nhãn dự đoán của 518 đoạn val và test.

## Loitering và CAVIAR

Random Forest trên 19.737 quỹ đạo nhiệt sử dụng độ dài theo frame, đường đi, độ dịch chuyển, độ thẳng, độ phân tán và thống kê chuyển động. Chia lại theo ngày tăng dần, khoảng 70/15/15% số ngày. Không có ID người xuyên ngày để chứng minh tách biệt danh tính. Kết quả chỉ áp dụng khi đã có cả quỹ đạo.

- Train 13.063 quỹ đạo, val 2.958 và test 3.716. Macro-F1 val 0,814 và test 0,748.
- Trên 913 quỹ đạo nán lại của test, nhận ra 606, bỏ sót 307. Có 413 dự đoán dương tính sai. Precision 0,595 và recall 0,664 cho lớp này.
- Với 29 video CAVIAR, 0/230 đoạn 5 giây có ít nhất một track đạt 12/20 tư thế hợp lệ ở cấu hình 416. Phóng ảnh gấp đôi và chạy ở 832 cho 100/230 đoạn đạt trên 24 video. Chưa dùng để train vì chưa đối chiếu từng người và vùng cửa với nhãn Nhóm B.

## Chạy lại từ thư mục gốc bằng PowerShell

Dùng môi trường backend đã cài Ultralytics 8.4.231. Nguồn cục bộ ở `datasets/door_behavior/raw_videos/public/` gồm Charades/door_inventory.csv, Charades/door_events.csv, video_inventory.csv, video tương ứng và Loitering/dataset/annotations_loitering.csv. Tuân thủ giấy phép đi kèm dữ liệu, đặc biệt giới hạn phân phối lại Charades.

```powershell
$python = 'backend/venv/Scripts/python.exe'
& $python -m training.public_pose
& $python -m training.train_public
& $python -m training.public_loitering
& $python -m training.public_caviar --size 416
& $python -m training.public_caviar --size 832
& $python -m pytest -q backend/tests/test_public_group_b.py backend/tests/test_a3_pose_and_temporal.py backend/tests/test_p1_pilot_readiness.py
```

Thư mục kết quả cục bộ `datasets/door_behavior/sequences/public_v1/` được Git bỏ qua. Xem charades.csv để kiểm toán từng đoạn, metrics.json, predictions.csv, thermal_metrics.json và caviar_832.csv để kiểm tra kết quả. inputs.npz chứa đầu vào đã chuẩn hóa cùng thống kê train. Các tệp mô hình là charades_offline.pt, charades_rf.joblib và thermal_rf.joblib. Lệnh trích xuất bỏ qua cửa sổ đã có. Khi thay đổi nguồn, trọng số hoặc cách trích xuất, dùng thư mục OUT phiên bản mới trong training/public_pose.py.

## Điều kiện để đánh giá hệ thống cửa

Cần video liên tục có vùng cửa, vùng tương tác và thời điểm sự kiện theo từng người. Gán nhãn độc lập để kiểm tra đồng thuận và xác nhận đủ các ca chờ ngắn, nán lại, đi qua lại và tác động kéo dài bên cạnh các ca đi ngang. Dùng dữ liệu nền liên tục để đo báo giả mỗi giờ. Đo độ trễ trên luồng thời gian thực và đánh giá theo sự kiện trên bộ độc lập trước khi xem xét chạy live. Không suy ra các chỉ số này từ Macro-F1 theo đoạn.
