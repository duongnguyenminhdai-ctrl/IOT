"""
Task A4 (Step 1): Kiểm toán nghiêm ngặt tập dữ liệu POLAR (cropped.zip) & trích xuất 17 khớp xương YOLOv8n-Pose.
Xuất:
  - IOT/datasets/polar/metadata/polar_manifest.csv
  - IOT/datasets/polar/metadata/polar_audit_report.json
  - IOT/datasets/polar/processed/polar_poses_v2.npz (lưu raw keypoints 17x3 + img_wh cho train/val/test)
Chỉ gán audit_status = "PASS" khi không có rò rỉ source_image_id hoặc trùng lặp SHA-256 xuyên split trên tập sử dụng.
"""
import csv
import hashlib
import json
import os
import re
import sys
import time
import zipfile
from collections import Counter, defaultdict
from pathlib import Path

import cv2
import numpy as np
import torch
from ultralytics import YOLO

ROOT_DIR = Path(__file__).resolve().parent.parent
BACKEND_DIR = ROOT_DIR / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.ai.pose_features import PoseGeometryExtractor
from app.ai.posture_model import LABELS_7CLASS, POLAR_9CLASS

# Khớp mẫu tên file trong cropped.zip: {split}/{label}/crop_{source_image_id}_person{idx}.jpg
_ENTRY_RE = re.compile(
    r"^(train|val|test)/([a-z]+)/crop_(.+)_person(\d+)\.(jpg|jpeg|png)$",
    re.IGNORECASE,
)

POLAR_9_TO_7 = {
    "standing": "STANDING",
    "walking": "WALKING",
    "bending": "BENDING",
    "squatting": "SQUATTING",
    "sitting": "SITTING",
    "lying": "LYING",
    "running": "OTHER",
    "jumping": "OTHER",
    "stretching": "OTHER",
}


def compute_sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def compute_file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def select_target_person_keypoints(result, img_w: int, img_h: int):
    """
    Trong ảnh đã crop quanh đối tượng mục tiêu:
    - Nếu 0 người: trả (None, 0)
    - Nếu 1 người: trả (kpts_17x3, 1)
    - Nếu >1 người: chọn hộp có diện tích lớn và tâm gần tâm ảnh crop nhất.
    """
    if result.keypoints is None or result.boxes is None or len(result.boxes) == 0:
        return None, 0
    kpts_all = result.keypoints.data.cpu().numpy()  # (N, 17, 3)
    boxes_xyxy = result.boxes.xyxy.cpu().numpy()    # (N, 4)
    n_det = len(boxes_xyxy)
    if n_det == 0 or len(kpts_all) == 0:
        return None, 0
    if n_det == 1:
        return kpts_all[0].astype(np.float32), 1

    cx_img, cy_img = img_w * 0.5, img_h * 0.5
    diag = max(1.0, float(np.hypot(img_w, img_h)))
    best_idx = 0
    best_score = -1e9
    for i in range(min(n_det, len(kpts_all))):
        x1, y1, x2, y2 = boxes_xyxy[i]
        area_ratio = max(0.0, (x2 - x1) * (y2 - y1)) / max(1.0, float(img_w * img_h))
        bcx, bcy = 0.5 * (x1 + x2), 0.5 * (y1 + y2)
        center_dist = float(np.hypot(bcx - cx_img, bcy - cy_img)) / diag
        score = area_ratio - 0.5 * center_dist
        if score > best_score:
            best_score = score
            best_idx = i
    return kpts_all[best_idx].astype(np.float32), n_det


