"""Closed-loop interception after the four-ball opening. Clock is local to handoff.
The field supplies geometry to the virtual sensors and to the independent
scorer. Decisions get the resulting detections, odometry and joint feedback.
"""

import math
from collections import deque
from dataclasses import asdict, dataclass, replace

import numpy as np
from fast_four_ball import BASE_Z, blue_name, opposite
from pickup_descent_gate import Odom, Pose
from scipy.interpolate import CubicHermiteSpline

from tools.localization.core import rotate

from .approach import (
    ACQUIRE,
    DIRECT_END,
    DIRECT_GATE,
    END,
    EXIT,
    GATE,
    R_PICK,
    SCAN_END,
    Route,
    bypass,
    first_returns,
    fit_cue,
    observe,
    scan_path,
)
from .arm import DT
from .bench import GENERATION
from .intercept import MovingArm, MovingFeedback, RunningPickup
from .sequence import AGE, CARRY, DWELL, POS, SPEED, Exposure
from .vision import camera_exposure

NAMES = tuple(f"Red{n:02d}" for n in range(1, 16))
TARGET = "Red03"
IDX = NAMES.index(TARGET)


def world(xyz, blue):
    return np.array(opposite(xyz) if blue else xyz)


def display_name(index, blue):
    return blue_name(index) if blue else index


@dataclass(frozen=True)
class Options:
    seed: int = 42
    latency: float = 0.05
    phase: float = 0.0
    noise: float = 0.0005
    scan_noise: float = 0.002
    loss: float = 0.05
    fault: str = ""
    spin: float = 0.53
    bearing: float = -77.0
    direct: bool = False


def photograph(arm, eye, blue, stamp, before, after, xyz, tracked, options, rng, shift=0.0):
    s0, q0 = before
    s1, q1 = after
    pose = q0 + (q1 - q0) * ((stamp - s0) / (s1 - s0))
    tip = arm.robot.tip(pose[3:])
    center = np.r_[rotate(tip[:2], pose[2]) + pose[:2], BASE_Z + tip[2] - shift]
    gap = center[2] - arm.robot.radius
    if eye is None:
        # A separate position-noise benchmark, with an ideal lift observation.
        floor = [
            p[:2] + rng.normal(0.0, options.noise, 2)
            for p in xyz
            if abs(p[2] - arm.robot.radius) < 0.002 and np.linalg.norm(p[:2] - center[:2]) < 0.125
        ]
        raised = gap >= 0.016 and np.linalg.norm(xyz[IDX] - center) < 0.0045
        if options.fault == "occlusion" and stamp >= ACQUIRE + 0.80:
            floor = []
        if options.fault == "ambiguous" and stamp >= ACQUIRE + 0.80:
            floor.append(center[:2] + [0.065, 0.0])
        return Exposure(stamp, GENERATION, tuple(floor), center[:2], gap, bool(raised)), None
    # Render actual world coordinates even on blue, with the entire same-colour set.
    scene = {display_name(n, blue): world(p, blue) for n, p in zip(NAMES, xyz)}
    actual = world(pose, blue)
    if blue:
        actual[2] += math.pi
    image, path = eye.shoot(arm.robot, actual, scene)
    history = [Odom(t, GENERATION, Pose(*p[:3])) for t, p in (before, after)]
    joints = [(t, GENERATION, p[3:]) for t, p in (before, after)]
    frame = camera_exposure(
        arm.robot,
        image,
        "blue" if blue else "red",
        stamp,
        history,
        joints,
        GENERATION,
        tracked=tracked,
        seat_shift=shift,
    )
    return frame, path.name


