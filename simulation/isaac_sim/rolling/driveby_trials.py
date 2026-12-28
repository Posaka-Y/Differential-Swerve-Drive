"""Paired sensor replay on the direct (uncollected) rollout, with no robot connection.

Only the pre-contact sphere positions and LiDAR surfaces are reused. Once
the target is gripped the position sensor in this sensitivity study is
ideal. The actual RGB, contact and full-scene audits use running_field.py.
"""

import argparse
import json
from collections import Counter
from dataclasses import replace
from pathlib import Path

import numpy as np
from fast_four_ball import BASE_Z, Robot
from upper_sysid import CServoCore

from tools.localization.core import rotate

from .arm import DT
from .driveby import IDX, Options, run


class Passive:
    blue = False
    drive = None

    def __init__(self, robot, recorded):
        self.robot = robot
        self.baskets = np.asarray(list(robot.field.camps.values()))
        self.data = recorded
        self.i = 0
        self.held = False

    def state(self):
        return self.xyz, self.vel

    def reset(self):
        self.i = 0
        self.target = IDX
        self.held = False
        self.xyz = self.data[0].copy()
        self.vel = (self.data[1] - self.xyz) / DT

    def catch(self, tip, pose):
        self.held = True
        self.offset = rotate(self.xyz[self.target, :2] - tip[:2], -pose[2])

    def advance(self, a, b, now, path, phase):
        self.i += 1
        if self.i >= len(self.data) and not self.held:
            raise ValueError("no uncollected ball sample past the end of the direct run")
        # Distant distractors no longer enter the camera after the lift.
        q = self.data[min(self.i, len(self.data) - 1)].copy()
        if self.held:
            p = self.robot.tip(b[3:])
            q[self.target, :2] = rotate(p[:2] + self.offset, b[2]) + b[:2]
            q[self.target, 2] = p[2] + BASE_Z
        self.vel = (q - self.xyz) / DT
        self.xyz = q


def scenarios(seed):
    rng = np.random.default_rng(seed + 2000)
    nominal = Options(seed=seed, latency=rng.uniform(0.03, 0.055), phase=rng.random() / 30)
    return {
        "nominal": nominal,
        "rough": replace(nominal, loss=0.15, scan_noise=0.004, noise=0.001),
        "uncompensated": replace(nominal, fault="no_compensation"),
    }


def study(work, count):
    record = json.loads((work / "direct-red-native/intercept.json").read_text())
    if not record["result"]["bypassed"] or any(f["held"] for f in record["frames"]):
        raise ValueError("uncollected control rollout required")
    start = np.array(record["frames"][0]["pose"])
    robot = Robot(work / "host/libupper_arm_path.so")
    core = CServoCore(work / "trial-core")
    field = Passive(robot, np.asarray([f["balls"] for f in record["frames"]]))

    def test(opt):
        field.reset()
        return run(field, robot, start, core, options=opt)

    results = {}
    for k in scenarios(0):
        rows = [test(scenarios(i + 127000)[k]) for i in range(count)]
        (work / (k + ".json")).write_text(json.dumps(rows, allow_nan=False))
        ok = [row for row in rows if row["success"]]
        results[k] = {
            "count": count,
            "held": len(ok),
            "bypass": sum(r["bypassed"] for r in rows),
            "failure": dict(Counter(r["reason"] for r in rows if r["reason"])),
            "peak_error_mm": max((r["peak_error_mm"] for r in ok), default=None),
            "min_moving_speed": min((r["min_body_m_s"] for r in ok), default=None),
            "peak_relative_mm_s": max((r["peak_relative_mm_s"] for r in ok), default=None),
        }
        print(k, results[k], flush=True)
    options = {
        name: Options(fault=name)
        for name in ("no_lidar", "generation", "stop", "empty", "occlusion", "ambiguous", "no_compensation")
    }
    options["late"] = Options(latency=0.12)
    options["no_candidate"] = Options(fault="no_candidate")
    options["all_invalid"] = Options(loss=1.0)
    options["direct"] = Options(direct=True)
    faults = {k: test(o) for k, o in options.items()}
    if any(row["success"] for row in faults.values()):
        raise ValueError("unexpected carry")
    results["guards"] = {
        k: {a: r[a] for a in ("end_s", "final", "reason", "bypassed", "success")} for k, r in faults.items()
    }
    (work / "trials.json").write_text(json.dumps(results, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("work", type=Path)
    ap.add_argument("--count", type=int, default=100)
    args = ap.parse_args()
    study(args.work, args.count)
