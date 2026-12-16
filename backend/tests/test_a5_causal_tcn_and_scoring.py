import numpy as np
import pytest
import torch


def test_tcn_strict_per_timestep_causality_across_all_blocks_and_seeds():
    """
    CausalDilatedTCN must use Per-Timestep Channel LayerNorm (NEVER GroupNorm/BatchNorm over T):
    - Modifying future steps t=13..19 must NOT change hidden states at t=0..12 in ANY block.
    - Invalid/padded steps (step_mask == 0) must be zeroed at the output of EVERY block.
    - Receptive field must equal 31 for 4Hz (4 blocks) and 63 for 8Hz (5 blocks).
    """
    from app.ai.behavior_models import CausalDilatedTCN

    tcn_4hz = CausalDilatedTCN(in_channels=19, num_classes=4, sampling_hz=4)
    tcn_8hz = CausalDilatedTCN(in_channels=19, num_classes=4, sampling_hz=8)
    assert tcn_4hz.receptive_field == 31
    assert tcn_8hz.receptive_field == 63

    tcn_4hz.eval()
    for seed in (7, 42, 123):
        torch.manual_seed(seed)
        base = torch.randn(2, 19, 20)
        x_a = base.clone()
        x_b = base.clone()
        # Wildly perturb future steps 13..19 in x_b
        x_b[:, :, 13:] = torch.randn(2, 19, 7) * 50.0 + 25.0

        # Include left padding (0..2) and a missing middle timestep (t=7)
        step_mask = torch.ones(2, 1, 20)
        step_mask[:, :, :3] = 0.0
        step_mask[:, :, 7] = 0.0

        with torch.no_grad():
            _, block_outs_a = tcn_4hz.forward_with_intermediates(x_a, step_mask)
            _, block_outs_b = tcn_4hz.forward_with_intermediates(x_b, step_mask)

        assert len(block_outs_a) == 4
        for blk_idx, (ha, hb) in enumerate(zip(block_outs_a, block_outs_b)):
            torch.testing.assert_close(
                ha[:, :, :13],
                hb[:, :, :13],
                atol=1e-5,
                rtol=1e-5,
                msg=f"Causality violated in block {blk_idx} on seed {seed}",
            )
            # Masked positions must be exact zero after each block
            assert float(ha[:, :, :3].abs().max().item()) == 0.0
            assert float(ha[:, :, 7].abs().max().item()) == 0.0


def test_risk_score_s2_bounds_monotonicity_and_unknown_anomaly_gate():
    """
    S2 = 100 * [P + lambda * (1 - P) * A]:
    - When A=0 and P=0.95 -> S2 = 95.0 (no 70-point cap)
    - AE never lowers supervised score: S2 >= 100*P
    - Unknown anomaly candidate flagged when P < 0.45, pose_quality >= 0.65, A >= 0.85
    """
    from app.ai.risk_scoring import RiskScorer

    scorer = RiskScorer(lambda_ae=0.35, temperature=1.0)

    r_sup_only = scorer.compute_score(
        p_abnormal=0.95,
        a_ae=0.0,
        ae_available=True,
        pose_quality=0.90,
        inside_roi=True,
    )
    assert abs(r_sup_only.risk_score - 95.0) < 1e-4

    r_boosted = scorer.compute_score(
        p_abnormal=0.80,
        a_ae=0.70,
        ae_available=True,
        pose_quality=0.90,
        inside_roi=True,
    )
    # 100 * (0.80 + 0.35 * 0.20 * 0.70) = 84.9
    assert abs(r_boosted.risk_score - 84.9) < 1e-3
    assert r_boosted.risk_score >= 80.0

    # Unknown anomaly candidate when B1 is low, pose quality is high, and AE is high
    r_unk = scorer.compute_score(
        p_abnormal=0.15,
        a_ae=0.92,
        ae_available=True,
        pose_quality=0.85,
        inside_roi=True,
    )
    assert r_unk.unknown_anomaly_candidate is True

    # Low pose quality inside ROI must NOT claim clean normal without observability flag
    r_blind = scorer.compute_score(
        p_abnormal=0.05,
        a_ae=0.95,
        ae_available=False,
        pose_quality=0.15,
        inside_roi=True,
    )
    assert r_blind.unknown_anomaly_candidate is False
    assert r_blind.low_observability_in_roi is True


def test_masked_temporal_autoencoder_handles_insufficient_data_and_quantiles():
    """MaskedTemporalAE returns INSUFFICIENT_DATA when valid coverage < 40% instead of false anomaly."""
    from app.ai.behavior_models import MaskedTemporalAE

    ae = MaskedTemporalAE(in_channels=15, latent_channels=8)
    ae.set_calibration_quantiles(q95=0.20, q995=0.80)
    ae.eval()

    x = torch.randn(1, 15, 20)
    sparse_mask = torch.zeros(1, 15, 20)
    sparse_mask[:, :, -3:] = 1.0  # Only 15% valid (< 40%)

    res_sparse = ae.score_anomaly(x, sparse_mask)
    assert res_sparse["status"] == "INSUFFICIENT_DATA"
    assert res_sparse["a_ae"] == 0.0

    full_mask = torch.ones(1, 15, 20)
    res_ok = ae.score_anomaly(x, full_mask)
    assert res_ok["status"] == "OK"
    assert 0.0 <= res_ok["a_ae"] <= 1.0
