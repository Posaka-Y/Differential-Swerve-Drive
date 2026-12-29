"""Stationary scan replay. Estimate X from the ends of both timber side walls."""

import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tools.localization.eval_trench_lines import TIMBER_BOXES, _ball_ranges, _box_ranges

OUT = ROOT / "tmp/front-drop"
Y = 2.481
XEND = 5.038
A = np.deg2rad(np.arange(-360, 361) * 0.25)
U = np.stack((np.cos(A), np.sin(A)), axis=1)


def rot(a):
    return np.array([[np.cos(a), -np.sin(a)], [np.sin(a), np.cos(a)]])


def estimate(scan, prior):
    # Fit the sides close to the robot. A visible edge has longer rays
    # immediately past the wall, not shorter hits on a foreground object.
    x, y, heading = prior
    pts = (U * scan[:, None] + [0.275, 0]) @ rot(heading).T
    ends = []
    slopes = []
    for sign in (-1, 1):
        idx = np.arange(360, 721) if sign == 1 else np.arange(360, -1, -1)
        p = pts[idx]
        r = scan[idx]
        by = Y + sign * 0.481
        mask = (abs(p[:, 1] + y - by) < 0.075) & (p[:, 0] + x < XEND + 0.09)
        support = mask & (p[:, 0] + x < XEND - 0.085) & (p[:, 0] < 1.35)
        if support.sum() < 24:
            return None
        fit = p[support]
        for _ in range(2):
            if len(fit) < 18 or np.ptp(fit[:, 0]) < 0.19:
                return None
            m, b = np.polyfit(fit[:, 0], fit[:, 1], 1)
            fit = fit[abs(fit[:, 1] - m * fit[:, 0] - b) < 0.016]
        if abs(m) > 0.08:
            return None
        slopes.append(np.arctan(m))
        good = (
            mask
            & (abs(p[:, 1] - m * p[:, 0] - b) < 0.023)
            & (abs(p[:, 0] + x - XEND) < 0.10)
        )
        # Scan order is from the opening to the near side wall.
        candidates = []
        for k in np.flatnonzero(good):
            if k < 4 or k + 7 >= len(p):
                continue
            if (r[k - 4 : k] > r[k] + 0.09).sum() < 3 or r[k - 1] <= r[k] + 0.09:
                continue
            if np.sum(abs(p[k : k + 7, 1] - m * p[k : k + 7, 0] - b) < 0.023) < 5:
                continue
            direction = rot(heading) @ U[idx[k]]
            mid = rot(-sign * np.deg2rad(0.125)) @ direction
            t = (b + 0.275 * (m * np.cos(heading) - np.sin(heading))) / (
                mid[1] - m * mid[0]
            )
            end = np.array([0.275 * np.cos(heading), 0.275 * np.sin(heading)]) + t * mid
            candidates.append(float(XEND - (rot(-np.arctan(m)) @ end)[0]))
        if len(candidates) != 1:
            return None
        ends.extend(candidates)
    if abs(ends[0] - ends[1]) > 0.025 or abs(slopes[0] - slopes[1]) > np.deg2rad(2):
        return None
    return float(np.mean(ends))


def simulate(x, kind, seed=12432, n=256):
    rng = np.random.default_rng(seed)
    rows = []
    for _ in range(n):
        y = Y + rng.uniform(-0.02, 0.02)
        h = np.deg2rad(rng.uniform(-1, 1))
        pos = np.array([x, y])
        origin = pos + 0.275 * rot(h)[:, 0]
        rays = U @ rot(h).T
        ranges = np.min(
            [_box_ranges(origin, rays, b) for b in TIMBER_BOXES.values()], axis=0
        )
        basket = np.array([4.838, Y]) if x > 4.18 else pos + [0.652, -0.0356]
        if x < 2.85:
            basket = np.array([3.5, Y])
        for c in [basket, (5.213, 3.462)]:
            ranges = np.minimum(ranges, _ball_ranges(origin, rays, c, 0.121))
        if kind == "loose":
            for y0 in [2.09, 2.87]:
                c = (rng.uniform(4.74, 5.03), y0 + rng.uniform(-0.05, 0.05))
                ranges = np.minimum(ranges, _ball_ranges(origin, rays, c, 0.0317))
        if kind == "blocked":
            ranges = np.minimum(
                ranges, _box_ranges(origin, rays, [4.91, 2.79, 5.16, 2.94])
            )
        error = rng.uniform(-0.05, 0.05)
        prior = (
            x + error,
            y + rng.uniform(-0.025, 0.025),
            h + np.deg2rad(rng.uniform(-2, 2)),
        )
        measured = ranges + rng.normal(0, 0.008, len(A))
        invalid = (measured < 0.1) | (measured > 4.5) | (rng.random(len(A)) < 0.03)
        measured[invalid] = np.nan
        out = estimate(measured, prior)
        rows.append([error * 1000, None if out is None else (out - x) * 1000])
    return {"x": x, "kind": kind, "errors_mm": rows}


if __name__ == "__main__":
    results = []
    for x in [1.962, 2.848, 3.50, 3.9, 4.187, 4.318]:
        for kind in ["clear", "loose", "blocked"]:
            row = simulate(x, kind)
            results.append(row)
            vals = [abs(b) for a, b in row["errors_mm"] if b is not None]
            print(
                x,
                kind,
                len(vals),
                np.round(np.percentile(vals, [95, 100]), 2) if vals else "-",
                flush=True,
            )
    (OUT / "validation.json").write_text(json.dumps(results))
