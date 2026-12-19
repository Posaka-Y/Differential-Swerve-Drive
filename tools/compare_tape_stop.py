"""Run python -m tools.compare_tape_stop TESTS_DIR on the four Dec 20 runs."""

import argparse
import json
import math
from collections import deque
from pathlib import Path
from statistics import mean

from tools.tape_cycle import DISTANCE, LEG, SPEED, Plan, profile, relative


def replay(rows, origin, leg, end, revised):
    direction = 1 if leg == "out" else -1
    goal = DISTANCE if direction > 0 else 0
    plan = Plan()
    plan.origin = [0] * 7
    plan.phase, plan.since = leg, rows[0]["t"]
    seed = min(rows, key=lambda r: abs(r["t"] - end + 1))
    pose = seed["odometry"]
    x, y, yaw = relative(origin, pose)
    angle = math.radians(yaw)
    c, s = math.cos(angle), math.sin(angle)
    v, lateral = pose[4:6]
    # Hold the measured initial command over the delay line. Freeze yaw,
    # neglect lateral motion after initialization, integrate at 10 ms.
    pending = deque([seed["vx"]] * 11)
    decay = math.exp(-0.01 / 0.08)
    for i in range(250):
        t = seed["t"] + i * 0.02
        elapsed = t - rows[0]["t"]
        if i == 0:
            cmd = seed["vx"]
        elif revised and plan.phase != leg:
            cmd = 0
        elif revised:
            cmd = plan.update(t, [0, x, y, angle, v, lateral, 0], [30 * v / SPEED] * 3)
            if plan.phase != leg and plan.leg_stops[leg]["timeout"]:
                raise ValueError("approach timed out")
        elif elapsed < LEG:
            distance, speed = profile(elapsed)
            target = distance if direction > 0 else DISTANCE - distance
            cmd = direction * max(0, min(SPEED, speed + 2 * direction * (target - x)))
        else:
            cmd = 0
        lateral = 0
        for _ in range(2):
            pending.append(cmd)
            u = pending.popleft()
            dx = 0.01 * u + (v - u) * 0.08 * (1 - decay)
            v = u + (v - u) * decay
            x += c * dx
            y += s * dx
    return (x - goal) * 1000


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tests", type=Path)
    args = parser.parse_args()
    print("run leg measured_mm old_mm revised_mm")
    for run in ("034034", "042214", "045244", "060349"):
        (path,) = args.tests.glob(f"cross-cycle-20261220-{run}*/samples.jsonl")
        with path.open() as f:
            rows = [json.loads(line) for line in f]
        origin = next(r["odometry"] for r in rows if r["phase"] == "start")
        for leg, rest, goal in (("out", "turn", DISTANCE), ("back", "home", 0)):
            segment = [r for r in rows if r["phase"] == leg]
            end = next(r["t"] for r in rows if r["phase"] == rest)
            a, b = rows[-1]["windows"][rest]
            measured = mean(
                relative(origin, r["odometry"])[0] for r in rows if a <= r["t"] <= b
            )
            values = [(measured - goal) * 1000] + [
                replay(segment, origin, leg, end, revised) for revised in (False, True)
            ]
            print(run, leg, *(f"{v:+.2f}" for v in values))


if __name__ == "__main__":
    main()
