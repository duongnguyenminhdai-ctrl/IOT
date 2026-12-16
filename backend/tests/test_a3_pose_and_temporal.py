import numpy as np
import pytest


def _upright_skeleton() -> np.ndarray:
    """Returns realistic 17x3 COCO skeleton (x, y, conf) standing upright in pixel coordinates."""
    kpts = np.zeros((17, 3), dtype=np.float32)
    kpts[:, 2] = 0.92
    kpts[0, :2] = [640, 160]   # nose
    kpts[1, :2] = [630, 150]   # left_eye
    kpts[2, :2] = [650, 150]   # right_eye
    kpts[3, :2] = [618, 155]   # left_ear
    kpts[4, :2] = [662, 155]   # right_ear
    kpts[5, :2] = [590, 220]   # left_shoulder
    kpts[6, :2] = [690, 220]   # right_shoulder  (W_S = 100)
    kpts[7, :2] = [575, 300]   # left_elbow
    kpts[8, :2] = [705, 300]   # right_elbow
    kpts[9, :2] = [570, 375]   # left_wrist
    kpts[10, :2] = [710, 375]  # right_wrist
    kpts[11, :2] = [605, 370]  # left_hip
    kpts[12, :2] = [675, 370]  # right_hip       (S=(640,220), H=(640,370), d(S,H)=150)
    kpts[13, :2] = [605, 490]  # left_knee
    kpts[14, :2] = [675, 490]  # right_knee
    kpts[15, :2] = [605, 610]  # left_ankle
    kpts[16, :2] = [675, 610]  # right_ankle
    return kpts


def test_all_keypoints_missing():
    from app.ai.pose_features import PoseGeometryExtractor

    ext = PoseGeometryExtractor()
    res = ext.extract(np.zeros((17, 3), dtype=np.float32))
    assert res.scale_mode == "POSE_INVALID"
    assert res.masks.sum() == 0
    assert np.all(np.isfinite(res.values))
    assert res.pose_quality == 0.0


def test_zero_length_bone():
    from app.ai.pose_features import PoseGeometryExtractor

    ext = PoseGeometryExtractor()
    kpts = _upright_skeleton()
    # Collapse left elbow onto left shoulder and left wrist onto left shoulder
    kpts[7, :2] = kpts[5, :2]
    kpts[9, :2] = kpts[5, :2]
    res = ext.extract(kpts)
    assert np.all(np.isfinite(res.values))
    assert res.masks[4] == 0.0  # left_elbow_angle invalid
    assert res.masks[5] == 1.0  # right_elbow_angle still valid!


def test_nan_keypoint():
    from app.ai.pose_features import PoseGeometryExtractor

    ext = PoseGeometryExtractor()
    kpts = _upright_skeleton()
    kpts[9, 0] = np.nan  # left wrist NaN
    res = ext.extract(kpts)
    assert np.all(np.isfinite(res.values))
    assert res.masks[4] == 0.0  # left_elbow_angle masked
    assert res.masks[6] == 0.0  # left_wrist_height masked


def test_inf_keypoint():
    from app.ai.pose_features import PoseGeometryExtractor

    ext = PoseGeometryExtractor()
    kpts = _upright_skeleton()
    kpts[15, 1] = np.inf  # left ankle Inf
    res = ext.extract(kpts)
    assert np.all(np.isfinite(res.values))
    assert res.masks[8] == 0.0   # left_knee_angle masked
    assert res.masks[10] == 0.0  # left_hip_ankle_ratio masked
    assert res.masks[9] == 1.0   # right_knee_angle remains valid


def test_low_confidence_hip():
    from app.ai.pose_features import PoseGeometryExtractor

    ext = PoseGeometryExtractor(fallback_alpha=1.45)
    kpts = _upright_skeleton()
    # Set outrageous garbage coords on hips with low conf -> must NEVER leak into calculation!
    kpts[11] = [99999.0, -88888.0, 0.12]
    kpts[12] = [-77777.0, 55555.0, 0.10]
    res = ext.extract(kpts)
    assert res.scale_mode == "SHOULDER_SCALE_VALID"
    assert np.all(np.isfinite(res.values))
    assert res.masks[0] == 0.0 and res.masks[1] == 0.0  # torso tilt masked
    assert res.masks[2] == 1.0  # head_shoulder_dist valid using shoulder scale
    assert res.masks[4] == 1.0 and res.masks[5] == 1.0  # elbow angles valid


def test_extreme_torso_foreshortening():
    """Deep forward bend: S and H valid, d(S,H)=9px < 12px, W_S=100px -> SHOULDER_SCALE_VALID & F14 valid!"""
    from app.ai.pose_features import PoseGeometryExtractor

    ext = PoseGeometryExtractor()
    kpts = _upright_skeleton()
    # Bring shoulders down to y=361 while hips are at y=370 -> d(S,H) = 9.0 px, W_S = 100.0 px
    kpts[5, :2] = [590, 361]
    kpts[6, :2] = [690, 361]
    res = ext.extract(kpts)
    assert res.scale_mode == "SHOULDER_SCALE_VALID"
    assert res.masks[0] == 0.0 and res.masks[1] == 0.0  # noisy direction masked
    assert res.masks[13] == 1.0  # F14 (torso_width_length_ratio) preserved!
    assert abs(res.values[13] - 0.09) < 1e-4


