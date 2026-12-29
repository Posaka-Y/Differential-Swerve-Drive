"""Offline motor pairs. Supply decoded trial folders with speed-spectrum.json."""

import json
import sys
from pathlib import Path

import numpy as np

from tools.fullrate.steady_ab import commands


def rms(x):
    return round(float(np.sqrt(np.mean(np.square(x)))), 3)


def segment(a):
    # Exclude held RPM/current/angle. Use timestamps for delayed command pairs.
    rows = np.flatnonzero(np.all(a[:, 4:7] == 1, axis=1))
    x = a[rows]
    dt = np.diff(x[:, 0])
    if not dt.size or dt.max() > 5:
        raise ValueError("insufficient samples or gap over 5 ms")
    rpm = x[:, 11:13]
    pos = np.unwrap(x[:, 13:15].astype(float), axis=0, period=8192) * 360 / 8192
    integral = ((rpm[:-1] + rpm[1:]) * 0.003 * dt[:, None]).sum(axis=0)
    applied = x[:, 7:9]
    feedback = x[:, 9:11]
    late = rows[rows >= 5]
    errors = [rms(a[late, 9:11] - a[late - k, 7:9]) for k in range(6)]
    steer = (a[:, 7] + a[:, 8]) / 2
    drive = (a[:, 7] - a[:, 8]) / 2
    exceed = x[abs(rpm[:, 0] - rpm[:, 1]) * 32 / 11 / 38 >= 3, 0]
    return {
        "steer_cmd_std": round(float(steer.std()), 3),
        "drive_cmd_std": round(float(drive.std()), 3),
        "steer_cmd_steps_over_300": int(sum(abs(np.diff(steer)) > 300)),
        "above_3rpm_count": len(exceed),
        "last_above_3rpm_ms": int(exceed[-1]) if len(exceed) else None,
        "n": len(x),
        "command_rms": [rms(v) for v in applied.T],
        "feedback_rms": [rms(v) for v in feedback.T],
        "feedback_mean": feedback.mean(axis=0).round(2).tolist(),
        "lag_rmse_0_to_5ms": errors,
        "peak_command": int(abs(applied).max()),
        "rpm_abs_max": abs(rpm).max(axis=0).tolist(),
        "wheel_abs_max": round(
            float(abs(rpm[:, 0] - rpm[:, 1]).max()) * 32 / 11 / 38, 3
        ),
        "angle_range_deg": np.ptp(pos, axis=0).round(3).tolist(),
        "angle_delta_deg": (pos[-1] - pos[0]).round(3).tolist(),
        "rpm_integral_deg": integral.round(3).tolist(),
    }


def review(folder):
    info = json.loads((folder / "fullrate.json").read_text())
    spectrum = json.loads((folder / "speed-spectrum.json").read_text())
    if (
        info["decoder_errors"]
        or spectrum["run"] != folder.name
        or len(info["units"]) != 3
    ):
        raise ValueError("incomplete or mismatched run")
    refs = commands(folder, None)
    records = {}
    for i, u in enumerate(info["units"], 1):
        a = np.loadtxt(
            folder / f"motor_{i}.csv", skiprows=1, dtype=np.int64, delimiter=","
        )
        if (
            not u["continuous"]
            or u["not_enqueued"]
            or len(a) != u["records"]
            or not np.all(np.diff(a[:, 0]) == 1)
        ):
            raise ValueError("invalid motor stream")
        for direction in ("out", "back"):
            key = f"{i}_{direction}"
            leg = spectrum["legs"][key]
            lo, hi = leg["drive_ms"]
            records[key] = segment(a[(a[:, 0] >= lo) & (a[:, 0] <= hi)])
            if records[key]["n"] != leg["fresh_pairs"]:
                raise ValueError("mismatched segment")
        records[f"{i}_last2s"] = segment(a[-2000:])
        # Central zero speed at turn, anchored to first corresponding local block.
        lo = spectrum["legs"][f"{i}_out"]["drive_ms"][1]
        hi = spectrum["legs"][f"{i}_back"]["drive_ms"][0]
        heads = a[(a[:, 2] == 0) & (a[:, 0] > lo) & (a[:, 0] < hi)]
        zeros = [r[0] for r in heads if not any(refs[r[1]][i - 1][1:])]
        if not zeros or zeros[-1] - zeros[0] < 1250:
            raise ValueError("insufficient turn hold")
        t0 = int(zeros[0])
        if any(np.diff(zeros) != 5):
            raise ValueError("interrupted turn hold")
        records[f"{i}_turn_ms"] = t0
        for begin, end in [(0, 1250), (600, 1250), (1050, 1250)]:
            records[f"{i}_turn_{begin}_{end}"] = segment(
                a[(a[:, 0] >= t0 + begin) & (a[:, 0] < t0 + end)]
            )
    return records


if __name__ == "__main__":
    print(
        json.dumps(
            {p.name: review(p) for p in map(Path, sys.argv[1:])},
            indent=2,
            allow_nan=False,
        )
    )
