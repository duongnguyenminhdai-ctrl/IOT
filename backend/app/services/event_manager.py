import uuid
from dataclasses import dataclass
from typing import Dict, Optional, Tuple


@dataclass(frozen=True)
class EventDecision:
    event_uid: Optional[str]
    alert_level: str          # NORMAL | OBSERVATION | WARNING | ALARM | RECOVERY
    event_type: str
    risk_score: float
    should_notify: bool
    should_sound_siren: bool
    reason_code: str


def compute_m1_heuristic_risk(
    inside_roi: bool,
    in_interaction_zone: bool,
    continuous_dwell_sec: float,
    cumulative_dwell_60s_sec: float,
    reentry_count_60s: int,
    bent_in_zone_sec: float,
    pose_quality: float,
    loitering_threshold_sec: float = 20.0,
    direction_changes: int = 0,
) -> Tuple[float, str]:
    """
    Deterministic Rule-based Risk Score for M1a / M1b (score_source = 'heuristic_rules').
    Never maps single-frame BENDING/SQUATTING probability directly to high risk;
    requires spatial ROI context and temporal persistence.
    """
    if not inside_roi:
        return 10.0, "NORMAL_PASSING"

    # 1. Continuous dwell risk component
    thresh = max(5.0, float(loitering_threshold_sec))
    if continuous_dwell_sec < 5.0:
        r_dwell = 15.0 + 2.0 * continuous_dwell_sec  # <= 25
    elif continuous_dwell_sec < 0.75 * thresh:
        span = max(1.0, 0.75 * thresh - 5.0)
        r_dwell = 25.0 + 37.0 * ((continuous_dwell_sec - 5.0) / span)  # 25 -> 62
    elif continuous_dwell_sec < thresh:
        span = max(1.0, 0.25 * thresh)
        r_dwell = 62.0 + 16.0 * ((continuous_dwell_sec - 0.75 * thresh) / span)  # 62 -> 78
    else:
        r_dwell = min(96.0, 84.0 + 0.6 * (continuous_dwell_sec - thresh))

    # 2. Repeated probing / pacing risk component (60s memory)
    if reentry_count_60s >= 3 and cumulative_dwell_60s_sec >= 15.0:
        r_pacing = min(92.0, 82.0 + 2.0 * (reentry_count_60s - 3))
    elif reentry_count_60s >= 2 and cumulative_dwell_60s_sec >= 10.0:
        r_pacing = 66.0
    elif reentry_count_60s >= 1 and cumulative_dwell_60s_sec >= 6.0:
        r_pacing = 46.0
    else:
        r_pacing = 10.0

    if inside_roi and direction_changes >= 3:
        r_pacing = max(66.0, r_pacing)

    # 3. Prolonged close-door interaction component (shipper < 2.5s strictly capped <= 35!)
    if inside_roi and (in_interaction_zone or bent_in_zone_sec > 0.0):
        if bent_in_zone_sec < 3.5:
            r_interact = min(35.0, 15.0 + 8.0 * bent_in_zone_sec)
        elif bent_in_zone_sec < 4.5:
            r_interact = 65.0 + 6.0 * (bent_in_zone_sec - 2.5)  # 65 -> 77
        else:
            r_interact = min(96.0, 84.0 + 2.5 * (bent_in_zone_sec - 4.5))
    else:
        r_interact = 0.0

    # Select dominant behavior & score
    best_score = max(r_dwell, r_pacing, r_interact)
    if inside_roi and pose_quality < 0.25 and continuous_dwell_sec >= 3.0:
        best_score = max(best_score, 48.0)

    if r_interact >= r_pacing and r_interact >= r_dwell and bent_in_zone_sec >= 3.5:
        label = "PROLONGED_DOOR_INTERACTION"
    elif inside_roi and (direction_changes >= 3 or (reentry_count_60s >= 2 and cumulative_dwell_60s_sec >= 10)):
        label = "PACING"
    elif inside_roi and continuous_dwell_sec >= thresh:
        label = "LOITERING"
    elif inside_roi:
        label = "BRIEF_VISIT"
    else:
        label = "NORMAL_PASSING"

    return round(float(best_score), 2), label


