"""Single-use rolling-ball trial. All times in seconds, positions in odom metres.

Only timestamped camera observations, measured tip feedback and a clearance
check enter the sequencer. It has no interface for simulator IDs or truth.
"""

import math
from dataclasses import dataclass

import numpy as np
from ball_pickup import TARGET_MATCH_RADIUS_M
from perception.held_ball import HoldTracker
from pickup_descent_gate import DescentGate

AGE = 0.100
DWELL = 0.200
PROBE = 0.026
CARRY = 0.100
POS = 0.005
SPEED = 0.025
MARGIN = 0.005
OBSERVE_S = 0.45


@dataclass(frozen=True)
class Exposure:
    stamp: float
    generation: tuple
    # Own-colour floor candidates in odom. Empty is a negative observation,
    # distinct from a control tick on which no new image has arrived.
    points: tuple
    tip_xy: np.ndarray  # FK at the same exposure, before delivery latency
    gap: float  # distance above seated height at exposure
    raised: bool = False


@dataclass(frozen=True)
class Feedback:
    xy: np.ndarray
    velocity: np.ndarray
    gap: float
    generation: tuple
    clearance: float
    stopped: bool = True  # chassis stationary, separately established
    permitted: bool = True


@dataclass(frozen=True)
class Reference:
    xy: np.ndarray
    velocity: np.ndarray
    gap: float
    suction: bool


class Track:
    """Short baseline least-squares velocity in odom. Never silently switch balls."""

    def __init__(self, seed, span=OBSERVE_S):
        self.seed = np.asarray(seed, dtype=float)
        if self.seed.shape != (2,) or not np.isfinite(self.seed).all() or not 0.12 <= span <= 1.0:
            raise ValueError("a finite XY seed and 120–1000 ms observation span are required")
        self.span = span
        self.points = []
        self.stamp = None
        self.xy = self.seed
        self.velocity = np.zeros(2)
        self.offsets = []
        self.falling_behind = False
        self.smooth_motion = None
        self.ready = False

    @property
    def baseline(self):
        return self.stamp - self.points[0][0] if self.points else 0.0

    def at(self, t):
        return self.xy + self.velocity * (t - self.stamp)

    def overrun(self, arm, now):
        """Guard against coasting past a ball which has just stopped.

        Look for a sustained lead in the fitted direction, then test the
        stopped-ball hypothesis through the next camera update. The tip
        feedback already includes the travel since exposure.
        """
        speed = np.linalg.norm(self.velocity)
        if not self.falling_behind or speed < 0.005 or len(self.offsets) < 2:
            return False
        direction = self.velocity / speed
        leads = [float(offset @ direction) for offset in self.offsets]
        if min(leads) <= 0:
            return False
        dt = self.stamp - self.points[-2][0]
        if self.smooth_motion is not None:
            speed_at_frame, acceleration = self.smooth_motion
            # Several identical positions can be clearer evidence of an
            # abrupt halt than a polynomial fitted across the change.
            recent = self.points[-4:]
            motion = max(np.linalg.norm(p - recent[0][1]) for _, p in recent[1:])
            stationary = motion <= 0.005 * (self.stamp - recent[0][0])
            if not stationary and speed_at_frame + (now - self.stamp + dt) * acceleration > 0.005:
                return False
        ahead = arm.xy + arm.velocity * dt - self.points[-1][1]
        return float(ahead @ direction) > POS

    def observe(self, frame):
        t = frame.stamp
        if self.stamp is not None and not 0 < t - self.stamp <= AGE:
            return "frame_gap"
        pred = self.at(t) if self.points else self.seed
        if any(np.shape(p) != (2,) or not np.isfinite(p).all() for p in frame.points):
            return "invalid"
        # A second same-colour sphere touching the first can be ~65 mm
        # away. Reject the pair before the contours overlap.
        distances = [(np.linalg.norm(p - pred), p) for p in frame.points]
        close = [p for d, p in distances if d <= 0.075]
        if len(close) > 1:
            return "ambiguous"
        gate = TARGET_MATCH_RADIUS_M if self.points else 0.060
        if not close or np.linalg.norm(close[0] - pred) > gate:
            return "lost"
        if self.ready and np.linalg.norm(close[0] - pred) > POS:
            return "innovation"
        self.points = [(s, p) for s, p in self.points if t - s <= self.span * 4 / 3 + 0.005]
        self.points.append((t, close[0]))
        self.offsets = [*self.offsets[-1:], frame.tip_xy - close[0]]
        self.stamp = t
        times, xy = map(np.asarray, zip(*self.points))
        self.xy = xy[-1]
        if len(times) >= 3:
            dt = times - times.mean()
            velocity = dt @ (xy - xy.mean(axis=0)) / (dt @ dt)
            fitted = xy.mean(axis=0) + velocity * dt[-1]
            if self.ready:
                # A slight change of fitted slope must not become a position
                # step at every exposure. The raw innovation is gated above.
                self.xy = 0.55 * fitted + 0.45 * pred
                self.velocity = 0.55 * velocity + 0.45 * self.velocity
            else:
                self.velocity, self.xy = velocity, fitted
            self.ready = len(times) >= 5 and self.baseline >= 0.12
            if self.ready:
                residual = xy - fitted - np.outer(times - t, velocity)
                if np.linalg.norm(residual, axis=1).max() > 0.0035:
                    return "inconsistent"
                # A noisy edge alone often appears to be slowing down.
                # Require a longitudinal miss against the pre-update forecast,
                # large relative to the observed residuals, before assuming rest.
                direction = self.velocity / max(np.linalg.norm(self.velocity), 1e-9)
                scatter = np.sqrt(np.mean(np.square(residual @ direction)))
                self.falling_behind = (pred - xy[-1]) @ direction > max(POS / 4, 3 * scatter)
                self.smooth_motion = None
                if self.falling_behind and len(times) >= 10:
                    # A ball slowing down smoothly also trails a straight-line
                    # prediction. Compare against a constant-acceleration fit
                    # without the latest measurement before inferring a stop.
                    u = times[:-1] - t
                    design = np.column_stack((np.ones_like(u), u, u * u))
                    along = (xy[:-1] - xy[-1]) @ direction
                    miss, rate, half_accel = np.linalg.lstsq(design, along, rcond=None)[0]
                    if miss <= max(POS / 4, 3 * scatter):
                        self.smooth_motion = rate, 2 * half_accel
        return None


