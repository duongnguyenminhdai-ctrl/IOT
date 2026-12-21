"""Short-term continuity for a fixed camera. No identity or appearance storage."""
import cv2
import numpy as np


def has_ground_reference(box, kp, width, height):
    """A partial silhouette touching an image edge does not locate a person's feet."""
    left, top, right, bottom = box
    clipped = (bottom >= .98 * height or top <= .02 * height
               or left <= .02 * width or right >= .98 * width)
    if not clipped:
        return True
    legs = kp[13:17]
    return bool(np.any((legs[:, 2] >= .5) & (legs[:, 1] >= top + .55 * (bottom - top))))


def foot_point(box, kp):
    """Prefer both reliable ankles to the bottom of a jittering detection."""
    left, top, right, bottom = box
    ankles = kp[15:17]
    if (np.isfinite(ankles).all() and (ankles[:, 2] >= .5).all()
            and (ankles[:, 1] >= top + .65 * (bottom - top)).all()
            and (ankles[:, 1] <= bottom).all()
            and (ankles[:, 0] >= left).all() and (ankles[:, 0] <= right).all()):
        return float(ankles[:, 0].mean()), float(ankles[:, 1].max())
    return (left + right) * .5, float(bottom)


def overlap(a, b):
    def area(box):
        return max(0, box[2] - box[0]) * max(0, box[3] - box[1])

    common = area((max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])))
    return common / max(1, area(a) + area(b) - common)


class TrackLinks:
    """Only repair a ByteTrack ID change for an unambiguous pair of boxes."""
    def __init__(self):
        self.recent = {}
        self.serial = 0

    def match(self, boxes, now):
        old = {k: v for k, v in self.recent.items() if now - v[2] <= .5}
        mapping = {k: old[k][0] for k in boxes if k in old}
        candidates = {
            k: [j for j in old if j not in boxes and overlap(old[j][1], boxes[k]) >= .6]
            for k in boxes if k not in old
        }
        for k, matches in candidates.items():
            if len(matches) == 1 and sum(matches[0] in c for c in candidates.values()) == 1:
                mapping[k] = old[matches[0]][0]
                old.pop(matches[0])
            else:
                self.serial += 1
                mapping[k] = self.serial
        old.update({k: (mapping[k], box, now) for k, box in boxes.items()})
        self.recent = old
        return mapping


class CameraMotion:
    """Check consensus of background features at ~5 Hz, excluding detected people."""
    def __init__(self):
        self.prev = None
        self.points = None
        self.last = -float("inf")
        self.until = -float("inf")

    def update(self, frame, boxes, now):
        if now - self.last < .18:
            return now < self.until
        h, w = frame.shape[:2]
        gray = cv2.cvtColor(cv2.resize(frame, (240, 180)), cv2.COLOR_BGR2GRAY)
        mask = np.full(gray.shape, 255, dtype=np.uint8)
        for x1, y1, x2, y2 in boxes:
            cv2.rectangle(mask, (int(x1*240/w)-3, int(y1*180/h)-3),
                          (int(x2*240/w)+3, int(y2*180/h)+3), 0, -1)
        if self.points is not None and len(self.points) >= 8 and now - self.last < .75:
            dst, valid, err = cv2.calcOpticalFlowPyrLK(self.prev, gray, self.points, None)
            xy = dst.reshape(-1, 2)
            keep = (valid.ravel() == 1) & (err.ravel() < 25)
            keep &= mask[xy[:, 1].clip(0, 179).astype(int), xy[:, 0].clip(0, 239).astype(int)] > 0
            if keep.sum() >= 8:
                src = self.points.reshape(-1, 2)[keep]
                shift = xy[keep] - src
                median = np.median(shift, axis=0)
                agree = np.linalg.norm(shift - median, axis=1) < 3
                if (np.linalg.norm(median) >= 4 and agree.mean() >= .65
                        and np.ptp(src[agree], axis=0).max() > 60):
                    self.until = now + .65
        self.points = cv2.goodFeaturesToTrack(gray, 90, .02, 10, mask=mask)
        self.prev, self.last = gray, now
        return now < self.until
