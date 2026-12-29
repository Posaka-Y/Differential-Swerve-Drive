"""Same-stage check of a clear-field possession bid after camera trial 32.

This is a constrained replay, not an autonomous physical robot. The body,
tool and grips follow their references. Supplies and baskets are dynamic
after release. Use one Isaac process per direction.
"""

from __future__ import annotations

import argparse
import ctypes as ct
import json
import math
import sys
from dataclasses import replace
from pathlib import Path

import numpy as np

from .engine import CLEAN, Match
from .geometry import COURSE, STOWED, lane, rotate, transform
from .planner import BASE, PROFILES, Policy
from .rules import END

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "isaac_sim"))
import itertools

import fast_four_ball as fast
from camera_four_ball import Shifted
from four_ball_physx import DT

BID = replace(BASE, name="possession", turn=True, order=(3, 1, 2, 4), supplies=(12, 13, 8, 14, 15))
SHORT = replace(BID, name="near", near=True)
# A single-robot check ends after the fourth retreat. There is no opponent
# to retake from, so the conditional fifth bank is left out of this replay.
SCORE = Policy(
    "points", 4, "endgame", "clock", True, 2, near=True, supplies=BID.supplies, recorded="recorded"
)
ARM_PHASE = {
    "grip": "close_on_rim",
    "raise": "lift_front",
    "lower": "lower_front",
    "release_grip": "release_rim",
    "stow": "stow_with_supply",
    "over_front": "catcher_over_front",
    "retract_front": "stow_arm",
    "pregrasp": "pregrasp",
}


def drive_sample(action, times):
    """Reconstruct synchronized rest-to-rest segments with the event solver's durations."""
    rows = np.array(action["path"], dtype=float)
    rows[:, 0] *= action["duration"]
    rows[:, 3] = np.unwrap(np.deg2rad(rows[:, 3]))
    if action["name"] == "enter":
        # This is a time series from diamond_planner, not a list of stops.
        return np.column_stack([np.interp(times, rows[:, 0], v) for v in rows[:, 1:].T])
    out = np.tile(rows[0, 1:], (len(times), 1))
    for a, b in itertools.pairwise(rows):
        delta = b[1:] - a[1:]
        # Preserve the signed 180° tie, just as math.remainder does in the planner.
        d, angle = np.linalg.norm(delta[:2]), abs(delta[2])
        if max(d, angle) < 1e-10:
            continue
        v = min(COURSE["speed"] / max(d, 1e-10), 1.5 / max(angle, 1e-10))
        acc = min(COURSE["accel"] / max(d, 1e-10), 3.0 / max(angle, 1e-10))
        v = min(v, math.sqrt(acc))
        duration = 1 / v + v / acc
        if duration > b[0] - a[0] + 0.001:
            raise ValueError(f"unsynchronized profile {action['name']}: {duration} vs {b[0] - a[0]}")
        t = np.clip((times - a[0]) * duration / (b[0] - a[0]), 0, duration)
        progress = np.where(
            t < v / acc,
            acc * t * t / 2,
            np.where(t < duration - v / acc, v * t - v * v / (2 * acc), 1 - acc * (duration - t) ** 2 / 2),
        )
        out += progress[:, None] * delta
    return out


