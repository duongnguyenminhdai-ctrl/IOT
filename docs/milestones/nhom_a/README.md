# Hồ sơ Nghiệm thu Mốc Nhóm A (`v0.1.0-group-a`)

Thư mục này lưu giữ bộ hồ sơ tham chiếu độc lập (khóa ngoài thư mục sinh trọng số `backend/models/`) phục vụ kiểm toán và tái lập thực nghiệm mốc **Nhóm A (`A0–A8` + `P0-01..P0-08`)**:

- `environment.json`: Thông tin hệ điều hành, phần cứng CPU/GPU RTX 5060, phiên bản Python/PyTorch/CUDA/Ultralytics, trạng thái Git và mã băm SHA-256 của mã nguồn/trọng số khóa.
- `model_manifest.json`: Bản Model Manifest độc lập đã khóa của **`PostureMLP v1.0` (`A9_projected_to_7`, run `polar_20261216_040457_cdb58c`)** dùng để `ModelArtifactGuard` đối chiếu chống thay thế cặp `weights + manifest` trái phép.
- `polar_audit_summary.json`: Kết quả tái tính độc lập từ `polar_manifest.csv` (`35,324` ảnh gốc $\to$ `31,834` mẫu hợp lệ, phân rã `TORSO_SCALE_VALID` vs `SHOULDER_SCALE_VALID` theo từng lớp).
- `metrics_summary.json` & `confusion_matrix.csv`: Số liệu kiểm định tái tính trên `POLAR Locked Test Set` (`6,360 / 7,065` mẫu), bao gồm cả độ phủ (coverage), accuracy có điều kiện & trên ảnh gốc, phân tích nhị phân nhóm `{BENDING, SQUATTING}` trên toàn bộ 5 lớp ngoài nhóm, và tương quan Pearson từng cặp hợp lệ của `F14`.
- `benchmark_summary.json`: Kết quả benchmark offline có kiểm soát giữa `M0`, `M1a` và `M1b` trên cùng chuỗi khung hình đa đối tượng `1280x720`, tách rõ `allocated` vs `reserved` vs `nvidia-smi` VRAM và tách throughput offline khỏi FPS webcam live.
- `test_results.xml`: Báo cáo JUnit XML kết quả chạy thực tế toàn bộ `pytest` (`51` bài kiểm thử trên `10` tệp, bao gồm `A-F01..A-F10`).
- `known_limitations.md`: Danh mục đầy đủ các giới hạn kỹ thuật, phạm vi bằng chứng và các hạng mục chuyển sang Nhóm B.
