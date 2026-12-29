"""Offline stationary, three-scan movement check against a camera target.
Simulated first returns. Invalid fits never authorize a grasp.
"""

import json
import sys
from multiprocessing import get_context
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tools.localization.eval_trench_lines import TIMBER_BOXES, _ball_ranges, _box_ranges

OUT = ROOT / "tmp/front-sequences"
R = 0.121
B = np.deg2rad(np.arange(-360, 361) * 0.25)
UNIT = np.stack([np.cos(B), np.sin(B)], 1)


def estimate(points, prior):
    # Restrict to the front surface of the expected arc. No hit labels.
    c = prior.copy()
    for i in range(6):
        diff = c - points
        dist = np.linalg.norm(diff, axis=1)
        ok = (abs(dist - R) < [0.060, 0.038, 0.026, 0.020, 0.018, 0.016][i]) & (
            np.sum(diff * points, axis=1) > 0
        )
        if ok.sum() < 16:
            return None
        J = diff[ok] / dist[ok, None]
        if np.linalg.eigvalsh(J.T @ J)[0] < 0.06 * len(J):
            return None
        c -= np.linalg.lstsq(J, dist[ok] - R, rcond=None)[0]
    if np.ptp(points[ok] @ np.array([-c[1], c[0]]) / np.linalg.norm(c)) < 0.135:
        return None
    return c


def test(args):
    row, loss, clutter, shift = args
    a = row["attempts"][-1]
    x, y, yaw = a["goal"]
    ang = np.deg2rad(yaw - 90)
    rot = np.array([[np.cos(ang), -np.sin(ang)], [np.sin(ang), np.cos(ang)]])
    laser = np.array([x, y]) + 0.275 * rot[:, 0]
    center = np.array([row["x"], 2.481 + row["dy"]])
    nominal = (center - laser) @ rot
    walls = np.min(
        [_box_ranges(laser, UNIT @ rot.T, b) for b in TIMBER_BOXES.values()], axis=0
    )
    rng = np.random.default_rng(4157 + int(x * 1e4))
    stats = {"accept": 0, "moved": 0, "unknown": 0, "accept5": 0, "accept4": 0}
    for _ in range(24):
        direction = rng.uniform(-np.pi, np.pi)
        actual = nominal + shift * np.array([np.cos(direction), np.sin(direction)])
        prior = nominal + rng.normal(0, 0.002, 2)
        returns = _ball_ranges(np.zeros(2), UNIT, actual, rng.uniform(0.118, 0.124))
        # One loose supply in front of the basket, or a clear line of sight.
        rr = walls
        if clutter:
            offset = rng.uniform(-0.12, 0.12)
            along = nominal / np.linalg.norm(nominal)
            ball = nominal - 0.20 * along + offset * np.array([-along[1], along[0]])
            rr = np.minimum(walls, _ball_ranges(np.zeros(2), UNIT, ball, 0.03167))
        fits = []
        for _ in range(3):
            scan = np.minimum(np.where(rng.random(len(B)) < loss, np.inf, returns), rr)
            scan += rng.normal(0, 0.008, len(scan))
            v = (scan >= 0.10) & (scan <= 0.75)
            fit = estimate(UNIT[v] * scan[v, None], prior)
            if fit is not None:
                fits.append(fit)
        if len(fits) < 2:
            stats["unknown"] += 1
        else:
            delta = np.linalg.norm(np.median(fits, axis=0) - prior)
            stats["moved" if delta > 0.008 else "accept"] += 1
            stats["accept5"] += int(delta <= 0.005)
            stats["accept4"] += int(delta <= 0.004)
    return dict(x=row["x"], dy=row["dy"], loss=loss, ball=clutter, shift=shift, **stats)


if __name__ == "__main__":
    rows = [
        r
        for r in map(json.loads, (OUT / "refine.jsonl").read_text().splitlines())
        if r["extension"] == 0.304 and r.get("passed") and abs(r["dy"]) <= 0.25
    ]
    assert rows
    jobs = [
        (r, loss, ball, shift)
        for r in rows
        for loss, ball in [(0.35, False), (0.7, True), (1.0, True)]
        for shift in (0.0, 0.01, 0.03, 0.06)
    ]
    with get_context("fork").Pool(8) as pool:
        result = pool.map(test, jobs)
    (OUT / "guard.json").write_text(json.dumps(result, indent=1))
    for loss in [0.35, 0.7, 1.0]:
        for shift in [0.0, 0.01, 0.03, 0.06]:
            subset = [r for r in result if r["loss"] == loss and r["shift"] == shift]
            print(
                loss,
                shift,
                {
                    k: sum(r[k] for r in subset)
                    for k in ["accept", "moved", "unknown", "accept5", "accept4"]
                },
            )
