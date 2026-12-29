"""Hold out continuous placements and look through the mesh with 0, 1, or 3 balls.

This is a synthetic optical check. A floor ball in the fourth scene is also
a possible drive obstacle, so no path is scored in that scene.
"""

from __future__ import annotations

import argparse
import json
import math
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

from .displaced import LOOK_BACK, home, minus, plus, turn
from .geometry import BALL, LANES, RIM
from .offset_scan import (
    MOUNT,
    VISIBLE,
    aggregate,
    foreground_center,
    isolated_center,
    result,
    sensitivity,
    sim,
    timber,
)

KINDS = ("empty_basket", "one", "three", "floor_obstruction")


def sample(job):
    number, seed = job
    side, trench = number % 2, (number // 2) % 4
    n = 3 - trench if side else trench
    g = LANES[n]
    rng = np.random.default_rng(seed)
    dx, dy = rng.uniform((-0.0525, -0.3335), (0.0525, 0.3335))
    truth = plus(home(g), (dx, dy))
    radius = rng.uniform(0.118, 0.129)
    phase = rng.uniform(0.0, math.tau)
    optics = sim.Optics(wire_pitch=rng.uniform(0.009, 0.016), mix=rng.uniform(0.05, 0.20), bias=0.02)
    nominal = (g["stage"][0] - LOOK_BACK, g["y"], 0.0)
    pose = np.add(nominal, rng.normal(0.0, (0.004, 0.004, math.radians(0.4))))
    residual = rng.normal(0.0, 0.002, size=2)
    wall, _ = timber(pose)
    ray = minus(truth, plus(pose, turn((MOUNT, 0.0), pose[2])))
    orientation = rng.uniform(0, math.tau)
    single = (turn((0.07 * math.sqrt(rng.random()), 0.0), orientation),)
    triangle = tuple(turn(xy, orientation) for xy in ((-0.045, -0.033), (0.045, -0.033), (0.0, 0.045)))
    floor_offset = turn((-0.205, -math.copysign(rng.uniform(0.03, 0.175), dy)), math.atan2(ray[1], ray[0]))
    if math.hypot(*floor_offset) <= RIM + BALL or abs(dy + floor_offset[1]) + BALL >= 0.481:
        raise ValueError("floor obstruction overlaps the basket or timber")
    scenes = ((), single, triangle, (*triangle, floor_offset))
    out = {}
    for label, balls in zip(KINDS, scenes, strict=True):
        local = turn(minus(truth, pose), -pose[2])
        targets = [("basket", local)]
        targets.extend(("ball", plus(local, turn(xy, -pose[2]))) for xy in balls)
        # Identical phases, sensor noise, pose and error for all four scenes.
        noise = np.random.default_rng(seed + 9000000)
        scans = []
        for _ in range(3):
            raw, _, _ = sim.raycast(targets, radius, phase, 0.0, 0.0, noise, optics)
            wood = wall * (1 + optics.bias) + noise.normal(0.0, optics.range_noise_m, len(wall))
            scans.append(np.where(VISIBLE, np.minimum(raw, np.round(wood, 3)), np.nan))
        center = foreground_center(scans, g, nominal, strict=True)
        for tag, fix in [(label, center), (label + "_clear", isolated_center(scans, nominal, center))]:
            if label == "floor_obstruction":
                out[tag] = (
                    {"status": "no_fix"}
                    if fix is None
                    else {"status": "measured", "error": 1000 * math.dist(fix, truth)}
                )
            else:
                out[tag] = result(n, g, truth, fix, residual)
                out[tag + "_static"] = result(n, g, truth, fix, (0.0, 0.0))
    return {
        "seed": seed,
        "side": side,
        "trench": trench + 1,
        "dx": dx * 1000,
        "dy": dy * (1 - 2 * side) * 1000,
        "results": out,
    }


def summarize(rows):
    measured = aggregate(rows)
    return {
        "n": len(rows),
        "all": measured,
        "bounds": {
            tag: sensitivity(rows, tag) for tag in measured if not tag.startswith("floor_obstruction")
        },
        "over10": {tag: sum(r["results"][tag].get("error", 0) > 10.0 for r in rows) for tag in measured},
        "max_error_mm": {
            tag: max((r["results"][tag].get("error", 0) for r in rows), default=0)
            if metric["measured"]
            else None
            for tag, metric in measured.items()
        },
        "different_fix": {
            tag: sum(
                ("error" in row["results"][tag]) != ("error" in row["results"]["empty_basket"])
                for row in rows
            )
            for tag in ("one", "three")
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--seed", type=int, default=6510000)
    parser.add_argument("--count", type=int, default=2000)
    args = parser.parse_args()
    if not 1 <= args.workers <= 12 or args.count <= 0 or args.count % 8:
        parser.error("use 1..12 workers and a positive sample count divisible by eight")
    args.out.mkdir(parents=True, exist_ok=False)
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        rows = list(pool.map(sample, ((i, args.seed + i) for i in range(args.count)), chunksize=8))
    data = {"seed": args.seed, **summarize(rows)}
    (args.out / "trials.jsonl").write_text("".join(json.dumps(row, allow_nan=False) + "\n" for row in rows))
    (args.out / "summary.json").write_text(json.dumps(data, indent=2, allow_nan=False) + "\n")
    for key, value in data["all"].items():
        print(key, value)


if __name__ == "__main__":
    main()
