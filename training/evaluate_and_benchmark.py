"""
Task A8: Đánh giá mô hình cấp cửa sổ (Window-level) và cấp sự kiện 1-1 (Event-level: Event Recall, FA/H, Delay).
"""
import statistics
from typing import Dict, List


def evaluate_event_level_predictions(
    gt_events: List[Dict],
    pred_alerts: List[Dict],
    valid_monitoring_hours: float,
    early_tolerance_sec: float = 2.0,
    late_tolerance_sec: float = 5.0,
) -> Dict:
    """
    One-to-One Event Matching Protocol:
    - Each ground-truth event can be matched at most ONCE (first valid alert in [eligible_sec - early_tol, end_sec + late_tol]).
    - Subsequent alerts falling inside an already-detected GT event are counted as `duplicate_alerts` (never extra TPs!).
    - Alerts matching no GT event are counted as `false_alarms`, divided by `valid_monitoring_hours` -> FA/H.
    """
    if valid_monitoring_hours <= 0:
        raise ValueError("valid_monitoring_hours must be > 0 to compute FA/H")

    matched_gt_indices = set()
    delays_sec: List[float] = []
    duplicate_alerts = 0
    false_alarms = 0

    sorted_preds = sorted(pred_alerts, key=lambda x: (x["video_id"], float(x["alert_sec"])))

    for alert in sorted_preds:
        vid = alert["video_id"]
        pref = alert.get("person_ref")
        ev_type = alert["event_type"]
        t_alert = float(alert["alert_sec"])

        matched_existing = False
        matched_new_idx = None

        for g_idx, gt in enumerate(gt_events):
            if gt["video_id"] != vid:
                continue
            if pref is not None and gt.get("person_ref") is not None and gt["person_ref"] != pref:
                continue
            if gt["event_type"] != ev_type:
                continue

            win_start = float(gt["eligible_sec"]) - early_tolerance_sec
            win_end = float(gt["end_sec"]) + late_tolerance_sec
            if win_start <= t_alert <= win_end:
                if g_idx in matched_gt_indices:
                    matched_existing = True
                elif matched_new_idx is None:
                    matched_new_idx = g_idx

        if matched_new_idx is not None:
            matched_gt_indices.add(matched_new_idx)
            gt_matched = gt_events[matched_new_idx]
            delays_sec.append(max(0.0, t_alert - float(gt_matched["eligible_sec"])))
        elif matched_existing:
            duplicate_alerts += 1
        else:
            false_alarms += 1

    tp = len(matched_gt_indices)
    total_gt = len(gt_events)
    fn = total_gt - tp
    event_recall = (tp / total_gt) if total_gt > 0 else 0.0
    fa_per_hour = false_alarms / float(valid_monitoring_hours)

    if delays_sec:
        delays_sorted = sorted(delays_sec)
        p50 = statistics.median(delays_sorted)
        p95 = delays_sorted[int(0.95 * (len(delays_sorted) - 1))]
    else:
        p50 = None
        p95 = None

    return {
        "total_gt_events": total_gt,
        "tp_events": tp,
        "fn_events": fn,
        "event_recall": round(event_recall, 4),
        "duplicate_alerts": duplicate_alerts,
        "false_alarms": false_alarms,
        "valid_monitoring_hours": round(float(valid_monitoring_hours), 4),
        "fa_per_hour": round(fa_per_hour, 4),
        "delay_p50_sec": round(p50, 3) if p50 is not None else None,
        "delay_p95_sec": round(p95, 3) if p95 is not None else None,
    }
