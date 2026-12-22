"""Evaluate prescribed measured wheel motions against independent north-wall travel."""

import argparse
import csv
import io
import json
import subprocess
import sys
from pathlib import Path

import numpy as np
from scipy.signal import savgol_filter

from tools.constants.drive_installation import AZIMUTH_DEG
from tools.fullrate.identify_response import load
from tools.fullrate.trench_sweep import CONTACT_FIELDS
from tools.fullrate.trench_three_way import displacement, north_wall, scans

ROOT = Path(__file__).resolve().parents[2]


def arguments(config):
    return [str(config[key]) for key in CONTACT_FIELDS]


def inputs(folder, end_s):
    run = load(folder / "fullrate")
    end = run.time[0] + end_s * 1e6
    t, b, dt, v, lo, hi = scans(folder, end)
    keep = (t > -1.45) & (t < 0.18)
    ts, y, yaw, _ = north_wall((t[keep], b, dt, v[keep], lo, hi))
    y = savgol_filter(y, 5, 2)
    # Spin up for 2 seconds before the comparison window.
    time = np.arange(-3200, 1) * 0.001
    tw = (run.time - end) * 1e-6
    if tw[0] > time[0] or tw[-1] < -1e-6:
        raise ValueError("incomplete replay")
    columns = []
    for i, az in enumerate(AZIMUTH_DEG):
        sign = -1 if run.mask & (1 << i) else 1
        columns.extend(
            [
                np.interp(time, tw, run.wheels[:, i, 6] + az),
                np.interp(time, tw, run.wheels[:, i, 7] * sign),
            ]
        )
    buf = io.StringIO()
    np.savetxt(buf, np.stack(columns, axis=1), fmt="%.9f")
    theta = np.interp(time, ts, savgol_filter(yaw, 7, 2))
    return buf.getvalue(), time, -np.exp(1j * theta), ts, y


def score(data, config):
    rows, time, rotation, ts, y = data
    result = subprocess.run(
        [ROOT / "central_firmware/build/host/sil/contact_replay"],
        input=" ".join(arguments(config)) + "\n" + rows,
        text=True,
        capture_output=True,
        check=True,
    )
    motion = np.loadtxt(io.StringIO(result.stdout))
    if motion.shape != (len(time), 4) or not np.isfinite(motion).all():
        raise ValueError("invalid motion")
    north = ((motion[:, 0] + 1j * motion[:, 1]) * rotation).imag
    q = np.linspace(-1.19164, 0, 121)
    lidar = np.interp(q, ts, y) * 1000
    diff = displacement(time, north, q) - (lidar - lidar[0])
    return dict(
        rmse_mm=np.sqrt(np.mean(diff**2)),
        **{
            f"last_{ms}_mm": displacement(time, north, np.array([-ms * 0.001, 0]))[-1]
            for ms in (300, 500, 800)
        },
        limited=int(motion[-1, 3] - motion[-501, 3]),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("logs", type=Path)
    parser.add_argument("config", type=Path)
    args = parser.parse_args()
    config = json.loads(args.config.read_text())
    windows = json.loads(
        (ROOT / "output/sim-review/three-way-20261222/windows.json").read_text()
    )
    writer = None
    for ident in ["192819", "204604", "205029"]:
        (folder,) = args.logs.glob(f"trench_four_*_20261222_{ident}")
        data = inputs(folder, windows[ident]["end_run_s"])
        cases = [dict(config, longitudinal=k) for k in (1, 1.5, 2, 3, 4, 6, 8, 12, 16)]
        cases.extend(
            dict(config, brake_scale=k) for k in (0.15, 0.2, 0.25, 0.33, 0.5, 0.75)
        )
        cases.extend(dict(config, mu=k) for k in (0.2, 0.3, 0.6))
        for params in cases:
            row = {"run": ident, **params, **score(data, params)}
            if writer is None:
                writer = csv.DictWriter(sys.stdout, list(row), lineterminator="\n")
                writer.writeheader()
            writer.writerow(row)


if __name__ == "__main__":
    main()
