"""Reproduce the untuned 045244 contact comparison. Inputs remain read-only."""

import argparse
from pathlib import Path

import numpy as np

from simulation.isaac_sim.axle_friction import float_prior

from .lab import evaluate
from .score import compare


def candidates():
    # Match the first twelve positions of first_fit and retain the 7-column grid.
    return [
        {"name": f"{key}-{i}", "round_treads": True, "lag_ms": 3.77, **params}
        for key, params, n in (
            ("nofric", {}, 4),
            ("prior", float_prior(), 8),
            ("repeat", float_prior(), 36),
        )
        for i in range(n)
    ]


def read(path):
    with np.load(path) as data:
        return dict(data)


def metrics(a, leg):
    direction = 1 if leg == "out" else -1
    signs = np.array([1, -1, -1]) * direction
    phase = a["phase"] == leg
    start = a["cmd_t"][phase & (a["cmd_twist"][:, 0] != 0)][0]
    end = a["cmd_t"][phase][-1]

    def cruise(t):
        return (t >= start + 2) & (t < end - 1)

    mask = cruise(a["drive_t"])
    rpm = a["wheel_rad_s"][mask] * (30 / np.pi) * signs
    # Real motor packets are asynchronous. The aligned array may be missing.
    if "motor_t" in a:
        raw = sum(
            sign
            * np.nanmean(
                a["motor_feedback_raw"][cruise(a["motor_t"]) & (a["motor_unit"] == i)]
                @ [0.5, -0.5]
            )
            for i, sign in enumerate(signs, 1)
        )
    else:
        raw = np.mean(a["current"][mask] @ [0.5, -0.5] @ signs)
    t = a["odom_t"] - start
    vx = a["odom_twist"][:, 0] * direction

    def hit(threshold):
        reached = t[(t >= 0) & (t < end - start) & (vx >= threshold)]
        return reached[0] * 1000 if reached.size else np.nan

    idle = np.ptp(a["odom_pose"][(t >= -3) & (t < 0), 0]) * 1000
    return np.array(
        [rpm.mean(), rpm.std(), raw, hit(0.005), hit(0.051), idle, mask.sum()]
    )


def summarize(real, runs):
    scores = [compare(real, a)[0] for a in runs]
    for leg in ("out", "back"):
        rows = np.stack([metrics(a, leg) for a in runs])
        errors = np.array(
            [
                [
                    d[leg][k]
                    for k in (
                        "wheel_rmse_rpm",
                        "vx_rmse_mm_s",
                        "lag_error_ms",
                        "stop_error_mm",
                        "wheel_peak_rpm",
                        "wheel_n",
                        "odom_n",
                    )
                ]
                + [d["home_error_mm"]]
                for d in scores
            ]
        )
        print(
            leg,
            len(rows),
            "rpm sd raw 5ms 51ms idle_mm n",
            np.median(rows, 0).round(3),
            "spread_ms",
            np.ptp(rows[:, 4]).round(3),
        )
        print(
            "RMSE rpm/mm_s, lag ms, stop mm, peak rpm, wheel/odom n, home mm (median/max)",
            np.round([np.median(errors, 0), errors.max(0)], 3),
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--simulate", action="store_true")
    args = parser.parse_args()
    if args.simulate and None in evaluate(args.run, candidates(), args.output):
        raise RuntimeError("failed lane, inspect run.json")
    real = read(args.run)
    summarize(real, [real])
    for root in (args.run.parent / "first", args.output):
        for key, n in (("nofric", 4), ("prior", 8), ("repeat", 36)):
            if key == "repeat" and root != args.output:
                continue
            print(root, key)
            summarize(real, [read(root / f"{key}-{i}" / "run.npz") for i in range(n)])


if __name__ == "__main__":
    main()
