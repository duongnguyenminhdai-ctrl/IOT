from typing import Dict, List, Optional, Tuple

import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F
from sklearn.ensemble import RandomForestClassifier


class TemporalChannelLayerNorm(nn.Module):
    """
    Per-timestep Channel LayerNorm on (B, C, T) tensors:
    Computes statistics strictly across C channels at each individual timestep t,
    guaranteeing zero future-to-past leakage along the temporal dimension T.
    """

    def __init__(self, channels: int):
        super().__init__()
        self.norm = nn.LayerNorm(channels)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        # (B, C, T) -> (B, T, C) -> LayerNorm(C) -> (B, C, T)
        return self.norm(x.transpose(1, 2)).transpose(1, 2)


class CausalTCNBlock(nn.Module):
    """
    Single-convolution Causal Dilated Residual Block:
      Left-only padding (2 * dilation) -> Conv1d(k=3, d=dilation)
      -> TemporalChannelLayerNorm -> GELU -> Dropout -> Residual -> Validity Masking.
    """

    def __init__(self, in_ch: int, out_ch: int, dilation: int, dropout: float = 0.2):
        super().__init__()
        self.pad_left = 2 * int(dilation)
        self.conv = nn.Conv1d(
            in_ch,
            out_ch,
            kernel_size=3,
            stride=1,
            dilation=int(dilation),
            padding=0,
        )
        self.norm = TemporalChannelLayerNorm(out_ch)
        self.act = nn.GELU()
        self.drop = nn.Dropout(dropout)
        self.res = nn.Identity() if in_ch == out_ch else nn.Conv1d(in_ch, out_ch, kernel_size=1)

    def forward(self, x: torch.Tensor, step_mask: Optional[torch.Tensor] = None) -> torch.Tensor:
        if step_mask is not None:
            x = x * step_mask
        x_padded = F.pad(x, (self.pad_left, 0))
        h = self.conv(x_padded)
        h = self.norm(h)
        h = self.act(h)
        h = self.drop(h)
        out = h + self.res(x)
        if step_mask is not None:
            out = out * step_mask
        return out


class CausalDilatedTCN(nn.Module):
    """
    Supervised Short-Horizon Temporal Convolutional Network (Model B1):
    - 4Hz (20 steps = 5.0s): 4 blocks with dilations (1, 2, 4, 8) -> Receptive Field R = 31 >= 20
    - 8Hz (40 steps = 5.0s): 5 blocks with dilations (1, 2, 4, 8, 16) -> Receptive Field R = 63 >= 40
    Supports B1-Core (19 channels, 4 short-horizon classes) and B1-Full (22 channels, 5 classes).
    """

    def __init__(
        self,
        in_channels: int = 19,
        num_classes: int = 4,
        sampling_hz: int = 4,
        dropout: float = 0.2,
    ):
        super().__init__()
        self.in_channels = int(in_channels)
        self.num_classes = int(num_classes)
        self.sampling_hz = int(sampling_hz)

        if self.sampling_hz <= 4:
            self.dilations: Tuple[int, ...] = (1, 2, 4, 8)
            channels = [32, 64, 64, 64]
        else:
            self.dilations = (1, 2, 4, 8, 16)
            channels = [32, 64, 64, 64, 64]

        self.receptive_field: int = 1 + 2 * sum(self.dilations)

        blocks = []
        c_prev = self.in_channels
        for c_next, dil in zip(channels, self.dilations):
            blocks.append(CausalTCNBlock(c_prev, c_next, dilation=dil, dropout=dropout))
            c_prev = c_next
        self.blocks = nn.ModuleList(blocks)
        self.head = nn.Linear(c_prev, self.num_classes)

    def forward_with_intermediates(
        self,
        x: torch.Tensor,
        step_mask: Optional[torch.Tensor] = None,
    ) -> Tuple[torch.Tensor, List[torch.Tensor]]:
        if step_mask is None:
            step_mask = torch.ones((x.shape[0], 1, x.shape[2]), dtype=x.dtype, device=x.device)
        elif step_mask.ndim == 2:
            step_mask = step_mask.unsqueeze(1)

        h = x * step_mask
        intermediates: List[torch.Tensor] = []
        for blk in self.blocks:
            h = blk(h, step_mask)
            intermediates.append(h)

        denom = step_mask.sum(dim=-1) + 1e-6  # (B, 1)
        pooled = (h * step_mask).sum(dim=-1) / denom  # (B, C)
        logits = self.head(pooled)
        return logits, intermediates

    def forward(self, x: torch.Tensor, step_mask: Optional[torch.Tensor] = None) -> torch.Tensor:
        logits, _ = self.forward_with_intermediates(x, step_mask)
        return logits

    def count_parameters(self) -> int:
        return sum(p.numel() for p in self.parameters() if p.requires_grad)


