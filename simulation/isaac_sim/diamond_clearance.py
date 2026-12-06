"""Check an offline diamond plan against the recorded poses of field objects."""

import argparse
import json
from pathlib import Path

import numpy as np
from camp_deposit_bench import Dock, yaw_matrix
from four_ball_physx import BASE_Z
from opening_four_ball import Clearance
from scipy.interpolate import PPoly


def check_leg(guard, leg, frame, shift, block):
    removed = set(frame["stored"])
    if leg["loaded"]:
        removed.add(leg["ball"])
    positions = dict(guard.field.supplies)
    positions.update(frame["balls"])
    balls = np.array([p for name, p in positions.items() if name not in removed])
    # Offset only the six pushed balls when replaying a perturbed layout.
    for name in ("Red01", "Red02", "Red03", "Red05", "Red06", "Red07"):
        names = [key for key in positions if key not in removed]
        if name in names:
            balls[names.index(name), 0] += shift
    camps = np.array([frame["basket"][:3], guard.field.camps["BlueCamp"]])
    return clear_curve(guard, leg, balls, camps, leg["loaded"], block)


def clear_curve(guard, leg, balls, camps, loaded=False, block=False):
    """Check a timed cubic against supplied snapshot obstacles in field coordinates."""
    if "hold_pose" in leg:
        x, y, deg = leg["hold_pose"]
        poses, pads = [[x, y, np.deg2rad(deg)]], [0.0]
    else:
        curve = PPoly(leg["pose_coefficients_xy_rad"], leg["knots"])
        knots = np.asarray(leg["u"])
        u = np.r_[
            np.linspace(knots[:-1], knots[1:], 5, endpoint=False).T.ravel(), knots[-1]
        ]
        mid = (u[1:] + u[:-1]) / 2
        half = np.diff(u) / 2
        v, a, j = (curve(mid, k) for k in (1, 2, 3))
        # Taylor bound from midpoint to any point in this cubic cell.
        dev = (
            abs(v) * half[:, None]
            + abs(a) * half[:, None] ** 2 / 2
            + abs(j) * half[:, None] ** 3 / 6
        )
        pads = np.linalg.norm(dev[:, :2], axis=1) + 0.8 * dev[:, 2]
        poses = curve(mid)
    if block:
        balls = np.vstack((balls, [*poses[len(poses) // 2][:2], 0.10]))
    for pose, pad in zip(poses, pads):
        xyz, rot = np.r_[pose[:2], BASE_Z], yaw_matrix(pose[2])
        guard.motion.dock = Dock(xyz, rot)
        centers, extents = guard.bounds.boxes(guard.frames, rot, xyz)
        fixed = guard.bounds.boxes(None, rot, xyz, fixed=True)
        payload = guard.motion.ball_world(guard.stowed) if loaded else None
        if not guard.check(
            np.vstack((centers, fixed[0])),
            np.vstack((extents, fixed[1])),
            np.array([guard.margin + pad, guard.margin + pad, guard.margin]),
            balls,
            camps,
            payload,
        ):
            return False
    return True


def layout_check(trace, library, shift=0.0, block=False):
    snapshots = {}
    with trace.open() as stream:
        for line in stream:
            frame = json.loads(line)
            snapshots.setdefault((frame["active"], frame["phase"]), frame)
    guard = Clearance(library, {}, None)

    def accepts(leg):
        key = (leg["ball"], "carry" if leg["loaded"] else "approach")
        frame = (
            snapshots.get(key)
            or snapshots[(key[0], "deposit" if leg["loaded"] else "pickup")]
        )
        return check_leg(guard, leg, frame, shift, block)

    return accepts


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("plan", "trace", "library"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--pushed-x-offset-m", type=float, default=0.0)
    parser.add_argument("--block", action="store_true")
    args = parser.parse_args()
    accepts = layout_check(args.trace, args.library, args.pushed_x_offset_m, args.block)
    valid = True
    for leg in json.loads(args.plan.read_text())["legs"]:
        ok = accepts(leg)
        print(
            leg["ball"],
            "carry" if leg["loaded"] else "approach",
            "clear" if ok else "blocked",
        )
        valid &= ok
    raise SystemExit(0 if valid else 1)
