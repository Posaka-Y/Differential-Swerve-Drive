import csv
import ctypes
import json
import sys

import numpy as np
from scipy.optimize import differential_evolution

from common import WORK as work, signal

unit = int(sys.argv[1])
p = json.loads((work / f"plant-id{unit}.json").read_text())
wheel = np.array(
    [
        p[k]
        for k in (
            "inertia",
            "positive_friction",
            "negative_friction",
            "viscosity",
            "current_lag_ticks",
            "static_friction",
        )
    ]
)
apis = []
arr = np.ctypeslib.ndpointer(dtype=np.float64, ndim=1, flags="C_CONTIGUOUS")
for variant in ("stock", "candidate"):
    fn = ctypes.CDLL(str(work / f"steer-{variant}.so")).float_steer
    fn.argtypes = [arr, ctypes.c_int, arr, arr, ctypes.c_double, arr, arr]
    fn.restype = None
    apis.append(fn)


def prepare(run):
    ev = list(
        map(json.loads, (run / "converted/events.jsonl").read_text().splitlines())
    )
    steps = [s for s in ev if s.get("kind") == "steer"]
    cmd = signal(
        run,
        unit,
        "cmd",
        ["steer_body_deg", "steer_rate_dps", "steer_accel_dps2", "duration_us"],
    )
    state = signal(run, unit, "state", ["wheel_body_rpm", "steer_body_deg"])
    t = np.arange(
        steps[0]["t"] - 0.2, steps[-1]["t"] + steps[-1]["seconds"] + 0.01, 0.001
    )
    c = cmd[np.searchsorted(cmd[:, 0], t, side="right") - 1]
    dt = np.minimum(t - c[:, 0], c[:, 4] * 1e-6)
    command = np.column_stack(
        [
            c[:, 1] + dt * c[:, 2] + 0.5 * dt * dt * c[:, 3],
            c[:, 2] + dt * c[:, 3],
            c[:, 3],
        ]
    ).ravel()
    windows = []
    for s in steps:
        sub = state[(state[:, 0] >= s["t"]) & (state[:, 0] < s["t"] + s["seconds"])]
        windows.append((s, np.rint((sub[:, 0] - t[0]) * 1000).astype(int), sub))
    return t, command, windows


runs = sorted((work / "logs/2026-12-02/float").iterdir())[2:]
cases = list(map(prepare, runs))


def simulate(params, i):
    t, cmd, windows = cases[i]
    angle = np.empty_like(t)
    rpm = np.empty_like(t)
    apis[int(i > 0)](cmd, len(t), wheel, params, 450 if i == 2 else 600, angle, rpm)
    rows = []
    cost = 0
    for s, idx, real in windows:
        j = np.clip(idx - round(params[6]), 0, len(t) - 1)
        rate = rpm[j]
        err = angle[j] - real[:, 2]
        active = real[:, 0] < s["t"] + 0.7
        rms = lambda v: np.mean(v * v) ** 0.5
        peak = max(abs(rate))
        cost += (
            rms(err[active])
            + 0.15 * rms(real[active, 1] - rate[active])
            + 0.12 * abs(peak - max(abs(real[:, 1])))
        )
        rows.append(
            dict(
                run=runs[i].name,
                unit=unit,
                step=s["index"],
                angle_rmse=rms(err),
                wheel_rmse=rms(real[:, 1] - rate),
                real_peak=max(abs(real[:, 1])),
                sim_peak=peak,
            )
        )
    return cost, rows, angle, rpm


bounds = [(0.35, 6), (20, 650), (0, 12), (1, 12), (-500, 500), (-1.3, 1.3), (0, 35)]
res = differential_evolution(
    lambda x: simulate(x, 0)[0],
    bounds,
    seed=277 + unit,
    maxiter=28,
    popsize=6,
    polish=False,
)
rows = []
for i, (run, case) in enumerate(zip(runs, cases)):
    _, metrics, angle, rpm = simulate(res.x, i)
    rows.extend(metrics)
    np.savez_compressed(
        work / f"steer-{unit}-{run.name}.npz",
        t=case[0] + round(res.x[6]) * 0.001,
        angle=angle,
        wheel=rpm,
    )
with (work / f"steer-id{unit}.csv").open("w") as f:
    w = csv.DictWriter(f, fieldnames=rows[0])
    w.writeheader()
    w.writerows(rows)
(work / f"steer-id{unit}.json").write_text(
    json.dumps(
        dict(
            zip(
                (
                    "inertia",
                    "kinetic_friction",
                    "viscosity",
                    "current_lag_ticks",
                    "differential_drag",
                    "cross_inertia",
                    "delay_ms",
                ),
                res.x,
            )
        ),
        indent=2,
    )
    + "\n"
)
