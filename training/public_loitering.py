"""Independent full-track classifier for thermal surveillance. No identity claims."""
import csv
import json
from collections import defaultdict

import joblib
import numpy as np
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import classification_report, confusion_matrix

from training.public_pose import RAW, OUT

FEATURES = ['span_frames', 'path', 'displacement', 'straightness', 'radius',
            'median_step', 'step_p90', 'slow_fraction']


def describe(points):
    a = np.array(sorted(points), dtype=float)
    xy = a[:, 1:]
    distances = np.linalg.norm(np.diff(xy, axis=0), axis=1)
    speed = distances / np.maximum(1, np.diff(a[:, 0]))
    total = distances.sum()
    net = np.linalg.norm(xy[-1] - xy[0])
    radius = np.linalg.norm(xy - xy.mean(axis=0), axis=1).mean()
    if not len(speed):
        speed = np.zeros(1)
    return [a[-1, 0] - a[0, 0] + 1, total, net, net/max(total, 1e-6), radius,
            np.median(speed), np.percentile(speed, 90), (speed < 1).mean()]


def main():
    OUT.mkdir(exist_ok=True, parents=True)
    points, meta = defaultdict(list), {}
    source = RAW.parents[2] / 'loitering/dataset/annotations_loitering.csv'
    if not source.is_file():
        source = RAW / 'Loitering/dataset/annotations_loitering.csv'
    with source.open() as f:
        for r in csv.DictReader(f):
            k = r['id']
            info = (r['folder'], r['clip'], int(r['loitering']))
            if meta.setdefault(k, info) != info:
                raise ValueError('Ambiguous trajectory ' + k)
            points[k].append((int(r['frame']), float(r['x']) + float(r['width'])/2,
                              float(r['y']) + float(r['height'])))
    dates = sorted({v[0] for v in meta.values()})
    # Hold out entire recording dates, including every camera clip from those dates.
    by_day = {d: 'train' if i < int(.7*len(dates)) else
              'val' if i < int(.85*len(dates)) else 'test' for i, d in enumerate(dates)}
    x = np.array([describe(p) for p in points.values()])
    y = np.array([meta[k][2] for k in points])
    split = np.array([by_day[meta[k][0]] for k in points])
    with (OUT / 'thermal.csv').open('w', newline='') as f:
        w = csv.writer(f)
        w.writerow(['id', 'date', 'clip', 'label', 'split', *FEATURES])
        for k, s, features in zip(points, split, x):
            w.writerow([k, *meta[k], s, *features])
    model = RandomForestClassifier(n_estimators=150, min_samples_leaf=4, random_state=42,
                                   class_weight='balanced', n_jobs=4)
    train = split == 'train'
    model.fit(x[train], y[train])
    result = {'dates': by_day, 'train': int(train.sum()), 'labels': ['other', 'loitering']}
    for s in ('val', 'test'):
        idx = split == s
        pred = model.predict(x[idx])
        result[s] = classification_report(y[idx], pred, output_dict=True, zero_division=0)
        result[s]['matrix'] = confusion_matrix(y[idx], pred, labels=[0, 1]).tolist()
        print(s, result[s]['macro avg'], result[s]['matrix'])
    joblib.dump(dict(model=model, features=FEATURES, live=False), OUT / 'thermal_rf.joblib')
    (OUT / 'thermal_metrics.json').write_text(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
