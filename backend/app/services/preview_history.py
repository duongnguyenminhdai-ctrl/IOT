"""Bounded, process-local summaries of preview tracks. Never stores frames."""
from collections import OrderedDict
from datetime import datetime
from threading import Lock
from time import monotonic


class PreviewHistory:
    def __init__(self, capacity=100):
        self.rows = OrderedDict()
        self.capacity = capacity
        self.lock = Lock()

    def observe(self, people):
        if not people:
            return
        now = monotonic()
        with self.lock:
            for p in people:
                key = p["id"]
                if key not in self.rows:
                    self.rows[key] = dict(id=key, start=datetime.now().strftime("%H:%M:%S"),
                                          peak_dwell=0., peak_turns=0, peak_risk=0.,
                                          behaviors=[], postures=[], actions=[])
                row = self.rows[key]
                row["last"] = now
                row["peak_dwell"] = max(row["peak_dwell"], round(p["dwell"], 2))
                row["peak_turns"] = max(row["peak_turns"], p["turns"])
                row["peak_risk"] = max(row["peak_risk"], p["risk"])
                for field, value in (("behaviors", p["behavior"]), ("postures", p["posture"]),
                                     ("actions", (p["tcn"] or {}).get("action"))):
                    if value and value not in row[field]:
                        row[field].append(value)
                self.rows.move_to_end(key)
            while len(self.rows) > self.capacity:
                self.rows.popitem(last=False)

    def snapshot(self):
        cutoff = monotonic() - 1800
        with self.lock:
            while self.rows and next(iter(self.rows.values()))["last"] < cutoff:
                self.rows.popitem(last=False)
            return [{k: v.copy() if isinstance(v, list) else v for k, v in row.items() if k != "last"}
                    for row in reversed(self.rows.values())]