class WindowRandomForest:
    """Classical ML baseline (M2) over masked summary statistics of the same 5-second window."""

    def __init__(self, n_estimators: int = 200, seed: int = 42):
        self.clf = RandomForestClassifier(
            n_estimators=n_estimators,
            class_weight="balanced",
            random_state=seed,
            n_jobs=-1,
        )

    @staticmethod
    def summarize_windows(windows_n_c_t: np.ndarray, step_masks_n_t: np.ndarray) -> np.ndarray:
        """Computes [mean, std, min, max, last_minus_first] per channel over valid steps only."""
        n, c, _t = windows_n_c_t.shape
        out = np.zeros((n, c * 5), dtype=np.float32)
        for i in range(n):
            valid_idx = np.where(step_masks_n_t[i] > 0.5)[0]
            if len(valid_idx) == 0:
                continue
            sub = windows_n_c_t[i, :, valid_idx]  # (len_valid, C) due to numpy advanced indexing!
            if sub.shape[0] == c and sub.shape[1] == len(valid_idx):
                sub_c_v = sub
            else:
                sub_c_v = sub.T
            m_mean = sub_c_v.mean(axis=1)
            m_std = sub_c_v.std(axis=1)
            m_min = sub_c_v.min(axis=1)
            m_max = sub_c_v.max(axis=1)
            m_delta = sub_c_v[:, -1] - sub_c_v[:, 0]
            out[i] = np.concatenate([m_mean, m_std, m_min, m_max, m_delta], axis=0)
        return out

    def fit(self, windows_n_c_t: np.ndarray, step_masks_n_t: np.ndarray, y: np.ndarray):
        feats = self.summarize_windows(windows_n_c_t, step_masks_n_t)
        self.clf.fit(feats, y)
        return self

    def predict_proba(self, windows_n_c_t: np.ndarray, step_masks_n_t: np.ndarray) -> np.ndarray:
        feats = self.summarize_windows(windows_n_c_t, step_masks_n_t)
        return self.clf.predict_proba(feats)


class MaskedTemporalAE(nn.Module):
    """
    Independent Bottleneck Temporal Autoencoder (Model B2 - OPTIONAL Phase 7):
    - Disjoint parameters from B1 (no shared encoder)
    - Bottleneck compression with no skip connections
    - Masked MSE reconstruction error + quantile normalization (Q95, Q99.5)
    - Returns INSUFFICIENT_DATA when valid mask coverage < 40%
    """

    def __init__(self, in_channels: int = 15, latent_channels: int = 8, min_valid_ratio: float = 0.40):
        super().__init__()
        self.in_channels = int(in_channels)
        self.latent_channels = int(latent_channels)
        self.min_valid_ratio = float(min_valid_ratio)
        self.q95: float = 0.25
        self.q995: float = 1.00

        self.encoder = nn.Sequential(
            nn.Conv1d(self.in_channels, 24, kernel_size=3, stride=2, padding=1),
            nn.GELU(),
            nn.Conv1d(24, self.latent_channels, kernel_size=3, stride=2, padding=1),
            nn.GELU(),
        )
        self.decoder = nn.Sequential(
            nn.ConvTranspose1d(self.latent_channels, 24, kernel_size=4, stride=2, padding=1),
            nn.GELU(),
            nn.ConvTranspose1d(24, self.in_channels, kernel_size=4, stride=2, padding=1),
        )

    def set_calibration_quantiles(self, q95: float, q995: float):
        self.q95 = float(q95)
        self.q995 = float(max(q995, q95 + 1e-4))

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        z = self.encoder(x)
        x_hat = self.decoder(z)
        if x_hat.shape[-1] != x.shape[-1]:
            x_hat = F.interpolate(x_hat, size=x.shape[-1], mode="linear", align_corners=False)
        return x_hat

    def masked_mse_per_sample(
        self,
        x: torch.Tensor,
        x_hat: torch.Tensor,
        mask: torch.Tensor,
        channel_weights: Optional[torch.Tensor] = None,
    ) -> torch.Tensor:
        if channel_weights is None:
            w = torch.ones((1, self.in_channels, 1), dtype=x.dtype, device=x.device)
        else:
            w = channel_weights.view(1, self.in_channels, 1)
        mw = mask * w
        sq_err = ((x - x_hat) ** 2) * mw
        num = sq_err.sum(dim=(1, 2))
        den = mw.sum(dim=(1, 2)) + 1e-6
        return num / den

    def score_anomaly(
        self,
        x: torch.Tensor,
        mask: torch.Tensor,
        channel_weights: Optional[torch.Tensor] = None,
    ) -> Dict:
        valid_ratio = float(mask.float().mean().item())
        if valid_ratio < self.min_valid_ratio:
            return {"status": "INSUFFICIENT_DATA", "e_rec": 0.0, "a_ae": 0.0, "valid_ratio": round(valid_ratio, 4)}

        self.eval()
        with torch.no_grad():
            x_masked = x * mask
            x_hat = self.forward(x_masked)
            e_rec = float(self.masked_mse_per_sample(x, x_hat, mask, channel_weights)[0].item())

        denom = max(self.q995 - self.q95, 1e-4)
        a_ae = float(np.clip((e_rec - self.q95) / denom, 0.0, 1.0))
        return {"status": "OK", "e_rec": round(e_rec, 6), "a_ae": round(a_ae, 4), "valid_ratio": round(valid_ratio, 4)}
