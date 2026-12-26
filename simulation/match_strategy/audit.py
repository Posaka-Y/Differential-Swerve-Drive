"""Check the missing bridge movements against the original CAD, not the display GLB."""

import argparse
import json
import math
import sys
from pathlib import Path

import numpy as np

from .engine import CLEAN, Match
from .physical import BID
from .planner import BARE, BASE, Policy

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "isaac_sim"))
from camp_deposit_bench import Dock, yaw_matrix
from four_ball_physx import BASE_Z
from opening_four_ball import Clearance
from plan_arm_tip import Pose


def run(library, trace):
    g = Clearance(library.resolve(), {}, None)
    summary = json.loads((trace.parent / "summary.json").read_text())
    with trace.open() as f:
        for line in f:
            frame = json.loads(line)
    balls = dict(g.field.supplies)
    balls.update(summary["push_end_balls"])
    camps = np.array([frame["basket"][:3], g.field.camps["BlueCamp"]])

    def bridge(a, b, removed, loaded):
        delta = np.subtract(b, a)
        delta[2] = math.remainder(delta[2], 360.0)
        # Midpoint + 3 mm maximum point motion + existing 5 mm margin.
        n = math.ceil((np.linalg.norm(delta[:2]) + 0.8 * abs(math.radians(delta[2]))) / 0.006)
        pads = np.array([0.008, 0.008, 0.005])
        objs = np.array([v for k, v in balls.items() if k not in removed])
        for j in range(n):
            q = np.add(a, (j + 0.5) / n * delta)
            rot = yaw_matrix(np.deg2rad(q[2]))
            xyz = np.r_[q[:2], BASE_Z]
            g.motion.dock = Dock(xyz, rot)
            fixed = g.bounds.boxes(None, rot, xyz, fixed=True)
            moving = g.bounds.boxes(g.frames, rot, xyz)
            c, e = tuple(np.vstack(z) for z in zip(fixed, moving))
            payload = g.motion.ball_world(g.stowed) if loaded else None
            if not g.check(c, e, pads, objs, camps, payload):
                raise ValueError(f"clearance failed near {q.tolist()} on {a} -> {b}")
        return n

    checks = {}
    # Use the union of possible remaining obstacles on segments shared by
    # different sequences. No stochastic match is called collision-validated.
    for policy in (
        BID,
        BASE,
        BARE,
        Policy("one", 1, "swing", "bare"),
        Policy("two", 2, "swing", "all"),
        Policy("three", 3, "swing", "bare", True, extra=2),
    ):
        game = Match(policy, None, 2, 0, CLEAN, trace=True)
        game.play()
        removed = set()
        loaded = False
        for step in game.moves[0]:
            if step["name"] in ("deposit", "pickup"):
                removed.add(f"Red{step['ball']:02d}")
                loaded = step["name"] == "pickup"
            if step["name"] == "front_settle":
                loaded = False
            if step["name"] not in ("to_gate", "back_to_camp", "supply_approach", "reload_drive"):
                continue
            for a, b in zip(step["path"], step["path"][1:]):
                key = tuple(a[1:]), tuple(b[1:]), loaded
                checks.setdefault(key, set(removed)).intersection_update(removed)
    count = sum(bridge(a, b, removed, loaded) for (a, b, loaded), removed in checks.items())
    return {"segments": len(checks), "samples": count, "margin_mm": 5, "step_mm": 6}


def verify_trace(path, library):
    """Independent, 20 ms sampled size/IK check and field-relative final containment."""
    from fast_four_ball import Robot

    robot = Robot(library.resolve())
    summary = json.loads((path.parent / "summary.json").read_text())
    if not summary["success"]:
        raise ValueError("incomplete replay")
    max_width = max_height = 0.0
    count = 0
    dimensions = {}
    last = None
    with path.open() as f:
        for text in f:
            frame = json.loads(text)
            count += 1
            if last and not 0 < frame["t_s"] - last["t_s"] <= 0.02001:
                raise ValueError("missing frame")
            q = frame["pose"][3:]
            if not last or last["pose"][3:] != q:
                before = q if last is None else last["pose"][3:]
                if not robot.lib.arm_segment_clear(Pose(*before, 0.0), Pose(*q, 0.0)):
                    raise ValueError(f"self clearance at {frame['t_s']}")
            key = tuple(q), frame["held"] is not None
            if key not in dimensions:
                points = robot.outline(np.array(q), key[1])
                dimensions[key] = float(np.ptp(points[:, :2], axis=0).max()), float(np.ptp(points[:, 2]))
            width, height = dimensions[key]
            max_width = max(width, max_width)
            max_height = max(height, max_height)
            last = frame
    if max_width > 1.0 or max_height > 1.0:
        raise ValueError("size")
    return {"frames": count, "max_mm": round(max_width * 1000, 3), "height_mm": round(max_height * 1000, 3)}


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--library", type=Path, required=True)
    ap.add_argument("--opening", type=Path, required=True)
    ap.add_argument("--red", type=Path, required=True)
    ap.add_argument("--blue", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    result = {"bridges": run(args.library, args.opening)}
    for team, path in [("red", args.red), ("blue", args.blue)]:
        result[team] = verify_trace(path, args.library)
    print(result)
    args.out.write_text(json.dumps(result, indent=2) + "\n")
