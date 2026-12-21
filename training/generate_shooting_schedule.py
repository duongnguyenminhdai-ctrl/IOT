"""
P1-02: Pre-Shoot Schedule Generator & Union-Find Dry-Run Auditor.
Generates three anti-shortcut, zero-leakage doorway recording schedules:
  1. pilot_schedule_24clips.csv (24 pilot clips across C1/C2/C3 camera configs, dev actors only)
  2. official_schedule_150clips_8subjects.csv (150 clips = 30/class x 5 classes, exact 10x35s + 10x45s + 10x60s per class,
     P01..P06 Development + P07..P08 Locked Test, balanced DAY/NIGHT, randomized entry delays & hard negatives)
  3. official_schedule_120clips_6subjects.csv (120 clips = 24/class x 5 classes, exact 8x35s + 8x45s + 8x60s per class,
     P01..P05 Development + P06 Locked Test)
Runs Union-Find connected-component verification BEFORE filming starts so zero subject/session/source leakage can occur.
"""
import csv
import json
import random
import sys
from collections import Counter
from pathlib import Path
from typing import Dict, List

ROOT_DIR = Path(__file__).resolve().parent.parent
BACKEND_DIR = ROOT_DIR / "backend"
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.ai.behavior_taxonomy import FULL_5_LABELS
from training.validate_and_split import (
    assign_connected_component_splits,
    summarize_connected_components,
    verify_disjoint_splits,
)

SCHEDULE_COLUMNS = [
    "clip_order",
    "video_id",
    "source_video_id",
    "planned_partition",
    "subject_id",
    "session_id",
    "scene_id",
    "camera_config_id",
    "label",
    "clip_duration_sec",
    "actor_entry_delay_hint_sec",
    "lighting",
    "is_hard_negative",
    "scenario_prompt_vi",
]

SCENARIO_PROMPTS = {
    "NORMAL_PASSING": [
        "Đi bộ bình thường ngang qua hành lang trước cửa, không dừng lại.",
        "Vừa đi ngang qua vừa cầm điện thoại/balo, bước đều không ngoái vào ổ khóa.",
        "Đi ngang qua từ trái sang phải rồi ra khỏi khung hình tự nhiên.",
    ],
    "BRIEF_VISIT": [
        "Shipper mang hộp hàng đặt trước thềm cửa (cúi <= 2.0s) rồi rời đi ngay (Hard Negative).",
        "Ghé bấm chuông/gõ cửa đứng thẳng chờ 6-8 giây không có ai mở rồi rời đi.",
        "Cúi buộc dây giày nhanh (~2 giây) ở mép thềm rồi đứng dậy đi tiếp (Hard Negative).",
    ],
    "LOITERING": [
        "Đứng nán lại trong vùng trước cửa liên tục >= 22-30 giây nhìn quanh chờ đợi.",
        "Người quen đứng bấm điện thoại chờ mở cửa >= 24 giây (Hard Negative: expected_alert=WARNING).",
        "Đứng tựa gần cửa / bước chậm loanh quanh không rời khỏi vùng ROI suốt >= 25 giây.",
    ],
    "PACING": [
        "Bước vào vùng cửa 4 giây, đi ra ngoài khuất tầm, quay lại lần 2 và lần 3 dò xét.",
        "Đi qua đi lại đổi hướng >= 3 lần liên tiếp ngay sát trước cửa nhà.",
        "Ghé nhìn ổ khóa, bỏ đi 5 giây rồi quay lại kiểm tra vùng cửa thêm 2 lượt.",
    ],
    "PROLONGED_DOOR_INTERACTION": [
        "Ngồi xổm hoặc cúi gập sát vùng ổ khóa thao tác tay liên tục >= 6-10 giây.",
        "Đứng cúi sát khe cửa / tay nắm cửa vặn thử và sờ ổ khóa kéo dài >= 7 giây.",
        "Lục tìm chùm chìa khóa & loay hoay tra ổ khóa sát cửa >= 6 giây khi cửa đang khóa (Hard Negative).",
    ],
}


