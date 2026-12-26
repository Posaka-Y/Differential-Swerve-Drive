"""Offline time-dilation bounds along a fixed recorded route. No gain updates."""

from __future__ import annotations

import argparse
import bisect
import json
from collections import defaultdict
from itertools import pairwise
from pathlib import Path

from .geometry import OPENING


def intervals(trace):
    """Return (dt,dZ,dR,dTheta) on the observation grid, split at exact releases."""
    events = OPENING["actions"]
    split = []
    t = 0.0
    for a in events:
        t += a["seconds"]
        split.append(t)
    group = defaultdict(list)
    all_steps = []
    last = None
    with trace.open() as f:
        for raw in f:
            row = json.loads(raw)
            if last is None:
                last = {**row, "t_s": 0.0}
            a, b = last["t_s"], row["t_s"]
            if not 0 < b - a <= 0.020001:
                raise ValueError("trace gap")
            d = [row["pose"][i] - last["pose"][i] for i in (4, 5, 3)]
            points = [a] + [s for s in split if a < s < b] + [b]
            for left, right in pairwise(points):
                name = row.get("phase", "fall")
                k = bisect.bisect_right(split, (left + right) / 2)
                if k < len(events):
                    ev = events[k]
                    name = ev["phase"] + str(ev["ball"] or "")
                part = [right - left, *[v * (right - left) / (b - a) for v in d]]
                group[name].append(part)
                all_steps.append(part)
            last = row
    if not last or last.get("phase") != "clear_head":
        raise ValueError("expected a complete red possession bid")
    return group, all_steps


def warp(samples, zr_mm_s, theta):
    return sum(
        max(dt, abs(z) * 1000 / zr_mm_s, abs(r) * 1000 / zr_mm_s, abs(a) / theta) for dt, z, r, a in samples
    )


def analyze(trace):
    phases, all_steps = intervals(trace)
    start = [
        x for k, seq in phases.items() if k.startswith(("push_", "fetch", "deposit", "fall")) for x in seq
    ]
    if abs(sum(x[0] for x in start) - OPENING["seconds"]) > 0.00001:
        raise ValueError("opening and continuation do not meet")
    factors = {k: round(warp(v, 35.0, 3.0) / sum(x[0] for x in v), 7) for k, v in phases.items()}
    results = []
    for v in (35, 100, 150, 200, 220, 230, 250, 300, 350):
        results.append(
            {
                "speed": v,
                "opening": round(warp(start, v, 3.0), 3),
                "total": round(warp(all_steps, v, 3.0), 3),
            }
        )
    lo, hi = 35, 350
    for _ in range(22):
        mid = (lo + hi) / 2
        if warp(all_steps, mid, 3.0) > 180:
            lo = mid
        else:
            hi = mid
    return {
        "trajectory": trace.name,
        "opening_z_m": round(sum(abs(x[1]) for x in start), 6),
        "total_z_m": round(sum(abs(x[1]) for x in all_steps), 6),
        "total_r_m": round(sum(abs(x[2]) for x in all_steps), 6),
        "speed_floor_mm_s": round(hi, 3),
        "warped": results,
        "theta15_s": round(warp(all_steps, 350, 1.5), 3),
        "factors35": factors,
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("trace", type=Path)
    p.add_argument("--out", type=Path, default=Path(__file__).with_name("zr35.json"))
    args = p.parse_args()
    d = analyze(args.trace)
    args.out.write_text(json.dumps(d, indent=2, allow_nan=False) + "\n")
    print(d)
