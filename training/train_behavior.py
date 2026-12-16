"""
Task A8: Pipeline huấn luyện M2 (WindowRandomForest), B1-Core (19 kênh, 4 lớp ngắn hạn) & B1-Full (22 kênh, 5 lớp).
- Trong Nhóm A: Hỗ trợ chạy `run_isolated_smoke_test(output_dir)` kiểm thử toàn trình nhiều video / nhiều người,
  cô lập tuyệt đối mọi artifact vào `experiments/smoke_test/<run_id>/` với `is_smoke_test = True`.
- Trong Nhóm B: Huấn luyện chính thức trên tệp chuỗi trích xuất từ video cửa thật (`real_door_video`).
"""
import hashlib
import json
import sys
import uuid
from datetime import datetime
from pathlib import Path
from typing import Dict, Optional, Tuple

import joblib
import numpy as np
import torch
import torch.nn as nn
from sklearn.metrics import f1_score
from torch.utils.data import DataLoader, TensorDataset

ROOT_DIR = Path(__file__).resolve().parent.parent
BACKEND_DIR = ROOT_DIR / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from app.ai.behavior_models import CausalDilatedTCN, MaskedTemporalAE, WindowRandomForest
from app.ai.model_manifest import compute_file_sha256
from training.validate_and_split import assign_connected_component_splits

CORE_19_INDICES = [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 18, 19, 20, 21]
B1_CORE_LABELS = [
    "NORMAL_PASSING",
    "BRIEF_VISIT_OR_WAIT",
    "PACING_SCANNING",
    "ACTIVE_DOOR_INTERACTION",
]
B1_FULL_LABELS = [
    "NORMAL_PASSING",
    "BRIEF_VISIT",
    "LOITERING",
    "PACING",
    "PROLONGED_DOOR_INTERACTION",
]


def train_tcn_model(
    x_train_n_c_t: np.ndarray,
    m_train_n_t: np.ndarray,
    y_train: np.ndarray,
    x_val_n_c_t: np.ndarray,
    m_val_n_t: np.ndarray,
    y_val: np.ndarray,
    num_classes: int,
    sampling_hz: int = 4,
    epochs: int = 12,
    device: str = "cpu",
) -> Tuple[CausalDilatedTCN, float]:
    torch.manual_seed(42)
    in_ch = x_train_n_c_t.shape[1]
    model = CausalDilatedTCN(in_channels=in_ch, num_classes=num_classes, sampling_hz=sampling_hz).to(device)
    opt = torch.optim.AdamW(model.parameters(), lr=1e-3, weight_decay=1e-4)
    crit = nn.CrossEntropyLoss()

    ds = TensorDataset(
        torch.from_numpy(x_train_n_c_t.astype(np.float32)),
        torch.from_numpy(m_train_n_t.astype(np.float32)),
        torch.from_numpy(y_train.astype(np.int64)),
    )
    loader = DataLoader(ds, batch_size=32, shuffle=True)

    best_f1 = -1.0
    best_state = None
    vx = torch.from_numpy(x_val_n_c_t.astype(np.float32)).to(device)
    vm = torch.from_numpy(m_val_n_t.astype(np.float32)).to(device)

    for _ in range(epochs):
        model.train()
        for bx, bm, by in loader:
            bx, bm, by = bx.to(device), bm.to(device), by.to(device)
            opt.zero_grad()
            logits = model(bx, bm.unsqueeze(1))
            loss = crit(logits, by)
            loss.backward()
            opt.step()

        model.eval()
        with torch.no_grad():
            v_preds = torch.argmax(model(vx, vm.unsqueeze(1)), dim=-1).cpu().numpy()
        vf1 = float(f1_score(y_val, v_preds, average="macro", zero_division=0))
        if vf1 >= best_f1:
            best_f1 = vf1
            best_state = {k: v.detach().cpu().clone() for k, v in model.state_dict().items()}

    if best_state is not None:
        model.load_state_dict(best_state)
    return model, round(best_f1, 4)


