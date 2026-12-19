"""Run python -m tools.compare_tape_stop TESTS_DIR on eight Dec 20 runs."""

import argparse
import json
import math
from collections import defaultdict
from itertools import product
from pathlib import Path
from statistics import mean
from unittest.mock import patch

from tools import tape_cycle as tc

RUNS = {
    "034034": 30,
    "042214": 30,
    "045244": 30,
    "060349": 30,
    "064212": 15,
    "064521": 30,
    "064806": 45,
    "065121": 60,
}


def load_cases(root):
    cases = []
    longest = 0.0
    print("run leg stop_mm speed_mm_s travel_mm coast_s")
    for run, rpm in RUNS.items():
        (path,) = root.glob(f"cross-cycle-20261220-{run}-*/samples.jsonl")
        with path.open() as f:
            rows = list(map(json.loads, f))
        origin = next(r["odometry"] for r in rows if r["phase"] == "start")

        def state(row, origin=origin):
            pose = row["odometry"]
            x, y, yaw = tc.relative(origin, pose)
            h = math.radians(yaw)
            return x, y, pose[4] * math.cos(h) - pose[5] * math.sin(h)

        for leg, rest, goal, d in (
            ("out", "turn", tc.DISTANCE, 1),
            ("back", "home", 0, -1),
        ):
            start = next(r["t"] for r in rows if r["phase"] == leg)
            end = next(r for r in rows if r["phase"] == rest)
            a, b = rows[-1]["windows"][rest]
            final = mean(state(r)[0] for r in rows if a <= r["t"] <= b)
            x, _, v = state(end)
            longest = max(longest, (final - x) / v)
            print(
                run,
                leg,
                round(d * (goal - x) * 1000, 2),
                round(d * v * 1000, 2),
                round(d * (final - x) * 1000, 2),
                round((final - x) / v, 3),
            )
            speed = tc.SPEED * rpm / 30
            edge = start + tc.DISTANCE / speed
            seed = min(rows, key=lambda r: abs(r["t"] - edge + 0.2))
            dt = seed["t"] - edge
            x, y, v = state(seed)
            cases.append((run, rpm, leg, dt, x, y, v))
    return cases, longest


def replay(leg, dt, x, y, v, coast, stall, noise):
    d = 1 if leg == "out" else -1
    goal = tc.DISTANCE if d == 1 else 0
    plan = tc.Plan()
    plan.origin = [0] * 7
    plan.phase, plan.since = leg, 0
    integral = 0
    stuck = False
    entry = None
    for i in range(200):
        t = tc.LEG - tc.RAMP + dt + i * 0.02
        measured = v + (-1) ** i * noise
        cmd = plan.update(t, [0, x, y, 0, measured, 0, 0], [v * 30 / tc.SPEED] * 3)
        assert 0 <= d * cmd <= tc.SPEED
        if plan.phase != leg:
            return (
                (x + coast * v - goal) * 1000,
                plan.leg_stops[leg]["timeout"],
                entry,
                t - tc.LEG,
            )
        # Low drive effort: drag, then static friction until integrated
        # command reaches the breakaway impulse. One event per approach.
        if stall and abs(cmd) < 0.050:
            if entry is None and abs(v) <= 0.013:
                stuck = True
                entry = d * (goal - x) * 1000
            if stuck:
                v = 0
                integral += abs(cmd) * 0.02
                stuck = integral < 0.03 * stall
                continue
            cmd *= min(
                1, (0.35 if entry is None else 0.65) + 32.5 * max(0, abs(cmd) - 0.03)
            )
        x += v * 0.02
        v += (cmd - v) * 0.02 / coast
    raise RuntimeError("missing stop")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tests", type=Path)
    cases, longest = load_cases(parser.parse_args().tests)
    for name, floor, gain, prediction in (
        ("old", 0.03, 2, 0.15),
        ("floor", 0.05, 2, tc.COAST),
        ("new", tc.CREEP, tc.APPROACH_GAIN, tc.COAST),
        ("coast20", tc.CREEP, tc.APPROACH_GAIN, 0.20),
        ("gain3", 0.05, 3, tc.COAST),
        ("fast", 0.05, 4, tc.COAST),
    ):
        results = defaultdict(list)
        long_coast = []
        for run, rpm, leg, *seed in cases:
            speed = tc.SPEED * rpm / 30
            ramp = speed / tc.ACCEL
            with patch.multiple(
                tc,
                SPEED=speed,
                RAMP=ramp,
                LEG=tc.DISTANCE / speed + ramp,
                CREEP=floor,
                COAST=prediction,
                APPROACH_GAIN=gain,
            ):
                if run in ("064212", "064521") and leg == "back":
                    err, timeout, entry, extra = replay(
                        leg, *seed, 0.15, 0.3 if rpm == 15 else 0.5, 0
                    )
                    print(
                        name,
                        rpm,
                        "back",
                        f"{err=:.2f} mm",
                        f"{timeout=}",
                        "stuck_mm",
                        None if entry is None else round(entry, 2),
                        f"{extra=:.2f} s",
                    )
                # Separate stress case at the largest measured coast ratio.
                for noise in (-0.005, 0, 0.005):
                    long_coast.append(replay(leg, *seed, longest, 0, noise)[0])
                for params in product((0.10, 0.15, 0.20), range(9), (-0.005, 0, 0.005)):
                    coast, tenth, noise = params
                    results[rpm, leg].append(
                        replay(leg, *seed, coast, tenth / 10, noise)
                    )
        print(
            name,
            f"{longest:.3f} s without stiction worst_mm",
            round(max(map(abs, long_coast)), 2),
        )
        print(name, "rpm leg worst_mm timeouts n max_extra_s")
        for key, values in sorted(results.items()):
            err, timeout, _, extra = zip(*values)
            print(
                *key,
                round(max(map(abs, err)), 2),
                sum(timeout),
                len(err),
                round(max(extra), 2),
            )


if __name__ == "__main__":
    main()
