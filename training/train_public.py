"""Train isolated Charades action baselines. No alarm labels or production manifests."""
import csv
import json
from collections import Counter

import joblib
import numpy as np
import torch
from sklearn.metrics import classification_report, confusion_matrix
from sklearn.model_selection import GroupShuffleSplit

from training.public_pose import OUT, STEPS, plan
from training.train_autoencoder import train_normalcy_autoencoder
from training.train_behavior import WindowRandomForest, train_tcn_model

CHANNELS = [0, 1, 2, 3, 4, 5, 6, 10, 11, 13]
LABELS = ['walk_through_doorway', 'door_or_knob_action']


def assign(rows):
    people = [r['subject'] for r in rows if r['split'] == 'train']
    if not all(r['subject'] and r['split'] in ('train', 'test') for r in rows):
        raise ValueError('Missing subject or split')
    _, val = next(GroupShuffleSplit(n_splits=1, test_size=.2, random_state=42).split(people, groups=people))
    held = {people[i] for i in val}
    seen, ids = {}, set()
    for r in rows:
        if r['split'] == 'train' and r['subject'] in held:
            r['split'] = 'val'
        if seen.setdefault(r['subject'], r['split']) != r['split'] or r['id'] in ids:
            raise ValueError('Source or subject leakage')
        ids.add(r['id'])


def track(x):
    if not np.isfinite(x).all():
        return 'nonfinite', None
    valid = x[:, :, :7].sum(axis=2) > .99
    counts = valid.sum(axis=1)
    if not len(x) or counts.max() < .6 * STEPS:
        return 'low_coverage', None
    if (counts >= .3 * STEPS).sum() > 1:
        return 'ambiguous', None
    i = counts.argmax()
    return 'accepted', (x[i][:, CHANNELS].T, valid[i].astype(np.float32))


def dataset():
    rows = list(plan())
    assign(rows)
    samples = []
    for r in rows:
        with np.load(OUT / 'windows' / (r['id'] + '.npz')) as data:
            if data['start'] != r['start']:
                raise ValueError('Stale cache ' + r['id'])
            status, sample = track(data['x']) if data['frames'] == STEPS else ('short', None)
        r['status'] = status
        if sample:
            samples.append((*sample, r['label'], r['split'], r['id']))
    with (OUT / 'charades.csv').open('w', newline='') as f:
        w = csv.DictWriter(f, list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    return rows, [np.array(t) for t in zip(*samples)]


def metrics(y, pred):
    d = classification_report(y, pred, labels=[0, 1], target_names=LABELS, zero_division=0, output_dict=True)
    d['matrix'] = confusion_matrix(y, pred, labels=[0, 1]).tolist()
    return d


def main():
    torch.set_num_threads(4)
    rows, (x, mask, y, split, ids) = dataset()
    report = dict(live=False, channels=CHANNELS, labels=LABELS, quality=Counter(r['status'] for r in rows))
    train, val, test = [split == s for s in ('train', 'val', 'test')]
    for s, idx in zip(('train', 'val', 'test'), (train, val, test)):
        report[s] = dict(counts=np.bincount(y[idx], minlength=2).tolist())
        if min(report[s]['counts']) == 0:
            raise ValueError('Missing class in ' + s)
    # Channel statistics over observed training steps only.
    valid = x[train].transpose(0, 2, 1)[mask[train] > 0]
    mean = valid.mean(0)[:, None]
    std = valid.std(0)[:, None].clip(min=1e-5)
    x = ((x - mean) / std) * mask[:, None, :]
    np.savez_compressed(OUT / 'inputs.npz', x=x, mask=mask, y=y, split=split, ids=ids, mean=mean, std=std)
    rf = WindowRandomForest().fit(x[train], mask[train], y[train])
    tcn, _ = train_tcn_model(x[train], mask[train], y[train], x[val], mask[val], y[val], 2)
    a, b = train & (y == 0), val & (y == 0)
    masks = np.repeat(mask[:, None], x.shape[1], axis=1)
    ae = train_normalcy_autoencoder(x[a], masks[a], x[b], masks[b])
    model = ae['model']
    joblib.dump(rf, OUT / 'charades_rf.joblib')
    torch.save(dict(tcn=tcn.state_dict(), ae=model.state_dict(), channels=CHANNELS, labels=LABELS,
                    mean=torch.tensor(mean), std=torch.tensor(std), q95=model.q95, q995=model.q995,
                    live=False), OUT / 'charades_offline.pt')
    with torch.no_grad(), (OUT / 'predictions.csv').open('w', newline='') as f:
        w = csv.writer(f)
        w.writerow(['id', 'split', 'truth', 'rf', 'tcn', 'ae_q95', 'error'])
        for s, idx in [('val', val), ('test', test)]:
            vx, vm = torch.tensor(x[idx]), torch.tensor(mask[idx])
            forest = rf.predict_proba(x[idx], mask[idx]).argmax(1)
            pred = tcn.eval()(vx, vm).argmax(1).numpy()
            err = model.masked_mse_per_sample(vx, model(vx), torch.tensor(masks[idx])).numpy()
            flags = (err > model.q95).astype(int)
            w.writerows(zip(ids[idx], split[idx], y[idx], forest, pred, flags, err))
            for name, guess in [('rf', forest), ('tcn', pred), ('ae_q95', flags)]:
                report[s][name] = metrics(y[idx], guess)
    (OUT / 'metrics.json').write_text(json.dumps(report, indent=2))
    print(report['quality'])
    for s in ('train', 'val', 'test'):
        print(s, report[s]['counts'])
        for name in ('rf', 'tcn', 'ae_q95'):
            if name in report[s]:
                print(name, report[s][name]['macro avg']['f1-score'], report[s][name]['matrix'])


if __name__ == '__main__':
    main()
