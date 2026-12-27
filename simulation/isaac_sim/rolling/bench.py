"""Pair a rolling sphere with a virtual RGB-guided pickup.

The plant is the only owner of the ball truth. After an in-tolerance dwell,
an ideal constraint attaches the sphere, conserving the XY residual. The
controller cannot read the constraint. It must observe a test lift.
"""

from collections import deque
from dataclasses import asdict, dataclass
from functools import partial

import numpy as np
from perception.occluded_ball import RADIUS_M
from pickup_descent_gate import Odom, Pose

from .arm import DT, Arm
from .sequence import DWELL, OBSERVE_S, POS, SPEED, Exposure, Feedback, Pickup
from .vision import camera_exposure

GENERATION = (1, 0, 0)


@dataclass(frozen=True)
class Case:
    vx: int = 30  # mm/s, away from the chassis
    vy: int = 0
    decel: float = 0.0  # mm/s²
    latency: float = 0.050
    phase: float = 0.0
    fps: float = 30.0
    noise: float = 0.0  # per-component Gaussian sigma [mm]
    bias: tuple = (0.0, 0.0)  # camera/arm registration error [mm]
    offset: tuple = (0.0, 0.0)  # initial offset from nominal [mm]
    radius: float | None = None  # URDF R [m]
    fixed: bool = False
    slow: bool = False
    span: float | None = None
    seed: int = 0
    color: str = "red"
    fault: str = ""
    hover: float = 0.075


class Sphere:
    def __init__(self, case, start_xy, archive):
        self.case = case
        self.origin = start_xy + 0.001 * np.asarray(case.offset)
        self.v0 = np.array([case.vx, case.vy]) * 0.001
        self.track = None
        if archive is not None:
            self.track = archive[f"{case.vx}_{case.vy}"]
            self.dt = float(archive["dt"])
        self.attached = self.seated = False
        self.grip_time = None
        self.residual = np.zeros(2)
        self.release = None

    def motion(self, t):
        if self.track is not None:
            i = t / self.dt
            a = int(i)
            if a + 1 >= len(self.track):
                raise ValueError("passive trace exhausted")
            row = self.track[a] + (i - a) * (self.track[a + 1] - self.track[a])
            return self.origin + row[:2], row[3:5], row[2]
        speed = np.linalg.norm(self.v0)
        rate = self.case.decel * 0.001 / speed if speed else 0.0
        t = min(t, 1 / rate) if rate else t
        if self.case.fault == "brake" and t >= 0.62:
            return self.origin + self.v0 * 0.62, np.zeros(2), RADIUS_M
        return self.origin + self.v0 * t * (1.0 - 0.5 * rate * t), self.v0 * (1.0 - rate * t), RADIUS_M

    def truth(self, t, tip):
        if self.release is not None and t >= self.release[0]:
            stamp, start = self.release
            return np.array([*start[:2], max(RADIUS_M, start[2] - 4.905 * (t - stamp) ** 2)])
        if self.grip_time is not None and t >= self.grip_time:
            return tip + [*self.residual, 0.0]
        xy, _, z = self.motion(t)
        return np.array([*xy, z])

    def seat(self, now, dwell, tip, ball):
        self.seated = len(dwell) >= round(DWELL / DT) and all(
            e <= POS and s <= SPEED and h <= 0.001 for e, s, h in dwell
        )
        self.attached = self.seated and self.case.fault != "empty"
        self.grip_time = now if self.attached else None
        self.residual = ball[:2] - tip[:2]


def exposure(case, arm, t, q, ball, rng, eye, joints, tracked):
    """Synthesize an exposure. The image path never supplies truth to measure()."""
    tip = arm.fk(q)
    gap = tip[2] - RADIUS_M
    fault = case.fault
    drop = fault == "occlusion" and 0.55 <= t < 0.62
    extra = fault in ("pair", "crossing")
    # Another same-colour ball approaches from the side. The trial
    # should end before contact, so no post-collision model is used.
    separation = 0.068 if fault == "pair" else 0.065 + max(0.68 - t, 0.0) * 0.18
    wrong = fault == "other_color"
    path = None
    if eye is None:
        # Surrogate for the faster parameter sweep; lift is *ideal* here.
        offset = 0.001 * (np.asarray(case.bias) + rng.normal(0.0, case.noise, 2))
        points = [ball[:2] + offset] if ball[2] < RADIUS_M + 0.002 else []
        if extra:
            points.append(ball[:2] + [0.0, separation])
        raised = gap >= 0.016 and np.linalg.norm(ball - tip) < 0.0045
        if drop or wrong:
            points, raised = [], False
    else:
        red = (case.color == "red") != wrong
        name, other = ("Red04", "Red03") if red else ("Blue05", "Blue06")
        # Reset both colour pairs even when reusing a Blender process.
        balls = {k: arm.robot.field.supplies[k] for k in ("Red04", "Red03", "Blue05", "Blue06")}
        if not drop:
            balls[name] = ball
        if extra:
            balls[other] = ball + [0.0, separation, 0.0]
        pose = np.r_[arm.dock, q]
        rgb, path = eye.shoot(arm.robot, pose, balls)
        history = [Odom(s, gen, Pose(*arm.dock)) for s, gen, _ in joints]
        sample = camera_exposure(
            arm.robot,
            rgb,
            case.color,
            t,
            history,
            joints,
            GENERATION,
            bias=0.001 * np.asarray(case.bias),
            tracked=tracked,
        )
        return sample, path
    return Exposure(t, GENERATION, tuple(points), tip[:2], gap, bool(raised)), path


