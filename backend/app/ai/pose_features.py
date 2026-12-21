import math
from dataclasses import dataclass
from typing import Tuple

import numpy as np

# COCO 17-keypoint left/right symmetric pairs
_COCO_FLIP_PAIRS: Tuple[Tuple[int, int], ...] = (
    (1, 2),   # eyes
    (3, 4),   # ears
    (5, 6),   # shoulders
    (7, 8),   # elbows
    (9, 10),  # wrists
    (11, 12), # hips
    (13, 14), # knees
    (15, 16), # ankles
)

FEATURE_NAMES_14: Tuple[str, ...] = (
    "torso_tilt_sin",
    "torso_tilt_cos",
    "head_shoulder_dist",
    "head_hip_dist",
    "left_elbow_angle",
    "right_elbow_angle",
    "left_wrist_height",
    "right_wrist_height",
    "left_knee_angle",
    "right_knee_angle",
    "left_hip_ankle_ratio",
    "right_hip_ankle_ratio",
    "shoulder_hip_width_ratio",
    "torso_width_length_ratio",
)


@dataclass(frozen=True)
class PoseGeometryResult:
    values: np.ndarray        # float32 (14,)
    masks: np.ndarray         # float32 (14,) in {0.0, 1.0}
    vector_28: np.ndarray     # float32 (28,) concatenation [values, masks]
    scale_mode: str           # TORSO_SCALE_VALID | SHOULDER_SCALE_VALID | POSE_INVALID
    scale_px: float
    pose_quality: float       # [0.0, 1.0]


def flip_keypoints_horizontal(kpts: np.ndarray, img_width: float) -> np.ndarray:
    """
    Flips raw COCO 17x3 (x, y, conf) keypoints horizontally across image width W
    and swaps symmetric left/right anatomical indices BEFORE feature computation.
    """
    arr = np.array(kpts, dtype=np.float32, copy=True)
    if arr.shape != (17, 3):
        raise ValueError(f"Expected (17, 3) keypoints, got {arr.shape}")

    finite_mask = np.all(np.isfinite(arr), axis=1) & (arr[:, 2] > 0.0)
    arr[finite_mask, 0] = float(img_width) - arr[finite_mask, 0]

    for left_idx, right_idx in _COCO_FLIP_PAIRS:
        tmp = arr[left_idx].copy()
        arr[left_idx] = arr[right_idx]
        arr[right_idx] = tmp
    return arr


