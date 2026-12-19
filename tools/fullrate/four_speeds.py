"""Combine four matched 1 kHz tests. All inputs are local files."""

import json
import math
import sys
from pathlib import Path

import numpy as np

from tools.fullrate import motion_review, motor_review, spectrum

TRIALS = ("064212-ac0ee402", "064521-739093d9", "064806-ff484b26", "065121-f8eeb033")


def rotor_check(x, j):
    """Cross-validate a fixed-angle harmonic fit on later samples, same leg."""
    theta = x[:, 13 + j] * 2 * np.pi / 8192
    y = x[:, 11 + j].astype(float)
    split = len(y) // 2

    def score(orders):
        design = np.column_stack(
            [np.ones_like(y)]
            + [fn(theta * k) for k in orders for fn in (np.cos, np.sin)]
        )
        beta = np.linalg.lstsq(design[:split], y[:split], rcond=None)[0]
        residual = y[split:] - design[split:] @ beta
        return float(
            1 - np.sum(residual**2) / np.sum((y[split:] - y[:split].mean()) ** 2)
        )

    return {str(k): score(k) for k in [(14, 28), (13, 27), (15, 29), (7, 14, 28)]}


def frequency(raw, lo, hi, rpm):
    x = raw[(raw[:, 0] >= lo) & (raw[:, 0] <= hi) & (raw[:, 5] == 1) & (raw[:, 6] == 1)]
    m, n = x[:, 11:13].T
    d = spectrum.series(
        raw,
        np.column_stack(
            [
                x[:, 0],
                (m + n) / 38,
                (m - n) / 38,
                (x[:, 9] + x[:, 10]) / 2,
                (x[:, 9] - x[:, 10]) / 2,
                (x[:, 7] + x[:, 8]) / 2,
                (x[:, 7] - x[:, 8]) / 2,
            ]
        ),
    )
    f, z = spectrum.spectra(d)
    hz = rpm * 19 / spectrum.SCALE[1] / 60 * 28
    b = abs(f - hz) <= 0.1 * hz
    v, w = z[0][:, b], z[4][:, b]
    return {
        "rotors": [rotor_check(x, j) for j in range(2)],
        "duration_s": d.shape[1] / 1000,
        "rpm_vs_angle_rms": float(np.linalg.norm(v) / np.linalg.norm(w)),
        "band_coherence_phase": spectrum.cross(v, w),
        "mean_wheel_rpm": float(d[0].mean()),
    }


def report(folder):
    motion = motion_review.review(folder)
    motors = motor_review.review(folder)
    score = json.loads((folder / "score.json").read_text())
    psd = json.loads((folder / "speed-spectrum.json").read_text())
    assert motion["rpm"] == psd["wheel_target_rpm"]
    freq = {}
    for i in (1, 2, 3):
        raw = np.loadtxt(
            folder / f"motor_{i}.csv", skiprows=1, delimiter=",", dtype=np.int64
        )
        for leg in ("out", "back"):
            key = f"{i}_{leg}"
            rec = psd["legs"][key]
            freq[key] = frequency(raw, *rec["drive_ms"], motion["rpm"])
            freq[key]["peak_hz"] = rec["peaks_hz_above_5"]
    return {
        "motion": motion,
        "motors": motors,
        "frequency": freq,
        "lidar_mm_deg": score["lidar_delta_mm_deg"],
        "return_mm": math.hypot(*score["lidar_delta_mm_deg"][:2]),
    }


if __name__ == "__main__":
    print(
        json.dumps(
            [report(Path(sys.argv[1]) / ("cross-cycle-20261220-" + r)) for r in TRIALS],
            indent=2,
            allow_nan=False,
        )
    )