class EventStateMachine:
    """
    Monotonic-clock Event Lifecycle State Machine:
      NORMAL <-> OBSERVATION -> WARNING (>=60 for >=1.0s) -> ALARM (>=80 for >=1.5s) -> RECOVERY (<45 for >=3.0s)
    Resets accumulation across missing data gaps > max_gap_sec (0.75s).
    """

    def __init__(
        self,
        warning_thresh: float = 60.0,
        warning_hold_sec: float = 1.0,
        alarm_thresh: float = 80.0,
        alarm_hold_sec: float = 1.5,
        recovery_thresh: float = 45.0,
        recovery_hold_sec: float = 3.0,
        cooldown_sec: float = 30.0,
        max_gap_sec: float = 0.75,
    ):
        self.warning_thresh = float(warning_thresh)
        self.warning_hold_sec = float(warning_hold_sec)
        self.alarm_thresh = float(alarm_thresh)
        self.alarm_hold_sec = float(alarm_hold_sec)
        self.recovery_thresh = float(recovery_thresh)
        self.recovery_hold_sec = float(recovery_hold_sec)
        self.cooldown_sec = float(cooldown_sec)
        self.max_gap_sec = float(max_gap_sec)

        self.state: str = "NORMAL"
        self.active_event_uid: Optional[str] = None
        self.peak_score: float = 0.0
        self._last_ts: Optional[float] = None
        self._warn_since: Optional[float] = None
        self._alarm_since: Optional[float] = None
        self._low_since: Optional[float] = None
        self._notified_levels_for_uid: set = set()
        self._last_notify_by_key: Dict[Tuple[Optional[int], str], float] = {}

    def _reset_hold_timers(self):
        self._warn_since = None
        self._alarm_since = None
        self._low_since = None

    def acknowledge_or_mute(self, ts_mono: float):
        if self.state == "ALARM":
            self.state = "RECOVERY"
            self._reset_hold_timers()
            self._low_since = ts_mono

    def resolve_all(self):
        self.state = "NORMAL"
        self.active_event_uid = None
        self.peak_score = 0.0
        self._notified_levels_for_uid.clear()
        self._reset_hold_timers()

    def step(
        self,
        ts_mono: float,
        is_armed: bool,
        risk_score: float,
        behavior_label: str,
        track_id: Optional[int] = None,
    ) -> EventDecision:
        # Reset candidate timers if sample stream stalled > max_gap_sec
        if self._last_ts is not None and (ts_mono - self._last_ts) > self.max_gap_sec:
            self._warn_since = None
            self._alarm_since = None
        self._last_ts = ts_mono

        if not is_armed:
            self.resolve_all()
            return EventDecision(
                event_uid=None,
                alert_level="NORMAL",
                event_type=behavior_label,
                risk_score=round(risk_score, 2),
                should_notify=False,
                should_sound_siren=False,
                reason_code="SYSTEM_DISARMED",
            )

        # Update candidate onset timestamps
        if risk_score >= self.warning_thresh:
            if self._warn_since is None:
                self._warn_since = ts_mono
            self._low_since = None
        else:
            self._warn_since = None

        if risk_score >= self.alarm_thresh:
            if self._alarm_since is None:
                self._alarm_since = ts_mono
        else:
            self._alarm_since = None

        if risk_score < self.recovery_thresh:
            if self._low_since is None:
                self._low_since = ts_mono
        else:
            self._low_since = None

        warn_held = (ts_mono - self._warn_since) if self._warn_since is not None else 0.0
        alarm_held = (ts_mono - self._alarm_since) if self._alarm_since is not None else 0.0
        low_held = (ts_mono - self._low_since) if self._low_since is not None else 0.0

        # State transitions
        if self.state == "NORMAL":
            if risk_score >= 45.0:
                self.state = "OBSERVATION"
                self.active_event_uid = f"evt_{uuid.uuid4().hex[:10]}"
                self.peak_score = risk_score
                self._notified_levels_for_uid.clear()

        if self.state == "OBSERVATION":
            self.peak_score = max(self.peak_score, risk_score)
            if alarm_held >= self.alarm_hold_sec:
                self.state = "ALARM"
            elif warn_held >= self.warning_hold_sec:
                self.state = "WARNING"
            elif risk_score < 40.0 and low_held >= 2.0:
                self.resolve_all()

        elif self.state == "WARNING":
            self.peak_score = max(self.peak_score, risk_score)
            if alarm_held >= self.alarm_hold_sec:
                self.state = "ALARM"
            elif low_held >= self.recovery_hold_sec:
                self.state = "RECOVERY"
                self._low_since = ts_mono

        elif self.state == "ALARM":
            self.peak_score = max(self.peak_score, risk_score)
            if low_held >= self.recovery_hold_sec:
                self.state = "RECOVERY"
                self._low_since = ts_mono

        elif self.state == "RECOVERY":
            if warn_held >= self.warning_hold_sec:
                self.state = "WARNING"
            elif risk_score < 40.0 and low_held >= 5.0:
                self.resolve_all()

        should_notify = False
        if self.state in ("WARNING", "ALARM") and self.active_event_uid is not None:
            if self.state not in self._notified_levels_for_uid:
                key = (track_id, f"{behavior_label}:{self.state}")
                last_t = self._last_notify_by_key.get(key, -1e9)
                if (ts_mono - last_t) >= self.cooldown_sec:
                    should_notify = True
                    self._notified_levels_for_uid.add(self.state)
                    self._last_notify_by_key[key] = ts_mono

        return EventDecision(
            event_uid=self.active_event_uid,
            alert_level=self.state,
            event_type=behavior_label,
            risk_score=round(risk_score, 2),
            should_notify=should_notify,
            should_sound_siren=(self.state == "ALARM"),
            reason_code=f"BEHAVIOR_{self.state}",
        )

    def trigger_immediate_hardware_event(
        self,
        ts_mono: float,
        is_armed: bool,
        hardware_event: str,
    ) -> EventDecision:
        """
        Independent physical event path:
        - PANIC: always fires ALARM immediately regardless of armed mode or behavior cooldown!
        - DOOR_OPEN: fires UNEXPECTED_DOOR_OPEN ALARM if ARMED; normal status update if DISARMED.
        """
        ev = hardware_event.upper()
        if ev == "PANIC":
            uid = f"evt_panic_{uuid.uuid4().hex[:8]}"
            self.state = "ALARM"
            self.active_event_uid = uid
            self.peak_score = 100.0
            return EventDecision(
                event_uid=uid,
                alert_level="ALARM",
                event_type="PANIC",
                risk_score=100.0,
                should_notify=True,
                should_sound_siren=True,
                reason_code="IMMEDIATE_PANIC_OVERRIDE",
            )

        if ev in ("DOOR_OPEN", "DOOR_BREACH", "UNEXPECTED_DOOR_OPEN"):
            if not is_armed:
                return EventDecision(
                    event_uid=None,
                    alert_level="NORMAL",
                    event_type="DOOR_OPEN",
                    risk_score=0.0,
                    should_notify=False,
                    should_sound_siren=False,
                    reason_code="DOOR_OPEN_WHILE_DISARMED",
                )
            key = (None, "UNEXPECTED_DOOR_OPEN")
            last_t = self._last_notify_by_key.get(key, -1e9)
            # Short 3.0s reed-switch bounce dedup window (does NOT share behavior 30s cooldown)
            should_notify = (ts_mono - last_t) >= 3.0
            if should_notify:
                self._last_notify_by_key[key] = ts_mono
            uid = f"evt_door_{uuid.uuid4().hex[:8]}"
            self.state = "ALARM"
            self.active_event_uid = uid
            self.peak_score = 100.0
            return EventDecision(
                event_uid=uid,
                alert_level="ALARM",
                event_type="UNEXPECTED_DOOR_OPEN",
                risk_score=100.0,
                should_notify=should_notify,
                should_sound_siren=True,
                reason_code="PHYSICAL_MC38_OPEN_WHILE_ARMED",
            )

        return EventDecision(None, self.state, ev, 0.0, False, False, "UNHANDLED_HW_EVENT")
