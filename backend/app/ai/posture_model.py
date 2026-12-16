import json
import logging
from pathlib import Path
from typing import List, Optional, Tuple, Union

import numpy as np
import torch
import torch.nn as nn

from app.ai.model_manifest import ModelArtifactGuard

logger = logging.getLogger("posture_model")

LABELS_7CLASS: List[str] = [
    "STANDING",
    "WALKING",
    "BENDING",
    "SQUATTING",
    "SITTING",
    "LYING",
    "OTHER",
]

POLAR_9CLASS: List[str] = [
    "bending",
    "jumping",
    "lying",
    "running",
    "sitting",
    "squatting",
    "standing",
    "stretching",
    "walking",
]


def project_polar9_probs_to_7(probs9: np.ndarray, validate_simplex: bool = False) -> np.ndarray:
    """
    Projects 9-class POLAR posterior probabilities onto the canonical 7-class interface
    BEFORE argmax so A7 and A9 are compared and consumed in identical label space:
      0:STANDING <- 6:standing
      1:WALKING  <- 8:walking
      2:BENDING  <- 0:bending
      3:SQUATTING<- 5:squatting
      4:SITTING  <- 4:sitting
      5:LYING    <- 2:lying
      6:OTHER    <- 3:running + 1:jumping + 7:stretching
    """
    arr = np.asarray(probs9, dtype=np.float32)
    if arr.shape[-1] != 9:
        raise ValueError(f"Expected trailing dimension 9, got {arr.shape}")
    if not np.all(np.isfinite(arr)):
        raise ValueError("Non-finite (NaN/Inf) values in 9-class probabilities")
    if validate_simplex:
        if np.any(arr < -1e-5) or np.any(arr > 1.0 + 1e-5):
            raise ValueError("9-class probabilities outside [0, 1]")
        sums = arr.sum(axis=-1)
        if not np.all(np.abs(sums - 1.0) <= 1e-3):
            raise ValueError(f"9-class probabilities do not sum to 1.0: {sums}")

    out_shape = arr.shape[:-1] + (7,)
    out = np.zeros(out_shape, dtype=np.float32)
    out[..., 0] = arr[..., 6]
    out[..., 1] = arr[..., 8]
    out[..., 2] = arr[..., 0]
    out[..., 3] = arr[..., 5]
    out[..., 4] = arr[..., 4]
    out[..., 5] = arr[..., 2]
    out[..., 6] = arr[..., 3] + arr[..., 1] + arr[..., 7]
    return out


class PostureMLP(nn.Module):
    """Lightweight masked-geometry MLP (28 -> 64 -> 32 -> C) trained on real POLAR human postures."""

    def __init__(self, input_dim: int = 28, num_classes: int = 7, dropout: float = 0.2):
        super().__init__()
        self.input_dim = int(input_dim)
        self.num_classes = int(num_classes)
        self.net = nn.Sequential(
            nn.Linear(self.input_dim, 64),
            nn.LayerNorm(64),
            nn.GELU(),
            nn.Dropout(dropout),
            nn.Linear(64, 32),
            nn.LayerNorm(32),
            nn.GELU(),
            nn.Linear(32, self.num_classes),
        )

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.net(x)

    def count_parameters(self) -> int:
        return sum(p.numel() for p in self.parameters() if p.requires_grad)


