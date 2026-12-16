"""
P1-01 & P1-03: Dual-Annotator Pilot Agreement & Quality Auditor.
Computes exact Cohen's Kappa on 5-class behavior labels, median absolute timestamp disagreement
(|onset_A - onset_B|, |eligible_A - eligible_B|, |offset_A - offset_B|), schema compliance,
and outputs a disagreement review report before official 120-150 clip recording begins.
"""
import argparse
import csv
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Dict, List, Tuple

import numpy as np

ROOT_DIR = Path(__file__).resolve().parent.parent
BACKEND_DIR = ROOT_DIR / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.ai.behavior_taxonomy import (
    ALLOWED_EXPECTED_ALERTS,
    ALLOWED_LIGHTING_LEVELS,
    ALLOWED_OCCLUSION_LEVELS,
    FULL_5_LABELS,
)


def compute_cohens_kappa(labels_a: List[str], labels_b: List[str], categories: Tuple[str, ...] = FULL_5_LABELS) -> float:
    if len(labels_a) != len(labels_b) or len(labels_a) == 0:
        raise ValueError("Annotator lists must have equal non-zero length")
    n = len(labels_a)
    cat_to_idx = {c: i for i, c in enumerate(categories)}
    k = len(categories)
    mat = np.zeros((k, k), dtype=np.float64)
    for la, lb in zip(labels_a, labels_b):
        if la not in cat_to_idx or lb not in cat_to_idx:
            raise ValueError(f"Unknown label in pair ({la}, {lb})")
        mat[cat_to_idx[la], cat_to_idx[lb]] += 1.0

    p_o = float(np.trace(mat) / n)
    row_marginals = mat.sum(axis=1) / n
    col_marginals = mat.sum(axis=0) / n
    p_e = float(np.sum(row_marginals * col_marginals))
    if abs(1.0 - p_e) < 1e-9:
        return 1.0 if abs(1.0 - p_o) < 1e-9 else 0.0
    return float((p_o - p_e) / (1.0 - p_e))


def audit_dual_annotations(rows_a: List[Dict], rows_b: List[Dict]) -> Dict:
    map_a = {(r["video_id"].strip(), r.get("person_ref", "A").strip()): r for r in rows_a}
    map_b = {(r["video_id"].strip(), r.get("person_ref", "A").strip()): r for r in rows_b}

    common_keys = sorted(set(map_a.keys()) & set(map_b.keys()))
    only_a = sorted(set(map_a.keys()) - set(map_b.keys()))
    only_b = sorted(set(map_b.keys()) - set(map_a.keys()))

    if not common_keys:
        raise ValueError("No matching (video_id, person_ref) pairs found between Annotator A and Annotator B")

    labels_a, labels_b = [], []
    onset_diffs, eligible_diffs, offset_diffs = [], [], []
    disagreements = []
    schema_errors = []

    for key in common_keys:
        ra, rb = map_a[key], map_b[key]
        la, lb = ra["label"].strip(), rb["label"].strip()
        labels_a.append(la)
        labels_b.append(lb)

        for tag, r in (("A", ra), ("B", rb)):
            if r.get("expected_alert", "NONE").strip() not in ALLOWED_EXPECTED_ALERTS:
                schema_errors.append(f"{key} ({tag}): invalid expected_alert '{r.get('expected_alert')}'")
            if r.get("occlusion", "LOW").strip() not in ALLOWED_OCCLUSION_LEVELS:
                schema_errors.append(f"{key} ({tag}): invalid occlusion '{r.get('occlusion')}'")
            if r.get("lighting", "DAY").strip() not in ALLOWED_LIGHTING_LEVELS:
                schema_errors.append(f"{key} ({tag}): invalid lighting '{r.get('lighting')}'")

        on_a, on_b = float(ra["onset_sec"]), float(rb["onset_sec"])
        off_a, off_b = float(ra["offset_sec"]), float(rb["offset_sec"])
        onset_diffs.append(abs(on_a - on_b))
        offset_diffs.append(abs(off_a - off_b))

        el_a_raw = (ra.get("eligible_sec") or "").strip()
        el_b_raw = (rb.get("eligible_sec") or "").strip()
        el_diff = None
        if el_a_raw and el_b_raw:
            el_diff = abs(float(el_a_raw) - float(el_b_raw))
            eligible_diffs.append(el_diff)

        if la != lb or abs(on_a - on_b) > 1.5 or abs(off_a - off_b) > 1.5 or (el_diff is not None and el_diff > 1.5):
            disagreements.append({
                "video_id": key[0],
                "person_ref": key[1],
                "label_A": la,
                "label_B": lb,
                "onset_diff_sec": round(abs(on_a - on_b), 3),
                "eligible_diff_sec": round(el_diff, 3) if el_diff is not None else None,
                "offset_diff_sec": round(abs(off_a - off_b), 3),
            })

    kappa = compute_cohens_kappa(labels_a, labels_b)
    exact_match_rate = sum(1 for a, b in zip(labels_a, labels_b) if a == b) / len(common_keys)
    med_onset = float(np.median(onset_diffs))
    med_offset = float(np.median(offset_diffs))
    med_elig = float(np.median(eligible_diffs)) if eligible_diffs else 0.0

    passed = (
        len(schema_errors) == 0
        and len(only_a) == 0
        and len(only_b) == 0
        and kappa >= 0.80
        and med_onset <= 1.0
        and med_offset <= 1.0
    )

    return {
        "matched_events": len(common_keys),
        "unmatched_only_annotator_a": len(only_a),
        "unmatched_only_annotator_b": len(only_b),
        "schema_errors": schema_errors,
        "exact_label_agreement_pct": round(100.0 * exact_match_rate, 2),
        "cohens_kappa": round(kappa, 4),
        "median_abs_onset_diff_sec": round(med_onset, 3),
        "median_abs_eligible_diff_sec": round(med_elig, 3),
        "median_abs_offset_diff_sec": round(med_offset, 3),
        "label_distribution_a": dict(Counter(labels_a)),
        "disagreement_cases": disagreements,
        "pilot_gate_status": "PASS" if passed else "NEEDS_RECONCILIATION",
    }


def main():
    parser = argparse.ArgumentParser(description="Kiểm toán độ đồng thuận 2 người gán nhãn trên Pilot 20-30 clips")
    parser.add_argument("--annotator-a", required=True, help="CSV của người gán nhãn A")
    parser.add_argument("--annotator-b", required=True, help="CSV của người gán nhãn B")
    parser.add_argument("--output", default=str(ROOT_DIR / "datasets" / "door_behavior" / "pilot_agreement_report.json"))
    args = parser.parse_args()

    with Path(args.annotator_a).open("r", encoding="utf-8") as fa:
        rows_a = list(csv.DictReader(fa))
    with Path(args.annotator_b).open("r", encoding="utf-8") as fb:
        rows_b = list(csv.DictReader(fb))

    rep = audit_dual_annotations(rows_a, rows_b)
    out_p = Path(args.output)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.write_text(json.dumps(rep, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(rep, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