def trial(robot, case, *, archive=None, eye=None, audit=False, trace=None, arm_type=Arm):
    """Return decision and independent plant scores. Exposure and receipt clocks are distinct."""
    if not 0 < case.fps <= 1 / DT or not 0 <= case.phase < 1 / case.fps or case.latency < 0:
        raise ValueError("invalid camera timing")
    if case.color not in ("red", "blue") or case.decel < 0 or case.noise < 0:
        raise ValueError("invalid ball or noise configuration")
    # Pre-positioning is a test condition. The sequencer does not know
    # the ball's velocity or use it to choose its starting configuration.
    r0 = case.radius if case.radius is not None else 0.260
    arm = arm_type(robot, r0, case.hover, fixed=case.fixed, slow=case.slow)
    reach = partial(arm.reach, audit=audit)
    sphere = Sphere(case, arm.tip[:2], archive)
    # Long descents amplify minute lateral velocity errors. Collect a
    # longer baseline before committing without extending frame freshness.
    span = case.span if case.span is not None else (0.60 if case.slow else OBSERVE_S)
    run = Pickup(arm.tip[:2], GENERATION, hover=case.hover, deadline=9.0 if case.slow else 3.9, span=span)
    rng = np.random.default_rng(case.seed)
    dwell, pipeline = [], deque()
    previous_q = arm.q.copy()
    shot = n = tick = 0
    score = {
        "case": asdict(case),
        "predicted_mm": None,
        "last_mm": None,
        "contact_s": None,
        "speed_mm_s": None,
        "dwell_mm": None,
        "dwell_mm_s": None,
        "descent_s": None,
    }
    predicted = last = None
    peak_xy = peak_speed = 0.0
    while not run.finished:
        now = tick * DT
        tip = arm.tip
        gap = tip[2] - RADIUS_M
        if sphere.attached and case.fault == "drop" and gap >= 0.045:
            sphere.release = now, sphere.truth(now, tip)
            sphere.attached = False
        ball = sphere.truth(now, tip)
        t_img = case.phase + shot / case.fps
        if t_img <= now + 1e-10:
            t_img = min(now, max(now - DT, t_img))
            q = previous_q + (arm.q - previous_q) * (1.0 - (now - t_img) / DT)
            joints = [(now - DT, GENERATION, previous_q), (now, GENERATION, arm.q)]
            sample, path = exposure(
                case, arm, t_img, q, sphere.truth(t_img, arm.fk(q)), rng, eye, joints, run.track.ready
            )
            pipeline.append((t_img + case.latency, sample))
            if trace is not None:
                trace["camera"].append(
                    {
                        "t": t_img,
                        "file": path.name if path else None,
                        "points": [p.tolist() for p in sample.points],
                        "raised": sample.raised,
                        "gap": sample.gap,
                    }
                )
            shot += 1
        frame = None
        if pipeline and pipeline[0][0] <= now + 1e-10:
            _, frame = pipeline.popleft()
            n += 1
        fault = case.fault if now >= 0.60 else ""
        feedback = Feedback(
            tip[:2],
            arm.vxy,
            gap,
            (2, 0, 0) if fault == "reset" else GENERATION,
            0.003 if fault == "wall" else 0.010,
            stopped=fault != "moving",
            permitted=fault != "stop",
        )
        phase = run.phase
        if phase == "seat":
            arm.seat_left = max(0.0, DWELL - (now - run.events[-1][0]))
        ref = run.tick(now, feedback, frame, reach)
        if run.phase == "descend" and phase != "descend":
            score["descent_s"] = now
            predicted = run.track.at(now + arm.descent_time(gap))
            last = run.track.points[-1][1]
        if run.phase in ("descend", "seat") or phase in ("descend", "seat"):
            _, velocity, _ = sphere.motion(now)
            distance = float(np.linalg.norm(tip[:2] - ball[:2]))
            relative = float(np.linalg.norm(arm.vxy - velocity))
            peak_xy = max(peak_xy, distance)
            peak_speed = max(peak_speed, relative)
        if run.phase == "seat" or phase == "seat":
            dwell.append((distance, relative, abs(tip[2] - ball[2])))
            if phase != "seat":
                score.update(
                    contact_s=now,
                    speed_mm_s=float(np.linalg.norm(velocity) * 1000),
                    predicted_mm=float(np.linalg.norm(predicted - ball[:2]) * 1000),
                    last_mm=float(np.linalg.norm(last - ball[:2]) * 1000),
                )
        if run.phase == "probe" and phase == "seat":
            sphere.seat(now, dwell, tip, ball)
        if trace is not None:
            target = run.track.at(now) if run.track.ready and phase not in ("probe", "lift") else None
            trace["samples"].append(
                {
                    "t": now,
                    "pose": arm.pose.tolist(),
                    "tip": tip.tolist(),
                    "ball": ball.tolist(),
                    "held": sphere.attached,
                    "phase": run.phase,
                    "target": None if target is None else target.tolist(),
                    "stamp": run.last_stamp,
                }
            )
        previous_q = arm.q.copy()
        if ref is not None:
            blocked = arm.step(ref, audit=audit)
            if blocked:
                run.stop(now, blocked)
        tick += 1
    if score["descent_s"] is not None:
        score.update(descent_max_mm=peak_xy * 1000, descent_max_mm_s=peak_speed * 1000)
    if dwell:
        score.update(
            dwell_mm=float(max(d[0] for d in dwell) * 1000), dwell_mm_s=float(max(d[1] for d in dwell) * 1000)
        )
    score.update(
        phase=run.phase,
        reason=run.reason,
        events=run.events,
        frames=n,
        time_s=now,
        seated=sphere.seated,
        attached=sphere.attached,
        success=bool(run.phase == "carried" and sphere.attached and gap >= 0.099),
    )
    return score
