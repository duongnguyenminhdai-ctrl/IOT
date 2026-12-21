"""
Task A8 & P0-07: Kiểm định annotations & Chia tập dữ liệu bằng Đồ thị Thành phần Liên thông (Connected Components).
Đảm bảo không bao giờ rò rỉ cùng một người (subject_id, kể cả video nhiều người), cùng một phiên quay
(session_id) hoặc cùng một video nguồn gốc (source_video_id) giữa các tập Train / Val / Locked Test.
Từ chối chia tập với thông báo lỗi rõ ràng nếu đồ thị gộp thành quá ít thành phần liên thông (A-F08).
"""
import csv
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path
from typing import Dict, List, Optional, Set

_EMPTY_SUBJECT_MARKERS = {"NONE", "EMPTY_SCENE"}


class _UnionFind:
    def __init__(self):
        self.parent = {}

    def find(self, x):
        self.parent.setdefault(x, x)
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def union(self, a, b):
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.parent[rb] = ra


def _parse_and_build_components(rows: List[Dict]):
    if not rows:
        raise ValueError("Annotation rows list is empty")

    uf = _UnionFind()
    video_meta: Dict[str, Dict] = {}

    for idx, r in enumerate(rows):
        vid = (r.get("video_id") or "").strip()
        if not vid:
            raise ValueError(f"Row {idx} has empty video_id")

        sess = (r.get("session_id") or "").strip()
        if not sess:
            raise ValueError(f"Video '{vid}' has empty session_id; blank session IDs are forbidden")

        raw_subj = (r.get("subject_id") or "").strip()
        if not raw_subj:
            raise ValueError(
                f"Video '{vid}' has empty subject_id; use explicit 'NONE' only for person-free background clips"
            )

        tokens = [s.strip() for s in raw_subj.split(";") if s.strip()]
        if not tokens:
            raise ValueError(f"Video '{vid}' has invalid whitespace-only subject_id")

        real_subjs = [s for s in tokens if s.upper() not in _EMPTY_SUBJECT_MARKERS]
        src_vid = (r.get("source_video_id") or "").strip()
        scene = (r.get("scene_id") or "DEFAULT").strip() or "DEFAULT"
        label = (r.get("label") or "UNLABELED").strip()

        v_node = f"VID:{vid}"
        uf.find(v_node)
        uf.union(v_node, f"SESS:{sess}")
        if src_vid:
            uf.union(v_node, f"SRC:{src_vid}")
        for s in real_subjs:
            uf.union(v_node, f"SUBJ:{s}")

        meta = video_meta.setdefault(
            vid,
            {"subjects": set(), "sessions": set(), "sources": set(), "scenes": set(), "labels": Counter()},
        )
        meta["subjects"].update(real_subjs)
        meta["sessions"].add(sess)
        if src_vid:
            meta["sources"].add(src_vid)
        meta["scenes"].add(scene)
        meta["labels"][label] += 1

    components: Dict[str, List[str]] = defaultdict(list)
    for vid in sorted(video_meta.keys()):
        root = uf.find(f"VID:{vid}")
        components[root].append(vid)

    ordered_components = [vids for _root, vids in sorted(components.items(), key=lambda kv: kv[1][0])]
    return ordered_components, video_meta


def summarize_connected_components(rows: List[Dict]) -> Dict:
    """Dry-run schedule auditor (P1-02): prints/returns component count, videos, subjects, sessions, and labels."""
    ordered_components, video_meta = _parse_and_build_components(rows)
    details = []
    for c_idx, vids in enumerate(ordered_components):
        subjs = sorted(set().union(*(video_meta[v]["subjects"] for v in vids)))
        sess = sorted(set().union(*(video_meta[v]["sessions"] for v in vids)))
        srcs = sorted(set().union(*(video_meta[v]["sources"] for v in vids)))
        lbls = Counter()
        for v in vids:
            lbls.update(video_meta[v]["labels"])
        details.append({
            "component_index": c_idx,
            "video_count": len(vids),
            "videos": vids,
            "subjects": subjs,
            "sessions": sess,
            "sources": srcs,
            "labels": dict(lbls),
        })
    return {
        "num_components": len(ordered_components),
        "total_unique_videos": len(video_meta),
        "can_split_train_val_test": len(ordered_components) >= 3,
        "components": details,
    }


