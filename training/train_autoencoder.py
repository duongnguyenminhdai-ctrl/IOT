"""
Task A8 (Phase 7 OPTIONAL): Huấn luyện độc lập MaskedTemporalAE (Model B2) chỉ trên chuỗi hành vi bình thường.
Tuyệt đối không dùng chung Encoder với Model B1.
"""
import sys
from pathlib import Path
from typing import Dict

import numpy as np
import torch

ROOT_DIR = Path(__file__).resolve().parent.parent
BACKEND_DIR = ROOT_DIR / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.ai.behavior_models import MaskedTemporalAE


def train_normalcy_autoencoder(
    normal_windows_n_15_t: np.ndarray,
    normal_masks_n_15_t: np.ndarray,
    val_normal_windows_n_15_t: np.ndarray,
    val_normal_masks_n_15_t: np.ndarray,
    epochs: int = 25,
    device: str = "cpu",
) -> Dict:
    torch.manual_seed(42)
    ae = MaskedTemporalAE(in_channels=normal_windows_n_15_t.shape[1], latent_channels=8).to(device)
    opt = torch.optim.AdamW(ae.parameters(), lr=1e-3, weight_decay=1e-4)

    x_tr = torch.from_numpy(normal_windows_n_15_t.astype(np.float32)).to(device)
    m_tr = torch.from_numpy(normal_masks_n_15_t.astype(np.float32)).to(device)

    for _ in range(epochs):
        ae.train()
        opt.zero_grad()
        x_hat = ae(x_tr * m_tr)
        loss = ae.masked_mse_per_sample(x_tr, x_hat, m_tr).mean()
        loss.backward()
        opt.step()

    ae.eval()
    with torch.no_grad():
        xv = torch.from_numpy(val_normal_windows_n_15_t.astype(np.float32)).to(device)
        mv = torch.from_numpy(val_normal_masks_n_15_t.astype(np.float32)).to(device)
        val_errs = ae.masked_mse_per_sample(xv, ae(xv * mv), mv).cpu().numpy()

    q95 = float(np.percentile(val_errs, 95.0))
    q995 = float(np.percentile(val_errs, 99.5))
    ae.set_calibration_quantiles(q95=q95, q995=q995)
    return {"model": ae, "q95": round(q95, 6), "q995": round(q995, 6)}
