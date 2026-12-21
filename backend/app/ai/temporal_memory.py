import math
from collections import deque
from dataclasses import dataclass
from typing import Deque, Dict, List, Optional, Tuple

import cv2
import numpy as np
from app.ai.pose_features import PoseGeometryResult


@dataclass(frozen=True)
class TemporalSnapshot:
    track_id: int
    window_22: np.ndarray           # (T, 22) float32
    step_mask: np.ndarray           # (T,) float32 in {0.0, 1.0}
    detail_masks: Dict[str, np.ndarray]  # sample_valid, pose_valid, wrist_valid, heading_valid, is_padding
    is_warming_up: bool
    inside_roi: bool
    in_interaction_zone: bool
    continuous_dwell_sec: float
    cumulative_dwell_60s_sec: float
    reentry_count_60s: int
    bent_in_zone_sec: float
    observed_span_sec: float
    coverage_observed: float = 0.0
    coverage_window: float = 0.0


class _PersonTrackState:
    def __init__(self, track_id: int, ts_sec: float, anchor_xy: Tuple[float, float], window_steps: int):
        self.track_id = track_id
        self.first_seen_ts = ts_sec
        self.segment_start_ts = ts_sec
        self.last_seen_ts = ts_sec
        self.window_steps = window_steps
        self.last_anchor = np.array(anchor_xy, dtype=np.float64)
        self.last_speed_norm = 0.0
        self.last_heading_rad: Optional[float] = None
        self.last_rel_wrists: Dict[int, np.ndarray] = {}

        # ROI state with time-based boundary hysteresis
        self.inside_roi = False
        self.roi_enter_ts: Optional[float] = None
        self.outside_since_ts: Optional[float] = None
        self.continuous_dwell_sec: float = 0.0
        self.roi_intervals_60s: Deque[Tuple[float, float]] = deque()  # (dt_slice_end, duration)
        self.entry_timestamps_60s: Deque[float] = deque()
        self.has_entered_once: bool = False
        self.bent_in_zone_sec: float = 0.0

        # Fixed-rate bin accumulator
        self.current_bin_idx: Optional[int] = None
        self.bin_accum: List[Tuple[np.ndarray, Dict[str, float]]] = []
        self.bins_22: Deque[np.ndarray] = deque(maxlen=window_steps)
        self.mask_sample: Deque[float] = deque(maxlen=window_steps)
        self.mask_pose: Deque[float] = deque(maxlen=window_steps)
        self.mask_wrist: Deque[float] = deque(maxlen=window_steps)
        self.mask_heading: Deque[float] = deque(maxlen=window_steps)

    def reset_short_term_segment(self, ts_sec: float):
        """Resets 5s short-term causal sequence after gap > max_gap_sec while preserving 60s macro-history."""
        self.segment_start_ts = ts_sec
        self.continuous_dwell_sec = 0.0
        self.roi_enter_ts = None
        self.bent_in_zone_sec = 0.0
        self.last_rel_wrists.clear()
        self.last_heading_rad = None
        self.last_speed_norm = 0.0
        self.current_bin_idx = None
        self.bin_accum.clear()
        self.bins_22.clear()
        self.mask_sample.clear()
        self.mask_pose.clear()
        self.mask_wrist.clear()
        self.mask_heading.clear()