def test_invalid_shoulder_width():
    from app.ai.pose_features import PoseGeometryExtractor

    ext = PoseGeometryExtractor()
    kpts = _upright_skeleton()
    kpts[11, 2] = 0.05
    kpts[12, 2] = 0.05
    kpts[5, :2] = [638, 220]
    kpts[6, :2] = [642, 220]  # W_S = 4px < 12px
    res = ext.extract(kpts)
    assert res.scale_mode == "POSE_INVALID"


def test_flip_twice_identity():
    from app.ai.pose_features import PoseGeometryExtractor, flip_keypoints_horizontal

    ext = PoseGeometryExtractor()
    kpts = _upright_skeleton()
    # Introduce slight asymmetry (lean right + raise left wrist)
    kpts[5, 0] += 18.0
    kpts[6, 0] += 18.0
    kpts[9, 1] = 190.0

    r0 = ext.extract(kpts)
    k_flip1 = flip_keypoints_horizontal(kpts, img_width=1280.0)
    r1 = ext.extract(k_flip1)
    k_flip2 = flip_keypoints_horizontal(k_flip1, img_width=1280.0)
    r2 = ext.extract(k_flip2)

    # Flip once: torso_tilt_sin negates, left & right wrist heights swap
    assert abs(r1.values[0] + r0.values[0]) < 1e-5
    assert abs(r1.values[6] - r0.values[7]) < 1e-5
    assert abs(r1.values[7] - r0.values[6]) < 1e-5

    # Flip twice: exact identity
    np.testing.assert_allclose(r2.values, r0.values, atol=1e-5)
    np.testing.assert_array_equal(r2.masks, r0.masks)


def test_scale_invariance_above_validity_threshold():
    from app.ai.pose_features import PoseGeometryExtractor

    ext = PoseGeometryExtractor()
    kpts1 = _upright_skeleton()
    kpts2 = kpts1.copy()
    kpts2[:, :2] *= 2.0

    r1 = ext.extract(kpts1)
    r2 = ext.extract(kpts2)
    np.testing.assert_allclose(r1.values, r2.values, rtol=1e-5, atol=1e-5)


def test_temporal_memory_fps_invariance_warming_up_and_multi_person_isolation():
    from app.ai.pose_features import PoseGeometryExtractor
    from app.ai.temporal_memory import TemporalMemoryManager

    roi_poly = np.array([[250, 150], [1030, 150], [1150, 680], [130, 680]], dtype=np.int32)
    ext = PoseGeometryExtractor()
    kpts = _upright_skeleton()
    geom = ext.extract(kpts)
    probs = np.array([0.85, 0.05, 0.02, 0.02, 0.02, 0.02, 0.02], dtype=np.float32)

    mem_15 = TemporalMemoryManager(sampling_hz=4)
    mem_60 = TemporalMemoryManager(sampling_hz=4)
    mem_8hz = TemporalMemoryManager(sampling_hz=8)

    # At t=0.5s (< 1.5s min_valid_duration_sec), BOTH 4Hz and 8Hz must report is_warming_up == True
    for i in range(9):
        t = i / 15.0
        s4 = mem_15.update_track(1, t, (640, 610), [580, 150, 700, 610], 0.9, kpts, geom, probs, roi_poly)
        s8 = mem_8hz.update_track(1, t, (640, 610), [580, 150, 700, 610], 0.9, kpts, geom, probs, roi_poly)
    assert s4.is_warming_up is True
    assert s8.is_warming_up is True

    # Feed up to t=6.0s at 15 FPS vs 60 FPS, plus a second independent person #2 outside ROI
    for i in range(9, 91):
        t = i / 15.0
        s_15 = mem_15.update_track(1, t, (640, 610), [580, 150, 700, 610], 0.9, kpts, geom, probs, roi_poly)
        s_p2 = mem_15.update_track(2, t, (60, 400), [30, 150, 90, 400], 0.9, kpts, geom, probs, roi_poly)
    for i in range(361):
        t = i / 60.0
        s_60 = mem_60.update_track(1, t, (640, 610), [580, 150, 700, 610], 0.9, kpts, geom, probs, roi_poly)

    assert s_15.is_warming_up is False
    assert s_60.is_warming_up is False
    assert abs(s_15.continuous_dwell_sec - 6.0) < 0.15
    assert abs(s_15.continuous_dwell_sec - s_60.continuous_dwell_sec) < 0.15
    assert s_p2.continuous_dwell_sec == 0.0
    assert s_15.window_22.shape == (20, 22)
