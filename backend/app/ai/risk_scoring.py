from dataclasses import dataclass
import numpy as np
import torch


@dataclass(frozen=True)
class RiskScoreResult:
    risk_score: float
    p_abnormal: float
    a_ae_effective: float
    unknown_anomaly_candidate: bool
    low_observability_in_roi: bool
    score_source: str


class RiskScorer:
    """
    Calibrated Boost Risk Score (S2):
      S2 = 100 * [P + lambda * (1 - P) * A], with P, A, lambda in [0, 1].
    Guarantees 100 * P <= S2 <= 100 (Autoencoder never lowers B1's supervised risk score),
    and separates high-AE / low-B1 into UNKNOWN_ANOMALY candidates without forcing siren alarm.
    """

    def __init__(self, lambda_ae: float = 0.35, temperature: float = 1.0):
        self.lambda_ae = float(np.clip(lambda_ae, 0.0, 1.0))
        self.temperature = max(0.05, float(temperature))

    def calibrated_softmax(self, logits: np.ndarray) -> np.ndarray:
        scaled = np.asarray(logits, dtype=np.float64) / self.temperature
        scaled = scaled - np.max(scaled, axis=-1, keepdims=True)
        exp_v = np.exp(scaled)
        return (exp_v / np.sum(exp_v, axis=-1, keepdims=True)).astype(np.float32)

    def compute_score(
        self,
        p_abnormal: float,
        a_ae: float = 0.0,
        ae_available: bool = False,
        pose_quality: float = 1.0,
        inside_roi: bool = False,
    ) -> RiskScoreResult:
        p = float(np.clip(p_abnormal, 0.0, 1.0))
        low_obs = bool(inside_roi and pose_quality < 0.30)

        if ae_available and not low_obs and pose_quality >= 0.40:
            a_eff = float(np.clip(a_ae, 0.0, 1.0))
            lam = self.lambda_ae
            src = "s2_hybrid"
        else:
            a_eff = 0.0
            lam = 0.0
            src = "calibrated_ml"

        s2 = 100.0 * (p + lam * (1.0 - p) * a_eff)
        s2 = float(np.clip(s2, 0.0, 100.0))

        unknown_candidate = bool(
            ae_available
            and (not low_obs)
            and (pose_quality >= 0.65)
            and (p < 0.45)
            and (a_ae >= 0.85)
        )

        return RiskScoreResult(
            risk_score=round(s2, 2),
            p_abnormal=round(p, 4),
            a_ae_effective=round(a_eff, 4),
            unknown_anomaly_candidate=unknown_candidate,
            low_observability_in_roi=low_obs,
            score_source=src,
        )