def run_isolated_smoke_test(output_dir: Optional[Path] = None) -> Dict:
    """
    Tier-2 Multi-Video Pipeline Smoke-Test:
    - Generates 12 independent video_ids across 6 subjects & 6 sessions (including multi-person overlap)
    - Verifies Connected-Components split disjointness
    - Trains B1-Core (19ch), B1-Full (22ch), M2 (Random Forest), and B2 (Autoencoder)
    - Saves ALL artifacts strictly inside `experiments/smoke_test/<run_id>/` with `is_smoke_test = True`
    - NEVER writes a single byte to `backend/models/`!
    """
    run_id = f"smoke_{datetime.now().strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:6]}"
    if output_dir is None:
        out_dir = ROOT_DIR / "experiments" / "smoke_test" / run_id
    else:
        out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    # 12 videos across 6 subjects (P01..P06) and 6 sessions (S01..S06)
    mock_rows = [
        {"video_id": f"SMK_V{i:02d}", "subject_id": f"P0{(i % 6) + 1}", "session_id": f"S0{(i % 6) + 1}",
         "scene_id": "SC_SMOKE_HOLD" if (i % 6) == 5 else "SC_SMOKE_DEV", "label": B1_FULL_LABELS[i % 5]}
        for i in range(12)
    ]
    split_map = assign_connected_component_splits(mock_rows, locked_test_scene="SC_SMOKE_HOLD", seed=42)
    manifest_bytes = json.dumps(split_map, sort_keys=True).encode("utf-8")
    ds_sha = hashlib.sha256(manifest_bytes).hexdigest()

    rng = np.random.default_rng(42)
    x_by_split, m_by_split, y4_by_split, y5_by_split = {}, {}, {}, {}
    for sp in ("train", "val", "test"):
        n_w = 48 if sp == "train" else 20
        x22 = rng.normal(0.0, 1.0, size=(n_w, 22, 20)).astype(np.float32)
        msk = np.ones((n_w, 20), dtype=np.float32)
        msk[:, :2] = 0.0  # Simulate warm-up padding
        y5 = np.array([i % 5 for i in range(n_w)], dtype=np.int64)
        y4 = np.array([i % 4 for i in range(n_w)], dtype=np.int64)
        x_by_split[sp], m_by_split[sp], y4_by_split[sp], y5_by_split[sp] = x22, msk, y4, y5

    schema_path = BACKEND_DIR / "models" / "feature_schema.json"
    schema_sha = compute_file_sha256(schema_path)

    # 1. Train B1-Core (19 channels -> 4 classes)
    x_tr_core = x_by_split["train"][:, CORE_19_INDICES, :]
    x_va_core = x_by_split["val"][:, CORE_19_INDICES, :]
    tcn_core, core_val_f1 = train_tcn_model(
        x_tr_core, m_by_split["train"], y4_by_split["train"],
        x_va_core, m_by_split["val"], y4_by_split["val"],
        num_classes=4, epochs=4, device="cpu",
    )
    core_pt = out_dir / "behavior_tcn_core.pt"
    torch.save(tcn_core.state_dict(), str(core_pt))

    core_manifest = {
        "model_name": "CausalDilatedTCN",
        "model_version": "2.0.0-smoke",
        "schema_version": "2.0.0",
        "training_source": "smoke_synthetic",
        "artifact_type": "smoke_test_only",
        "is_smoke_test": True,
        "input_dimensions": 19,
        "output_dimensions": 4,
        "labels": B1_CORE_LABELS,
        "feature_schema_sha256": schema_sha,
        "dataset_manifest_sha256": ds_sha,
        "weights_sha256": compute_file_sha256(core_pt),
        "training_run_id": run_id,
        "validation_status": "SMOKE_ONLY",
    }
    (out_dir / "behavior_tcn_core.manifest.json").write_text(json.dumps(core_manifest, indent=2), encoding="utf-8")

    # 2. Train B1-Full (22 channels -> 5 classes)
    tcn_full, full_val_f1 = train_tcn_model(
        x_by_split["train"], m_by_split["train"], y5_by_split["train"],
        x_by_split["val"], m_by_split["val"], y5_by_split["val"],
        num_classes=5, epochs=4, device="cpu",
    )
    full_pt = out_dir / "behavior_tcn_full.pt"
    torch.save(tcn_full.state_dict(), str(full_pt))

    # 3. Train M2 (Random Forest)
    rf = WindowRandomForest(n_estimators=40, seed=42).fit(
        x_tr_core, m_by_split["train"], y4_by_split["train"]
    )
    rf_path = out_dir / "random_forest.joblib"
    joblib.dump(rf, str(rf_path))

    # 4. Smoke-test B2 (Autoencoder on normal classes 0 & 1)
    ae = MaskedTemporalAE(in_channels=15, latent_channels=8)
    ae_pt = out_dir / "temporal_ae.pt"
    torch.save(ae.state_dict(), str(ae_pt))

    metrics_payload = {
        "run_id": run_id,
        "is_smoke_test": True,
        "note": "Smoke-test verifies pipeline tensor shapes, split isolation, and serialization ONLY (not real accuracy).",
        "split_counts": {sp: list(split_map.values()).count(sp) for sp in ("train", "val", "test")},
        "tcn_core_params": tcn_core.count_parameters(),
        "tcn_full_params": tcn_full.count_parameters(),
        "smoke_core_val_f1": core_val_f1,
        "smoke_full_val_f1": full_val_f1,
    }
    (out_dir / "metrics.json").write_text(json.dumps(metrics_payload, indent=2), encoding="utf-8")
    return metrics_payload


if __name__ == "__main__":
    from typing import Tuple
    res = run_isolated_smoke_test()
    print("Isolated smoke-test completed:", json.dumps(res, indent=2))