def run(
    plant,
    robot,
    start,
    core,
    *,
    eye=None,
    options=Options(),
    audit=None,
    trace=None,
    residual=None,
    departure=None,
):
    """One request. Termination is latched. The simulation ends at the first fault."""
    blue = plant.blue
    arm = MovingArm(robot, start, core)
    drive = plant.drive
    arm.seat_shift = drive.shift if drive else 0.0
    # The camp handoff is already in URDF coordinates. Its height above
    # seating decreases by exactly the change of datum at the catcher.
    arm.initial_gap -= arm.seat_shift
    history = deque(maxlen=5)
    rng = np.random.default_rng(options.seed)
    scan = scan_path(start)
    cue = route = pickup = None
    scans = []
    shots = 0
    pending = deque()
    phase = "scan"
    events = [(0.0, phase)]
    score = {
        "success": False,
        "target": display_name(TARGET, blue),
        "options": asdict(options),
        "rgb": eye is not None,
        "events": events,
        "reason": None,
    }
    dwell = []
    min_speed = math.inf
    peak_error = peak_relative = 0.0
    last = arm.pose
    previous_xyz = None
    previous_tip = arm.tip
    last_image = None
    direct = False
    gate, end = GATE, END
    for i in range(round(END / DT) + 1):
        now = round(i * DT, 6)
        pose = arm.pose
        if drive:
            arm.dock, arm.twist = drive.state()
            pose = np.r_[arm.dock, drive.upper.position()[:3]]
            arm.tip = drive.tip()
            drive.peak_fk = max(
                drive.peak_fk, float(np.linalg.norm(arm.tip - arm.fk(pose[3:]) + [0.0, 0.0, drive.shift]))
            )
            arm.vxy = (arm.tip[:2] - previous_tip[:2]) / DT if i else np.zeros(2)
            history.append((now, arm.dock, arm.twist))
        xyz, vel = plant.state()
        target = xyz[IDX]
        if audit is not None:
            why = audit.check(last, pose, xyz, now, plant.held)
            if why:
                score["reason"] = why
                break
        if now >= ACQUIRE and not direct and not score.get("raised_s"):
            min_speed = min(min_speed, float(np.linalg.norm(arm.twist[:2])))
        # Raw range rendering needs the sphere state, but the cue fitter
        # receives only anonymous, deskewed candidate points.
        beam_start = 0.75 + len(scans) * 0.025
        if beam_start + 0.01251 <= now <= SCAN_END:
            view = CubicHermiteSpline(*map(np.asarray, zip(*history))) if drive else scan
            args = first_returns(
                view,
                beam_start,
                xyz - vel * (now - beam_start),
                vel,
                plant.baskets,
                rng,
                options.scan_noise,
                options.loss,
            )
            if options.fault == "no_lidar" or not np.isfinite(args[0]).any():
                score["reason"] = "missing_scan"
                break
            hits = observe(view, beam_start, *args)
            if options.fault == "no_candidate":
                hits = []  # valid wall returns, no matching ball
            scans.append(hits)
        if now == SCAN_END:
            cue = fit_cue(scans)
            score["scans"] = len(scans)
            direct = options.direct or cue is None
            if cue is not None:
                score["cue"] = {
                    "xy": cue.xy.tolist(),
                    "velocity": cue.velocity.tolist(),
                    "stamp": cue.stamp,
                    "frames": cue.frames,
                    "rms_mm": 1000 * cue.rms,
                }
            if direct:
                route = bypass()
                phase = "direct"
            else:
                route = Route(
                    scan, cue, robot.reach0 + R_PICK, robot.side, spin=options.spin, bearing=options.bearing
                )
                if departure is not None:
                    route, gate, metrics = departure(route)
                    end = round(gate + (END - GATE), 6)
                    if not EXIT < gate <= GATE or abs(round(end / DT) * DT - end) > 1e-7:
                        raise ValueError("invalid simulated departure clock")
                    score["departure"] = metrics
                pickup = RunningPickup(cue.at(ACQUIRE), GENERATION, deadline=4.0)
                phase = "approach"
            events.append((now, phase))
        path = route if route is not None else scan
        ref = None
        frame = None
        error = float(np.linalg.norm(arm.tip[:2] - target[:2]))
        # Compare displacements over the *same* control interval. The ball's
        # final solver velocity is instantaneous, unlike the tip difference.
        measured = (target[:2] - previous_xyz[IDX, :2]) / DT if previous_xyz is not None else vel[IDX, :2]
        relative = float(np.linalg.norm(arm.vxy - measured))
        if direct and now >= DIRECT_GATE and phase != "bypass":
            phase = "bypass"
            events.append((now, phase))
        if now >= ACQUIRE and not direct:
            if now == ACQUIRE:
                score["cue_error_mm"] = float(1000 * np.linalg.norm(cue.at(now) - target[:2]))
            stamp = ACQUIRE + options.phase + shots / 30
            if stamp <= now + 1e-9:
                stamp = min(now, stamp)
                observed = xyz + (previous_xyz - xyz) * ((now - stamp) / DT)
                shot, image = photograph(
                    arm,
                    eye,
                    blue,
                    stamp,
                    (now - DT, last),
                    (now, pose),
                    observed,
                    pickup.track.ready,
                    options,
                    rng,
                    drive.shift if drive else 0.0,
                )
                pending.append((stamp + options.latency, shot))
                if trace is not None:
                    trace["camera"].append(
                        {
                            "t": stamp,
                            "file": image,
                            "raised": shot.raised,
                            "points": [p.tolist() for p in shot.points],
                        }
                    )
                shots += 1
            if pending and pending[0][0] <= now + 1e-9:
                _, frame = pending.popleft()
                last_image = frame.stamp
            if not pickup.finished:
                gen = (2, 1, 0) if options.fault == "generation" and now >= ACQUIRE + 0.85 else GENERATION
                safe = not (options.fault == "stop" and now >= ACQUIRE + 0.85)
                fb = MovingFeedback(
                    arm.tip[:2],
                    arm.vxy,
                    arm.tip[2] - robot.radius,
                    gen,
                    0.010,
                    False,
                    safe,
                    pose=arm.dock,
                    twist=arm.twist,
                    stamp=now,
                )
                left = max(0.0, DWELL - (now - pickup.events[-1][0])) if phase == "seat" else DWELL
                ref = pickup.tick(
                    now,
                    fb,
                    frame,
                    lambda xy, v, z, plan=route, window=left: arm.future(plan, xy, v, z, window),
                )
                if pickup.phase in ("acquire", "align") and now + arm.descent_time(fb.gap) + DWELL > EXIT:
                    pickup.stop(now, "arc_end")
                    ref = None
                if pickup.phase != phase:
                    phase = pickup.phase
                    events.append((now, phase))
                    if phase == "descend":
                        score["descent_s"] = now
                    if phase == "seat":
                        score.update(
                            contact_s=now,
                            contact_body_m_s=float(np.linalg.norm(arm.twist[:2])),
                            contact_yaw_rad_s=float(arm.twist[2]),
                            contact_ball_m_s=float(np.linalg.norm(vel[IDX, :2])),
                            contact_xy_m=target[:2].tolist(),
                            contact_error_mm=1000 * error,
                        )
                    # The plant independently tests actual slip and seating
                    # for the entire dwell. No result goes to the controller.
                    if (
                        phase == "probe"
                        and len(dwell) >= round(DWELL / DT)
                        and all(dx <= POS and dv <= SPEED and dz <= 0.001 for dx, dv, dz in dwell)
                        and options.fault != "empty"
                    ):
                        plant.catch(arm.tip, pose)
                    if phase == "carried":
                        score["raised_s"] = now
                        score["raised_mm"] = float(1000 * (target[2] - robot.radius))
                if pickup.reason:
                    score["reason"] = pickup.reason
                # Optional offline experiment. Only XY velocity feedforward
                # can change, after all the original authorization checks.
                if residual is not None and ref is not None and phase in ("align", "descend"):
                    dv = np.asarray(residual(now, fb, ref, pose[3], phase), dtype=float)
                    if dv.shape != (2,) or not np.isfinite(dv).all() or np.linalg.norm(dv) > 0.020001:
                        score["reason"] = "invalid_residual"
                        break
                    ref = replace(ref, velocity=ref.velocity + dv)
                if phase in ("descend", "seat", "probe") and not plant.held:
                    peak_error = max(peak_error, error)
                    peak_relative = max(peak_relative, relative)
                if phase == "seat":
                    dwell.append((error, relative, abs(arm.tip[2] - target[2])))
            if pickup.phase == "carried":
                if (
                    last_image is None
                    or now - last_image > AGE
                    or (frame and not frame.raised)
                    or abs(arm.tip[2] - robot.radius - CARRY) > 0.003
                ):
                    score["reason"] = "carry_lost"
                ref = arm.carry(pickup.grip_local)
                if now >= gate and phase != "enter":
                    phase = "enter"
                    events.append((now, phase))
        if trace is not None:
            trace["frames"].append(
                {
                    "t": now,
                    "pose": pose.tolist(),
                    "tip": arm.tip.tolist(),
                    "balls": xyz.tolist(),
                    "phase": phase,
                    "held": plant.held,
                    "velocity": arm.twist.tolist(),
                    "wheels": drive.wheels() if drive else None,
                    "velocity_ball": vel[IDX].tolist(),
                    "tip_velocity": arm.vxy.tolist(),
                    "estimate": pickup.track.at(now).tolist()
                    if pickup and pickup.track.ready and phase in ("align", "descend", "seat")
                    else None,
                }
            )
        if score["reason"] or now >= (DIRECT_END if direct else end) - 1e-8:
            break
        last = pose
        previous_tip = arm.tip
        previous_xyz = xyz
        arm.move(
            ref,
            path(now + DT),
            path(now + DT, 1),
            compensate=options.fault != "no_compensation",
            bypass=direct,
        )
        plant.advance(last, arm.pose, now, path, phase)
    score.update(
        end_s=now,
        frames=shots,
        final=phase,
        min_body_m_s=None if not np.isfinite(min_speed) else min_speed,
        peak_error_mm=peak_error * 1000,
        peak_relative_mm_s=peak_relative * 1000,
        dwell_count=len(dwell),
        dwell_error_mm=max((v[0] * 1000 for v in dwell), default=None),
        dwell_slip_mm_s=max((v[1] * 1000 for v in dwell), default=None),
        final_ball_m=target.tolist(),
        end_pose=pose.tolist(),
    )
    if audit is not None:
        score["audit"] = audit.summary()
        if (
            not score["reason"]
            and phase in ("enter", "bypass")
            and (
                audit.entry_depth is None
                or audit.entry_depth <= 0
                or audit.minima.get("trench_side", 0.0) <= 0
            )
        ):
            score["reason"] = "entry_incomplete"
    if drive:
        score["wheel_model"] = drive.summary()
    score["bypassed"] = bool(phase == "bypass" and not plant.held and not score["reason"])
    score["success"] = bool(
        phase == "enter"
        and plant.held
        and not score["reason"]
        and score.get("contact_ball_m_s", 0.0) > 0.005
        and min_speed > 0.05
        and target[2] - robot.radius >= CARRY - 0.002
        and score["raised_mm"] >= 99.0
        and peak_error <= POS
        and peak_relative <= SPEED
    )
    return score