def main():
    t0 = time.perf_counter()
    zip_path = ROOT_DIR / "datasets" / "polar" / "raw" / "cropped.zip"
    meta_dir = ROOT_DIR / "datasets" / "polar" / "metadata"
    proc_dir = ROOT_DIR / "datasets" / "polar" / "processed"
    meta_dir.mkdir(parents=True, exist_ok=True)
    proc_dir.mkdir(parents=True, exist_ok=True)

    if not zip_path.is_file():
        raise FileNotFoundError(f"Không tìm thấy {zip_path}. Hãy tải cropped.zip trước.")

    print("=" * 72)
    print(" [TASK A4.1] KIỂM TOÁN TẬP DỮ LIỆU POLAR & TRÍCH XUẤT POSE (RTX 5060)")
    print("=" * 72)

    archive_sha256 = compute_file_sha256(zip_path)
    print(f"  * Archive SHA-256 : {archive_sha256}")

    pose_weights = BACKEND_DIR / "models" / "yolov8n-pose.pt"
    device = "cuda:0" if torch.cuda.is_available() else "cpu"
    pose_model = YOLO(str(pose_weights))
    geom_extractor = PoseGeometryExtractor()

    records = []
    unmatched_entries = []
    ambiguous_entries = []
    corrupted_images = 0
    source_to_splits = defaultdict(set)
    hash_to_splits = defaultdict(set)
    hash_counter = Counter()

    with zipfile.ZipFile(zip_path, "r") as zf:
        file_entries = [n for n in zf.namelist() if not n.endswith("/")]
        print(f"  * Tổng số file trong archive : {len(file_entries)}")

        # Pha 1: Kiểm tra tên file, ánh xạ source_image_id, split, label và SHA-256 từng mẫu
        for idx, entry in enumerate(file_entries):
            m = _ENTRY_RE.match(entry)
            if not m:
                unmatched_entries.append(entry)
                continue
            split, raw_label, source_img_id, person_idx, _ext = m.groups()
            split = split.lower()
            raw_label = raw_label.lower()
            if raw_label not in POLAR_9_TO_7:
                ambiguous_entries.append(entry)
                continue

            raw_bytes = zf.read(entry)
            sha = compute_sha256_bytes(raw_bytes)
            source_to_splits[source_img_id].add(split)
            hash_to_splits[sha].add(split)
            hash_counter[sha] += 1

            records.append({
                "sample_id": f"POLAR_{idx:05d}",
                "zip_entry": entry,
                "source_image_id": source_img_id,
                "person_crop_idx": int(person_idx),
                "split": split,
                "raw_label": raw_label,
                "label_7class": POLAR_9_TO_7[raw_label],
                "sha256": sha,
            })

        overlapping_sources = {src for src, sps in source_to_splits.items() if len(sps) > 1}
        cross_split_hashes = {h for h, sps in hash_to_splits.items() if len(sps) > 1}
        duplicate_images_total = sum(cnt - 1 for cnt in hash_counter.values() if cnt > 1)

        print(f"  * Matched samples            : {len(records)} (Unmatched: {len(unmatched_entries)})")
        print(f"  * Raw cross-split sources    : {len(overlapping_sources)}")
        print(f"  * Raw cross-split SHA256     : {len(cross_split_hashes)} (Total exact dupes: {duplicate_images_total})")

        # Cách ly (quarantine) bất kỳ mẫu nào có source_image_id hoặc sha256 xuất hiện ở >1 split (nếu có)
        # để tập đưa vào train/val/test có giao nhau BẰNG 0 tuyệt đối, đồng thời thống kê minh bạch!
        quarantined_overlap_count = 0
        for rec in records:
            if rec["source_image_id"] in overlapping_sources or rec["sha256"] in cross_split_hashes:
                rec["quarantined"] = True
                quarantined_overlap_count += 1
            else:
                rec["quarantined"] = False

        # Pha 2: Giải mã ảnh & chạy YOLOv8n-Pose theo batch 64 trên GPU
        batch_size = 64
        missing_pose_samples = 0
        multi_person_samples = 0
        invalid_pose_samples = 0

        all_kpts = np.zeros((len(records), 17, 3), dtype=np.float32)
        all_wh = np.zeros((len(records), 2), dtype=np.float32)

        batch_imgs = []
        batch_indices = []

        def _process_batch(imgs, idxs):
            nonlocal missing_pose_samples, multi_person_samples, invalid_pose_samples
            results = pose_model.predict(
                source=imgs,
                imgsz=384,
                conf=0.25,
                device=device,
                half=(device.startswith("cuda")),
                verbose=False,
            )
            for b_i, res in enumerate(results):
                r_idx = idxs[b_i]
                h_i, w_i = imgs[b_i].shape[:2]
                all_wh[r_idx] = [float(w_i), float(h_i)]
                kpt, n_det = select_target_person_keypoints(res, w_i, h_i)
                if n_det > 1:
                    multi_person_samples += 1
                if kpt is None:
                    missing_pose_samples += 1
                    records[r_idx]["pose_valid"] = False
                    records[r_idx]["scale_mode"] = "NO_DETECTION"
                else:
                    all_kpts[r_idx] = kpt
                    g = geom_extractor.extract(kpt)
                    is_val = (g.scale_mode != "POSE_INVALID") and (float(g.masks.sum()) >= 4.0)
                    if not is_val:
                        invalid_pose_samples += 1
                    records[r_idx]["pose_valid"] = bool(is_val)
                    records[r_idx]["scale_mode"] = g.scale_mode

        for r_idx, rec in enumerate(records):
            raw_bytes = zf.read(rec["zip_entry"])
            arr = np.frombuffer(raw_bytes, dtype=np.uint8)
            img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
            if img is None or img.size == 0:
                corrupted_images += 1
                rec["pose_valid"] = False
                rec["scale_mode"] = "CORRUPTED_IMAGE"
                continue
            batch_imgs.append(img)
            batch_indices.append(r_idx)
            if len(batch_imgs) >= batch_size:
                _process_batch(batch_imgs, batch_indices)
                batch_imgs.clear()
                batch_indices.clear()
                if (r_idx + 1) % 5120 == 0:
                    print(f"    ... Đã trích xuất pose {r_idx + 1}/{len(records)} ảnh ({time.perf_counter() - t0:.1f}s)")

        if batch_imgs:
            _process_batch(batch_imgs, batch_indices)

    # Kiểm tra tập dữ liệu thực sự đưa vào sử dụng (usable: not quarantined & pose_valid)
    usable_indices_by_split = {"train": [], "val": [], "test": []}
    used_sources_by_split = {"train": set(), "val": set(), "test": set()}
    used_hashes_by_split = {"train": set(), "val": set(), "test": set()}
    class_dist = {
        sp: {"raw_total": Counter(), "usable_9class": Counter(), "usable_7class": Counter(), "dropped_by_9class": Counter()}
        for sp in ("train", "val", "test")
    }

    nan_or_inf_count = 0
    for r_idx, rec in enumerate(records):
        sp = rec["split"]
        rl = rec["raw_label"]
        l7 = rec["label_7class"]
        class_dist[sp]["raw_total"][rl] += 1

        if (not rec["quarantined"]) and rec.get("pose_valid", False):
            if not np.all(np.isfinite(all_kpts[r_idx])):
                nan_or_inf_count += 1
                continue
            usable_indices_by_split[sp].append(r_idx)
            used_sources_by_split[sp].add(rec["source_image_id"])
            used_hashes_by_split[sp].add(rec["sha256"])
            class_dist[sp]["usable_9class"][rl] += 1
            class_dist[sp]["usable_7class"][l7] += 1
        else:
            class_dist[sp]["dropped_by_9class"][rl] += 1

    # Kiểm định giao nhau trên tập sử dụng thực tế
    used_source_overlap = (
        len(used_sources_by_split["train"] & used_sources_by_split["val"])
        + len(used_sources_by_split["train"] & used_sources_by_split["test"])
        + len(used_sources_by_split["val"] & used_sources_by_split["test"])
    )
    used_hash_overlap = (
        len(used_hashes_by_split["train"] & used_hashes_by_split["val"])
        + len(used_hashes_by_split["train"] & used_hashes_by_split["test"])
        + len(used_hashes_by_split["val"] & used_hashes_by_split["test"])
    )

    # Cổng kiểm toán cứng (HARD AUDIT GATE)
    gate_passed = (
        len(unmatched_entries) == 0
        and len(ambiguous_entries) == 0
        and used_source_overlap == 0
        and used_hash_overlap == 0
        and nan_or_inf_count == 0
        and len(usable_indices_by_split["train"]) > 1000
        and len(usable_indices_by_split["val"]) > 200
        and len(usable_indices_by_split["test"]) > 200
        # Nếu số mẫu bị cách ly vì trùng nguồn vượt quá 5% tổng tập thì coi như split gốc không đáng tin
        and (quarantined_overlap_count / max(1, len(records))) < 0.05
    )

    # Xuất polar_manifest.csv
    manifest_csv_path = meta_dir / "polar_manifest.csv"
    with manifest_csv_path.open("w", newline="", encoding="utf-8") as cf:
        writer = csv.writer(cf)
        writer.writerow([
            "sample_id", "source_image_id", "split", "raw_label",
            "label_7class", "sha256", "pose_valid", "quarantined", "scale_mode",
        ])
        for rec in records:
            writer.writerow([
                rec["sample_id"], rec["source_image_id"], rec["split"], rec["raw_label"],
                rec["label_7class"], rec["sha256"], rec.get("pose_valid", False),
                rec["quarantined"], rec.get("scale_mode", "UNKNOWN"),
            ])

    manifest_sha256 = compute_file_sha256(manifest_csv_path)

    # Lưu tệp nén keypoints đã lọc sạch cho từng split
    npz_payload = {}
    label9_to_idx = {c: i for i, c in enumerate(POLAR_9CLASS)}
    label7_to_idx = {c: i for i, c in enumerate(LABELS_7CLASS)}

    for sp in ("train", "val", "test"):
        idxs = np.array(usable_indices_by_split[sp], dtype=np.int32)
        npz_payload[f"{sp}_kpts"] = all_kpts[idxs]
        npz_payload[f"{sp}_wh"] = all_wh[idxs]
        npz_payload[f"{sp}_y9"] = np.array([label9_to_idx[records[i]["raw_label"]] for i in idxs], dtype=np.int64)
        npz_payload[f"{sp}_y7"] = np.array([label7_to_idx[records[i]["label_7class"]] for i in idxs], dtype=np.int64)

    npz_path = proc_dir / "polar_poses_v2.npz"
    np.savez_compressed(str(npz_path), **npz_payload)

    serializable_dist = {
        sp: {k: dict(v) for k, v in d.items()} for sp, d in class_dist.items()
    }

    audit_report = {
        "dataset_name": "POLAR",
        "dataset_doi": "10.17632/hvnsh7rwz7.1",
        "archive_sha256": archive_sha256,
        "dataset_manifest_sha256": manifest_sha256,
        "total_samples": len(file_entries),
        "matched_samples": len(records),
        "unmatched_samples": len(unmatched_entries),
        "ambiguous_samples": len(ambiguous_entries),
        "corrupted_images": corrupted_images,
        "duplicate_images": duplicate_images_total,
        "raw_cross_split_duplicates": len(cross_split_hashes),
        "raw_cross_split_source_overlap": len(overlapping_sources),
        "quarantined_cross_split_samples": quarantined_overlap_count,
        "cross_split_duplicates": used_hash_overlap,
        "cross_split_source_overlap": used_source_overlap,
        "nan_or_inf_features": nan_or_inf_count,
        "missing_pose_samples": missing_pose_samples,
        "multi_person_samples": multi_person_samples,
        "invalid_pose_samples": invalid_pose_samples,
        "valid_train_samples": len(usable_indices_by_split["train"]),
        "valid_val_samples": len(usable_indices_by_split["val"]),
        "valid_test_samples": len(usable_indices_by_split["test"]),
        "class_distribution": serializable_dist,
        "processing_time_sec": round(time.perf_counter() - t0, 2),
        "audit_status": "PASS" if gate_passed else "FAIL",
    }

    audit_json_path = meta_dir / "polar_audit_report.json"
    audit_json_path.write_text(json.dumps(audit_report, indent=2, ensure_ascii=False), encoding="utf-8")

    print("-" * 72)
    print(f"  * Audit Status       : {audit_report['audit_status']} ({audit_report['processing_time_sec']}s)")
    print(f"  * Valid Train / Val / Test : {audit_report['valid_train_samples']} / {audit_report['valid_val_samples']} / {audit_report['valid_test_samples']}")
    print(f"  * Missing / Invalid Pose   : {missing_pose_samples} / {invalid_pose_samples} (Quarantined overlap: {quarantined_overlap_count})")
    print(f"  * Used Cross-Split Overlap : source={used_source_overlap}, sha256={used_hash_overlap}")
    print(f"  * Saved Audit JSON   : {audit_json_path}")
    print("=" * 72)

    if not gate_passed:
        raise SystemExit("HARD AUDIT GATE FAILED: Xem polar_audit_report.json trước khi train!")


if __name__ == "__main__":
    main()
