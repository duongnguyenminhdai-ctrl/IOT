import numpy as np
import pytest

from training.public_pose import select_window
from training.train_public import assign, track
from training.public_loitering import describe


def test_exclusive_action_interval():
    walk = dict(action='c097', start='0', end='3.50')
    touch = dict(action='c141', start='2', end='4')
    assert select_window([walk], 5) == (0, 0)
    assert select_window([walk, touch], 5) is None
    assert select_window([dict(walk, end='3.25')], 5) is None
    assert select_window([dict(touch, start='0')], 5) == (1, 0)


def test_subject_split_and_holdout():
    rows = [dict(id=str(i), split='train', subject=str(i // 2)) for i in range(20)]
    rows.append(dict(id='test', split='test', subject='other'))
    assign(rows)
    groups = [{r['subject'] for r in rows if r['split'] == s} for s in ('train', 'val', 'test')]
    assert all(groups) and groups[0].isdisjoint(groups[1]) and groups[2] == {'other'}
    for key in ('id', 'subject'):
        rows = [dict(id=str(i), split='train', subject=str(i)) for i in range(10)]
        rows.append(dict(id='new', subject='other', split='test'))
        rows[-1][key] = rows[0][key]
        with pytest.raises(ValueError):
            assign(rows)


def test_pose_gate_and_missing_door_geometry():
    x = np.zeros((2, 20, 22), np.float32)
    x[0, :11, 0] = 1
    assert track(x)[0] == 'low_coverage'
    x[0, 11, 0] = 1
    x[:, :, 7:10] = 100
    status, (features, mask) = track(x)
    assert status == 'accepted' and mask.sum() == 12 and features.max() == 1
    x[1, :6, 1] = 1
    assert track(x)[0] == 'ambiguous'


def test_thermal_features_independent_of_position():
    assert np.allclose(describe([(3, 4, 5), (1, 2, 3)]), describe([(1, 12, 13), (3, 14, 15)]))
    assert np.isfinite(describe([(3, 2, 1)])).all()