class TemporalMemoryManager:
    """
    FPS-invariant per-person temporal buffer (4 Hz = 20x250ms or 8 Hz = 40x125ms)
    plus 60-second ROI macro-history and conservative single-candidate track re-linking.
    """

    def __init__(
        self,
        sampling_hz: int = 4,
        window_sec: float = 5.0,
        min_valid_duration_sec: float = 1.5,
        min_valid_coverage: float = 0.60,
        max_gap_sec: float = 0.75,
        relink_max_gap_sec: float = 3.0,
        relink_max_dist_norm: float = 0.22,
        conf_threshold: float = 0.40,
    ):
        self.sampling_hz = int(sampling_hz)
        self.dt_bin = 1.0 / float(self.sampling_hz)
        self.window_sec = float(window_sec)
        self.window_steps = int(round(self.window_sec * self.sampling_hz))
        self.min_valid_duration_sec = float(min_valid_duration_sec)
        self.min_valid_coverage = float(min_valid_coverage)
        self.max_gap_sec = float(max_gap_sec)
        self.relink_max_gap_sec = float(relink_max_gap_sec)
        self.relink_max_dist_norm = float(relink_max_dist_norm)
        self.conf_threshold = float(conf_threshold)

        self.active_tracks: Dict[int, _PersonTrackState] = {}
        self.recently_lost: Dict[int, _PersonTrackState] = {}
        self.relink_events_count: int = 0
        self.expired_tracks_count: int = 0

    def reset_all(self):
        """Clears all active and recently lost tracks (e.g., on camera session reconnect)."""
        self.active_tracks.clear()
        self.recently_lost.clear()

    @staticmethod
    def _polygon_metrics(roi_poly: Optional[np.ndarray]) -> Tuple[np.ndarray, float]:
        if roi_poly is None or len(roi_poly) < 3:
            return np.array([640.0, 360.0], dtype=np.float64), 720.0
        pts = roi_poly.reshape(-1, 2).astype(np.float64)
        center = pts.mean(axis=0)
        mins = pts.min(axis=0)
        maxs = pts.max(axis=0)
        diag = max(32.0, float(np.linalg.norm(maxs - mins)))
        return center, diag

    def _try_conservative_relink(
        self,
        new_track_id: int,
        ts_sec: float,
        anchor_xy: Tuple[float, float],
        roi_diag: float,
    ) -> Optional[_PersonTrackState]:
        # Purge stale lost tracks first
        expired = [tid for tid, st in self.recently_lost.items() if (ts_sec - st.last_seen_ts) > self.relink_max_gap_sec]
        for tid in expired:
            del self.recently_lost[tid]
            self.expired_tracks_count += 1

        if not self.recently_lost:
            return None

        pt = np.array(anchor_xy, dtype=np.float64)
        candidates = []
        for old_id, st in self.recently_lost.items():
            gap = ts_sec - st.last_seen_ts
            if 0.0 < gap <= self.relink_max_gap_sec:
                dist_norm = float(np.linalg.norm(pt - st.last_anchor) / max(32.0, roi_diag))
                if dist_norm <= self.relink_max_dist_norm:
                    candidates.append((old_id, st))

        # STRICT RULE: Relink ONLY when there is a single unambiguous candidate
        if len(candidates) == 1:
            old_id, st = candidates[0]
            del self.recently_lost[old_id]
            st.track_id = new_track_id
            self.relink_events_count += 1
            return st
        return None

    @staticmethod
    def _flush_bin(st: _PersonTrackState):
        if not st.bin_accum:
            return
        vecs = np.stack([item[0] for item in st.bin_accum], axis=0)
        avg_vec = vecs.mean(axis=0).astype(np.float32)
        avg_vec[21] = 1.0  # sample_valid = 1.0
        flags = st.bin_accum[-1][1]
        st.bins_22.append(avg_vec)
        st.mask_sample.append(1.0)
        st.mask_pose.append(flags["pose_valid"])
        st.mask_wrist.append(flags["wrist_valid"])
        st.mask_heading.append(flags["heading_valid"])
        st.bin_accum.clear()

    def update_track(
        self,
        track_id: int,
        ts_sec: float,
        anchor_xy: Tuple[float, float],
        bbox_xyxy: List[float],
        bbox_conf: float,
        kpts: Optional[np.ndarray],
        geom: PoseGeometryResult,
        posture_probs_7: np.ndarray,
        roi_polygon: Optional[np.ndarray],
        interaction_polygon: Optional[np.ndarray] = None,
        anchor_valid: bool = True,
    ) -> TemporalSnapshot:
        roi_center, roi_diag = self._polygon_metrics(roi_polygon)
        inter_poly = interaction_polygon if (interaction_polygon is not None and len(interaction_polygon) >= 3) else roi_polygon
        inter_center, _ = self._polygon_metrics(inter_poly)

        if track_id not in self.active_tracks:
            relinked = self._try_conservative_relink(track_id, ts_sec, anchor_xy, roi_diag)
            if relinked is not None:
                self.active_tracks[track_id] = relinked
            else:
                self.active_tracks[track_id] = _PersonTrackState(track_id, ts_sec, anchor_xy, self.window_steps)

        st = self.active_tracks[track_id]
        dt = max(0.0, float(ts_sec - st.last_seen_ts))

        # Do NOT accumulate dwell across missing gaps strictly > max_gap_sec; reset short-term 5s window while keeping 60s history
        is_gap_exceeded = dt > (self.max_gap_sec + 1e-9)
        effective_dt = 0.0 if is_gap_exceeded else dt
        if is_gap_exceeded:
            st.reset_short_term_segment(ts_sec)

        # Spatial ROI check with small signed-distance boundary hysteresis (-0.02 * roi_diag)
        ax, ay = float(anchor_xy[0]), float(anchor_xy[1])
        signed_dist = -1000.0
        if roi_polygon is not None and len(roi_polygon) >= 3:
            signed_dist = float(cv2.pointPolygonTest(roi_polygon, (ax, ay), True))

        hysteresis_margin = -0.025 * roi_diag
        raw_inside = anchor_valid and ((signed_dist >= 0.0) or (st.inside_roi and signed_dist >= hysteresis_margin))

        if raw_inside:
            st.outside_since_ts = None
            if not st.inside_roi:
                st.inside_roi = True
                st.roi_enter_ts = ts_sec
                if st.has_entered_once:
                    st.entry_timestamps_60s.append(ts_sec)
                st.has_entered_once = True
            st.continuous_dwell_sec += effective_dt
            if effective_dt > 0.0:
                st.roi_intervals_60s.append((ts_sec, effective_dt))
        else:
            if st.inside_roi:
                if st.outside_since_ts is None:
                    st.outside_since_ts = ts_sec
                elif (ts_sec - st.outside_since_ts) >= 0.60:
                    st.inside_roi = False
                    st.continuous_dwell_sec = 0.0
                    st.roi_enter_ts = None
                    st.bent_in_zone_sec = 0.0

        # Prune 60s rolling history
        cutoff_60 = ts_sec - 60.0
        while st.roi_intervals_60s and st.roi_intervals_60s[0][0] < cutoff_60:
            st.roi_intervals_60s.popleft()
        while st.entry_timestamps_60s and st.entry_timestamps_60s[0] < cutoff_60:
            st.entry_timestamps_60s.popleft()

        cumulative_60s = float(sum(dur for _, dur in st.roi_intervals_60s))
        reentries_60s = len(st.entry_timestamps_60s)

        # Motion kinematics
        curr_anchor = np.array([ax, ay], dtype=np.float64)
        if dt > 1e-4 and not is_gap_exceeded:
            disp = curr_anchor - st.last_anchor
            speed_norm = float(min(5.0, (np.linalg.norm(disp) / roi_diag) / dt))
            accel_norm = float(np.clip((speed_norm - st.last_speed_norm) / dt, -5.0, 5.0))
            if speed_norm >= 0.04:
                heading = math.atan2(float(disp[1]), float(disp[0]))
                if st.last_heading_rad is not None:
                    diff = heading - st.last_heading_rad
                    heading_delta = float(math.atan2(math.sin(diff), math.cos(diff)) / math.pi)
                    heading_valid = 1.0
                else:
                    heading_delta = 0.0
                    heading_valid = 0.0
                st.last_heading_rad = heading
            else:
                heading_delta = 0.0
                heading_valid = 0.0
        else:
            speed_norm = 0.0
            accel_norm = 0.0
            heading_delta = 0.0
            heading_valid = 0.0

        st.last_anchor = curr_anchor
        st.last_speed_norm = speed_norm

        # Relative wrist kinematics (relative to shoulder midpoint so walking translation cancels out)
        wrist_valid = 0.0
        wrist_rel_motion = 0.0
        wrist_door_dist = 0.0
        in_interaction_zone = 0.0

        if kpts is not None and kpts.shape == (17, 3) and geom.scale_px > 0.0:
            v_sh = bool(
                np.all(np.isfinite(kpts[5:7]))
                and kpts[5, 2] >= self.conf_threshold
                and kpts[6, 2] >= self.conf_threshold
            )
            if v_sh:
                sh_mid = 0.5 * (kpts[5, :2].astype(np.float64) + kpts[6, :2].astype(np.float64))
                valid_wrist_dists = []
                rel_speeds = []
                for w_idx in (9, 10):
                    if np.all(np.isfinite(kpts[w_idx])) and kpts[w_idx, 2] >= self.conf_threshold:
                        wrist_valid = 1.0
                        w_xy = kpts[w_idx, :2].astype(np.float64)
                        rel_pos = (w_xy - sh_mid) / max(12.0, geom.scale_px)
                        if w_idx in st.last_rel_wrists and 1e-4 < dt and not is_gap_exceeded:
                            rel_speeds.append(float(np.linalg.norm(rel_pos - st.last_rel_wrists[w_idx]) / dt))
                        st.last_rel_wrists[w_idx] = rel_pos

                        d_inter = float(np.linalg.norm(w_xy - inter_center) / roi_diag)
                        valid_wrist_dists.append(min(3.0, d_inter))
                        if inter_poly is not None and len(inter_poly) >= 3:
                            if cv2.pointPolygonTest(inter_poly, (float(w_xy[0]), float(w_xy[1])), False) >= 0:
                                in_interaction_zone = 1.0

                if rel_speeds:
                    wrist_rel_motion = float(min(5.0, max(rel_speeds)))
                if valid_wrist_dists:
                    wrist_door_dist = float(min(valid_wrist_dists))

        # Track sustained bent/crouched active interaction inside door zone
        probs = np.asarray(posture_probs_7, dtype=np.float32)
        if probs.shape != (7,) or geom.pose_quality <= 0.0:
            probs = np.zeros(7, dtype=np.float32)
            pose_valid = 0.0
        else:
            pose_valid = 1.0

        door_dist = float(min(3.0, np.linalg.norm(curr_anchor - roi_center) / roi_diag))
        is_bent_or_squat = (float(probs[2] + probs[3]) >= 0.55) or (
            geom.masks[13] > 0.5 and geom.values[13] < 0.95
        ) or (
            (geom.masks[8] > 0.5 and geom.values[8] < 0.68) or (geom.masks[9] > 0.5 and geom.values[9] < 0.68)
        )
        near_door_zone = bool(in_interaction_zone > 0.5 or (st.inside_roi and door_dist <= 0.45))

        if st.inside_roi and near_door_zone and is_bent_or_squat and (wrist_rel_motion >= 0.08 or wrist_valid == 0.0):
            st.bent_in_zone_sec += effective_dt
        else:
            st.bent_in_zone_sec = max(0.0, st.bent_in_zone_sec - 1.5 * effective_dt)

        # Assemble 22-dim step vector matching feature_schema.json
        step_vec = np.zeros(22, dtype=np.float32)
        step_vec[0:7] = probs
        step_vec[7] = 1.0 if st.inside_roi else 0.0
        step_vec[8] = door_dist
        step_vec[9] = in_interaction_zone
        step_vec[10] = speed_norm
        step_vec[11] = heading_delta
        step_vec[12] = accel_norm
        step_vec[13] = wrist_rel_motion
        step_vec[14] = wrist_door_dist if wrist_valid > 0.5 else 0.0
        step_vec[15] = min(st.continuous_dwell_sec / 25.0, 1.5)
        step_vec[16] = min(cumulative_60s / 60.0, 1.0)
        step_vec[17] = min(reentries_60s / 4.0, 1.5)
        step_vec[18] = geom.pose_quality
        step_vec[19] = float(np.clip(bbox_conf, 0.0, 1.0))
        step_vec[20] = wrist_valid
        step_vec[21] = 1.0

        # Time-binning at fixed sampling_hz relative to current continuous short-term segment
        bin_idx = int(math.floor((ts_sec - st.segment_start_ts + 1e-9) / self.dt_bin))
        if st.current_bin_idx is None:
            st.current_bin_idx = bin_idx
        elif bin_idx > st.current_bin_idx:
            self._flush_bin(st)
            gap_bins = min(self.window_steps, bin_idx - st.current_bin_idx - 1)
            for _ in range(gap_bins):
                st.bins_22.append(np.zeros(22, dtype=np.float32))
                st.mask_sample.append(0.0)
                st.mask_pose.append(0.0)
                st.mask_wrist.append(0.0)
                st.mask_heading.append(0.0)
            st.current_bin_idx = bin_idx

        st.bin_accum.append((
            step_vec,
            {"pose_valid": pose_valid, "wrist_valid": wrist_valid, "heading_valid": heading_valid},
        ))
        st.last_seen_ts = ts_sec

        # Build current padded window (left-padded with zeros & is_padding=1)
        committed_list = list(st.bins_22)
        m_sample_list = list(st.mask_sample)
        m_pose_list = list(st.mask_pose)
        m_wrist_list = list(st.mask_wrist)
        m_head_list = list(st.mask_heading)

        if st.bin_accum:
            live_avg = np.stack([x[0] for x in st.bin_accum], axis=0).mean(axis=0).astype(np.float32)
            live_flags = st.bin_accum[-1][1]
            committed_list = (committed_list + [live_avg])[-self.window_steps:]
            m_sample_list = (m_sample_list + [1.0])[-self.window_steps:]
            m_pose_list = (m_pose_list + [live_flags["pose_valid"]])[-self.window_steps:]
            m_wrist_list = (m_wrist_list + [live_flags["wrist_valid"]])[-self.window_steps:]
            m_head_list = (m_head_list + [live_flags["heading_valid"]])[-self.window_steps:]

        n_cur = len(committed_list)
        pad_len = self.window_steps - n_cur
        win_22 = np.zeros((self.window_steps, 22), dtype=np.float32)
        if n_cur > 0:
            win_22[pad_len:] = np.stack(committed_list, axis=0)

        step_mask = np.array([0.0] * pad_len + m_sample_list, dtype=np.float32)
        is_padding = np.array([1.0] * pad_len + [0.0] * n_cur, dtype=np.float32)
        pose_mask = np.array([0.0] * pad_len + m_pose_list, dtype=np.float32)
        wrist_mask = np.array([0.0] * pad_len + m_wrist_list, dtype=np.float32)
        head_mask = np.array([0.0] * pad_len + m_head_list, dtype=np.float32)

        observed_span = max(0.0, ts_sec - st.segment_start_ts)
        expected_bins_observed = max(
            1, min(self.window_steps, int(math.floor((observed_span + 1e-9) / self.dt_bin)) + 1)
        )
        coverage_observed = float(step_mask[-expected_bins_observed:].mean())
        coverage_window = float(step_mask.mean())
        is_warming_up = (
            (observed_span + 1e-9) < self.min_valid_duration_sec
            or (coverage_observed + 1e-9) < self.min_valid_coverage
        )

        return TemporalSnapshot(
            track_id=track_id,
            window_22=win_22,
            step_mask=step_mask,
            detail_masks={
                "sample_valid": step_mask,
                "pose_valid": pose_mask,
                "wrist_valid": wrist_mask,
                "heading_valid": head_mask,
                "is_padding": is_padding,
            },
            is_warming_up=is_warming_up,
            inside_roi=st.inside_roi,
            in_interaction_zone=bool(in_interaction_zone > 0.5),
            continuous_dwell_sec=round(st.continuous_dwell_sec, 3),
            cumulative_dwell_60s_sec=round(cumulative_60s, 3),
            reentry_count_60s=reentries_60s,
            bent_in_zone_sec=round(st.bent_in_zone_sec, 3),
            observed_span_sec=round(observed_span, 3),
            coverage_observed=round(coverage_observed, 4),
            coverage_window=round(coverage_window, 4),
        )

    def cleanup_inactive_tracks(self, active_ids: set, now_ts: float):
        for tid in list(self.active_tracks.keys()):
            if tid not in active_ids:
                st = self.active_tracks[tid]
                if (now_ts - st.last_seen_ts) > 0.5:
                    self.recently_lost[tid] = self.active_tracks.pop(tid)

        for tid in list(self.recently_lost.keys()):
            if (now_ts - self.recently_lost[tid].last_seen_ts) > self.relink_max_gap_sec:
                del self.recently_lost[tid]
                self.expired_tracks_count += 1
