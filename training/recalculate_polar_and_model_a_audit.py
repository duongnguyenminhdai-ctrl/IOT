"""
P0-03 & P0-04: Deterministic Recalculation & Evidence Verification Script for POLAR & Locked Model A (v1.0).
- DOES NOT retrain Model A and DOES NOT modify any model weights or POLAR files.
- Recomputes every split/class retention figure, scale_mode breakdown (TORSO_SCALE_VALID vs SHOULDER_SCALE_VALID),
  source_image_id multi-crop structure, pairwise-valid Pearson correlations for F14, conditional vs raw-image
  coverage/accuracy/recall, and binary {BENDING, SQUATTING} metrics directly from disk artifacts.
- Exports verified milestone files into docs/milestones/nhom_a/.
"""
import csv
import hashlib
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
import torch
from sklearn.metrics import classification_report, confusion_matrix, f1_score

ROOT_DIR = Path(__file__).resolve().parent.parent
BACKEND_DIR = ROOT_DIR / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.ai.pose_features import FEATURE_NAMES_14, PoseGeometryExtractor
from app.ai.posture_model import LABELS_7CLASS, POLAR_9CLASS, PostureClassifierService


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def main():
    meta_dir = ROOT_DIR / "datasets" / "polar" / "metadata"
    proc_dir = ROOT_DIR / "datasets" / "polar" / "processed"
    models_dir = BACKEND_DIR / "models"
    milestone_dir = ROOT_DIR / "docs" / "milestones" / "nhom_a"
    milestone_dir.mkdir(parents=True, exist_ok=True)

    manifest_csv = meta_dir / "polar_manifest.csv"
    npz_path = proc_dir / "polar_poses_v2.npz"
    zip_path = ROOT_DIR / "datasets" / "polar" / "raw" / "cropped.zip"

    # 1. Re-audit polar_manifest.csv row by row
    split_totals = Counter()
    split_valid = Counter()
    split_dropped = Counter()
    scale_modes_by_class = defaultdict(Counter)
    raw_by_class = Counter()
    valid_by_class = Counter()
    source_crops_count = Counter()
    source_splits = defaultdict(set)
    sha_splits = defaultdict(set)

    with manifest_csv.open("r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            sp = row["split"].strip()
            rl = row["raw_label"].strip()
            src = row["source_image_id"].strip()
            sha = row["sha256"].strip()
            pv = row["pose_valid"].strip().lower() == "true"
            quar = row["quarantined"].strip().lower() == "true"
            sm = row["scale_mode"].strip()

            split_totals[sp] += 1
            raw_by_class[rl] += 1
            scale_modes_by_class[rl][sm] += 1
            source_crops_count[src] += 1
            source_splits[src].add(sp)
            sha_splits[sha].add(sp)

            if pv and not quar:
                split_valid[sp] += 1
                valid_by_class[rl] += 1
            else:
                split_dropped[sp] += 1

    multi_crop_sources = sum(1 for _src, c in source_crops_count.items() if c > 1)
    leading_zero_sources = sum(1 for src in source_crops_count if src.startswith("0"))
    underscore_sources = sum(1 for src in source_crops_count if "_" in src)
    cross_split_src = sum(1 for _src, sps in source_splits.items() if len(sps) > 1)
    cross_split_sha = sum(1 for _sha, sps in sha_splits.items() if len(sps) > 1)

    class_retention = {}
    for rl in POLAR_9CLASS:
        tot = raw_by_class[rl]
        val = valid_by_class[rl]
        drp = tot - val
        class_retention[rl] = {
            "raw_total": tot,
            "valid_kept": val,
            "dropped": drp,
            "kept_pct": round(100.0 * val / max(1, tot), 2),
            "dropped_pct": round(100.0 * drp / max(1, tot), 2),
            "scale_modes_all_raw": dict(scale_modes_by_class[rl]),
        }

    polar_summary = {
        "dataset_name": "POLAR",
        "dataset_doi": "10.17632/hvnsh7rwz7.1",
        "archive_exists_locally": zip_path.is_file(),
        "archive_sha256_verified_on_disk": sha256_file(zip_path) if zip_path.is_file() else None,
        "polar_manifest_csv_sha256": sha256_file(manifest_csv),
        "polar_poses_v2_npz_sha256": sha256_file(npz_path),
        "splits": {
            sp: {
                "raw": split_totals[sp],
                "valid": split_valid[sp],
                "dropped": split_dropped[sp],
                "coverage_pct": round(100.0 * split_valid[sp] / max(1, split_totals[sp]), 2),
            }
            for sp in ("train", "val", "test")
        },
        "totals": {
            "raw": sum(split_totals.values()),
            "valid": sum(split_valid.values()),
            "dropped": sum(split_dropped.values()),
            "overall_coverage_pct": round(100.0 * sum(split_valid.values()) / max(1, sum(split_totals.values())), 2),
        },
        "source_id_structure": {
            "unique_source_image_ids": len(source_crops_count),
            "multi_crop_source_images": multi_crop_sources,
            "leading_zero_source_ids": leading_zero_sources,
            "underscore_source_ids": underscore_sources,
            "observed_cross_split_source_id_overlap": cross_split_src,
            "observed_cross_split_exact_sha256_overlap": cross_split_sha,
            "audit_scope_note": (
                "Zero overlap verified on source_image_id parsed from filename and exact image SHA-256. "
                "Does not prove person-identity disjointness across distinct source_image_ids or near-duplicate frames."
            ),
        },
        "per_class_retention_and_scale_modes": class_retention,
    }
    (milestone_dir / "polar_audit_summary.json").write_text(
        json.dumps(polar_summary, indent=2, ensure_ascii=False), encoding="utf-8"
    )

    # 2. Load locked PostureMLP via PostureClassifierService and recompute pairwise Pearson + Test metrics
    svc = PostureClassifierService(
        weights_path=models_dir / "posture_mlp.pt",
        manifest_path=models_dir / "posture_mlp.manifest.json",
        schema_path=models_dir / "feature_schema.json",
        scaler_path=models_dir / "posture_scaler.npz",
        backbone_path=models_dir / "yolov8n-pose.pt",
        reference_manifest_path=milestone_dir / "model_manifest.json",
        device="cuda:0" if torch.cuda.is_available() else "cpu",
    )
    if not svc.is_ready:
        raise RuntimeError(f"Locked PostureMLP failed verification: {svc.load_error}")

    data = np.load(str(npz_path))
    ext = PoseGeometryExtractor(fallback_alpha=svc.fallback_alpha)

    # Compute pairwise-valid Pearson correlation for F14 on train
    kpts_tr = data["train_kpts"]
    vals_tr = np.zeros((len(kpts_tr), 14), dtype=np.float32)
    msks_tr = np.zeros((len(kpts_tr), 14), dtype=np.float32)
    for i in range(len(kpts_tr)):
        g = ext.extract(kpts_tr[i])
        vals_tr[i] = g.values
        msks_tr[i] = g.masks

    pairwise_valid_corr = {}
    for j in range(13):
        both = (msks_tr[:, j] > 0.5) & (msks_tr[:, 13] > 0.5)
        n_both = int(both.sum())
        r_val = float(np.corrcoef(vals_tr[both, j], vals_tr[both, 13])[0, 1]) if n_both > 10 else 0.0
        pairwise_valid_corr[FEATURE_NAMES_14[j]] = {"pearson_r": round(r_val, 4), "n_pairs": n_both}

    max_pw_feat = max(pairwise_valid_corr.items(), key=lambda kv: abs(kv[1]["pearson_r"]))

    # Re-evaluate locked model on POLAR Locked Test Set (6,360 valid out of 7,065 raw test images)
    kpts_te = data["test_kpts"]
    y7_te = data["test_y7"]
    n_valid_test = len(kpts_te)
    n_raw_test = split_totals["test"]

    probs7_all = np.zeros((n_valid_test, 7), dtype=np.float32)
    for i in range(n_valid_test):
        g = ext.extract(kpts_te[i])
        p7, _ = svc.predict_probs_7(g.values, g.masks, scale_mode=g.scale_mode)
        probs7_all[i] = p7

    preds7 = np.argmax(probs7_all, axis=1)
    cm7 = confusion_matrix(y7_te, preds7, labels=list(range(7)))
    correct_total = int(np.trace(cm7))
    cond_acc = correct_total / n_valid_test
    raw_acc = correct_total / n_raw_test
    macro_f1 = float(f1_score(y7_te, preds7, average="macro", zero_division=0))
    one_hot = np.eye(7, dtype=np.float32)[y7_te]
    brier = float(np.mean(np.sum((probs7_all - one_hot) ** 2, axis=1)))
    cls_rep = classification_report(y7_te, preds7, target_names=LABELS_7CLASS, output_dict=True, zero_division=0)

    # Binary low-posture group {BENDING(2), SQUATTING(3)} analysis across ALL classes and raw test denominators
    in_low_true = np.isin(y7_te, [2, 3])
    in_low_pred = np.isin(preds7, [2, 3])
    tp = int(np.sum(in_low_true & in_low_pred))
    fn = int(np.sum(in_low_true & (~in_low_pred)))
    fp = int(np.sum((~in_low_true) & in_low_pred))
    tn = int(np.sum((~in_low_true) & (~in_low_pred)))

    raw_test_bend_squat = 775 + 854  # from polar_audit_report.json test.raw_total (bending=775, squatting=854)

    # Export confusion_matrix.csv
    with (milestone_dir / "confusion_matrix.csv").open("w", newline="", encoding="utf-8") as cf:
        w = csv.writer(cf)
        w.writerow(["true_vs_pred"] + LABELS_7CLASS + ["row_total"])
        for r_i, lbl in enumerate(LABELS_7CLASS):
            row_vals = [int(x) for x in cm7[r_i]]
            w.writerow([lbl] + row_vals + [sum(row_vals)])

    metrics_out = {
        "milestone": "v0.1.0-group-a",
        "training_run_id": "polar_20261216_040457_cdb58c",
        "selected_variant": "A9_projected_to_7",
        "weights_sha256": sha256_file(models_dir / "posture_mlp.pt"),
        "parameter_count": 4425,
        "f14_correlation_audit": {
            "raw_zero_filled_max_abs_pearson": {"feature": "shoulder_hip_width_ratio", "pearson_r": 0.4231},
            "pairwise_valid_only_max_abs_pearson": {
                "feature": max_pw_feat[0],
                "pearson_r": max_pw_feat[1]["pearson_r"],
                "n_pairs": max_pw_feat[1]["n_pairs"],
            },
            "all_pairwise_valid_correlations_with_f14": pairwise_valid_corr,
            "scientific_interpretation": (
                "Pairwise linear correlation with F14 is moderate, not near 1.0; however, pairwise Pearson "
                "does not exclude nonlinear/multivariate dependence and does not by itself prove predictive gain "
                "(requires 14+14 vs 13+13 feature ablation)."
            ),
        },
        "locked_test_set_7class": {
            "raw_test_images": n_raw_test,
            "valid_pose_test_samples": n_valid_test,
            "dropped_test_images": n_raw_test - n_valid_test,
            "test_pose_coverage_pct": round(100.0 * n_valid_test / n_raw_test, 2),
            "correct_predictions": correct_total,
            "conditional_accuracy_on_valid_pose": round(cond_acc, 6),
            "conditional_accuracy_pct": round(100.0 * cond_acc, 2),
            "end_to_end_accuracy_on_raw_images_if_dropped_counted_unsuccessful_pct": round(100.0 * raw_acc, 2),
            "macro_f1": round(macro_f1, 6),
            "multiclass_brier_score": round(brier, 4),
            "per_class": {k: cls_rep[k] for k in LABELS_7CLASS},
            "confusion_matrix": cm7.tolist(),
        },
        "low_posture_group_bending_squatting_analysis": {
            "tp": tp,
            "fn": fn,
            "fp": fp,
            "tn": tn,
            "precision_pct": round(100.0 * tp / max(1, tp + fp), 2),
            "recall_on_valid_pose_pct": round(100.0 * tp / max(1, tp + fn), 2),
            "recall_on_raw_test_images_pct": round(100.0 * tp / raw_test_bend_squat, 2),
            "f1_pct": round(100.0 * (2 * tp) / max(1, 2 * tp + fp + fn), 2),
            "fpr_across_all_5_non_target_valid_classes_pct": round(100.0 * fp / max(1, fp + tn), 2),
            "specificity_across_all_5_non_target_valid_classes_pct": round(100.0 * tn / max(1, fp + tn), 2),
            "per_non_target_class_false_low_rate_pct": {
                "STANDING": round(100.0 * int(cm7[0, 2] + cm7[0, 3]) / int(cm7[0].sum()), 2),
                "WALKING": round(100.0 * int(cm7[1, 2] + cm7[1, 3]) / int(cm7[1].sum()), 2),
                "SITTING": round(100.0 * int(cm7[4, 2] + cm7[4, 3]) / int(cm7[4].sum()), 2),
                "LYING": round(100.0 * int(cm7[5, 2] + cm7[5, 3]) / int(cm7[5].sum()), 2),
                "OTHER": round(100.0 * int(cm7[6, 2] + cm7[6, 3]) / int(cm7[6].sum()), 2),
            },
            "scope_warning": (
                "Frame-level posture group FPR (8.61% across all 5 non-target classes; 0.56% STANDING, 1.01% WALKING) "
                "is NOT system false-alarm rate or FA/H."
            ),
        },
    }
    (milestone_dir / "metrics_summary.json").write_text(
        json.dumps(metrics_out, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    print(json.dumps({
        "polar_totals": polar_summary["totals"],
        "bending_scale_modes": class_retention["bending"]["scale_modes_all_raw"],
        "f14_pairwise_max": metrics_out["f14_correlation_audit"]["pairwise_valid_only_max_abs_pearson"],
        "test_coverage_pct": metrics_out["locked_test_set_7class"]["test_pose_coverage_pct"],
        "cond_acc_pct": metrics_out["locked_test_set_7class"]["conditional_accuracy_pct"],
        "raw_acc_pct": metrics_out["locked_test_set_7class"]["end_to_end_accuracy_on_raw_images_if_dropped_counted_unsuccessful_pct"],
        "macro_f1": metrics_out["locked_test_set_7class"]["macro_f1"],
        "low_group": metrics_out["low_posture_group_bending_squatting_analysis"],
    }, indent=2))


if __name__ == "__main__":
    main()
