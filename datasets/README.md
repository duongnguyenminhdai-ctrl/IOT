# Dữ liệu Nhóm A và Nhóm B

Chạy các lệnh sau ở thư mục gốc repo. Cần Git LFS để tải tệp ZIP của POLAR.

```powershell
git lfs install
git lfs pull
Get-FileHash datasets/polar/raw/cropped.zip -Algorithm SHA256
```

SHA-256 của ZIP là `e234f867d6ea6c709effcb31896dcd5a98442f728a3647c3456b254eb73fce83`. Giữ nguyên byte của manifest CSV để đối chiếu với hồ sơ Nhóm A.

## Nguồn và giấy phép

| Bộ dữ liệu | Nội dung trong repo | Nguồn và điều kiện sử dụng |
|---|---|---|
| POLAR | `polar/` có 35.324 ảnh trong ZIP, manifest, kết quả kiểm toán và đặc trưng khớp xương NPZ | Wentao Ma và Shuang Liang, [POLAR V1](https://doi.org/10.17632/hvnsh7rwz7.1), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Dữ liệu ảnh được cắt theo người, xem [bản chuyển đổi](https://huggingface.co/datasets/mathewsaji/POLAR-Posture-Level-Action-Recognition-Dataset). Nhóm tạo manifest và trích xuất đặc trưng. |
| CAVIAR | `door_behavior/raw_videos/public/CAVIAR/` có 29 video MPEG và 32 tệp XML. Danh mục ở `caviar_inventory.csv` cùng cấp thư mục CAVIAR. | EC Funded CAVIAR project/IST 2001 37540, [Đại học Edinburgh](https://homepages.inf.ed.ac.uk/rbf/CAVIARDATA1/). Nguồn công bố Creative Commons BY-SA, không ghi phiên bản. Giữ nguyên giấy phép này cho phần CAVIAR. Nhóm chọn tập con và đo độ phủ khung xương. |
| Loitering | `loitering/dataset/` có 20 tệp gốc, gồm 874.936 dòng chú thích của 19.737 quỹ đạo | [RS-WACV24_Loitering](https://github.com/johnnynunez/RS-WACV24_Loitering/tree/64e6ffdda4dad87b8d13daf69e8b2b9655a6459c), © 2023 Johnny, [MIT](loitering/LICENSE). Dùng CSV khi chạy thí nghiệm, không cần nạp pickle. |

Các bảng kiểm tra CAVIAR, đặc trưng quỹ đạo và kết quả đánh giá Loitering ở `door_behavior/sequences/public_v1/`. Chạy lại bằng `python -m training.public_caviar` và `python -m training.public_loitering` trong môi trường backend có đủ mô hình.

## Khôi phục Charades từ nguồn của tác giả

Charades của Gunnar A. Sigurdsson và cộng sự, [Hollywood in Homes](https://arxiv.org/abs/1604.01753). Giấy phép phi thương mại của Allen Institute for Artificial Intelligence trong [gói chú thích](https://ai2-public-datasets.s3.amazonaws.com/charades/Charades.zip) không cấp quyền phân phối lại dữ liệu cho bên thứ ba. Repo không chứa video, nhãn, đặc trưng hay trọng số Charades.

Lệnh đầu tải gói chú thích và in giấy phép. Nếu mục đích sử dụng phù hợp và bạn đồng ý với giấy phép, lệnh thứ hai lấy 2.663 video từ kho gốc bằng HTTP Range, kiểm tra CRC và tạo hai CSV cho pipeline. Dành khoảng 5 GB dung lượng. Có thể chạy lại để tiếp tục khi mạng bị ngắt.

```powershell
$python = 'backend/venv/Scripts/python.exe'
& $python -m training.fetch_charades
& $python -m training.fetch_charades --accept-license
& $python -m training.public_pose
& $python -m training.train_public
```

Các tệp Charades được tạo cục bộ trong thư mục Git bỏ qua. Không dùng `git add -f` cho các tệp này. Xem [báo cáo Nhóm B](../docs/nhom_b_pilot/KET_QUA_PUBLIC_V1.md) để biết cách chia tập và giới hạn của mô hình. Bản xem thử TCN kiểm tra mã băm trọng số, nên tệp huấn luyện lại cần được xác minh riêng.
