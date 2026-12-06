import csv
import ctypes
import json
import sys

import numpy as np
from scipy.optimize import differential_evolution

from common import WORK as work, signal

unit = int(sys.argv[1])
runlist = sorted((work / "logs/2026-12-02/float").iterdir())
api = ctypes.CDLL(str(work / "float_drive.so")).float_drive
arr = np.ctypeslib.ndpointer(dtype=np.float64, ndim=1, flags="C_CONTIGUOUS")
api.argtypes = [arr, ctypes.c_int, arr, ctypes.c_double, arr, arr]
api.restype = None


def prepare(run):
    events = list(
        map(json.loads, (run / "converted/events.jsonl").read_text().splitlines())
    )
    steps = [e for e in events if e.get("kind") == "drive"]
    cmd = signal(
        run, unit, "cmd", ["wheel_body_rpm", "wheel_accel_rpm_s", "duration_us"]
    )
    state = signal(run, unit, "state", ["wheel_body_rpm"])
    diag = signal(run, unit, "diag", ["drive_mode_cmd_raw"])
    t = np.arange(
        max(cmd[0, 0], steps[0]["t"] - 0.4),
        steps[-1]["t"] + steps[-1]["seconds"] + 0.02,
        0.001,
    )
    c = cmd[np.searchsorted(cmd[:, 0], t, side="right") - 1]
    target = c[:, 1] + np.minimum(t - c[:, 0], c[:, 3] * 1e-6) * c[:, 2]
    windows = []
    for s in steps:
        dt = state[:, 0] - s["t"]
        mask = (dt >= 0) & (dt < s["seconds"])
        d = diag[(diag[:, 0] >= s["t"] + 1) & (diag[:, 0] < s["t"] + s["seconds"])]
        windows.append(
            (
                s,
                dt[mask],
                np.rint((state[mask, 0] - t[0]) * 1000).astype(int),
                state[mask, 1],
                np.rint((d[:, 0] - t[0]) * 1000).astype(int),
                np.mean(abs(d[:, 1])),
            )
        )
    return t, target, windows


cases = list(map(prepare, runlist))


def run_case(p, case, ff):
    t, cmd, ws = case
    wheel = np.empty_like(t)
    current = np.empty_like(t)
    api(cmd, len(t), p, ff, wheel, current)
    metrics = []
    cost = 0
    for s, dt, idx, real, di, amps in ws:
        # Host command reception and feedback reception have a combined effective delay.
        sim = wheel[np.maximum(0, idx - round(p[6]))]
        launch = dt < 0.5
        tail = dt > s["seconds"] - 1
        sign = np.sign(s["rpm"])
        rms = lambda v: np.mean(v * v) ** 0.5
        error = sim - real
        mid = (dt >= 0.5) & (dt < 1.5)
        sim_raw = np.mean(abs(current[di]))
        cost += (
            rms(error[launch]) + 0.5 * rms(error[~launch]) + 0.018 * abs(sim_raw - amps)
        )
        metrics.append(
            dict(
                target=s["rpm"],
                launch_rmse=rms(error[launch]),
                wheel_rmse=rms(error),
                real_peak=max(sign * real),
                sim_peak=max(sign * sim),
                real_tail=np.mean(real[tail]),
                sim_tail=np.mean(sim[tail]),
                real_mid=np.mean(real[mid]),
                sim_mid=np.mean(sim[mid]),
                rise_real_ms=1000 * dt[np.argmax(sign * real >= 5)],
                rise_sim_ms=1000 * dt[np.argmax(sign * sim >= 5)],
                real_raw=amps,
                sim_raw=sim_raw,
            )
        )
    return cost, metrics, wheel, current


bounds = [(0.4, 5), (40, 320), (40, 320), (0, 8), (1, 12), (180, 650), (0, 35)]


def loss(p):
    return sum(run_case(p, c, 600)[0] for c in cases[:2])


res = differential_evolution(
    loss, bounds, seed=102 + unit, maxiter=23, popsize=5, polish=False
)
prior = [
    [1, 150, 150, 2, 1, 300, 0],
    [2.5, 150, 150, 1, 1, 300, 0],
    [1.5, 250, 250, 0, 1, 250, 0],
][unit - 1]
rows = []
for i, (run, case) in enumerate(zip(runlist, cases)):
    for label, p in [("prior", np.array(prior, dtype=float)), ("fit", res.x)]:
        _, metrics, wheel, current = run_case(p, case, 450 if i == 4 else 600)
        for row in metrics:
            rows.append(
                dict(
                    run=run.name,
                    unit=unit,
                    model=label,
                    split="train" if i < 2 else "validation",
                    **row,
                )
            )
        if label == "fit":
            np.savez_compressed(
                work / f"sil-{unit}-{run.name}.npz",
                t=case[0] + round(p[6]) * 0.001,
                wheel=wheel,
                current=current,
            )
(work / f"plant-id{unit}.json").write_text(
    json.dumps(
        dict(
            inertia=res.x[0],
            positive_friction=res.x[1],
            negative_friction=res.x[2],
            viscosity=res.x[3],
            current_lag_ticks=res.x[4],
            static_friction=res.x[5],
            delay_ms=round(res.x[6]),
            train_cost=res.fun,
        ),
        indent=2,
    )
    + "\n"
)
with (work / f"sil-id{unit}.csv").open("w") as f:
    w = csv.DictWriter(f, fieldnames=rows[0])
    w.writeheader()
    w.writerows(rows)