class PoseGeometryExtractor:
    """
    Extracts 14 scale-normalized 2D geometric features + 14 individual validity masks (28 dims total).
    Feature 14 (torso_width_length_ratio = d(S,H) / W_S) captures 2D projected torso foreshortening
    relative to shoulder width to assist deep-bend recognition under valid upper-body geometry.
    """

    def __init__(
        self,
        conf_threshold: float = 0.40,
        min_torso_px: float = 12.0,
        min_shoulder_px: float = 12.0,
        min_hip_width_px: float = 8.0,
        min_upper_bone_px: float = 6.0,
        min_lower_bone_px: float = 8.0,
        fallback_alpha: float = 1.45,
    ):
        self.conf_threshold = float(conf_threshold)
        self.min_torso_px = float(min_torso_px)
        self.min_shoulder_px = float(min_shoulder_px)
        self.min_hip_width_px = float(min_hip_width_px)
        self.min_upper_bone_px = float(min_upper_bone_px)
        self.min_lower_bone_px = float(min_lower_bone_px)
        self.fallback_alpha = float(fallback_alpha)

    @staticmethod
    def _joint_angle_norm(a: np.ndarray, b: np.ndarray, c: np.ndarray, min_bone_px: float) -> Tuple[float, bool]:
        u = a - b
        v = c - b
        nu = float(np.linalg.norm(u))
        nv = float(np.linalg.norm(v))
        if nu < min_bone_px or nv < min_bone_px:
            return 0.0, False
        cos_theta = float(np.dot(u, v) / (nu * nv))
        cos_theta = max(-1.0, min(1.0, cos_theta))
        angle_norm = math.acos(cos_theta) / math.pi
        return angle_norm, True

    def extract(self, kpts: np.ndarray) -> PoseGeometryResult:
        values = np.zeros(14, dtype=np.float32)
        masks = np.zeros(14, dtype=np.float32)

        if kpts is None:
            return PoseGeometryResult(values, masks, np.zeros(28, dtype=np.float32), "POSE_INVALID", 0.0, 0.0)

        arr = np.asarray(kpts, dtype=np.float32)
        if arr.shape != (17, 3):
            return PoseGeometryResult(values, masks, np.zeros(28, dtype=np.float32), "POSE_INVALID", 0.0, 0.0)

        # Strict per-keypoint finiteness and confidence gate (invalid coordinates are zeroed and never read)
        valid = np.all(np.isfinite(arr), axis=1) & (arr[:, 2] >= self.conf_threshold)
        xy = np.where(valid[:, None], arr[:, :2], 0.0).astype(np.float64)

        shoulders_ok = bool(valid[5] and valid[6])
        hips_ok = bool(valid[11] and valid[12])

        S = 0.5 * (xy[5] + xy[6]) if shoulders_ok else np.zeros(2, dtype=np.float64)
        H = 0.5 * (xy[11] + xy[12]) if hips_ok else np.zeros(2, dtype=np.float64)
        w_s = float(np.linalg.norm(xy[5] - xy[6])) if shoulders_ok else 0.0
        w_h = float(np.linalg.norm(xy[11] - xy[12])) if hips_ok else 0.0
        d_sh = float(np.linalg.norm(S - H)) if (shoulders_ok and hips_ok) else 0.0

        # 3-State Scale Resolution
        if shoulders_ok and hips_ok and d_sh >= self.min_torso_px:
            scale_mode = "TORSO_SCALE_VALID"
            L = d_sh
        elif shoulders_ok and w_s >= self.min_shoulder_px:
            scale_mode = "SHOULDER_SCALE_VALID"
            L = self.fallback_alpha * w_s
        else:
            scale_mode = "POSE_INVALID"
            L = 0.0

        # 1-2: Torso tilt direction in 2D image plane (requires non-degenerate d(S, H))
        if shoulders_ok and hips_ok and d_sh >= self.min_torso_px:
            values[0] = float((S[0] - H[0]) / d_sh)
            values[1] = float((H[1] - S[1]) / d_sh)
            masks[0] = 1.0
            masks[1] = 1.0

        # 3: Head-shoulder distance
        if valid[0] and shoulders_ok and L > 0.0:
            values[2] = float(min(4.0, np.linalg.norm(xy[0] - S) / L))
            masks[2] = 1.0

        # 4: Head-hip distance
        if valid[0] and hips_ok and L > 0.0:
            values[3] = float(min(4.0, np.linalg.norm(xy[0] - H) / L))
            masks[3] = 1.0

        # 5-6: Left & right elbow angles (intrinsic joint angles; independent of scale L when bones are valid)
        if valid[5] and valid[7] and valid[9]:
            ang, ok = self._joint_angle_norm(xy[5], xy[7], xy[9], self.min_upper_bone_px)
            if ok:
                values[4] = float(ang)
                masks[4] = 1.0

        if valid[6] and valid[8] and valid[10]:
            ang, ok = self._joint_angle_norm(xy[6], xy[8], xy[10], self.min_upper_bone_px)
            if ok:
                values[5] = float(ang)
                masks[5] = 1.0

        # 7-8: Left & right wrist height relative to shoulder midpoint
        if valid[9] and shoulders_ok and L > 0.0:
            values[6] = float(np.clip((S[1] - xy[9, 1]) / L, -3.0, 3.0))
            masks[6] = 1.0

        if valid[10] and shoulders_ok and L > 0.0:
            values[7] = float(np.clip((S[1] - xy[10, 1]) / L, -3.0, 3.0))
            masks[7] = 1.0

        # 9-10: Left & right knee angles
        if valid[11] and valid[13] and valid[15]:
            ang, ok = self._joint_angle_norm(xy[11], xy[13], xy[15], self.min_lower_bone_px)
            if ok:
                values[8] = float(ang)
                masks[8] = 1.0

        if valid[12] and valid[14] and valid[16]:
            ang, ok = self._joint_angle_norm(xy[12], xy[14], xy[16], self.min_lower_bone_px)
            if ok:
                values[9] = float(ang)
                masks[9] = 1.0

        # 11-12: Left & right hip-to-ankle extension ratio
        if valid[11] and valid[15] and L > 0.0:
            values[10] = float(min(4.0, np.linalg.norm(xy[11] - xy[15]) / L))
            masks[10] = 1.0

        if valid[12] and valid[16] and L > 0.0:
            values[11] = float(min(4.0, np.linalg.norm(xy[12] - xy[16]) / L))
            masks[11] = 1.0

        # 13: Shoulder-to-hip width ratio
        if shoulders_ok and hips_ok and w_h >= self.min_hip_width_px and w_s >= self.min_shoulder_px:
            values[12] = float(np.clip(w_s / w_h, 0.2, 4.0))
            masks[12] = 1.0

        # 14: Projected torso-length to shoulder-width ratio (remains valid even when d_sh < 12px!)
        if shoulders_ok and hips_ok and w_s >= self.min_shoulder_px:
            values[13] = float(np.clip(d_sh / w_s, 0.0, 4.0))
            masks[13] = 1.0

        # Ensure masked features carry exact 0.0
        values = np.where(masks > 0.5, values, 0.0).astype(np.float32)
        pose_quality = 0.0 if scale_mode == "POSE_INVALID" else float(round(float(masks.mean()), 4))
        vec_28 = np.concatenate([values, masks], axis=0).astype(np.float32)

        return PoseGeometryResult(
            values=values,
            masks=masks,
            vector_28=vec_28,
            scale_mode=scale_mode,
            scale_px=round(float(L), 3),
            pose_quality=pose_quality,
        )
