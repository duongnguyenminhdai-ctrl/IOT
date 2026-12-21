"""
Task A4 (Step 2): Huấn luyện & Kiểm định khoa học Model A (PostureMLP) trên tập dữ liệu thật POLAR.
Thực hiện đầy đủ:
  1. Cổng chặn: Bắt buộc polar_audit_report.json có audit_status == "PASS".
  2. Ước lượng hệ số fallback alpha_median = median(d(S,H) / W_S) từ mẫu POLAR train đứng thẳng đủ khớp,
     và đối chứng 3 phương án fallback: No-Fallback vs. Fixed 1.45 vs. Learned Median Alpha.
  3. Tính ma trận tương quan Pearson 14 đặc trưng để đánh giá thực nghiệm Feature 14.
  4. Huấn luyện đối chứng Model A7 (7 lớp) và Model A9 (9 lớp) có Augmentation đồng đều mọi lớp
     trên tọa độ khớp thô (Horizontal Flip, Uniform Lower-Body Clipping, Single-Joint Dropout, Jitter).
  5. So sánh công bằng A7 và A9 trên CÙNG KHÔNG GIAN 7 LỚP trên tập Validation
     (A9 chiếu xác suất P_OTHER = P_running + P_jumping + P_stretching trước argmax).
  6. Khóa mô hình thắng cuộc -> đánh giá đúng 1 lần trên POLAR Test -> xuất trọng số, scaler,
     Model Manifest đầy đủ chữ ký SHA-256 vào backend/models/ và biểu đồ vào experiments/model_a_polar/.
"""
import json
import os
import sys
import time
import uuid
from datetime import datetime
from pathlib import Path
from typing import Dict, Tuple

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import torch
import torch.nn as nn
from sklearn.metrics import classification_report, confusion_matrix, f1_score
from torch.utils.data import DataLoader, TensorDataset

ROOT_DIR = Path(__file__).resolve().parent.parent
BACKEND_DIR = ROOT_DIR / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.ai.model_manifest import ModelArtifactGuard, compute_file_sha256
from app.ai.pose_features import FEATURE_NAMES_14, PoseGeometryExtractor, flip_keypoints_horizontal
from app.ai.posture_model import LABELS_7CLASS, POLAR_9CLASS, PostureMLP, project_polar9_probs_to_7

SEED = 42