def build_pilot_24_schedule(seed: int = 42) -> List[Dict]:
    rng = random.Random(seed)
    configs = ["C1_160cm_10deg", "C2_180cm_20deg", "C3_200cm_30deg"]
    subjects = [("P01", "SP01_DEV"), ("P02", "SP02_DEV"), ("P03", "SP03_DEV"), ("P04", "SP04_DEV")]
    durations = [35, 45, 60]
    rows = []
    idx = 1
    for c_i, cam_cfg in enumerate(configs):
        for s_i in range(8):
            subj, sess = subjects[(c_i + s_i) % len(subjects)]
            lbl = FULL_5_LABELS[(c_i * 8 + s_i) % len(FULL_5_LABELS)]
            dur = durations[(c_i + s_i) % 3]
            light = "DAY" if (s_i % 2 == 0) else "NIGHT"
            prompts = SCENARIO_PROMPTS[lbl]
            prompt = prompts[s_i % len(prompts)]
            is_hn = "Hard Negative" in prompt
            vid = f"PILOT_{idx:03d}"
            rows.append({
                "clip_order": idx,
                "video_id": vid,
                "source_video_id": f"RAW_{vid}",
                "planned_partition": "pilot_dev_only",
                "subject_id": subj,
                "session_id": f"{sess}_{cam_cfg[:2]}",
                "scene_id": "DOOR_PILOT",
                "camera_config_id": cam_cfg,
                "label": lbl,
                "clip_duration_sec": dur,
                "actor_entry_delay_hint_sec": rng.choice([3, 5, 7, 9]),
                "lighting": light,
                "is_hard_negative": str(is_hn).lower(),
                "scenario_prompt_vi": prompt,
            })
            idx += 1
    return rows