class PostureClassifierService:
    """Verified runtime wrapper for Model A (PostureMLP) enforcing ModelArtifactGuard & post-load sanity checks."""

    MIN_VALID_FEATURES: float = 4.0

    def __init__(
        self,
        weights_path: Union[str, Path],
        manifest_path: Union[str, Path],
        schema_path: Union[str, Path],
        scaler_path: Optional[Union[str, Path]] = None,
        backbone_path: Optional[Union[str, Path]] = None,
        reference_manifest_path: Optional[Union[str, Path]] = None,
        device: str = "cpu",
    ):
        self.weights_path = Path(weights_path)
        self.manifest_path = Path(manifest_path)
        self.schema_path = Path(schema_path)
        self.scaler_path = Path(scaler_path) if scaler_path is not None else None
        self.backbone_path = Path(backbone_path) if backbone_path is not None else None
        self.reference_manifest_path = (
            Path(reference_manifest_path) if reference_manifest_path is not None else None
        )
        self.device = device

        self.is_ready: bool = False
        self.load_error: Optional[str] = None
        self.model: Optional[PostureMLP] = None
        self.raw_num_classes: int = 7
        self.fallback_alpha: float = 1.45
        self._mean_14 = np.zeros(14, dtype=np.float32)
        self._std_14 = np.ones(14, dtype=np.float32)
        self._try_load()

    def _try_load(self):
        guard = ModelArtifactGuard(
            self.schema_path,
            expected_schema_version="2.0.0",
            reference_manifest_path=self.reference_manifest_path,
        )
        if not self.manifest_path.is_file():
            self.load_error = f"Missing manifest: {self.manifest_path.name}"
            return

        try:
            manifest = json.loads(self.manifest_path.read_text(encoding="utf-8"))
        except Exception as exc:
            self.load_error = f"Manifest parse error: {exc}"
            return

        out_dim = int(manifest.get("output_dimensions", 7))
        if out_dim not in (7, 9):
            self.load_error = f"Unsupported PostureMLP output_dimensions: {out_dim}"
            return
        expected_labels = LABELS_7CLASS if out_dim == 7 else POLAR_9CLASS

        ok, reason = guard.verify_artifact(
            weights_path=self.weights_path,
            manifest_path=self.manifest_path,
            expected_model_name="PostureMLP",
            allowed_sources={"POLAR"},
            expected_input_dim=28,
            expected_output_dim=out_dim,
            expected_labels=expected_labels,
            scaler_path=self.scaler_path,
            backbone_path=self.backbone_path,
            expected_projected_labels=LABELS_7CLASS,
        )
        if not ok:
            self.load_error = reason
            logger.warning(f"PostureMLP artifact rejected by guard: {reason}")
            return

        try:
            if self.scaler_path is not None:
                sc = np.load(str(self.scaler_path), allow_pickle=False)
                mean_arr = sc["mean"].astype(np.float32)
                std_arr = sc["std"].astype(np.float32)
                if mean_arr.shape != (14,) or std_arr.shape != (14,):
                    raise ValueError(f"Scaler shape mismatch: mean={mean_arr.shape}, std={std_arr.shape}")
                if not (np.all(np.isfinite(mean_arr)) and np.all(np.isfinite(std_arr))):
                    raise ValueError("Scaler contains NaN/Inf")
                if np.any(std_arr <= 0.0):
                    raise ValueError("Scaler std contains non-positive values")
                self._mean_14 = mean_arr
                self._std_14 = np.maximum(std_arr, 1e-5)
                if "fallback_alpha" in sc:
                    alpha_val = float(sc["fallback_alpha"])
                    if not np.isfinite(alpha_val) or alpha_val <= 0.0:
                        raise ValueError(f"Invalid fallback_alpha in scaler: {alpha_val}")
                    self.fallback_alpha = alpha_val

            ckpt = torch.load(str(self.weights_path), map_location=self.device, weights_only=True)
            state_dict = ckpt["state_dict"] if isinstance(ckpt, dict) and "state_dict" in ckpt else ckpt
            if not isinstance(state_dict, dict):
                raise ValueError("Checkpoint does not contain a valid state_dict dictionary")

            model = PostureMLP(input_dim=28, num_classes=out_dim, dropout=0.0)
            model.load_state_dict(state_dict, strict=True)
            for pname, param in model.named_parameters():
                if not torch.all(torch.isfinite(param)):
                    raise ValueError(f"Model parameter '{pname}' contains NaN or Inf")
            model.to(self.device)
            model.eval()

            # Mandatory post-load dummy inference & simplex check (A-F01 / A-F02)
            with torch.no_grad():
                dummy_in = torch.zeros((1, 28), dtype=torch.float32, device=self.device)
                dummy_in[0, 14:] = 1.0
                logits = model(dummy_in)
                probs = torch.softmax(logits, dim=-1).cpu().numpy()[0]
                if not np.all(np.isfinite(probs)):
                    raise ValueError("Post-load dummy inference produced NaN/Inf")
                probs7 = (
                    project_polar9_probs_to_7(probs, validate_simplex=True)
                    if out_dim == 9
                    else probs.astype(np.float32)
                )
                if probs7.shape != (7,) or abs(float(probs7.sum()) - 1.0) > 1e-3:
                    raise ValueError(f"Post-load projected output invalid: shape={probs7.shape}, sum={probs7.sum()}")
        except Exception as exc:
            self.is_ready = False
            self.model = None
            self.load_error = f"Runtime state_dict/sanity load failure: {exc}"
            logger.error(self.load_error)
            return

        self.model = model
        self.raw_num_classes = out_dim
        self.is_ready = True
        self.load_error = None
        logger.info(f"Loaded verified PostureMLP ({out_dim} classes -> 7-class interface) on {self.device}.")

    def predict_probs_7(
        self,
        values_14: np.ndarray,
        masks_14: np.ndarray,
        scale_mode: str = "TORSO_SCALE_VALID",
    ) -> Tuple[np.ndarray, str]:
        if (
            not self.is_ready
            or self.model is None
            or scale_mode == "POSE_INVALID"
            or float(np.sum(masks_14)) < self.MIN_VALID_FEATURES
            or not (np.all(np.isfinite(values_14)) and np.all(np.isfinite(masks_14)))
        ):
            return np.zeros(7, dtype=np.float32), "POSE_INVALID" if scale_mode == "POSE_INVALID" else "UNKNOWN"

        scaled_vals = ((values_14 - self._mean_14) / self._std_14) * masks_14
        vec_28 = np.concatenate([scaled_vals.astype(np.float32), masks_14.astype(np.float32)], axis=0)
        if not np.all(np.isfinite(vec_28)):
            return np.zeros(7, dtype=np.float32), "UNKNOWN"

        with torch.no_grad():
            tensor_in = torch.from_numpy(vec_28).unsqueeze(0).to(self.device)
            logits = self.model(tensor_in)
            probs = torch.softmax(logits, dim=-1).cpu().numpy()[0]

        if not np.all(np.isfinite(probs)):
            return np.zeros(7, dtype=np.float32), "UNKNOWN"

        try:
            if self.raw_num_classes == 9:
                probs7 = project_polar9_probs_to_7(probs, validate_simplex=True)
            else:
                probs7 = probs.astype(np.float32)
                if abs(float(probs7.sum()) - 1.0) > 1e-3:
                    return np.zeros(7, dtype=np.float32), "UNKNOWN"
        except ValueError:
            return np.zeros(7, dtype=np.float32), "UNKNOWN"

        label = LABELS_7CLASS[int(np.argmax(probs7))]
        return probs7, label
