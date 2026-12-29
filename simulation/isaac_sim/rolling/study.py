"""Reproducible offline comparison. See README.md for the build and camera export."""

import argparse
import json
from collections import Counter
from dataclasses import replace
from functools import partial
from pathlib import Path

import numpy as np
from camera_four_ball import Eye, lens_pose
from fast_four_ball import Robot
from perception.ak_camera import camera_height_mm
from perception.occluded_ball import locate
from upper_sysid import CServoCore

from tools.constants.urdf_upper_alignment import J503

from .arm import Arm
from .bench import Case, trial
from .sequence import POS, SPEED
from .servo import ServoArm
from .vision import measure

NOMINAL = Case(radius=0.229, fixed=True)
SPEEDS = (0, 10, 20, 30, 40, 50, 60)
CAD = {
    "outward": replace(NOMINAL, vx=40),
    "diagonal": Case(vx=20, vy=20, color="blue", radius=0.235),
    "straight": replace(NOMINAL, radius=0.236),
    "empty": replace(NOMINAL, fault="empty", radius=0.236),
    "dropped": replace(NOMINAL, fault="drop", radius=0.236, color="blue"),
    "fast": replace(NOMINAL, vx=50),
    "inward": replace(NOMINAL, vx=-30, radius=0.297, color="blue"),
    "sideways": Case(vx=0, vy=50, radius=0.280),
    "obscured": replace(NOMINAL, fault="occlusion", radius=0.236),
    "crossing": replace(NOMINAL, fault="crossing", radius=0.236),
    "wrong": replace(NOMINAL, fault="other_color"),
    "rest": replace(NOMINAL, vx=0),
    "capped": replace(NOMINAL, vx=20, slow=True),
}


def write(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, allow_nan=False, indent=2) + "\n")


def summarize(rows):
    contacts = [r for r in rows if r["contact_s"] is not None]
    carried = [r for r in rows if r["success"]]
    if any(r["phase"] == "carried" and not r["success"] for r in rows):
        raise ValueError("false confirmation")
    return {
        "n": len(rows),
        "descend": sum(r["descent_s"] is not None for r in rows),
        "contact": len(contacts),
        "carried": len(carried),
        "moving": sum(r["speed_mm_s"] >= 5.0 for r in carried),
        "within_during_descent": sum(
            r["descent_max_mm"] <= POS * 1000 and r["descent_max_mm_s"] <= SPEED * 1000 for r in carried
        ),
        "descent_max_mm": max((r["descent_max_mm"] for r in carried), default=None),
        "descent_max_mm_s": max((r["descent_max_mm_s"] for r in carried), default=None),
        "reasons": dict(Counter(r["reason"] for r in rows if r["reason"])),
        "prediction_p95_mm": float(np.percentile([r["predicted_mm"] for r in contacts], 95))
        if contacts
        else None,
        "latest_p95_mm": float(np.percentile([r["last_mm"] for r in contacts], 95)) if contacts else None,
        "dwell_max_mm": max((r["dwell_mm"] for r in carried), default=None),
        "dwell_max_mm_s": max((r["dwell_mm_s"] for r in carried), default=None),
    }


def perturb(i):
    rng = np.random.default_rng(2712000 + i)
    return replace(
        NOMINAL,
        bias=tuple(rng.uniform(-0.7, 0.7, 2)),
        offset=tuple(rng.uniform(-1.5, 1.5, 2)),
        latency=rng.uniform(0.030, 0.055),
        phase=rng.random() / 30,
        noise=0.5,
        seed=2715000 + i,
    )


def sweep(work, run, n):
    scores = {}
    changes = {
        "radial": {},
        "shorter_reach": {"radius": 0.236},
        "jitter": {"noise": 1.0},
        "slow": {"slow": True},
        "decelerating": {"decel": 20.0},
        "short_window": {"span": 0.30},
        "jitter_short": {"noise": 1.0, "span": 0.30},
        "slow_short": {"slow": True, "span": 0.30},
    }
    # Reserve a separate block for validation after the timing and stop studies.
    samples = [perturb(30000 + i) for i in range(n)]
    for variant, change in changes.items():
        scores[variant] = {}
        raw = []
        for v in SPEEDS:
            rows = [run(replace(case, vx=v, **change)) for case in samples]
            raw.extend(rows)
            scores[variant][v] = summarize(rows)
        write(work / ("sweep-" + variant + ".json"), raw)
        print(variant, [item["carried"] for item in scores[variant].values()], flush=True)
    cases = {
        k: replace(NOMINAL, fault=k)
        for k in (
            "pair",
            "crossing",
            "occlusion",
            "other_color",
            "empty",
            "drop",
            "wall",
            "brake",
            "stop",
            "reset",
            "moving",
        )
    }
    cases.update(
        lag=replace(NOMINAL, latency=0.08),
        late=replace(NOMINAL, latency=0.12),
        cross_fixed=replace(NOMINAL, vx=0, vy=30, radius=0.28),
        brake_slow=replace(NOMINAL, vx=20, slow=True, fault="brake"),
        brake_mid=replace(NOMINAL, vx=25, fault="brake"),
        brake_fast=replace(NOMINAL, vx=40, fault="brake"),
    )
    scores["faults"] = {name: run(c, audit=True) for name, c in cases.items()}
    if any(s["success"] for s in scores["faults"].values()):
        raise ValueError("unexpected carry under fault")
    write(work / "sweep.json", scores)


