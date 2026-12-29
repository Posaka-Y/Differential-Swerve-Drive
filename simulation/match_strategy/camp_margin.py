"""Conservative square of setup translations for the recorded opening path.

Use the existing 4 ms midpoint / swept box convention in fast_four_ball.
The camp is treated as stationary here. The independent dynamic runs report
where the ball actually settled and whether the camp moved.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "isaac_sim"))
from camera_four_ball import Shifted
from camp_deposit_bench import yaw_matrix
from fast_four_ball import BASE_Z, FALL_S, Robot, Timeline
from four_ball_physx import DT


def limits(library, centre_mm):
    robot = Robot(library.resolve())
    trial = json.loads((HERE / "fixtures/trials.json").read_text())[0]["replay"]
    line = Timeline(trial["start"])
    line.moves = trial["moves"]
    motion = Shifted(line, trial["errors"])
    events = [e for e in trial["events"] if e["kind"] in ("catch", "release")]
    if not np.isfinite(centre_mm).all() or max(map(abs, centre_mm)) > 27.5:
        raise ValueError("centre must be in the setup box")
    times = np.arange(0.0, 27.5 - max(map(abs, centre_mm)) + 0.0001, 0.5)
    span = times[:, None, None] / 1000
    camp = robot.camp[:2] + np.asarray(centre_mm, dtype=float) * 0.001
    radial = robot.rim - robot.radius
    worst = np.full((3, len(times)), np.inf)
    at = np.zeros_like(worst)
    prev = 0.0

    def bound(distances, buf, t, kind):
        # Distance from an axis-aligned rectangle to a square translation
        # set is the componentwise separation followed by the Euclidean norm.
        near = distances if kind == 1 else distances[np.linalg.norm(distances, axis=1) < buf + 0.090]
        if len(near):
            d = np.linalg.norm(np.maximum(near - span, 0.0), axis=2).min(axis=1) - buf
            at[kind, d < worst[kind]] = t
            worst[kind] = np.minimum(worst[kind], d)

    for j, event in enumerate(events + [{"kind": "end", "t": events[-1]["t"] + FALL_S}]):
        end = event["t"]
        n = math.ceil((end - prev) / 0.004)
        poses = motion.sample(np.linspace(prev, end, n + 1))
        mid = motion.sample(prev + (np.arange(n) + 0.5) * (end - prev) / n)
        for k, (p, d) in enumerate(zip(mid, np.abs(np.diff(poses, axis=0)))):
            t = prev + (k + 0.5) * (end - prev) / n
            rot = yaw_matrix(p[2])
            base = np.r_[p[:2], BASE_Z]
            joint = np.r_[p[3:], 0.0]
            xy = math.hypot(*d[:2]) + 0.5 * d[2]
            side = xy + 0.4 * d[2] + 0.9 * d[3] + d[5]
            for fixed in (False, True):
                c, e = robot.bounds.boxes(None if fixed else robot.body.world(joint), rot, base, fixed=fixed)
                grow = np.array([xy, xy, 0.0] if fixed else [side, side, d[4]]) / 2.0
                keep = c[:, 2] - e[:, 2] - grow[2] <= robot.height
                distances = np.maximum(np.abs(c[keep, :2] - camp) - e[keep, :2] - grow[:2], 0.0)
                bound(distances, robot.rim, t, 0)
            if j % 2:
                tip = rot @ robot.motion.ball_local(joint) + base
                if tip[2] - robot.radius - 0.5 * d[4] <= robot.height:
                    bound(np.abs(tip[:2] - camp)[None, :], robot.rim + robot.radius + side * 0.5, t, 1)
        if event["kind"] == "release":
            release = math.ceil(end / DT - 1e-8) * DT
            p = motion.sample([release])[0]
            tip = yaw_matrix(p[2]) @ robot.motion.ball_local(np.r_[p[3:], 0.0]) + np.r_[p[:2], BASE_Z]
            gaps = radial - np.linalg.norm(np.abs(tip[:2] - camp) + span[:, 0, :], axis=1)
            at[2, gaps < worst[2]] = release
            worst[2] = np.minimum(worst[2], gaps)
        prev = end
    out = []
    for i, s in enumerate(times):
        out.append(
            {
                "half_width_mm": float(s),
                **{
                    key: round(1000 * float(worst[j, i]), 4) if np.isfinite(worst[j, i]) else None
                    for j, key in enumerate(("body_mm", "held_mm", "release_mm"))
                },
                "worst_body_s": round(float(at[0, i]), 3),
                "worst_release_s": round(float(at[2, i]), 3),
            }
        )
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--library", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--centre-mm", type=float, nargs=2, default=(0.0, 0.0))
    args = ap.parse_args()
    data = limits(args.library, args.centre_mm)
    args.out.write_text(json.dumps(data, indent=2, allow_nan=False) + "\n")
    print(*data[::10], data[-1], sep="\n")
