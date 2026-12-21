"""Offline 4 Hz experiments. Run from the repository root with -m training.public_pose."""
import argparse
import csv
from collections import defaultdict
from pathlib import Path
from types import SimpleNamespace

import numpy as np

BASE = Path(__file__).resolve().parents[1] / 'datasets/door_behavior'
RAW = BASE / 'raw_videos/public'
OUT = BASE / 'sequences/public_v1'
HZ = 4
STEPS = 20


def read(path):
    with path.open(encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))


def select_window(events, duration):
    """Find the five seconds with most exclusive evidence for one action family."""
    times = np.arange(int(duration * HZ)) / HZ
    if len(times) < STEPS:
        return None
    active = np.zeros((2, len(times)), dtype=bool)
    for e in events:
        if e['action'] not in {'c097', 'c006', 'c007', 'c008', 'c140', 'c141'}:
            raise ValueError('Unexpected Charades label ' + e['action'])
        label = int(e['action'] != 'c097')
        active[label] |= (times >= float(e['start'])) & (times < float(e['end']))
    counts = np.array([np.convolve(a, np.ones(STEPS, dtype=int), 'valid') for a in active])
    scores = np.where(counts[::-1] == 0, counts, 0)
    label, start = np.unravel_index(scores.argmax(), scores.shape)
    if scores[label, start] < 14:
        return None
    return int(label), float(times[start])


def plan():
    events = defaultdict(list)
    for e in read(RAW / 'Charades/door_events.csv'):
        events[e['id']].append(e)
    inventory = read(RAW / 'Charades/door_inventory.csv')
    if len(inventory) != len(events) or {r['id'] for r in inventory} != set(events):
        raise ValueError('Incomplete inventory')
    for r in inventory:
        chosen = select_window(events[r['id']], float(r['seconds']))
        if chosen:
            yield dict(id=r['id'], file=r['file'], subject=r['subject'], split=r['split'],
                       label=chosen[0], start=chosen[1])


def frames(path, start):
    import cv2
    v = cv2.VideoCapture(str(path))
    try:
        fps = v.get(cv2.CAP_PROP_FPS)
        targets = np.rint((start + np.arange(STEPS) / HZ) * fps).astype(int)
        if fps < HZ or not v.set(cv2.CAP_PROP_POS_FRAMES, int(targets[0])):
            raise ValueError(path)
        result = []
        for i in range(targets[0], targets[-1] + 1):
            if not v.grab():
                break
            if i == targets[len(result)]:
                ok, frame = v.retrieve()
                if not ok:
                    break
                result.append(frame)
        return result
    finally:
        v.release()


class Extractor:
    def __init__(self):
        from training.extract_sequence_dataset import (YOLO, BACKEND_DIR, PostureClassifierService,
                                                        PoseGeometryExtractor, settings, torch)
        models = BACKEND_DIR / 'models'
        torch.set_num_threads(2)
        self.device = 'cuda:0' if torch.cuda.is_available() else 'cpu'
        self.yolo = YOLO(str(models / 'yolov8n-pose.pt'))
        self.posture = PostureClassifierService(
            weights_path=models / 'posture_mlp.pt', manifest_path=models / 'posture_mlp.manifest.json',
            schema_path=models / 'feature_schema.json', scaler_path=models / 'posture_scaler.npz', device='cpu')
        if not self.posture.is_ready:
            raise RuntimeError(self.posture.load_error)
        self.geometry = PoseGeometryExtractor(conf_threshold=settings.YOLO_CONF_THRESHOLD,
                                              fallback_alpha=self.posture.fallback_alpha)

    def extract(self, images, imgsz=416):
        from ultralytics.trackers.byte_tracker import BYTETracker
        from app.ai.temporal_memory import TemporalMemoryManager
        tracker = BYTETracker(SimpleNamespace(track_buffer=3, track_high_thresh=.25, track_low_thresh=.1,
                                              new_track_thresh=.25, match_thresh=.8, fuse_score=True))
        memory = TemporalMemoryManager(sampling_hz=HZ, relink_max_gap_sec=0)
        snapshots = {}
        if not images:
            return snapshots
        h, w = images[0].shape[:2]
        scene = np.array([[0, 0], [w, 0], [w, h], [0, h]], np.int32)
        predictions = self.yolo.predict(images, imgsz=imgsz, conf=.1, device=self.device,
                                        quantize=16 if self.device.startswith('cuda') else None, verbose=False)
        for i, result in enumerate(predictions):
            r = result.cpu().numpy()
            for x1, y1, x2, y2, tid, conf, _, idx in tracker.update(r.boxes):
                kp = r.keypoints.data[int(idx)]
                g = self.geometry.extract(kp)
                probs, _ = self.posture.predict_probs_7(g.values, g.masks, g.scale_mode)
                snap = memory.update_track(int(tid), i / HZ, ((x1+x2)/2, y2),
                                           [x1,y1,x2,y2], conf, kp, g, probs, scene)
                snapshots[int(tid)] = (i, snap)
        return snapshots


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--limit', type=int)
    args = parser.parse_args()
    rows = list(plan())
    out = OUT / 'windows'
    out.mkdir(exist_ok=True, parents=True)
    print('eligible', len(rows), flush=True)
    extractor = Extractor()
    for i, row in enumerate(rows[:args.limit]):
        path = out / (row['id'] + '.npz')
        if path.exists():
            continue
        images = frames(RAW / row['file'], row['start'])
        tracks = extractor.extract(images)
        # Store on the original time grid, including missing observations at either end.
        x = np.zeros((len(tracks), STEPS, 22), np.float32)
        for j, (end, snap) in enumerate(tracks.values()):
            x[j, :end+1] = snap.window_22[-end-1:] * snap.step_mask[-end-1:, None]
        tmp = path.with_suffix('.tmp.npz')
        np.savez_compressed(tmp, x=x, frames=len(images), start=row['start'], ids=list(tracks))
        tmp.replace(path)
        if i % 100 == 0 or args.limit:
            print(i, row['id'], len(images), len(tracks), flush=True)


if __name__ == '__main__':
    main()
