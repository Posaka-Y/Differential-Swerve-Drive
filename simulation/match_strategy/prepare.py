"""Rebuild the small motion library from the full USD and a completed opening.

Use the project's Isaac Python environment and a host build of upper_arm_path.
The Monte Carlo runner itself only needs the Python standard library.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np
from pxr import Usd, UsdGeom, UsdPhysics
from scipy.spatial import ConvexHull

HERE = Path(__file__).resolve().parent
SIM = HERE.parent / "isaac_sim"
ROOT = HERE.parents[1]
sys.path.insert(0, str(SIM))

import itertools

from arm_collision import visual_triangles
from camp_deposit_bench import FIELD, RADIUS, RIM
from drive import DEFAULT_URDF, LOWERED_LIDAR_ASSET
from four_ball_physx import BASE_Z
from front_carry import A_MAX, V_MAX, Leg, plan, trench_geometry
from opening_four_ball import PUSHED, TARGETS, Clearance
from plan_arm_tip import Pose
from trench_entry import approach_clear, docking_goals, generate
from upper_motion import LINKS, link_paths


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def outer(points, count=72):
    """Circumscribe the exact projected hull by supporting lines, never inscribe."""
    hull = points[ConvexHull(points).vertices]
    angles = np.arange(count) * math.tau / count
    normals = np.stack((np.cos(angles), np.sin(angles)), axis=1)
    support = (hull @ normals.T).max(axis=0) + 2e-6  # cover JSON rounding
    a = np.stack((normals, np.roll(normals, -1, axis=0)), axis=1)
    b = np.stack((support, np.roll(support, -1)), axis=1)
    xy = np.linalg.solve(a, b[..., None])[..., 0]
    assert ((hull @ normals.T) <= (np.round(xy, 6) * normals).sum(axis=1)).all()
    return np.round(xy, 6).tolist()


def cut(points, faces, top):
    """Projected vertices and actual triangle-edge intersections with the timber top."""
    z = points[:, 2]
    if z.min() > top:
        return np.empty((0, 2))
    out = [points[z <= top, :2]]
    if z.max() > top:
        h = z[faces]
        crossed = faces[(h.min(axis=1) <= top) & (h.max(axis=1) > top)]
        for i in range(3):
            a, b = crossed[:, i], crossed[:, (i + 1) % 3]
            valid = (z[a] <= top) != (z[b] <= top)
            a, b = a[valid], b[valid]
            f = (top - z[a]) / (z[b] - z[a])
            out.append(points[a, :2] + f[:, None] * (points[b, :2] - points[a, :2]))
    return np.vstack(out)


def envelopes(guard, start):
    """Full visual triangles in CAD +X,+Y. Bound the steering assemblies through 360°."""
    stage = Usd.Stage.Open(str(LOWERED_LIDAR_ASSET))
    cache = UsdGeom.XformCache()
    paths = link_paths(stage.GetDefaultPrim().GetPath())
    inv = cache.GetLocalToWorldTransform(stage.GetPrimAtPath(paths["base_link"])).GetInverse()
    height = guard.field.walls[0][1][2]
    top = height + 1e-6
    points = defaultdict(list)
    q0 = np.r_[start[3:], 0.0]
    initial = guard.motion.body.world(q0)
    high = 0.0
    links = 0
    for prim in stage.Traverse():
        if not prim.HasAPI(UsdPhysics.RigidBodyAPI) or prim.GetName() == "base_link":
            continue
        verts, faces = visual_triangles(prim, cache)
        links += 1
        m = np.asarray(cache.GetLocalToWorldTransform(prim) * inv).T
        name = next((k for k in LINKS[1:] if paths[k] == prim.GetPath()), None)
        if name:
            m = guard.frames[name]
        v = verts @ m[:3, :3].T + m[:3, 3]
        v[:, 2] += BASE_Z
        projected = v[:, :2]
        low = cut(v, faces, top)
        # The mast and carried tools stay above timber during transport.
        # Pickup and deposit arm sweeps are checked separately by the source planners.
        if name and len(low):
            raise ValueError(f"{name} entered the timber height band")
        if not name:
            points["chassis"].append(projected[ConvexHull(projected).vertices])
        if name:
            s = initial[name]
            initial_v = verts @ s[:3, :3].T + s[:3, 3]
        else:
            initial_v = v.copy()
            initial_v[:, 2] -= BASE_Z
        high = max(high, initial_v[:, 2].max() + BASE_Z)
        uv = initial_v[:, :2]
        points["initial"].append(uv[ConvexHull(uv).vertices])
        points["stowed"].append(projected[ConvexHull(projected).vertices])
        if len(low):
            points["low"].append(low[ConvexHull(low).vertices])
        parent = prim
        while parent and "steering_link_" not in parent.GetName():
            parent = parent.GetParent()
        if parent:
            center = np.asarray(cache.GetLocalToWorldTransform(parent) * inv)[3, :3].copy()
            center[2] += BASE_Z
            # Spinning a wheel preserves distances to its axle. The offset of the
            # pivot from that line is covered twice by the triangle inequality.
            allowance = 0.0
            if prim != parent:
                d = m[:3, 3].copy()
                d[2] += BASE_Z
                allowance = 2 * np.linalg.norm(np.cross(center - d, m[:3, 2]))
            radius = np.linalg.norm(v - center, axis=1).max() + allowance
            a = np.arange(96) * math.tau / 96
            disk = center[:2] + radius / math.cos(math.pi / 96) * np.stack((np.cos(a), np.sin(a)), axis=1)
            for k in ("low", "chassis", "stowed", "initial"):
                points[k].append(disk)
    if links != 29:
        raise ValueError(f"Expected all 29 visual links, got {links}")
    return (
        {k: outer(np.vstack(v)) for k, v in points.items()},
        {"initial_q": q0.tolist(), "height_m": round(float(high), 6)},
    )


def reduce_path(rows, tolerance=0.00025):
    """Keep timed poses to within 0.25 mm of the trace, including the yaw lever arm."""
    a = np.array(rows, dtype=float)
    a[:, 3] = np.unwrap(np.deg2rad(a[:, 3]))

    def split(i, j):
        if j <= i + 1:
            return [i]
        t = (a[i + 1 : j, 0] - a[i, 0]) / (a[j, 0] - a[i, 0])
        delta = a[i + 1 : j, 1:] - (a[i, 1:] + t[:, None] * (a[j, 1:] - a[i, 1:]))
        err = np.linalg.norm(delta[:, :2], axis=1) + 0.5 * np.abs(delta[:, 2])
        if err.max() <= tolerance:
            return [i]
        k = i + 1 + int(np.argmax(err))
        return split(i, k) + split(k, j)

    indices = split(0, len(a) - 1) + [len(a) - 1]
    a[:, 3] = np.rad2deg(a[:, 3])
    a[:, 0] = (a[:, 0] - a[0, 0]) / (a[-1, 0] - a[0, 0])
    return a[indices].round(6).tolist()


def opening(trace):
    """Replay one measured-clock PhysX case; do not infer duration from the movie."""
    from camera_four_ball import Shifted
    from fast_four_ball import FALL_S, Timeline
    from four_ball_physx import DT

    summary = json.loads((trace.parent / "summary.json").read_text())
    if not summary["success"] or tuple(summary["stored"]) != TARGETS:
        raise ValueError("Require the complete red camera-guided opening")
    fixture = HERE / "fixtures/trials.json"
    case = json.loads(fixture.read_text())[0]["replay"]
    timeline = Timeline(case["start"])
    timeline.moves = case["moves"]
    line = Shifted(timeline, case["errors"])
    with trace.open() as stream:
        for raw in stream:
            frame = json.loads(raw)
    if tuple(frame["stored"]) != TARGETS or frame["t_s"] < summary["last_release_s"] + 0.6:
        raise ValueError("Missing stable storage after release")
    # Full replay switches to the next action on a physics tick, which can
    # follow the last 20 ms sample from the original standalone recording.
    last_release = max(e["t"] for e in case["events"] if e["kind"] == "release")
    seconds = round(round((last_release + FALL_S) / DT) * DT, 6)
    if not 0 <= seconds - frame["t_s"] < 0.020001:
        raise ValueError("Camera trace does not include the last sample period")
    phases = []
    previous = 0.0

    def segment(phase, end, number=None):
        nonlocal previous
        ts = np.linspace(previous, end, math.ceil((end - previous) / 0.01) + 1)
        poses = line.sample(ts)
        path = reduce_path([[t, x, y, math.degrees(a)] for t, (x, y, a, *_) in zip(ts, poses)])
        phases.append(
            {
                "phase": phase,
                "ball": number,
                "seconds": round(end - previous, 8),
                "path": path,
                "arm_end": poses[-1, 3:].tolist(),
            }
        )
        previous = end

    segment("push_north", timeline.moves[1]["end"])
    segment("push_south", case["events"][1]["t"])
    for event in case["events"][2:]:
        seconds_at = math.ceil(event["t"] / 0.002 - 1e-8) * 0.002
        segment("fetch" if event["kind"] == "catch" else "deposit", seconds_at, int(event["ball"][3:]))
    if abs(previous - summary["last_release_s"]) > 1e-6:
        raise ValueError("Camera trial and PhysX results differ")
    return (
        {
            "seconds": seconds,
            "actions": phases,
            "post_release": seconds - previous,
            "last_release": previous,
            "physical_releases": summary["releases"],
            "pushed": {str(int(k[3:])): frame["balls"][k][:2] for k in sorted(PUSHED)},
            "camp": frame["basket"][:2],
            "summary_sha256": sha(trace.parent / "summary.json"),
            "case_sha256": sha(fixture),
        },
        frame,
        case,
    )


def arm_seconds(guard, route, loaded=False):
    """Re-time the same F405 segments. Sim assumptions, no changes to board limits."""
    import ctypes as ct

    from fast_four_ball import LIMITS

    keys = ("theta", "z", "r")
    speed = [LIMITS[k][0] for k in keys]
    if loaded:
        speed[1] = 0.06  # 30 mm test lift/lower with a loaded gripper
    acc = [LIMITS[k][1] for k in keys]
    lib = guard.motion.planner.lib
    total = 0.0
    for a, b in itertools.pairwise(route):
        p, q = Pose(*a), Pose(*b)
        if not lib.arm_segment_clear(p, q):
            raise ValueError("arm path rejected")
        t = lib.arm_segment_duration(p, q, (ct.c_float * 3)(*speed), (ct.c_float * 3)(*acc))
        if not 0 <= t < 30:
            raise ValueError("arm time")
        total += math.ceil(t * 100) / 100
    return round(total, 4)


def retime(guard, carry):
    result = {}
    for step in carry["steps"]:
        key = step["phase"]
        t = step["estimate_s"]
        if step["kind"] == "arm":
            t = arm_seconds(guard, step["route"], key in ("lift_front", "lower_front"))
            if key in ("close_on_rim", "release_rim"):
                t += 0.74  # 440 ms stroke and 300 ms wait; NOT proof of load
        result[key] = t
    return result


def refill(guard, library, frame, opening):
    """Check stationary pickups at the five remaining undisturbed column plants."""
    import fast_four_ball as fast

    robot = fast.Robot(library.resolve())
    stow = guard.stowed[:3]
    supplies = {k: np.array(v) for k, v in frame["balls"].items() if k not in TARGETS}
    checks = {}
    for n in (12, 13, 14, 15, 8):
        name = f"Red{n:02d}"
        target = robot.field.supplies[name]
        dock = np.array([0.72, target[1] - 0.132, math.pi / 2])
        other = np.array([v for k, v in supplies.items() if k != name])
        q = robot.solve(dock, target, robot.z_floor, stow[0])
        move = fast.Timeline([*dock, *stow])
        side, end = fast.fetch_moves(move, 0, dock, q, (0, 0, 0.2))
        if end - fast.last_descent() - side < 0.32:
            raise ValueError("insufficient camera window")
        bad = robot.check(move, 0, end, other, False, target)
        gripped = end + fast.CATCH_S
        finish = fast.carry_moves(move, gripped, dock, stow, (0.65,))
        if bad or robot.check(move, gripped, finish, other, True):
            raise ValueError(f"{name} pickup clearance failed")
        checks[str(n)] = {
            "pose": [float(dock[0]), round(float(dock[1]), 6), 90.0],
            "seconds": finish,
            "correction_s": end - fast.last_descent() - side,
        }
    # Cue for a branch between opening deposits: first return to a transport
    # posture, and when resuming the opening move back to its last pose.
    for a in opening["actions"]:
        if a["phase"] != "deposit":
            continue
        route = [np.r_[a["arm_end"], 0.0], guard.stowed]
        a["stow_s"] = arm_seconds(guard, route)
    return checks


def build(trace, library):
    guard = Clearance(library.resolve(), {}, None)
    opener, frame, case = opening(trace)
    field = guard.field
    hulls, setup = envelopes(guard, case["start"])
    result = {
        "source": {
            "urdf": sha(DEFAULT_URDF),
            "field": sha(FIELD),
            "asset": sha(LOWERED_LIDAR_ASSET),
            "arm_path": sha(ROOT / "firmware/upper_body/arm_path.c"),
        },
        "hulls": hulls,
        "setup": setup,
        "opening": opener,
        "refill": refill(guard, library, frame, opener),
        "rim": RIM,
        "ball_radius": RADIUS,
        "speed": V_MAX,
        "accel": A_MAX,
        "walls": [np.round([*lo[:2], *hi[:2]], 6).tolist() for lo, hi in field.walls[:16]],
        "plants": {
            str(int(k[3:])): v[:2].round(6).tolist() for k, v in field.supplies.items() if k.startswith("Red")
        },
        "lanes": [],
    }
    for number in range(1, 5):
        geom = trench_geometry(field.stage, number)
        xy = field.camps[f"Front{number}"]
        start = [geom["mouth_x"] - 0.50, xy[1], -90.0]
        entry = generate(guard, frame, start, [0.0] * 3, number, xy, 60.0)
        if entry["status"] != "ready":
            raise ValueError(f"entry rejected for {number}")
        carry = plan(guard, frame, entry, number, "Red12")
        turn = plan(guard, frame, entry, number, "Red12", prefer_turn=True)
        # The home-head case only needs a 48 mm approach, outside the trench.
        # Validate the straight segment, the pre-grasp and both possible finishes
        # separately, instead of trying to spline a zero-length entry.
        home = np.array([7 - carry["front_placed_xyz_m"][0], xy[1], 0.0])
        goal, handoff = next(docking_goals(guard, home))
        back = {
            "status": "ready",
            "front_xyz_m": home.tolist(),
            "waypoints": [start, goal],
            "handoff": handoff,
            "trajectory": {"duration_s": 0.0},
        }
        leg = Leg(guard, frame, back, number, "Red12")
        camps = np.vstack((leg.other_camps, home))
        short = leg.drive(start, goal, guard.stowed, None, 0.0, camps, "home_head")
        routes = list(map(np.array, handoff["pregrasp_waypoints"]))
        if not approach_clear(guard, goal, routes, leg.balls, camps):
            raise ValueError("Unsafe reach to home head")
        leg.arm(goal, routes, None, 0.0, camps, "home_pre")
        recovery = [
            plan(guard, frame, back, number, "Red12", prefer_turn=turning) for turning in (False, True)
        ]
        if goal[0] + max(y for _, y in hulls["stowed"]) >= geom["mouth_x"]:
            raise ValueError("Entered lane before lifting the front")
        pre = entry["handoff"]["pregrasp_waypoints"]
        ts = entry["trajectory"]
        data = {
            "y": round(float(xy[1]), 6),
            "min_y": round(geom["y"][0], 6),
            "max_y": round(geom["y"][1], 6),
            "head": [round(x, 6) for x in geom["head_x"]],
            "mouth": round(geom["mouth_x"], 6),
            "fast_pre": arm_seconds(guard, pre),
            "fast_steps": retime(guard, carry),
            "fast_turn": retime(guard, turn),
            "arm_routes": {
                "pregrasp": pre,
                **{s["phase"]: s["route"] for s in turn["steps"] if s["kind"] == "arm"},
            },
            "stage": start,
            "grasp": entry["waypoints"][-1],
            "place": carry["robot_at_place"],
            "target": carry["front_placed_xyz_m"][:2],
            "dock": carry["robot_at_drop"],
            "exit": carry["exit_pose"],
            "presteer": ts["presteer"]["duration_s"],
            "entry_s": ts["duration_s"],
            "pregrasp": 0.01 * sum(1 for _ in guard.motion.samples(list(map(np.asarray, pre)))),
            "entry": reduce_path(
                [[t, x, y, math.degrees(a)] for t, (x, y, a) in zip(ts["sample_t_s"], ts["pose_xy_rad"])]
            ),
            "steps": {s["phase"]: s["estimate_s"] for s in carry["steps"]},
            "checked": carry["poses_checked"],
            "release_offset": carry["release_offset_from_front_centre_m"],
            "turn_dock": turn["robot_at_drop"],
            "turn_checked": turn["poses_checked"],
            "turn_steps": {s["phase"]: s["estimate_s"] for s in turn["steps"]},
            "retake_grasp": goal,
            "retake_in": short["estimate_s"],
            "retake_carry": next(
                s["estimate_s"] for s in recovery[0]["steps"] if s["phase"] == "carry_to_head_zone"
            ),
            "retake_checked": [v["poses_checked"] for v in recovery],
            "rim_clearance": carry["release_ball_bottom_above_rim_m"],
        }
        result["lanes"].append(data)
        print(f"T{number}: {data['steps']}, {data['checked']} poses", flush=True)
    return result


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--trace", required=True, type=Path)
    cli.add_argument("--library", required=True, type=Path)
    cli.add_argument("--output", type=Path, default=HERE / "course.json")
    args = cli.parse_args()
    course = build(args.trace, args.library)
    args.output.write_text(
        json.dumps(course, ensure_ascii=False, allow_nan=False, separators=(",", ":")) + "\n"
    )
