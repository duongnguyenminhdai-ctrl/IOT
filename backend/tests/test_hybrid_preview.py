import numpy as np
import pytest


def test_preview_history_keeps_peaks_and_expires(monkeypatch):
    from app.services import preview_history
    clock = [100.]
    monkeypatch.setattr(preview_history, "monotonic", lambda: clock[0])
    history = preview_history.PreviewHistory(capacity=2)
    p = dict(id=1, dwell=21., risk=84., turns=0, behavior="LOITERING", posture="STANDING",
             tcn=None, frame="must not be stored")
    history.observe([p])
    old = history.snapshot()
    history.observe([dict(p, dwell=0., turns=3, behavior="PACING", risk=66.)])
    row = history.snapshot()[0]
    assert "frame" not in row and row["peak_turns"] == 3 and row["peak_dwell"] == 21
    assert row["behaviors"] == ["LOITERING", "PACING"] and old[0]["behaviors"] == ["LOITERING"]
    history.observe([dict(p, id=2), dict(p, id=3)])
    assert [r["id"] for r in history.snapshot()] == [3, 2]
    clock[0] += 1801
    assert history.snapshot() == []


def test_turns_require_real_motion_and_reset_on_loss():
    from app.services.door_preview import Motion
    m = Motion()
    for i, x in enumerate([.20, .21, .19, .22, .5, .2, .5, .2]):
        count, _ = m.update(i / 4, np.array([x, .8]), True, False)
    assert count == 3
    assert m.update(4, np.array([.3, .8]), True, True) == (0, 0.)


def test_lock_time_requires_visible_wrist_inside():
    from app.services.door_preview import Motion
    m = Motion()
    for i in range(15):
        _, elapsed = m.update(i / 4, np.zeros(2), True, True)
    assert elapsed == 3.5
    assert m.update(3.75, np.zeros(2), True, False)[1] == 0


def test_rule_boundaries():
    from app.services.event_manager import compute_m1_heuristic_risk as risk
    assert risk(True, False, 19, 19, 0, 0, .9)[1] == "BRIEF_VISIT"
    assert risk(True, False, 20, 20, 0, 0, .9)[1] == "LOITERING"
    assert risk(True, False, 4, 4, 0, 0, .9, direction_changes=3)[1] == "PACING"
    assert risk(True, True, 4, 4, 0, 3.49, .9)[1] == "BRIEF_VISIT"
    assert risk(True, True, 4, 4, 0, 3.5, .9)[1] == "PROLONGED_DOOR_INTERACTION"


def test_lock_polygon_validation():
    from fastapi import HTTPException
    from app.routers.stream import validate_polygon
    validate_polygon([(0, 0), (1, 1), (1, 0)])
    for points in [[(0, 0)] * 3, [(0, 0), (1, 1), (2, 0)]]:
        with pytest.raises(HTTPException):
            validate_polygon(points)


def test_local_preview_abstains_on_insufficient_pose():
    from app.services.door_preview import ARTIFACT, DoorPreview
    if not ARTIFACT.exists():
        pytest.skip("Optional local weights")
    model = DoorPreview()
    x = np.zeros((20, 22), np.float32)
    x[:11, 1] = 1
    assert model.classify(x) is None
    x[11, 1] = 1
    assert model.classify(x)["action"] in model.labels
