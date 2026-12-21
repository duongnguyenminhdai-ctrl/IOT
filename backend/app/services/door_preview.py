"""Per-track motion and optional Charades inference. No actuator dependencies."""
import hashlib
from collections import deque
from pathlib import Path

import numpy as np
import torch

from app.ai.behavior_models import CausalDilatedTCN
from app.ai.posture_model import LABELS_7CLASS
from app.ai.temporal_memory import TemporalMemoryManager

ARTIFACT = Path(__file__).resolve().parents[3] / "datasets/door_behavior/sequences/public_v1/charades_offline.pt"
SHA256 = "3e769011f0e1993939a0815c685da8a32faaE1071f8454eb33d4b8d579f9e2a2".lower()


class Motion:
    def __init__(self):
        self.last = None
        self.touch_start = None
        self.turns = deque()
        self.origin = self.peak = self.direction = None
        self.next_sample = None
        self.prediction = None
        self.positions = deque()
        self.postures = deque()
        self.votes = deque(maxlen=3)
        self.peak_time = None
        self.walking = False
        self.last_walk = -float("inf")
        self.inside_since = None

    def posture(self, now, probs, label):
        if label not in LABELS_7CLASS:
            self.postures.clear()
            return label
        self.postures.append((now, probs))
        while now - self.postures[0][0] > .4:
            self.postures.popleft()
        return LABELS_7CLASS[int(np.argmax(np.mean([p for _, p in self.postures], axis=0)))]

    def supported(self, candidate, touch, valid):
        if not candidate or not valid:
            return None
        if candidate["action"] == "door_or_knob_action":
            return candidate if touch >= .75 else None
        return candidate if self.walking and touch == 0 else None

    def vote(self, ts, candidate):
        if self.votes and ts - self.votes[-1][0] > .26:
            self.votes.clear()
        self.votes.append((ts, candidate))
        self.prediction = None
        if candidate and len(self.votes) == 3 and all(
            vote and vote["action"] == candidate["action"] and vote["score"] >= .75
            for _, vote in self.votes
        ):
            self.prediction = candidate
        return self.prediction

    def update(self, now, point, inside, wrist_inside):
        if self.last is not None and now - self.last > .75:
            self.__init__()
        self.last = now
        self.positions.append((now, point))
        while now - self.positions[0][0] > 1.0:
            self.positions.popleft()
        # Ignore brief jumps in detection bounds, and reduce sensitivity to crouching.
        point = np.median([p for t, p in self.positions if now - t <= .12], axis=0)
        # Compare two smoothed positions. Walking toward the camera also shifts feet vertically.
        if now - self.positions[0][0] >= .45:
            start = np.median([p for t, p in self.positions if t - self.positions[0][0] <= .12], axis=0)
            if np.linalg.norm((point - start) * [1, .8]) >= .08:
                self.last_walk = now
        self.walking = now - self.last_walk <= .5
        point = point * [1, .45]
        while self.turns and now - self.turns[0] > 60:
            self.turns.popleft()
        if not inside or not wrist_inside:
            self.touch_start = None
        elif self.touch_start is None:
            self.touch_start = now
        if not inside:
            self.origin = self.direction = None
            self.inside_since = None
            self.walking = False
        elif self.inside_since is None:
            self.inside_since = now
        elif now - self.inside_since < .12:
            self.origin = None
        elif self.origin is None:
            self.origin = self.peak = point
        else:
            # Require a distinct leg and a substantial return, ignoring box jitter.
            if self.direction is None:
                delta = point - self.origin
                length = np.linalg.norm(delta)
                if length >= .18:
                    self.direction = delta / length
                    self.peak = point
                    self.peak_time = now
            else:
                delta = point - self.peak
                progress = np.dot(delta, self.direction)
                if progress > 0:
                    self.peak = point
                    self.peak_time = now
                elif (progress <= -.18 and progress <= -.8 * np.linalg.norm(delta)
                      and now - self.peak_time >= .24):
                    self.turns.append(now)
                    self.direction = delta / np.linalg.norm(delta)
                    self.peak = point
                    self.peak_time = now
        return len(self.turns), now - self.touch_start if self.touch_start is not None else 0.


class DoorPreview:
    def __init__(self):
        if hashlib.sha256(ARTIFACT.read_bytes()).hexdigest() != SHA256:
            raise ValueError("Unexpected Charades artifact")
        state = torch.load(ARTIFACT, weights_only=True, map_location="cpu")
        self.channels = state["channels"]
        self.labels = state["labels"]
        self.mean, self.std = state["mean"], state["std"]
        self.model = CausalDilatedTCN(len(self.channels), 2)
        self.model.load_state_dict(state["tcn"])
        self.model.eval()
        self.memory = TemporalMemoryManager(sampling_hz=4, relink_max_gap_sec=0)

    @torch.inference_mode()
    def classify(self, window):
        mask = torch.from_numpy((window[:, :7].sum(1) > .99).astype(np.float32))
        if mask.sum() < 12:
            return None
        x = torch.from_numpy(window[:, self.channels].T)
        x = ((x - self.mean) / self.std) * mask
        scores = self.model(x[None], mask[None]).softmax(-1)[0]
        return dict(action=self.labels[int(scores.argmax())], score=round(float(scores.max()), 3))

    def sample(self, motion, now, scene, **inputs):
        if motion.next_sample is None:
            motion.next_sample = now
        if now < motion.next_sample:
            return motion.prediction
        # Snap timestamps to the 4 Hz training grid, retaining gaps as invalid steps.
        ts = motion.next_sample + int((now - motion.next_sample) * 4) * .25
        motion.next_sample = ts + .25
        snap = self.memory.update_track(ts_sec=ts, roi_polygon=scene, **inputs)
        candidate = self.classify(snap.window_22) if not snap.is_warming_up else None
        return motion.vote(ts, candidate)
