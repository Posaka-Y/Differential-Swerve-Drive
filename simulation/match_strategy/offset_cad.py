"""Full projected-envelope and segment checks for shifted front pickups, offline only."""

from __future__ import annotations

import argparse
import json
import math
import sys
from collections import Counter
from pathlib import Path

import numpy as np

from .displaced import PAD, home, look_path, look_time, plus, route
from .geometry import LANES, RIM, WIDTH, pose_between, rotate

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "isaac_sim"))
import itertools

from camp_deposit_bench import HEIGHT, yaw_matrix
from fast_four_ball import TARGETS, blue_name, opposite
from four_ball_physx import BASE_Z
from front_carry import LIFT_M, Leg
from opening_four_ball import Clearance
from plan_arm_tip import Pose
from upper_motion import LINKS

# Horizontal offsets in the west team's local coordinates. Test centres, wall
# placements, front/back edges, a partial placement and moved neutral fronts.
SAMPLES = (
    (0, 0),
    (0, 150),
    (0, -150),
    (0, 300),
    (0, -300),
    (-45, 325),
    (45, -325),
    (45, 325),
    (-45, -325),
    (80, -250),
    (500, 300),
    (1338, -300),
    (1338, 300),
    (2000, -300),
    (2000, 300),
    (2600, -325),
    (2600, 325),
)


def snapshot(trace, blue):
    with trace.open() as f:
        for raw in f:
            row = json.loads(raw)
    if not blue:
        return row
    by_name = {blue_name(f"Red{i:02d}"): f"Red{i:02d}" for i in range(1, 16)}
    return {
        "stored": [by_name[n] for n in row["stored"]],
        "basket": opposite(row["basket"]),
        "balls": {by_name[n]: opposite(v) for n, v in row["balls"].items()},
    }


def check(guard, frame, path, held):
    g = path.g
    pos = np.r_[path.source, 0.0]
    leg = Leg(guard, frame, {"front_xyz_m": pos}, path.index + 1, held)
    baskets = np.vstack((leg.other_camps, pos))
    q = g["arm_routes"]
    grasp = np.array(q["close_on_rim"][-1])
    lifted = np.array(q["lift_front"][-1])
    bearing = np.array([math.cos(path.angle), math.sin(path.angle)])
    rot = yaw_matrix(math.radians(path.pickup[2]))
    xyz = np.r_[path.pickup[:2], BASE_Z]
    target = pos + np.r_[-RIM * bearing, HEIGHT]
    actual = xyz + rot @ guard.motion.body.world(grasp)[LINKS[-1]][:3, 3]
    tcp = float(np.linalg.norm(target - actual))
    if tcp > 0.0001:
        raise ValueError(f"missed handoff {tcp}")
    limits = WIDTH - g["head"][0]
    min_head = math.inf
    leg.drive(g["stage"], path.pickup, guard.stowed, None, 0.0, baskets, "approach")
    # Before lifting a home-head front only that team's head can be entered.
    for name, center, obstacles in (
        ("pregrasp", None, baskets),
        ("close_on_rim", None, leg.other_camps),
        ("lift_front", pos, leg.other_camps),
    ):
        points = list(map(np.array, q[name]))
        for a, b in itertools.pairwise(points):
            if not guard.motion.planner.lib.arm_segment_clear(Pose(*a), Pose(*b)):
                raise RuntimeError("self clearance " + name)
            if path.source[0] + RIM <= limits + 1e-8:
                radius = guard.motion.body.rotation_radius
                n = max(1, math.ceil((radius * abs(a[0] - b[0]) + sum(abs(a[1:] - b[1:]))) / 0.008))
                for j in range(n):
                    joint = a + (b - a) * (j + 0.5) / n
                    c, e = guard.bounds.boxes(guard.motion.body.world(joint), rot, xyz)
                    high = max((c + e)[:, 0])
                    if held:
                        high = max(high, (xyz + rot @ guard.motion.ball_local(joint))[0] + guard.radius)
                    min_head = min(min_head, limits - high - 0.004)
        if name == "lift_front":
            # The default 8 mm sample spacing unnecessarily expands XY by
            # 3.75 mm for the vertical lift. Keep the 5 mm margin and refine
            # to 2 mm, bounding sample error by another 1 mm in every axis.
            points = list(np.linspace(points[0], points[-1], 17))
        leg.arm(path.pickup, points, center, 0.0, obstacles, name)
    if min_head < PAD:
        raise RuntimeError("arm outside home head before lift")
    # A carried front follows a circular arc as yaw returns to -90 degrees.
    # Include the midpoint error of the outermost point in the guard padding.
    reach = max(0.85, math.dist(path.pickup[:2], path.source) + RIM)
    span = math.dist(path.pickup[:2], path.aligned[:2]) + reach * abs(path.angle)
    count = max(1, math.ceil(span / 0.004))
    for k in range(count):
        pose = pose_between(path.pickup, path.aligned, (k + 0.5) / count)
        center = np.r_[path.basket_at(pose), 0.0]
        issues = leg.clear(pose, lifted, span / (2 * count), center, LIFT_M, leg.other_camps)
        if issues:
            raise RuntimeError("center: " + issues[0])
    # Final centre is the original field-fixed target. Lower/release and
    # optional ball drop use the already tested path from that pose.
    leg.drive(
        path.aligned,
        g["place"],
        lifted,
        np.subtract(g["target"], g["place"][:2]),
        LIFT_M,
        leg.other_camps,
        "to_far_head",
    )
    leg.arm(
        g["place"],
        list(map(np.array, q["lower_front"])),
        np.r_[g["target"], 0.0],
        0.0,
        leg.other_camps,
        "lower",
    )
    leg.arm(g["place"], list(map(np.array, q["release_rim"])), None, 0.0, leg.other_camps, "open")
    return {
        "tcp_mm": round(1000 * tcp, 6),
        "samples": leg.checked,
        "own_head_mm": round(min_head * 1000, 4) if math.isfinite(min_head) else None,
    }