def _build_balanced_official_schedule(
    total_per_class: int,
    dev_actors: List[str],
    test_actors: List[str],
    seed: int = 100,
) -> List[Dict]:
    """
    Guarantees exact 1:1:1 balance across (35s, 45s, 60s) within EVERY behavior class,
    50/50 DAY/NIGHT balance, and strict connected-component isolation between Dev actors and Locked Test actors.
    """
    assert total_per_class % 3 == 0, "total_per_class must be divisible by 3 for exact 35s/45s/60s balance"
    per_dur = total_per_class // 3
    rng = random.Random(seed)

    n_actors = len(dev_actors) + len(test_actors)
    test_quota_per_class = max(3, int(round(total_per_class * (len(test_actors) / n_actors))))
    # Keep test quota divisible by 3 if possible so test set also has exact 1:1:1 duration balance!
    test_quota_per_class = max(3, (test_quota_per_class // 3) * 3)
    dev_quota_per_class = total_per_class - test_quota_per_class

    raw_items = []
    for lbl in FULL_5_LABELS:
        # Build exact duration list: [35]*per_dur + [45]*per_dur + [60]*per_dur
        test_durs = [35] * (test_quota_per_class // 3) + [45] * (test_quota_per_class // 3) + [60] * (test_quota_per_class // 3)
        dev_durs = [35] * (dev_quota_per_class // 3) + [45] * (dev_quota_per_class // 3) + [60] * (dev_quota_per_class // 3)
        rng.shuffle(test_durs)
        rng.shuffle(dev_durs)

        prompts = SCENARIO_PROMPTS[lbl]

        for j, dur in enumerate(dev_durs):
            actor = dev_actors[j % len(dev_actors)]
            light = "DAY" if (j % 2 == 0) else "NIGHT"
            sess = f"S_DEV_{actor}_{light}"
            # Include 1 two-person clip strictly within the first pair of dev actors on its own shared session
            # ONLY when len(dev_actors) >= 6 (leaving 5 independent dev components for LOSO/Val!)
            subj_field = actor
            if len(dev_actors) >= 6 and j == 0 and lbl in ("NORMAL_PASSING", "BRIEF_VISIT"):
                subj_field = f"{dev_actors[0]};{dev_actors[1]}"
                sess = f"S_DEV_PAIR_{dev_actors[0]}_{dev_actors[1]}"

            prompt = prompts[j % len(prompts)]
            raw_items.append({
                "planned_partition": "development",
                "subject_id": subj_field,
                "session_id": sess,
                "scene_id": "DOOR_DEV",
                "label": lbl,
                "clip_duration_sec": dur,
                "lighting": light,
                "is_hard_negative": str("Hard Negative" in prompt).lower(),
                "scenario_prompt_vi": prompt,
            })

        for j, dur in enumerate(test_durs):
            actor = test_actors[j % len(test_actors)]
            light = "DAY" if (j % 2 == 0) else "NIGHT"
            sess = f"S_TEST_{actor}_{light}"
            prompt = prompts[(j + 1) % len(prompts)]
            raw_items.append({
                "planned_partition": "locked_test",
                "subject_id": actor,
                "session_id": sess,
                "scene_id": "DOOR_LOCKED_TEST",
                "label": lbl,
                "clip_duration_sec": dur,
                "lighting": light,
                "is_hard_negative": str("Hard Negative" in prompt).lower(),
                "scenario_prompt_vi": prompt,
            })

    # Shuffle recording order within each session so actors do NOT perform all 5 classes in a fixed predictable sequence
    rng.shuffle(raw_items)
    raw_items.sort(key=lambda x: (x["planned_partition"], x["session_id"]))

    rows = []
    for idx, item in enumerate(raw_items, start=1):
        vid = f"V{idx:03d}"
        max_delay = 8 if item["label"] == "LOITERING" and item["clip_duration_sec"] == 35 else 12
        rows.append({
            "clip_order": idx,
            "video_id": vid,
            "source_video_id": f"RAW_{vid}",
            "planned_partition": item["planned_partition"],
            "subject_id": item["subject_id"],
            "session_id": item["session_id"],
            "scene_id": item["scene_id"],
            "camera_config_id": "LOCKED_AFTER_PILOT",
            "label": item["label"],
            "clip_duration_sec": item["clip_duration_sec"],
            "actor_entry_delay_hint_sec": rng.randint(3, max_delay),
            "lighting": item["lighting"],
            "is_hard_negative": item["is_hard_negative"],
            "scenario_prompt_vi": item["scenario_prompt_vi"],
        })
    return rows


def _write_csv(path: Path, rows: List[Dict]):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=SCHEDULE_COLUMNS)
        w.writeheader()
        w.writerows(rows)


def audit_schedule_dryrun(name: str, rows: List[Dict]) -> Dict:
    summary = summarize_connected_components(rows)
    split_map = assign_connected_component_splits(rows, locked_test_scene="DOOR_LOCKED_TEST", seed=42)
    verify_disjoint_splits(rows, split_map)

    split_counts = Counter(split_map.values())
    class_by_split = {sp: Counter() for sp in ("train", "val", "test")}
    dur_by_class = {lbl: Counter() for lbl in FULL_5_LABELS}
    total_duration_sec = 0

    for r in rows:
        sp = split_map[r["video_id"]]
        lbl = r["label"]
        dur = int(r["clip_duration_sec"])
        class_by_split[sp][lbl] += 1
        dur_by_class[lbl][dur] += 1
        total_duration_sec += dur

    # Assert zero duration-label shortcut correlation: every class has identical (35, 45, 60) counts!
    first_dist = dict(dur_by_class[FULL_5_LABELS[0]])
    for lbl in FULL_5_LABELS:
        if dict(dur_by_class[lbl]) != first_dist:
            raise AssertionError(f"Duration distribution mismatch for {lbl}: {dur_by_class[lbl]} != {first_dist}")

    # Assert every split contains all 5 classes
    for sp in ("train", "val", "test"):
        missing_cls = set(FULL_5_LABELS) - set(class_by_split[sp].keys())
        if missing_cls:
            raise AssertionError(f"Schedule '{name}' split '{sp}' is missing classes: {missing_cls}")

    return {
        "schedule_name": name,
        "total_clips": len(rows),
        "total_duration_sec": total_duration_sec,
        "total_duration_min": round(total_duration_sec / 60.0, 2),
        "num_connected_components": summary["num_components"],
        "split_clip_counts": dict(split_counts),
        "duration_balance_per_class": {k: dict(v) for k, v in dur_by_class.items()},
        "class_distribution_by_split": {k: dict(v) for k, v in class_by_split.items()},
        "zero_leakage_verified": True,
        "zero_clip_length_shortcut_verified": True,
    }


def main():
    sched_dir = ROOT_DIR / "datasets" / "door_behavior" / "schedules"
    pilot_rows = build_pilot_24_schedule()
    official_150 = _build_balanced_official_schedule(
        total_per_class=30,
        dev_actors=["P01", "P02", "P03", "P04", "P05", "P06"],
        test_actors=["P07", "P08"],
        seed=150,
    )
    official_120 = _build_balanced_official_schedule(
        total_per_class=24,
        dev_actors=["P01", "P02", "P03", "P04", "P05"],
        test_actors=["P06"],
        seed=120,
    )

    _write_csv(sched_dir / "pilot_schedule_24clips.csv", pilot_rows)
    _write_csv(sched_dir / "official_schedule_150clips_8subjects.csv", official_150)
    _write_csv(sched_dir / "official_schedule_120clips_6subjects.csv", official_120)

    pilot_comp = summarize_connected_components(pilot_rows)
    audit_150 = audit_schedule_dryrun("official_150clips_8subjects", official_150)
    audit_120 = audit_schedule_dryrun("official_120clips_6subjects", official_120)

    report = {
        "pilot_24clips_summary": {
            "total_clips": len(pilot_rows),
            "num_connected_components": pilot_comp["num_components"],
            "note": "Development-only pilot clips across C1/C2/C3 camera configs; never mixed into final test.",
        },
        "official_150clips_dryrun": audit_150,
        "official_120clips_dryrun": audit_120,
    }
    out_json = sched_dir / "dryrun_split_audit.json"
    out_json.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(report, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