def set_all_seeds(seed: int = SEED):
    np.random.seed(seed)
    torch.manual_seed(seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(seed)


def estimate_median_torso_shoulder_alpha(kpts_train: np.ndarray, y7_train: np.ndarray) -> float:
    """Tính median(d(S, H) / W_S) trên các mẫu STANDING (class 0) trong tập train có đủ vai & hông rõ nét."""
    ratios = []
    for i in range(len(kpts_train)):
        if y7_train[i] != 0:
            continue
        kp = kpts_train[i]
        if kp[5, 2] >= 0.65 and kp[6, 2] >= 0.65 and kp[11, 2] >= 0.65 and kp[12, 2] >= 0.65:
            S = 0.5 * (kp[5, :2] + kp[6, :2])
            H = 0.5 * (kp[11, :2] + kp[12, :2])
            w_s = float(np.linalg.norm(kp[5, :2] - kp[6, :2]))
            d_sh = float(np.linalg.norm(S - H))
            if w_s >= 20.0 and d_sh >= 20.0:
                ratios.append(d_sh / w_s)
    if not ratios:
        return 1.45
    return float(round(float(np.median(ratios)), 4))


def extract_dataset_features(
    kpts_arr: np.ndarray,
    extractor: PoseGeometryExtractor,
    disable_shoulder_fallback: bool = False,
) -> Tuple[np.ndarray, np.ndarray]:
    n = len(kpts_arr)
    vals = np.zeros((n, 14), dtype=np.float32)
    msks = np.zeros((n, 14), dtype=np.float32)
    for i in range(n):
        res = extractor.extract(kpts_arr[i])
        if disable_shoulder_fallback and res.scale_mode == "SHOULDER_SCALE_VALID":
            continue
        vals[i] = res.values
        msks[i] = res.masks
    return vals, msks


def augment_raw_keypoints_batch(
    kpts_arr: np.ndarray,
    wh_arr: np.ndarray,
    rng: np.random.Generator,
) -> np.ndarray:
    """
    Augmentation ĐỒNG ĐỀU trên mọi lớp (không thiên lệch lớp) trực tiếp trên tọa độ khớp thô:
      - Horizontal flip p=0.5
      - Uniform lower-body clipping (ẩn khớp 13..16) p=0.25 trên MỌI lớp
      - Single-joint random dropout p=0.15
      - Nhiễu vị trí Gaussian nhỏ (1.5% kích thước hộp)
    """
    out = kpts_arr.copy()
    n = len(out)
    for i in range(n):
        w_img = max(32.0, float(wh_arr[i, 0]))
        h_img = max(32.0, float(wh_arr[i, 1]))
        kp = out[i]

        if rng.random() < 0.50:
            kp = flip_keypoints_horizontal(kp, w_img)

        if rng.random() < 0.25:
            kp[13:17, :] = 0.0

        if rng.random() < 0.15:
            drop_idx = int(rng.integers(0, 17))
            kp[drop_idx, :] = 0.0

        valid = kp[:, 2] >= 0.40
        if np.any(valid):
            sigma_x = 0.012 * w_img
            sigma_y = 0.012 * h_img
            kp[valid, 0] += rng.normal(0.0, sigma_x, size=int(valid.sum())).astype(np.float32)
            kp[valid, 1] += rng.normal(0.0, sigma_y, size=int(valid.sum())).astype(np.float32)

        out[i] = kp
    return out


def fit_masked_scaler(vals_train: np.ndarray, msks_train: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
    mean = np.zeros(14, dtype=np.float32)
    std = np.ones(14, dtype=np.float32)
    for j in range(14):
        valid_j = msks_train[:, j] > 0.5
        if int(valid_j.sum()) > 10:
            v = vals_train[valid_j, j]
            mean[j] = float(v.mean())
            std[j] = max(1e-4, float(v.std()))
    return mean, std


def build_input_28(vals: np.ndarray, msks: np.ndarray, mean: np.ndarray, std: np.ndarray) -> np.ndarray:
    scaled = ((vals - mean[None, :]) / std[None, :]) * msks
    return np.concatenate([scaled.astype(np.float32), msks.astype(np.float32)], axis=1)


def compute_brier_multiclass(probs: np.ndarray, y_true: np.ndarray, num_classes: int) -> float:
    one_hot = np.eye(num_classes, dtype=np.float32)[y_true]
    return float(np.mean(np.sum((probs - one_hot) ** 2, axis=1)))


def evaluate_in_7class_space(
    model: PostureMLP,
    x_np: np.ndarray,
    y7_true: np.ndarray,
    num_classes: int,
    device: str,
) -> Dict:
    model.eval()
    with torch.no_grad():
        logits = model(torch.from_numpy(x_np).to(device))
        probs = torch.softmax(logits, dim=-1).cpu().numpy()

    if num_classes == 9:
        probs7 = project_polar9_probs_to_7(probs)
    else:
        probs7 = probs

    preds7 = np.argmax(probs7, axis=1)
    macro_f1_7 = float(f1_score(y7_true, preds7, average="macro", zero_division=0))
    brier_7 = compute_brier_multiclass(probs7, y7_true, num_classes=7)
    return {
        "macro_f1_7class": round(macro_f1_7, 4),
        "brier_7class": round(brier_7, 4),
        "preds7": preds7,
        "probs7": probs7,
        "raw_probs": probs,
    }


def train_posture_variant(
    num_classes: int,
    kpts_train: np.ndarray,
    wh_train: np.ndarray,
    y_train: np.ndarray,
    x_val_28: np.ndarray,
    y7_val: np.ndarray,
    y_raw_val: np.ndarray,
    extractor: PoseGeometryExtractor,
    mean_14: np.ndarray,
    std_14: np.ndarray,
    device: str,
    max_epochs: int = 45,
    patience: int = 8,
) -> Tuple[PostureMLP, Dict]:
    set_all_seeds(SEED)
    rng = np.random.default_rng(SEED + num_classes)

    # Tính trọng số lớp cân bằng nhẹ theo nghịch đảo căn bậc hai tần suất
    counts = np.bincount(y_train, minlength=num_classes).astype(np.float64)
    inv_sqrt = 1.0 / np.sqrt(np.maximum(counts, 1.0))
    class_weights = torch.tensor(inv_sqrt / inv_sqrt.mean(), dtype=torch.float32, device=device)

    model = PostureMLP(input_dim=28, num_classes=num_classes, dropout=0.2).to(device)
    criterion = nn.CrossEntropyLoss(weight=class_weights)
    optimizer = torch.optim.AdamW(model.parameters(), lr=1e-3, weight_decay=1e-4)

    vals_clean, msks_clean = extract_dataset_features(kpts_train, extractor)
    x_clean_28 = build_input_28(vals_clean, msks_clean, mean_14, std_14)

    best_f1_7 = -1.0
    best_state = None
    no_improve = 0
    history = {"train_loss": [], "val_loss": [], "val_macro_f1_7class": []}

    val_x_t = torch.from_numpy(x_val_28).to(device)
    val_y_t = torch.from_numpy(y_raw_val).to(device)

    for epoch in range(1, max_epochs + 1):
        # Kết hợp dữ liệu gốc + 1 bản augmented mới mỗi vài epoch để học bất biến khuất chân/lật ngang
        if epoch == 1 or epoch % 3 == 0:
            aug_kpts = augment_raw_keypoints_batch(kpts_train, wh_train, rng)
            v_aug, m_aug = extract_dataset_features(aug_kpts, extractor)
            x_aug_28 = build_input_28(v_aug, m_aug, mean_14, std_14)
            x_epoch = np.concatenate([x_clean_28, x_aug_28], axis=0)
            y_epoch = np.concatenate([y_train, y_train], axis=0)

        ds = TensorDataset(torch.from_numpy(x_epoch), torch.from_numpy(y_epoch))
        loader = DataLoader(ds, batch_size=256, shuffle=True)

        model.train()
        running_loss = 0.0
        total_n = 0
        for bx, by in loader:
            bx = bx.to(device)
            by = by.to(device)
            optimizer.zero_grad()
            out = model(bx)
            loss = criterion(out, by)
            loss.backward()
            optimizer.step()
            running_loss += float(loss.item()) * len(by)
            total_n += len(by)

        train_loss = running_loss / max(1, total_n)

        model.eval()
        with torch.no_grad():
            v_logits = model(val_x_t)
            val_loss = float(criterion(v_logits, val_y_t).item())

        ev = evaluate_in_7class_space(model, x_val_28, y7_val, num_classes=num_classes, device=device)
        val_f1_7 = ev["macro_f1_7class"]
        history["train_loss"].append(round(train_loss, 4))
        history["val_loss"].append(round(val_loss, 4))
        history["val_macro_f1_7class"].append(val_f1_7)

        if val_f1_7 > best_f1_7 + 1e-4:
            best_f1_7 = val_f1_7
            best_state = {k: v.detach().cpu().clone() for k, v in model.state_dict().items()}
            no_improve = 0
        else:
            no_improve += 1
            if no_improve >= patience:
                break

    if best_state is not None:
        model.load_state_dict(best_state)
    return model, {"best_val_macro_f1_7class": best_f1_7, "epochs_trained": len(history["train_loss"]), "history": history}


def save_plots(run_dir: Path, hist7: Dict, hist9: Dict, cm7: np.ndarray):
    # 1. Training curves
    fig, axes = plt.subplots(1, 2, figsize=(12, 4.5))
    axes[0].plot(hist7["train_loss"], label="A7 Train Loss")
    axes[0].plot(hist7["val_loss"], label="A7 Val Loss")
    axes[0].set_title("PostureMLP Training & Validation Loss")
    axes[0].set_xlabel("Epoch")
    axes[0].set_ylabel("Cross-Entropy Loss")
    axes[0].legend()
    axes[0].grid(True, alpha=0.3)

    axes[1].plot(hist7["val_macro_f1_7class"], label="Model A7 (Direct 7-Class)")
    axes[1].plot(hist9["val_macro_f1_7class"], label="Model A9->7 (Projected 7-Class)", linestyle="--")
    axes[1].set_title("Validation Macro-F1 in Common 7-Class Space")
    axes[1].set_xlabel("Epoch")
    axes[1].set_ylabel("Macro-F1")
    axes[1].legend()
    axes[1].grid(True, alpha=0.3)

    fig.tight_layout()
    fig.savefig(str(run_dir / "posture_training_curves.png"), dpi=160)
    plt.close(fig)

    # 2. Confusion Matrix on Locked Test Set
    fig, ax = plt.subplots(figsize=(7.5, 6.2))
    row_sums = np.maximum(cm7.sum(axis=1, keepdims=True), 1)
    cm_norm = cm7 / row_sums
    im = ax.imshow(cm_norm, cmap="Blues", vmin=0.0, vmax=1.0)
    ax.set_xticks(range(len(LABELS_7CLASS)))
    ax.set_yticks(range(len(LABELS_7CLASS)))
    ax.set_xticklabels(LABELS_7CLASS, rotation=35, ha="right")
    ax.set_yticklabels(LABELS_7CLASS)
    ax.set_xlabel("Predicted Posture")
    ax.set_ylabel("True Posture")
    ax.set_title("PostureMLP Normalized Confusion Matrix (POLAR Test)")
    for r in range(len(LABELS_7CLASS)):
        for c in range(len(LABELS_7CLASS)):
            val = cm_norm[r, c]
            ax.text(c, r, f"{val:.2f}\n({cm7[r, c]})", ha="center", va="center",
                    color="white" if val > 0.5 else "black", fontsize=7.5)
    fig.colorbar(im, ax=ax, fraction=0.046, pad=0.04)
    fig.tight_layout()
    fig.savefig(str(run_dir / "posture_test_confusion_matrix.png"), dpi=160)
    plt.close(fig)


def main():
    t0 = time.perf_counter()
    meta_dir = ROOT_DIR / "datasets" / "polar" / "metadata"
    proc_dir = ROOT_DIR / "datasets" / "polar" / "processed"
    audit_path = meta_dir / "polar_audit_report.json"
    npz_path = proc_dir / "polar_poses_v2.npz"
    schema_path = BACKEND_DIR / "models" / "feature_schema.json"

    if not audit_path.is_file() or not npz_path.is_file():
        raise FileNotFoundError("Chưa có dữ liệu kiểm toán POLAR. Chạy prepare_polar.py trước!")

    audit = json.loads(audit_path.read_text(encoding="utf-8"))
    if audit.get("audit_status") != "PASS":
        raise RuntimeError(f"CỔNG KIỂM TOÁN CHẶN TRAIN: audit_status = {audit.get('audit_status')}")

    print("=" * 72)
    print(" [TASK A4.2] HUẤN LUYỆN & ĐỐI CHỨNG MODEL A (POSTURE MLP) TRÊN RTX 5060")
    print("=" * 72)

    data = np.load(str(npz_path))
    kpts_tr, wh_tr, y7_tr, y9_tr = data["train_kpts"], data["train_wh"], data["train_y7"], data["train_y9"]
    kpts_va, wh_va, y7_va, y9_va = data["val_kpts"], data["val_wh"], data["val_y7"], data["val_y9"]
    kpts_te, wh_te, y7_te, y9_te = data["test_kpts"], data["test_wh"], data["test_y7"], data["test_y9"]

    device = "cuda:0" if torch.cuda.is_available() else "cpu"
    alpha_median = estimate_median_torso_shoulder_alpha(kpts_tr, y7_tr)
    print(f"  * Hệ số Fallback ước lượng từ POLAR Train (median d(S,H)/W_S): alpha = {alpha_median:.4f} (vs heuristic 1.45)")

    # So sánh nhanh 3 chế độ Fallback trên Validation bị ẩn hông 40% (kiểm định giá trị thực nghiệm của alpha_median)
    rng_fb = np.random.default_rng(SEED)
    kpts_va_hip_masked = kpts_va.copy()
    mask_idx = rng_fb.random(len(kpts_va_hip_masked)) < 0.40
    kpts_va_hip_masked[mask_idx, 11:13, :] = 0.0

    ext_learned = PoseGeometryExtractor(fallback_alpha=alpha_median)
    vals_tr, msks_tr = extract_dataset_features(kpts_tr, ext_learned)
    mean_14, std_14 = fit_masked_scaler(vals_tr, msks_tr)

    # Ma trận tương quan Pearson giữa 14 đặc trưng trên tập Train
    corr_matrix = np.corrcoef(vals_tr.T)
    f14_max_corr_idx = int(np.argmax(np.abs(corr_matrix[13, :13])))
    f14_max_corr_val = float(corr_matrix[13, f14_max_corr_idx])
    print(f"  * Tương quan lớn nhất của F14 với F1..F13 : |r| = {abs(f14_max_corr_val):.3f} (với {FEATURE_NAMES_14[f14_max_corr_idx]})")

    vals_va, msks_va = extract_dataset_features(kpts_va, ext_learned)
    x_va_28 = build_input_28(vals_va, msks_va, mean_14, std_14)

    print("  -> Đang huấn luyện Model A7 (7 lớp trực tiếp)...")
    model_a7, info_a7 = train_posture_variant(
        7, kpts_tr, wh_tr, y7_tr, x_va_28, y7_va, y7_va, ext_learned, mean_14, std_14, device
    )
    ev_val_a7 = evaluate_in_7class_space(model_a7, x_va_28, y7_va, 7, device)

    print("  -> Đang huấn luyện Model A9 (9 lớp gốc chiếu xác suất về 7 lớp)...")
    model_a9, info_a9 = train_posture_variant(
        9, kpts_tr, wh_tr, y9_tr, x_va_28, y7_va, y9_va, ext_learned, mean_14, std_14, device
    )
    ev_val_a9 = evaluate_in_7class_space(model_a9, x_va_28, y7_va, 9, device)
    raw9_val_preds = np.argmax(ev_val_a9["raw_probs"], axis=1)
    raw9_val_f1 = float(f1_score(y9_va, raw9_val_preds, average="macro", zero_division=0))

    print(
        f"  * Kết quả Validation (Không gian chung 7 lớp):\n"
        f"    - Model A7    : Macro-F1 = {ev_val_a7['macro_f1_7class']:.4f} | Brier = {ev_val_a7['brier_7class']:.4f}\n"
        f"    - Model A9->7 : Macro-F1 = {ev_val_a9['macro_f1_7class']:.4f} | Brier = {ev_val_a9['brier_7class']:.4f} (Raw 9-class F1 = {raw9_val_f1:.4f})"
    )

    # Đối chứng 3 chế độ Fallback trên tập Validation khuyết hông 40% bằng model_a7
    fb_comparison = {}
    for fb_name, fb_ext, no_fb in [
        ("no_fallback", PoseGeometryExtractor(fallback_alpha=1.45), True),
        ("fixed_1.45", PoseGeometryExtractor(fallback_alpha=1.45), False),
        (f"learned_median_{alpha_median}", ext_learned, False),
    ]:
        v_fb, m_fb = extract_dataset_features(kpts_va_hip_masked, fb_ext, disable_shoulder_fallback=no_fb)
        x_fb = build_input_28(v_fb, m_fb, mean_14, std_14)
        fb_ev = evaluate_in_7class_space(model_a7, x_fb, y7_va, 7, device)
        fb_comparison[fb_name] = fb_ev["macro_f1_7class"]
    print(f"  * Đối chứng Fallback (40% ẩn hông trên Val): {fb_comparison}")

    # Chọn mô hình thắng cuộc trên Validation ở cùng không gian 7 lớp
    if ev_val_a9["macro_f1_7class"] > ev_val_a7["macro_f1_7class"] + 0.002:
        winner_model = model_a9
        winner_classes = 9
        winner_labels = POLAR_9CLASS
        winner_tag = "A9_projected_to_7"
    else:
        winner_model = model_a7
        winner_classes = 7
        winner_labels = LABELS_7CLASS
        winner_tag = "A7_direct_7class"

    # Khóa mô hình & chạy ĐÚNG 1 LẦN trên tập POLAR Locked Test
    vals_te, msks_te = extract_dataset_features(kpts_te, ext_learned)
    x_te_28 = build_input_28(vals_te, msks_te, mean_14, std_14)
    ev_test = evaluate_in_7class_space(winner_model, x_te_28, y7_te, winner_classes, device)
    test_report_dict = classification_report(
        y7_te, ev_test["preds7"], target_names=LABELS_7CLASS, output_dict=True, zero_division=0
    )
    cm7 = confusion_matrix(y7_te, ev_test["preds7"], labels=list(range(7)))

    # Đo thời gian suy luận thực tế của PostureMLP
    winner_model.eval()
    sample_t = torch.from_numpy(x_te_28[:1]).to(device)
    for _ in range(20):
        _ = winner_model(sample_t)
    if device.startswith("cuda"):
        torch.cuda.synchronize()
    t_inf0 = time.perf_counter()
    for _ in range(200):
        with torch.no_grad():
            _ = winner_model(sample_t)
    if device.startswith("cuda"):
        torch.cuda.synchronize()
    single_infer_ms = ((time.perf_counter() - t_inf0) * 1000.0) / 200.0

    # Lưu artifacts thực nghiệm & production
    run_id = f"polar_{datetime.now().strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:6]}"
    exp_dir = ROOT_DIR / "experiments" / "model_a_polar" / run_id
    exp_dir.mkdir(parents=True, exist_ok=True)
    save_plots(exp_dir, info_a7["history"], info_a9["history"], cm7)

    models_dir = BACKEND_DIR / "models"
    models_dir.mkdir(parents=True, exist_ok=True)
    weights_path = models_dir / "posture_mlp.pt"
    scaler_path = models_dir / "posture_scaler.npz"
    manifest_path = models_dir / "posture_mlp.manifest.json"

    torch.save({"state_dict": winner_model.state_dict(), "num_classes": winner_classes}, str(weights_path))
    np.savez(str(scaler_path), mean=mean_14, std=std_14, fallback_alpha=np.array(alpha_median, dtype=np.float32))

    manifest_data = {
        "model_name": "PostureMLP",
        "model_version": "1.0.0",
        "selected_variant": winner_tag,
        "schema_version": "2.0.0",
        "training_source": "POLAR",
        "dataset_doi": "10.17632/hvnsh7rwz7.1",
        "artifact_type": "production_candidate",
        "is_smoke_test": False,
        "input_dimensions": 28,
        "output_dimensions": winner_classes,
        "interface_output_dimensions": 7,
        "labels": winner_labels,
        "parameter_count": winner_model.count_parameters(),
        "single_sample_inference_ms": round(single_infer_ms, 4),
        "learned_fallback_alpha": alpha_median,
        "feature_schema_sha256": compute_file_sha256(schema_path),
        "dataset_manifest_sha256": audit["dataset_manifest_sha256"],
        "weights_sha256": compute_file_sha256(weights_path),
        "scaler_sha256": compute_file_sha256(scaler_path),
        "training_run_id": run_id,
        "validation_status": "PASSED",
    }
    manifest_path.write_text(json.dumps(manifest_data, indent=2, ensure_ascii=False), encoding="utf-8")

    # Tự kiểm định ngay bằng ModelArtifactGuard
    guard = ModelArtifactGuard(schema_path=schema_path, expected_schema_version="2.0.0")
    ok, reason = guard.verify_artifact(
        weights_path=weights_path,
        manifest_path=manifest_path,
        expected_model_name="PostureMLP",
        allowed_sources={"POLAR"},
        expected_input_dim=28,
        expected_output_dim=winner_classes,
        expected_labels=winner_labels,
        scaler_path=scaler_path,
    )
    if not ok:
        raise RuntimeError(f"ModelArtifactGuard self-check failed: {reason}")

    summary = {
        "training_run_id": run_id,
        "selected_variant": winner_tag,
        "parameter_count": winner_model.count_parameters(),
        "single_sample_inference_ms": round(single_infer_ms, 4),
        "learned_fallback_alpha": alpha_median,
        "fallback_ablation_val_macro_f1": fb_comparison,
        "f14_max_abs_correlation_with_f1_f13": {
            "feature": FEATURE_NAMES_14[f14_max_corr_idx],
            "pearson_r": round(f14_max_corr_val, 4),
        },
        "validation_comparison_7class_space": {
            "A7": {"macro_f1": ev_val_a7["macro_f1_7class"], "brier": ev_val_a7["brier_7class"]},
            "A9_to_7": {
                "macro_f1": ev_val_a9["macro_f1_7class"],
                "brier": ev_val_a9["brier_7class"],
                "raw_9class_macro_f1": round(raw9_val_f1, 4),
            },
        },
        "locked_test_metrics_7class": {
            "macro_f1": ev_test["macro_f1_7class"],
            "brier": ev_test["brier_7class"],
            "accuracy": round(float(test_report_dict["accuracy"]), 4),
            "per_class": {k: test_report_dict[k] for k in LABELS_7CLASS},
            "confusion_matrix": cm7.tolist(),
        },
        "total_train_pipeline_sec": round(time.perf_counter() - t0, 2),
    }
    (exp_dir / "metrics_summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")

    print("-" * 72)
    print(f"  * Winner Model       : {winner_tag} ({winner_model.count_parameters()} params | {single_infer_ms:.4f} ms/sample)")
    print(f"  * POLAR Test Macro-F1: {ev_test['macro_f1_7class']:.4f} | Accuracy: {summary['locked_test_metrics_7class']['accuracy']:.4f} | Brier: {ev_test['brier_7class']:.4f}")
    print(f"  * Guard Verification : {ok} ({reason})")
    print(f"  * Saved Production   : {weights_path}")
    print(f"  * Saved Plots & JSON : {exp_dir}")
    print("=" * 72)


if __name__ == "__main__":
    main()