def joints(robot, action, side, q, times):
    name, i = action["name"], action["i"]
    out = np.tile(q, (len(times), 1))
    stowed = np.array(lane(side, 0)["arm_routes"]["pregrasp"][0][:3])
    catch = None
    if name == "pickup":
        x, y, a = rotate(side, action["path"][0][1:])
        a = math.remainder(a, 360)
        dock = np.array([x, y, math.radians(a)])
        ball = robot.field.supplies[f"Red{action['ball']:02d}"]
        floor = robot.solve(dock, ball, robot.z_floor, stowed[0])
        plan = fast.Timeline([*dock, *stowed])
        _, end = fast.fetch_moves(plan, 0, dock, floor, (0, 0, 0.20))
        catch = end + fast.CATCH_S
        finish = fast.carry_moves(plan, catch, dock, stowed, (0.65,))
        # End-plant routes can finish slightly earlier. Keep the same slot
        # as the original pickup and hold at rest for its last 30-65 ms.
        if not -0.001 <= action["duration"] - finish <= 0.066:
            raise ValueError("pickup duration mismatch")
        return plan.sample(times)[:, 3:], int(np.searchsorted(times, catch))
    if name == "camp_stow":
        route = [np.r_[q, 0.0], np.r_[stowed, 0.0]]
    elif name in ARM_PHASE:
        route = lane(side, i)["arm_routes"][ARM_PHASE[name]]
    else:
        return out, catch
    if len(route) != 2 or np.linalg.norm(np.array(route[0][:3]) - q) > 0.0001:
        raise ValueError(f"wrong arm handoff at {name}: {q}, {route[0]}")
    lib = robot.lib
    start, end = (robot.Pose(*v) for v in route)
    if not lib.arm_segment_clear(start, end):
        raise ValueError("self interference in " + name)
    elapsed = action["duration"] - (0.74 if name in ("grip", "release_grip") else 0)
    for j, t in enumerate(times):
        sample = robot.Pose()
        if not lib.arm_segment_sample(
            start, end, elapsed, max(0.0, t - (0.74 if name == "release_grip" else 0.0)), ct.byref(sample)
        ):
            raise ValueError("F405 segment sampling failed")
        out[j] = sample.array()[:3]
    return out, catch


def clock_map(times, angles, profile, loaded=False):
    """Stretch the shared time base at the maximum per-axis speed, never speed up."""
    if times[0] != 0 or len(times) != len(angles):
        raise ValueError("invalid sample grid")
    prefix = "loaded_" if loaded else ""
    a, z, r = np.diff(angles, axis=0).T
    dt = np.maximum.reduce(
        (
            np.diff(times),
            np.abs(a) / profile["theta_rad_s"],
            z * 1000 / profile[prefix + "up_mm_s"],
            -z * 1000 / profile[prefix + "down_mm_s"],
            np.abs(r) * 1000 / profile["r_mm_s"],
        )
    )
    return np.r_[0.0, np.cumsum(dt)]


class SlowerOpening:
    """Apply the rate envelope to the complete concurrent opening, including events."""

    def __init__(self, source, events, profile):
        self.start = source.start
        end = max(e["t"] for e in events) + fast.FALL_S
        times = np.arange(0, end + DT, DT)
        self.pose = source.sample(times)
        self.clock = clock_map(times, self.pose[:, 3:], profile)
        self.events = [{**e, "t": float(np.interp(e["t"], times, self.clock))} for e in events]

    def sample(self, t, lag=(0.0, 0.0, 0.0)):
        if any(lag):
            raise ValueError("lag and time dilation must be evaluated separately")
        return np.column_stack([np.interp(t, self.clock, v) for v in self.pose.T])


def trajectory(robot, action, side, q, policy):
    name = action["name"]
    if policy.recorded and (name in ARM_PHASE or name in ("pickup", "camp_stow")):
        # Recreate the original F405 interpolation, then stretch the pose grid
        # without changing geometry. Recheck times independently of the 20 ms
        # factors used in the strategy tournament.
        dt = action["duration"] / policy.factors[name]
        t0 = np.minimum(np.arange(math.ceil(dt / DT - 1e-7) + 1) * DT, dt)
        angles, grip = joints(robot, {**action, "duration": dt}, side, q, t0)
        clock = clock_map(t0, angles, PROFILES[policy.recorded], name in ("raise", "lower"))
        t = np.arange(1, math.ceil(clock[-1] / DT - 1e-7) + 1) * DT
        arm = np.column_stack([np.interp(t, clock, col) for col in angles.T])
        if grip is not None:
            grip = int(np.searchsorted(t, clock[grip]))
        if any(
            np.linalg.norm(np.subtract(a[1:], b[1:])) > 1e-6 for a, b in itertools.pairwise(action["path"])
        ):
            raise ValueError("expected stationary arm action")
        return drive_sample(action, t), arm, grip, t
    n = math.ceil(action["duration"] / DT - 1e-7)
    times = np.minimum(np.arange(1, n + 1) * DT, action["duration"])
    arm, capture = joints(robot, action, side, q, times)
    return drive_sample(action, times), arm, capture, times


def world_point(p, blue):
    return np.array(fast.opposite(p) if blue else p)


