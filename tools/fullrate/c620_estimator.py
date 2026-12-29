"""Reproduce reported rotor rpm from angle words, using local logs only."""

import json
import sys
from pathlib import Path

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view

from tools.fullrate.four_speeds import TRIALS
from tools.fullrate.steady_ab import RUN

HISTORY = 12
CPR = 8192


def samples(rows, motor):
    # No padding, interpolation, held packets or gaps in the full 13-point window.
    valid = sliding_window_view(rows[:, 5 + motor], HISTORY + 1).all(1)
    valid &= rows[HISTORY:, 0] - rows[:-HISTORY, 0] == HISTORY
    diff = (np.diff(rows[:, 13 + motor].astype(float)) + CPR / 2) % CPR - CPR / 2
    x = sliding_window_view(diff, HISTORY)[valid, ::-1] * 60000 / CPR
    return x, rows[HISTORY:, 11 + motor][valid]


def slope(n):
    # Least-squares line through n+1 equally spaced angle samples.
    w = np.arange(1, n + 1) * np.arange(n, 0, -1)
    return w / w.sum()


def rms(x):
    return float(np.sqrt(np.mean(x * x)))


def compare(x, y):
    candidates = {}
    for n in range(1, 9):
        for lag in range(5):
            block = x[:, lag : lag + n]
            candidates[f"diff_{n}_{lag}"] = rms(block.mean(1) - y)
            candidates[f"line_{n}_{lag}"] = rms(block @ slope(n) - y)
    return candidates


def block(folder, unit):
    a = np.loadtxt(
        folder / f"motor_{unit}.csv", delimiter=",", skiprows=1, dtype=np.int64
    )
    if not np.all(np.diff(a[:, 0]) == 1):
        raise ValueError("drive time discontinuity")
    return a


def evaluate(folder, holdout=False):
    meta = json.loads((folder / "fullrate.json").read_text())
    if meta["decoder_errors"] or not all(u["continuous"] for u in meta["units"]):
        raise ValueError("bad input")
    if not holdout:
        spec = json.loads((folder / "speed-spectrum.json").read_text())
        if spec["run"] != folder.name:
            raise ValueError("trial mismatch")
    parts = []
    details = {}
    for unit in range(1, 4):
        a = block(folder, unit)
        if len(a) != meta["units"][unit - 1]["records"]:
            raise ValueError("short CSV")
        for leg in ["all"] if holdout else ["out", "back"]:
            lo, hi = (
                (a[0, 0], a[-1, 0])
                if holdout
                else spec["legs"][f"{unit}_{leg}"]["drive_ms"]
            )
            b = a[(a[:, 0] >= lo) & (a[:, 0] <= hi)]
            for j in (0, 1):
                x, y = samples(b, j)
                if holdout:
                    # Held-out run includes stops. Keep only moving windows by angle.
                    moving = abs(x.mean(1)) > 30
                    x, y = x[moving], y[moving]
                parts.append(np.column_stack([x, y]))
                err = compare(x, y)
                details[f"{unit}_{leg}_M{j + 1}"] = {
                    "n": len(y),
                    "best": min(err, key=err.get),
                    "diff1": err["diff_1_0"],
                    "diff5": err["diff_5_0"],
                    "line5": err["line_5_0"],
                }
    z = np.vstack(parts)
    x, y = z[:, :-1], z[:, -1]
    err = compare(x, y)
    return {
        "run": folder.name,
        "n": len(y),
        "best": min(err, key=err.get),
        "rmse": err,
        "series": details,
        "fit_fir_12": np.linalg.lstsq(x, y, rcond=None)[0].tolist(),
    }


if __name__ == "__main__":
    root = Path(sys.argv[1])
    report = {
        rpm: evaluate(root / ("cross-cycle-20261220-" + r))
        for rpm, r in zip((15, 30, 45, 60), TRIALS, strict=True)
    }
    report["other_run"] = evaluate(root / RUN, True)
    print(json.dumps(report, indent=2, allow_nan=False))
