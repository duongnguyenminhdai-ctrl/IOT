"""
P1-01: Single Source of Truth Behavior Taxonomy & Annotation Schema for Nhóm B.
Unifies class IDs, label names, Core-4 -> Full-5 history fusion, overlap precedence,
and half-open [onset_sec, offset_sec) temporal annotation validation across:
  - backend/models/feature_schema.json (locked v2.0.0)
  - M1a/M1b (event_manager.py), M2 (RF), M3-Core (19ch), M3-Full (22ch)
  - Annotation CSVs, Dual-Annotator Pilot Audit, and React Dashboard UI.
"""
import json
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np

TAXONOMY_VERSION: str = "2.1.0-nhom-b"

# Canonical 5-class doorway event taxonomy (Reviewer Section 9.1 & feature_schema.json)
FULL_5_LABELS: Tuple[str, ...] = (
    "NORMAL_PASSING",              # 0: Đi ngang qua, không dừng tương tác đáng kể
    "BRIEF_VISIT",                 # 1: Ghé cửa ngắn (giao hàng, gõ cửa, chờ ngắn hợp lệ)
    "LOITERING",                   # 2: Lưu lại lâu vượt ngưỡng quy ước (>= 20s)
    "PACING",                      # 3: Đổi hướng qua lại / quay lại vùng cửa nhiều lần trong 60s
    "PROLONGED_DOOR_INTERACTION",  # 4: Tương tác kéo dài quan sát được sát vùng cửa/ổ khóa
)

# Canonical 4-class short-horizon (5-second window, 19 channels, NO 60s history) taxonomy for B1-Core
CORE_4_LABELS: Tuple[str, ...] = (
    "NORMAL_PASSING",           # 0: Chuyển động đi ngang qua không dừng
    "BRIEF_VISIT_OR_WAIT",      # 1: Đứng dừng/chờ trong cửa sổ 5s (chưa biết đã đủ 20s hay chưa)
    "PACING_SCANNING",          # 2: Đổi hướng/quay đầu liên tục trong cửa sổ 5s
    "ACTIVE_DOOR_INTERACTION",  # 3: Cúi/ngồi xổm hoặc thao tác cổ tay sát vùng tương tác cửa trong 5s
)

# Non-class window states for windows before eligible_sec or with < 60% valid coverage
SPECIAL_WINDOW_STATES: Tuple[str, ...] = (
    "PENDING",            # Giữa [onset_sec, eligible_sec): đã bắt đầu xuất hiện nhưng chưa đủ ngưỡng kết luận sự kiện dài hạn
    "INSUFFICIENT_DATA",  # Cửa sổ thiếu dữ liệu (< 1.5s hoặc coverage_observed < 60%)
)

ALLOWED_EXPECTED_ALERTS: Tuple[str, ...] = ("NONE", "OBSERVATION", "WARNING", "ALARM")
ALLOWED_OCCLUSION_LEVELS: Tuple[str, ...] = ("NONE", "LOW", "MEDIUM", "HIGH")
ALLOWED_LIGHTING_LEVELS: Tuple[str, ...] = ("DAY", "NIGHT", "MIXED")

# Precedence when multiple behaviors overlap on the same person/window (highest priority last index / largest weight)
LABEL_PRECEDENCE_RANK: Dict[str, int] = {
    "NORMAL_PASSING": 0,
    "BRIEF_VISIT": 1,
    "PACING": 2,
    "LOITERING": 3,
    "PROLONGED_DOOR_INTERACTION": 4,
}

ANNOTATION_CSV_COLUMNS: Tuple[str, ...] = (
    "video_id",
    "source_video_id",
    "subject_id",
    "session_id",
    "scene_id",
    "camera_config_id",
    "event_id",
    "person_ref",
    "label",
    "onset_sec",
    "eligible_sec",
    "offset_sec",
    "expected_alert",
    "occlusion",
    "lighting",
    "is_hard_negative",
    "is_simulated",
    "annotator_id",
    "annotation_version",
    "review_status",
    "notes",
)


def verify_alignment_with_locked_feature_schema(schema_path: Path) -> bool:
    """Ensures runtime taxonomy constants match locked backend/models/feature_schema.json byte-for-byte."""
    data = json.loads(Path(schema_path).read_text(encoding="utf-8"))
    if tuple(data.get("model_b1_full_labels", [])) != FULL_5_LABELS:
        raise ValueError("FULL_5_LABELS out of sync with feature_schema.json")
    if tuple(data.get("model_b1_core_labels", [])) != CORE_4_LABELS:
        raise ValueError("CORE_4_LABELS out of sync with feature_schema.json")
    return True