def check_observer(guard, frame, side, i):
    g = LANES[i]
    nominal = look_path(g)
    cases = []
    for y in (-0.325, 0.0, 0.325):
        p = np.r_[plus(home(g), (-0.0525, y)), 0.0]
        for name, path in (("simultaneous", [nominal[0], nominal[2], nominal[-1]]), ("turn_first", nominal)):
            leg = Leg(guard, frame, {"front_xyz_m": p}, i + 1, "Red12")
            camps = np.vstack((leg.other_camps, p))
            row = {"side": side, "trench": 4 - i if side else i + 1, "dy": y, "path": name, "clear": True}
            try:
                for a, b in itertools.pairwise(path):
                    leg.drive(a, b, guard.stowed, None, 0.0, camps, "observation")
            except RuntimeError as exc:
                row.update(clear=False, reason=str(exc))
            row["samples"] = leg.checked
            if name == "turn_first":
                row["duration_s"] = look_time(g)
            cases.append(row)
    return cases


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--library", type=Path, required=True)
    ap.add_argument("--red", type=Path, required=True)
    ap.add_argument("--blue", type=Path, required=True)
    ap.add_argument("--output", type=Path, required=True)
    ap.add_argument("--side", type=int, choices=(0, 1))
    ap.add_argument("--lane", type=int, choices=(1, 2, 3, 4))
    ap.add_argument("--smoke", action="store_true")
    ap.add_argument("--watch", action="store_true")
    args = ap.parse_args()
    guard = Clearance(args.library.resolve(), {}, None)
    rows = []
    for side, source in enumerate([args.red, args.blue]):
        if args.side is not None and args.side != side:
            continue
        frame = snapshot(source, side)
        if set(frame["stored"]) != set(TARGETS):
            raise ValueError("wrong initial configuration")
        for i, g in enumerate(LANES):
            lane_no = 4 - i if side else i + 1
            if args.lane and args.lane != lane_no:
                continue
            if args.watch:
                rows.extend(check_observer(guard, frame, side, i))
                continue
            for dx, dy in SAMPLES[:1] + SAMPLES[3:9] + SAMPLES[-1:] if args.smoke else SAMPLES:
                observed = plus(home(g), (dx / 1000, dy / 1000))
                for method in ("pivot", "slide") if not dx and abs(dy) in (150, 300) else ("pivot",):
                    path = route(i, observed, method)
                    row = {
                        "team": side,
                        "trench": lane_no,
                        "dx": dx,
                        "dy": dy,
                        "method": method,
                        "x_y": rotate(side, observed),
                        "angle_deg": math.degrees(path.angle),
                        "drive_s": path.time,
                        "wood_mm": 1000 * path.wood_m,
                    }
                    if not path.allowed():
                        row["reason"] = "screen"
                    else:
                        try:
                            row.update(check(guard, frame, path, "Red12"))
                        except RuntimeError as e:
                            row["reason"] = str(e)
                    rows.append(row)
                    print(side, lane_no, dx, dy, method, row.get("reason", "ok"), flush=True)
    args.output.write_text(json.dumps(rows, indent=2, allow_nan=False) + "\n")
    print(Counter(r.get("reason", "ok") for r in rows))


if __name__ == "__main__":
    main()