def assign_connected_component_splits(
    rows: List[Dict],
    locked_test_scene: Optional[str] = None,
    val_fraction: float = 0.20,
    test_fraction: float = 0.20,
    seed: int = 42,
    require_three_splits: bool = True,
) -> Dict[str, str]:
    """
    Groups video_ids into indivisible Connected Components whenever two videos share
    ANY subject_id (supporting multi-subject 'P01;P02'), ANY session_id, OR ANY source_video_id.
    Raises ValueError (never silently random-splits!) when components cannot form disjoint train/val/test (A-F08).
    """
    ordered_components, video_meta = _parse_and_build_components(rows)

    if require_three_splits and len(ordered_components) < 3:
        raise ValueError(
            f"Indivisible connected component graph: {len(video_meta)} video(s) collapsed into only "
            f"{len(ordered_components)} component(s); need >= 3 independent components for train/val/test."
        )

    split_map: Dict[str, str] = {}
    dev_components: List[List[str]] = []

    for vids in ordered_components:
        comp_scenes = set().union(*(video_meta[v]["scenes"] for v in vids))
        if locked_test_scene and locked_test_scene in comp_scenes:
            for v in vids:
                split_map[v] = "test"
        else:
            dev_components.append(vids)

    import random
    rng = random.Random(seed)
    rng.shuffle(dev_components)

    has_test = any(sp == "test" for sp in split_map.values())
    if (not has_test) and len(dev_components) >= 3 and test_fraction > 0:
        n_test = max(1, int(round(len(dev_components) * test_fraction)))
        n_test = min(n_test, len(dev_components) - 2)
        for comp in dev_components[:n_test]:
            for v in comp:
                split_map[v] = "test"
        dev_components = dev_components[n_test:]

    if len(dev_components) >= 2:
        n_val = max(1, int(round(len(dev_components) * val_fraction)))
        n_val = min(n_val, len(dev_components) - 1)
    else:
        n_val = 0

    for idx, comp in enumerate(dev_components):
        sp = "val" if idx < n_val else "train"
        for v in comp:
            split_map[v] = sp

    if require_three_splits:
        present_splits = set(split_map.values())
        missing_splits = {"train", "val", "test"} - present_splits
        if missing_splits:
            raise ValueError(
                f"Connected-component split failed to populate {sorted(missing_splits)} "
                f"(components={len(ordered_components)}, locked_test_scene={locked_test_scene})."
            )

    verify_disjoint_splits(rows, split_map)
    return split_map


def verify_disjoint_splits(rows: List[Dict], split_map: Dict[str, str]):
    vids: Dict[str, Set[str]] = {"train": set(), "val": set(), "test": set()}
    subjs: Dict[str, Set[str]] = {"train": set(), "val": set(), "test": set()}
    sess: Dict[str, Set[str]] = {"train": set(), "val": set(), "test": set()}
    srcs: Dict[str, Set[str]] = {"train": set(), "val": set(), "test": set()}

    for r in rows:
        vid = r["video_id"].strip()
        sp = split_map[vid]
        vids[sp].add(vid)
        sess[sp].add(r["session_id"].strip())
        src_vid = (r.get("source_video_id") or "").strip()
        if src_vid:
            srcs[sp].add(src_vid)
        for s in r["subject_id"].split(";"):
            tok = s.strip()
            if tok and tok.upper() not in _EMPTY_SUBJECT_MARKERS:
                subjs[sp].add(tok)

    for a, b in (("train", "val"), ("train", "test"), ("val", "test")):
        assert vids[a].isdisjoint(vids[b]), f"Video leakage between {a} and {b}!"
        assert subjs[a].isdisjoint(subjs[b]), f"Subject leakage between {a} and {b}: {subjs[a] & subjs[b]}"
        assert sess[a].isdisjoint(sess[b]), f"Session leakage between {a} and {b}: {sess[a] & sess[b]}"
        assert srcs[a].isdisjoint(srcs[b]), f"Source video leakage between {a} and {b}: {srcs[a] & srcs[b]}"


def save_split_manifest(annotations_csv: Path, output_json: Path, locked_test_scene: Optional[str] = None) -> Dict:
    with annotations_csv.open("r", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    summary = summarize_connected_components(rows)
    split_map = assign_connected_component_splits(rows, locked_test_scene=locked_test_scene)
    payload = {
        "seed": 42,
        "locked_test_scene": locked_test_scene,
        "total_annotation_rows": len(rows),
        "unique_videos": len(split_map),
        "num_connected_components": summary["num_components"],
        "video_splits": split_map,
    }
    raw_txt = json.dumps(payload, indent=2, sort_keys=True)
    payload["manifest_sha256"] = hashlib.sha256(raw_txt.encode("utf-8")).hexdigest()
    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return payload