def resolve_window_target_label(
    window_end_sec: float,
    event_label: str,
    onset_sec: float,
    offset_sec: float,
    eligible_sec: Optional[float] = None,
) -> Tuple[str, str]:
    """
    Maps a causal 5-second window ending at `window_end_sec` onto:
      (full5_target_or_state, core4_target_or_state)
    using half-open interval [onset_sec, offset_sec) per Reviewer Section 10.4:
      - Outside [onset_sec, offset_sec): ('NORMAL_PASSING', 'NORMAL_PASSING')
      - Inside [onset_sec, eligible_sec) for long-horizon events (LOITERING / PACING / PROLONGED_DOOR_INTERACTION):
          * full5_target = 'PENDING' (excluded from 5-class supervised loss so early frames aren't mislabeled as 20s loitering!)
          * core4_target = observable short-horizon behavior ('BRIEF_VISIT_OR_WAIT', 'PACING_SCANNING', or 'ACTIVE_DOOR_INTERACTION')
      - Inside [eligible_sec, offset_sec): full event label!
    """
    if event_label not in FULL_5_LABELS:
        raise ValueError(f"Unknown behavior label '{event_label}', expected one of {FULL_5_LABELS}")
    if offset_sec <= onset_sec:
        raise ValueError(f"Invalid interval [{onset_sec}, {offset_sec}): offset_sec must exceed onset_sec")

    if window_end_sec < onset_sec or window_end_sec >= offset_sec:
        return "NORMAL_PASSING", "NORMAL_PASSING"

    short_map = {
        "NORMAL_PASSING": "NORMAL_PASSING",
        "BRIEF_VISIT": "BRIEF_VISIT_OR_WAIT",
        "LOITERING": "BRIEF_VISIT_OR_WAIT",
        "PACING": "PACING_SCANNING",
        "PROLONGED_DOOR_INTERACTION": "ACTIVE_DOOR_INTERACTION",
    }
    core_lbl = short_map[event_label]

    if eligible_sec is not None and window_end_sec < eligible_sec:
        if eligible_sec < onset_sec or eligible_sec > offset_sec:
            raise ValueError(f"eligible_sec={eligible_sec} must lie within [{onset_sec}, {offset_sec}]")
        return "PENDING", core_lbl

    return event_label, core_lbl


def fuse_core4_probs_with_history(
    core4_probs: np.ndarray,
    inside_roi: bool,
    continuous_dwell_sec: float,
    cumulative_dwell_60s_sec: float,
    reentry_count_60s: int,
    bent_in_zone_sec: float,
    loitering_threshold_sec: float = 20.0,
) -> Tuple[np.ndarray, str]:
    """
    Projects B1-Core 4-class short-horizon probabilities onto the canonical 5-class system space
    by combining 5-second visual observations with 60-second history rules (phi_dwell).
    Note: The fused 5-vector is a normalized decision distribution in [0,1]^5 summing to 1.0
    (not claimed to be temperature-calibrated posterior probability without post-fusion calibration).
    """
    p4 = np.asarray(core4_probs, dtype=np.float32)
    if p4.shape != (4,) or not np.all(np.isfinite(p4)):
        raise ValueError(f"Expected finite (4,) core probabilities, got {p4.shape}")

    p_pass, p_wait, p_pace_short, p_interact_short = [float(x) for x in p4]

    # Gate 1: How much of "waiting/stopping" has matured into long-term LOITERING?
    thresh = max(5.0, float(loitering_threshold_sec))
    if not inside_roi:
        loiter_ratio = 0.0
    else:
        loiter_ratio = float(np.clip((continuous_dwell_sec - 0.5 * thresh) / (0.5 * thresh), 0.0, 1.0))

    p_loiter = p_wait * loiter_ratio
    p_brief = p_wait * (1.0 - loiter_ratio)

    # Gate 2: Combine short-window turning with 60s re-entry pacing boost
    pacing_boost = 0.0
    if reentry_count_60s >= 2 and cumulative_dwell_60s_sec >= 8.0:
        pacing_boost = min(0.45, 0.15 * reentry_count_60s)
    p_pacing = p_pace_short + pacing_boost

    # Gate 3: Sustained close-door interaction requires >= 2.5s persistence to separate from brief parcel drop
    interact_gate = float(np.clip(bent_in_zone_sec / 3.5, 0.15, 1.0)) if inside_roi else 0.10
    p_prolonged_interact = p_interact_short * interact_gate
    p_brief += p_interact_short * (1.0 - interact_gate)

    out5 = np.array([p_pass, p_brief, p_loiter, p_pacing, p_prolonged_interact], dtype=np.float32)
    total = float(out5.sum())
    if total <= 1e-6:
        out5 = np.array([1.0, 0.0, 0.0, 0.0, 0.0], dtype=np.float32)
    else:
        out5 = out5 / total

    pred_label = FULL_5_LABELS[int(np.argmax(out5))]
    return out5, pred_label
