import math
from dataclasses import dataclass
from typing import Optional

import cv2
import numpy as np


@dataclass(frozen=True)
class CameraHealthResult:
    status: str
    brightness: float
    contrast: float
    laplacian_var: float
    frame_diff: float
    frame_age_sec: float
    is_warmed_up: bool
    baseline_frozen: bool


class CameraHealthMonitor:
    """
    FPS-invariant Camera Health Monitor using Time-Aware EMA (alpha = 1 - exp(-dt / tau)).
    States: CAMERA_NORMAL, CAMERA_LOW_LIGHT, CAMERA_BLUR, CAMERA_OBSTRUCTION,
            CAMERA_FROZEN_SUSPECTED, CAMERA_OFFLINE.
    """

    def __init__(
        self,
        tau_ema_sec: float = 15.0,
        offline_timeout_sec: float = 2.0,
        warmup_min_sec: float = 1.5,
        warmup_min_frames: int = 10,
        low_light_thresh: float = 25.0,
    ):
        self.tau_ema_sec = float(tau_ema_sec)
        self.offline_timeout_sec = float(offline_timeout_sec)
        self.warmup_min_sec = float(warmup_min_sec)
        self.warmup_min_frames = int(warmup_min_frames)
        self.low_light_thresh = float(low_light_thresh)

        self.baseline_brightness: float = 0.0
        self.baseline_contrast: float = 0.0
        self.baseline_laplacian: float = 0.0

        self._first_valid_ts: Optional[float] = None
        self._last_eval_ts: Optional[float] = None
        self._last_frame_id: int = -1
        self._prev_gray: Optional[np.ndarray] = None
        self._valid_frames: int = 0
        self._is_warmed_up: bool = False
        self._last_close_person_ts: float = -1e9

        # Monotonic duration accumulators for sustained conditions
        self._frozen_dur: float = 0.0
        self._dark_dur: float = 0.0
        self._blur_dur: float = 0.0
        self._obstruct_dur: float = 0.0
        self._current_status: str = "CAMERA_NORMAL"

    def reset(self):
        """Resets EMA baselines and timers when camera reconnects under a new camera_session_id."""
        self.baseline_brightness = 0.0
        self.baseline_contrast = 0.0
        self.baseline_laplacian = 0.0
        self._first_valid_ts = None
        self._last_eval_ts = None
        self._last_frame_id = -1
        self._prev_gray = None
        self._valid_frames = 0
        self._is_warmed_up = False
        self._last_close_person_ts = -1e9
        self._frozen_dur = 0.0
        self._dark_dur = 0.0
        self._blur_dur = 0.0
        self._obstruct_dur = 0.0
        self._current_status = "CAMERA_NORMAL"

    def evaluate(
        self,
        frame: Optional[np.ndarray],
        frame_id: int,
        capture_mono_ts: float,
        now_mono_ts: float,
        is_connected: bool = True,
        max_person_area_ratio: float = 0.0,
    ) -> CameraHealthResult:
        frame_age = max(0.0, float(now_mono_ts - capture_mono_ts))
        if not is_connected or frame is None or frame_age > self.offline_timeout_sec:
            self._current_status = "CAMERA_OFFLINE"
            return CameraHealthResult(
                status="CAMERA_OFFLINE",
                brightness=0.0,
                contrast=0.0,
                laplacian_var=0.0,
                frame_diff=0.0,
                frame_age_sec=round(frame_age, 3),
                is_warmed_up=self._is_warmed_up,
                baseline_frozen=True,
            )

        small = cv2.resize(frame, (320, 180), interpolation=cv2.INTER_AREA)
        gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY) if small.ndim == 3 else small
        gray_f = gray.astype(np.float32)

        brightness = float(gray_f.mean())
        contrast = float(gray_f.std())
        lap_var = float(cv2.Laplacian(gray, cv2.CV_64F).var())

        dt = 0.0
        if self._last_eval_ts is not None:
            dt = max(0.0, min(1.0, float(capture_mono_ts - self._last_eval_ts)))

        is_new_frame = frame_id != self._last_frame_id
        if self._prev_gray is not None and is_new_frame:
            frame_diff = float(np.mean(np.abs(gray_f - self._prev_gray)))
        elif self._prev_gray is None:
            frame_diff = 1.0
        else:
            frame_diff = 0.0

        if is_new_frame:
            self._prev_gray = gray_f
            self._last_frame_id = frame_id
            self._valid_frames += 1

        self._last_eval_ts = capture_mono_ts
        if self._first_valid_ts is None:
            self._first_valid_ts = capture_mono_ts
            self.baseline_brightness = brightness
            self.baseline_contrast = max(1.0, contrast)
            self.baseline_laplacian = max(1.0, lap_var)

        if max_person_area_ratio >= 0.55:
            self._last_close_person_ts = capture_mono_ts
        recent_close_person = (capture_mono_ts - self._last_close_person_ts) <= 2.5

        if not self._is_warmed_up:
            span = capture_mono_ts - self._first_valid_ts
            if span >= self.warmup_min_sec and self._valid_frames >= self.warmup_min_frames:
                self._is_warmed_up = True

        # Evaluate suspect condition flags only after warm-up
        suspect_active = False
        if self._is_warmed_up and dt > 0.0:
            # 1. Byte-identical frozen buffer despite incrementing frame_id
            if is_new_frame and frame_diff < 1e-4:
                self._frozen_dur += dt
                suspect_active = True
            elif is_new_frame:
                self._frozen_dur = 0.0

            # 2. Low light
            if brightness < self.low_light_thresh:
                self._dark_dur += dt
                suspect_active = True
            else:
                self._dark_dur = 0.0

            # 3. Obstruction (sharp collapse of BOTH contrast and Laplacian edges, not preceded by close person)
            contrast_collapsed = contrast < max(6.0, 0.15 * self.baseline_contrast)
            edges_collapsed = lap_var < max(12.0, 0.15 * self.baseline_laplacian)
            if (brightness >= self.low_light_thresh) and contrast_collapsed and edges_collapsed and not recent_close_person:
                self._obstruct_dur += dt
                suspect_active = True
            else:
                self._obstruct_dur = 0.0

            # 4. Defocus / Blur (sufficient light and macro contrast, but fine Laplacian edges collapsed)
            blur_edges = lap_var < max(15.0, 0.05 * self.baseline_laplacian)
            if (brightness >= self.low_light_thresh) and (not contrast_collapsed) and blur_edges and not recent_close_person:
                self._blur_dur += dt
                suspect_active = True
            else:
                self._blur_dur = 0.0

        # Freeze baseline whenever any degradation suspect is accumulating or a close person dominates scene
        baseline_frozen = suspect_active or (max_person_area_ratio >= 0.40)
        if not baseline_frozen and dt > 0.0:
            alpha = 1.0 - math.exp(-dt / max(0.5, self.tau_ema_sec))
            self.baseline_brightness = alpha * brightness + (1.0 - alpha) * self.baseline_brightness
            self.baseline_contrast = alpha * contrast + (1.0 - alpha) * self.baseline_contrast
            self.baseline_laplacian = alpha * lap_var + (1.0 - alpha) * self.baseline_laplacian

        # Priority resolution of status
        if self._frozen_dur >= 3.0:
            status = "CAMERA_FROZEN_SUSPECTED"
        elif self._obstruct_dur >= 3.5:
            status = "CAMERA_OBSTRUCTION"
        elif self._dark_dur >= 2.0:
            status = "CAMERA_LOW_LIGHT"
        elif self._blur_dur >= 3.0:
            status = "CAMERA_BLUR"
        else:
            status = "CAMERA_NORMAL"

        self._current_status = status
        return CameraHealthResult(
            status=status,
            brightness=round(brightness, 2),
            contrast=round(contrast, 2),
            laplacian_var=round(lap_var, 2),
            frame_diff=round(frame_diff, 4),
            frame_age_sec=round(frame_age, 3),
            is_warmed_up=self._is_warmed_up,
            baseline_frozen=baseline_frozen,
        )