def follow(physics, tensor, robot, last, trace, blue, policy=BID):
    from camp_deposit_bench import yaw_matrix

    side = int(blue)
    game = Match(policy, None, 0, side, CLEAN, True)
    expected = game.play()
    points_run = bool(policy.recorded)
    if (not expected["early"] and not points_run) or expected["winner"] != side:
        raise RuntimeError("No completed plan")
    if points_run and expected["players"][side]["abcd"] != [5, 5, 80, 10]:
        raise RuntimeError("Expected four released fronts with two extra supplies")
    fronts = [tensor.create_rigid_body_view(f"/World/Field/Baskets/Front{j + 1}") for j in range(4)]
    if any(f.count != 1 for f in fronts):
        raise RuntimeError("front missing")
    q = last[3:].copy()
    target_balls = {}
    events = []
    carried = None
    start = trace[-1]["t_s"]
    moves = game.moves[side]
    planned_start = next(k["end"] for k in moves if k["name"] == "camp_settle")
    if abs(start - planned_start) > 0.05:
        raise ValueError("Opening does not meet planned handoff")
    placements = []
    previous = rotate(side, [last[0], last[1], math.degrees(last[2])])
    peak = 0.0
    steps = 0
    contacts = []
    inside = True
    peak_stored_offset = 0.0
    for action in moves:
        if action["end"] <= planned_start + 1e-6:
            continue
        name, i = action["name"], action["i"]
        first = action["path"][0][1:]
        if (
            math.dist(previous[:2], first[:2]) > 0.001
            or abs(math.remainder(previous[2] - first[2], 360)) > 0.01
        ):
            raise RuntimeError(f"discontinuous {name} {previous} => {first}")
        previous = action["path"][-1][1:]
        body, arm, capture, times = trajectory(robot, action, side, q, policy)
        n = len(times)
        q = arm[-1].copy()
        if name == "raise":
            f = fronts[i].get_transforms()[0].copy()
            nominal = np.array([3.5, lane(side, i)["y"], 0.0])
            miss = float(np.linalg.norm(f[:3] - world_point(nominal, blue)))
            if miss > 0.005:
                raise ValueError(f"Front{i + 1} moved {miss * 1000:.1f} mm before grasp")
            contacts.append(miss)
            carried = f.copy()
        if name == "front_settle":
            if physics.held is None:
                raise ValueError("no additional supply")
            basket = fronts[i].get_transforms()[0].copy()
            point = physics.point_in_basket(physics.held, basket)
            gap = point[2] - physics.radius - physics.height
            if gap <= 0 or np.linalg.norm(point[:2]) + physics.radius >= physics.rim:
                raise ValueError("release misses rim")
            target_balls[i] = physics.held
            events.append(
                {
                    "front": i + 1,
                    "ball": fast.blue_name(physics.held) if blue else physics.held,
                    "release_s": start + steps * DT,
                    "vertical_mm": float(gap * 1000),
                    "radial_mm": float((physics.rim - physics.radius - np.linalg.norm(point[:2])) * 1000),
                }
            )
            physics.held = None
        for j, ((x, y, yaw), angles) in enumerate(zip(body, arm)):
            if carried is not None:
                g = lane(side, i)
                z = angles[1] - g["arm_routes"]["lift_front"][0][1]
                xy = rotate(side, (x, y))
                carried[:3] = world_point(
                    [xy[0] + 3.5 - g["grasp"][0], xy[1] + g["y"] - g["grasp"][1], max(0, z)], blue
                )
                if not game.board.fronts[i].in_trench(carried[:2]):
                    raise ValueError("carried basket outside the lane")
                fronts[i].set_transforms(carried[None, :], physics.indices)
                fronts[i].set_velocities(physics.zero_velocity, physics.indices)
            if physics.held or capture == j:
                tip = yaw_matrix(yaw) @ robot.tip(angles) + [x, y, fast.BASE_Z]
            else:
                tip = None
            if capture == j:
                physics.catch(f"Red{action['ball']:02d}", tip)
            physics.step(tip)
            steps += 1
            if steps % 10 == 0 or j == n - 1:
                baskets = [v.get_transforms()[0].copy() for v in fronts]
                camp = physics.basket_pose()
                if not all(physics.inside(k, camp) for k in fast.TARGETS):
                    raise ValueError(f"camp supply lost during {name}")
                for number, ball in target_balls.items():
                    if number == i and name == "front_settle" and times[j] < 0.6:
                        continue
                    if not physics.inside(ball, baskets[number]):
                        raise ValueError(f"Front{number + 1} failed containment during {name}")
                    goal = rotate(side, lane(side, number)["target"])
                    peak_stored_offset = max(peak_stored_offset, math.dist(goal, baskets[number][:2]))
                if carried is not None:
                    peak = max(peak, float(np.linalg.norm(carried[:3] - baskets[i][:3])))
                trace.append(
                    {
                        "t_s": round(start + steps * DT, 4),
                        "phase": name,
                        "pose": [float(x), float(y), float(yaw), *angles.tolist()],
                        "held": (fast.blue_name(physics.held) if blue else physics.held)
                        if physics.held
                        else None,
                        "fronts": [v.tolist() for v in baskets],
                        "basket": camp.tolist(),
                        "balls": {
                            (fast.blue_name(k) if blue else k): v.get_transforms()[0, :3].tolist()
                            for k, v in physics.balls.items()
                        },
                    }
                )
        if name == "lower":
            carried = None
        if name == "release_grip":
            placements.append({"front": i + 1, "release_s": round(start + steps * DT, 3)})
        if name == "front_settle":
            events[-1]["confirmed_s"] = start + steps * DT
            print(f"Stored in front {i + 1} at {start + steps * DT:.3f}s", flush=True)
    gaps = []
    for i, view in enumerate(fronts):
        g = lane(side, i)
        center = view.get_transforms()[0]
        x, y = rotate(side, center[:2])
        gaps.append(min(x - g["head"][0], g["head"][1] - x, y - g["min_y"], g["max_y"] - y) - physics.rim)
        if i in target_balls:
            inside &= physics.inside(target_balls[i], center)
    inside &= len(target_balls) == (2 if points_run else 4) and len({x["front"] for x in placements}) == 4
    x, y, yaw = rotate(side, previous)
    back = max(a for a, b in transform((x, y, yaw), STOWED))
    retreat = lane(side, 0)["head"][0] - back
    t = start + steps * DT
    return {
        "success": bool(t < END and inside and min(gaps) > 0 and retreat > 0),
        "route": policy.name,
        "time_s": t,
        "expected_s": moves[-1]["end"],
        "opening_s": start,
        "placements": placements,
        "target_points": expected["players"][side]["points"],
        "front_margin_mm": [float(x * 1000) for x in gaps],
        "exit_mm": retreat * 1000,
        "stored": events,
        "initial_center_miss_mm": [x * 1000 for x in contacts],
        "peak_held_deviation_mm": peak * 1000,
        "peak_stored_offset_mm": peak_stored_offset * 1000,
        "same_stage": True,
        "kinematic_body_and_grips": True,
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--library", type=Path, required=True)
    ap.add_argument("--blue", action="store_true")
    ap.add_argument("--output", type=Path, required=True)
    ap.add_argument("--original-floor", action="store_true")
    ap.add_argument("--near", action="store_true", help="take R12/R08 from the trench side")
    ap.add_argument("--points", action="store_true", help="12/17 Z speed sensitivity, two extra supplies")
    args = ap.parse_args()
    if args.points and args.near:
        ap.error("--points already uses the short approach")
    trial = json.loads((HERE / "fixtures/trials.json").read_text())[0]["replay"]
    line = fast.Timeline(trial["start"])
    line.moves = trial["moves"]
    balls = {k: v for k, v in trial["balls"].items() if k not in fast.PUSHED}
    fast.MARGIN = np.zeros(3)  # same audit convention as camera_four_ball run
    args.output.mkdir(parents=True)
    from functools import partial

    motion = Shifted(line, trial["errors"])
    policy = SCORE if args.points else SHORT if args.near else BID
    events = trial["events"]
    if args.points:
        motion = SlowerOpening(motion, events, PROFILES[policy.recorded])
        events = motion.events
    fast.simulate(
        args.library,
        motion,
        events,
        args.output,
        balls,
        blue=args.blue,
        plane=not args.original_floor,
        after_opening=partial(follow, policy=policy),
    )


if __name__ == "__main__":
    main()