class Pickup:
    """A latched stop requires a new trial. No blind descent or automatic retry."""

    allow_empty_before_lock = False

    def __init__(self, seed, generation, *, hover=0.075, deadline=4.0, span=OBSERVE_S):
        self.track = Track(seed, span)
        self.generation = generation
        self.hover, self.deadline = hover, deadline
        self.gate = DescentGate(vel_tol_mps=SPEED, pos_tol_m=POS, min_margin_m=MARGIN)
        self.hold = HoldTracker()
        self.phase, self.reason = "acquire", None
        self.events = []
        self.last_stamp = self.last_time = self.start = None
        self.lock_xy = None
        self.matched_since = None
        self.centered_since = None
        self.centered_frames = 0
        self.seat_frames = 0

    @property
    def finished(self):
        return self.phase in ("skip", "stop", "carried")

    def _enter(self, now, phase):
        self.phase = phase
        self.events.append((now, phase))

    def stop(self, now, reason):
        if not self.finished:
            self.reason = reason
            self._enter(now, "skip" if self.phase in ("acquire", "align") else "stop")

    def accepts_base(self, now, arm):
        """The stationary bench still requires a stopped chassis."""
        return arm.stopped

    def settled(self, arm, xy, velocity):
        """Pre-descent settling test. The descent gate checks position separately."""
        return np.linalg.norm(arm.velocity - velocity) <= SPEED

    def tick(self, now, arm, frame, check_reach):
        """100 Hz. check_reach(xy, velocity, gap) must cover the descent and seat."""
        if self.finished:
            return None
        if not math.isfinite(now) or (
            self.last_time is not None and not 0 < now - self.last_time <= 0.020001
        ):
            return self.stop(now, "clock")
        if self.start is None:
            self.start = now
            self._enter(now, "acquire")
        self.last_time = now
        if not arm.permitted or not self.accepts_base(now, arm):
            return self.stop(now, "interlock")
        if arm.generation != self.generation or (frame and frame.generation != self.generation):
            return self.stop(now, "generation")
        if not np.isfinite([*arm.xy, *arm.velocity, arm.gap, arm.clearance]).all() or arm.gap < -0.001:
            return self.stop(now, "feedback")
        if arm.clearance < MARGIN:
            return self.stop(now, "clearance")
        if now - self.start > self.deadline:
            return self.stop(now, "timeout")
        if frame:
            if self.last_stamp is not None and frame.stamp <= self.last_stamp:
                return self.stop(now, "non_monotonic")
            if self.last_stamp is not None and frame.stamp - self.last_stamp > AGE:
                return self.stop(now, "frame_gap")
            if (
                not math.isfinite(frame.gap)
                or frame.gap < -0.001
                or np.shape(frame.tip_xy) != (2,)
                or not np.isfinite(frame.tip_xy).all()
            ):
                return self.stop(now, "invalid")
            self.last_stamp = frame.stamp
        if self.last_stamp is None:
            if now - self.start > AGE:
                return self.stop(now, "stale")
            return None
        if not 0 <= now - self.last_stamp <= AGE:
            return self.stop(now, "stale")
        if self.phase in ("probe", "lift"):
            return self._lifting(now, arm, frame)

        if frame:
            # A bounded, high-camera search can consume a fresh empty image
            # while still uncommitted. Never coast through a lost target.
            if self.allow_empty_before_lock and not self.track.points and not frame.points:
                return None
            error = self.track.observe(frame)
            if error:
                return self.stop(now, error)
            # A smooth prediction can keep travelling after a sudden stop.
            # Check the corresponding *unfiltered* ball and tip as well.
            if np.linalg.norm(frame.tip_xy - self.track.points[-1][1]) > POS:
                self.centered_since = None
                self.centered_frames = 0
                if self.phase in ("descend", "seat"):
                    return self.stop(now, "image_error")
            else:
                if self.centered_since is None:
                    self.centered_since = frame.stamp
                self.centered_frames += 1
        if not self.track.ready:
            if self.phase != "acquire":
                return self.stop(now, "lost")
            return None
        if self.phase == "acquire":
            self._enter(now, "align")
        xy, velocity = self.track.at(now), self.track.velocity
        gate = self.gate.update(now, self.track.stamp, frame is not None, [xy], arm.xy, arm.clearance)
        matched = np.linalg.norm(arm.velocity - velocity) <= SPEED
        overrun = self.track.overrun(arm, now)
        if self.phase == "align":
            if not self.settled(arm, xy, velocity):
                self.matched_since = None
            elif self.matched_since is None:
                self.matched_since = now
            if not (
                gate.permit
                and matched
                and self.matched_since is not None
                and not overrun
                and self.centered_frames >= 3
                and self.track.stamp - self.centered_since >= 0.10 - 1e-9
                and now - self.matched_since >= 0.10 - 1e-9
                and self.track.baseline >= self.track.span - 1e-9
            ):
                return Reference(xy, velocity, self.hover, False)
        elif not gate.permit or not matched:
            return self.stop(now, gate.reason if not gate.permit else "rel_speed")
        elif overrun:
            return self.stop(now, "overrun")
        blocked = check_reach(xy, velocity, arm.gap)
        if blocked:
            return self.stop(now, blocked)
        if self.phase == "align":
            self._enter(now, "descend")
        if self.phase == "descend" and arm.gap <= 0.0005:
            self._enter(now, "seat")
        if self.phase == "seat":
            entered = self.events[-1][0]
            if arm.gap > 0.001:
                return self.stop(now, "unseated")
            if frame and frame.stamp > entered and frame.gap <= 0.001:
                self.seat_frames += 1
            if now - entered >= DWELL - 1e-9 and self.seat_frames >= 3:
                self.lock_xy = arm.xy.copy()
                self._enter(now, "probe")
                return Reference(self.lock_xy, np.zeros(2), PROBE, True)
        return Reference(xy, velocity, 0.0, True)

    def _lifting(self, now, arm, frame):
        phase_time = self.events[-1][0]
        if np.linalg.norm(arm.xy - self.lock_xy) > POS:
            return self.stop(now, "lift_alignment")
        if frame and frame.stamp > phase_time and frame.gap >= 0.016:
            if not frame.raised:
                return self.stop(now, "dropped" if self.phase == "lift" else "empty")
            evidence = self.hold.update("raised", frame.stamp)
            if evidence == "raised" and self.phase == "probe" and arm.gap >= PROBE - 0.001:
                self._enter(now, "lift")
            elif (
                self.phase == "lift"
                and evidence == "raised"
                and frame.gap >= CARRY - 0.001
                and arm.gap >= CARRY - 0.001
            ):
                self._enter(now, "carried")
                return None
        return Reference(self.lock_xy, np.zeros(2), PROBE if self.phase == "probe" else CARRY, True)