def surfaces(work, run):
    scores = {}
    for name in ("native", "plane"):
        with np.load(work / (name + ".npz")) as archive:
            scores[name] = {}
            for key in archive.files:
                if key == "dt":
                    continue
                x, y = map(int, key.split("_"))
                radius = 0.297 if x < 0 else 0.280 if x == 0 and y else 0.235 if y else 0.229
                case = replace(NOMINAL, vx=x, vy=y, fixed=not y, radius=radius)
                scores[name][key] = run(case, archive=archive, audit=True)
    write(work / "surfaces.json", scores)


def camera(work, run, eye):
    scores = {}
    with np.load(work / "native.npz") as archive:
        for name, case in CAD.items():
            trace = {"samples": [], "camera": []}
            result = run(case, archive=archive, eye=eye, audit=True, trace=trace)
            scores[name] = result
            trace["result"] = result
            write(work / (name + ".json"), trace)
            print(name, result["phase"], result["reason"], result["contact_s"], flush=True)
    write(work / "camera.json", scores)


def optics(work, robot, eye):
    """Floor-only edge check, including a deliberately mismatched height datum."""
    result = []
    arm = Arm(robot, 0.255, 0.075)
    offsets = [(0, 0), (-3, -4), (3, 4), (-7, 4), (7, -4), (0, 16), (0, 37)]
    for color, name in [("red", "Red04"), ("blue", "Blue05")]:
        for gap in (0, 8, 16, 24, 35, 60, 90, 130):
            arm.q[1] = robot.z_floor + gap * 0.001
            tip = arm.fk(arm.q)
            lens, axes = lens_pose(robot, arm.pose)
            # Apply the real sweep height to the *same CAD pixels*. This
            # probes sensitivity to a mismatch, not actual mounting error.
            alternate = lens.copy()
            alternate[2] = camera_height_mm((arm.q[1] - J503) * 1000) / 1000
            for x, y in offsets:
                ball = np.array([tip[0] + x * 0.001, tip[1] + y * 0.001, robot.radius])
                balls = {k: robot.field.supplies[k] for k in ("Red04", "Blue05", "Red03", "Blue06")}
                balls[name] = ball
                image, path = eye.shoot(robot, arm.pose, balls)
                hits, raised = measure(image, color, lens, axes, tip, tracked=True)
                shifted, false_lift = measure(image, color, alternate, axes, tip, tracked=True)
                error = float(np.linalg.norm(hits[0] - ball[:2]) * 1000) if len(hits) == 1 else None
                result.append(
                    {
                        "color": color,
                        "gap": gap,
                        "x": x,
                        "y": y,
                        "file": path.name,
                        "old": len(locate(image, lens[2], color)),
                        "hits": len(hits),
                        "error_mm": error,
                        "lifted": raised,
                        "height_shift_mm": float((alternate[2] - lens[2]) * 1000),
                        "shifted_error_mm": float(np.linalg.norm(shifted[0] - ball[:2]) * 1000)
                        if len(shifted) == 1
                        else None,
                        "shifted_lifted": false_lift,
                    }
                )
    write(work / "optics.json", result)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("work", type=Path)
    ap.add_argument("mode", choices=["sweep", "surfaces", "cad", "optics", "all"])
    ap.add_argument("--trials", type=int, default=100)
    args = ap.parse_args()
    work = args.work.resolve()
    robot = Robot(work / "host/libupper_arm_path.so")
    arm = partial(ServoArm, core=CServoCore(work / "host"))
    run = partial(trial, robot, arm_type=arm)
    if args.mode in ("sweep", "all"):
        sweep(work, run, args.trials)
    if args.mode in ("surfaces", "all"):
        surfaces(work, run)
    for mode, task, seed in [
        ("cad", partial(camera, work, run), 12027),
        ("optics", partial(optics, work, robot), 27),
    ]:
        if args.mode in (mode, "all"):
            eye = Eye(work / "eye", seed)
            try:
                eye.count = 0 if mode == "cad" else 5000
                task(eye)
            finally:
                eye.close()


if __name__ == "__main__":
    main()
