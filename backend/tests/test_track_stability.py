import cv2
import numpy as np


def test_unique_switch_but_not_ambiguous_or_late():
    from app.services.track_stability import TrackLinks
    link = TrackLinks()
    box = (40, 40, 140, 300)
    initial = link.match({40: box}, 1)[40]
    assert link.match({50: (44, 40, 146, 301)}, 1.2)[50] == initial
    assert initial not in link.match({60: box, 70: box}, 1.3).values()
    new = link.match({80: box}, 1.4)[80]
    assert new not in (1, 2, 3)
    assert link.match({90: box}, 2)[90] != new


def test_camera_shift_and_settle():
    from app.services.track_stability import CameraMotion
    detector = CameraMotion()
    image = np.random.default_rng(42).integers(0, 256, (180, 240, 3), dtype=np.uint8)
    shifted = np.roll(image, 7, axis=1)
    assert not detector.update(image, [], 0)
    assert detector.update(shifted, [], .2)
    assert detector.update(shifted, [], .4)
    assert not detector.update(shifted, [], 1.1)
    cv2.rectangle(shifted, (80, 30), (140, 170), (255, 255, 255), -1)
    assert not detector.update(shifted, [(80, 30, 140, 170)], 1.4)


def test_jitter_and_real_turns_at_30fps():
    from app.services.door_preview import Motion
    m = Motion()
    for i in range(600):
        x = .7 if i % 17 == 0 else .45
        turns, _ = m.update(i / 30, np.array([x, .9 + .05 * np.sin(i)]), True, False)
        assert turns == 0
    for i in range(150):
        x = np.interp(i, [0, 30, 60, 90, 120], [.45, .75, .35, .75, .35])
        turns, _ = m.update(20 + i / 30, np.array([x, .9]), True, False)
    assert turns == 3


def test_posture_spike_and_tcn_evidence():
    from app.services.door_preview import Motion
    m = Motion()
    for i in range(5):
        m.posture(i/20, np.eye(7)[0], "STANDING")
    assert m.posture(.3, np.eye(7)[2], "BENDING") == "STANDING"
    touch = dict(action="door_or_knob_action", score=.93)
    walk = dict(action="walk_through_doorway", score=.98)
    assert m.vote(1, touch) is None and m.vote(1.25, touch) is None
    assert m.vote(1.5, touch) == touch
    assert m.vote(2, touch) is None
    assert m.supported(touch, 0, True) is None
    assert m.supported(touch, 1, True) == touch
    assert m.supported(walk, 0, True) is None
    assert m.supported(touch, 1, False) is None
    for i in range(20):
        m.update(i / 20, np.array([.5, .55 + .012 * i]), True, False)
    assert m.supported(walk, 0, True) == walk
    for i in range(20, 60):
        m.update(i / 20, np.array([.5, .78]), True, False)
    assert m.supported(walk, 0, True) is None


def test_roi_boundary_dwell_survives_box_jitter_and_id_change(monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import Mock
    import torch
    from app.config import settings
    from app.services.behavior_engine import BehaviorAnalysisEngine
    monkeypatch.setattr(settings, "CAMERA_PREVIEW_ONLY", True)
    eng = BehaviorAnalysisEngine()
    eng.effective_mode = "M1a"
    eng.update_roi_from_percent([(.1, .25), (.9, .25), (.9, .95), (.1, .95)])
    eng.pose_model = Mock()
    frame = np.zeros((480, 640, 3), np.uint8)
    kp = torch.zeros(1, 17, 3)
    kp[0, 15:] = torch.tensor([[300, 440, .9], [340, 445, .95]])
    ids = set()
    for i in range(85):
        box = SimpleNamespace(id=torch.tensor([7 if i < 40 else 13]),
                              xyxy=torch.tensor([[230, 50, 410, 478 if i % 2 else 451]]),
                              conf=torch.tensor([.95]))
        eng.pose_model.track.return_value = [SimpleNamespace(boxes=[box], keypoints=SimpleNamespace(data=kp))]
        eng.process_packet(frame, i, i / 4, i / 4, True)
        ids.add(eng.people[0]["id"])
    assert len(ids) == 1
    assert eng.people[0]["turns"] == 0
    assert eng.people[0]["dwell"] == 21
    assert eng.people[0]["behavior"] == "LOITERING"
    kp.zero_()
    box.xyxy = torch.tensor([[0, 0, 410, 480]])
    for i in range(85, 175):
        eng.process_packet(frame, i, i / 4, i / 4, True)
    assert eng.people[0]["behavior"] == "UNCONFIRMED"
    assert eng.people[0]["dwell"] == 0
    assert eng.current_risk_score == 0
