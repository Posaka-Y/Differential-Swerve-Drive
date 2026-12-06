"""Continuous lifted module replay with a fresh controller per run and ID."""

import argparse
import csv
import ctypes
import json
import numpy as np

from common import WORK as work, signal

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument(
    "--counterfactual-450",
    action="store_true",
    help="Replay e24689a1 commands unchanged with a 450 raw Coulomb FF",
)
alternate = parser.parse_args().counterfactual_450
output_name = "counterfactual-450" if alternate else "full"
rows = []
ptr = np.ctypeslib.ndpointer(dtype=np.float64, ndim=1, flags="C_CONTIGUOUS")
for run in sorted((work / "logs/2026-12-02/float").iterdir()):
    events = list(
        map(json.loads, (run / "converted/events.jsonl").read_text().splitlines())
    )
    tag = next(
        e["drive_tag"] for e in events if e.get("event") == "manual_waiting_for_options"
    )
    if alternate and tag != "e24689a1":
        continue
    steps = [s for s in events if s.get("event") == "float_step"]
    if tag not in ("dffe3202", "e24689a1", "73b11c18"):
        raise ValueError(f"Unknown firmware tag {tag}")
    variant = "stock" if tag == "dffe3202" else "candidate"
    api = ctypes.CDLL(str(work / f"steer-{variant}.so")).float_module
    api.argtypes = [
        ptr,
        ctypes.c_int,
        ctypes.c_int,
        ptr,
        ptr,
        ctypes.c_double,
        ptr,
        ptr,
    ]
    api.restype = None
    for unit in (1, 2, 3):
        drive = json.loads((work / f"plant-id{unit}.json").read_text())
        steer = json.loads((work / f"steer-id{unit}.json").read_text())
        d = np.array(
            [
                drive[k]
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
        p = np.array(
            [
                steer[k]
                for k in (
                    "inertia",
                    "kinetic_friction",
                    "viscosity",
                    "current_lag_ticks",
                    "differential_drag",
                    "cross_inertia",
                    "delay_ms",
                )
            ]
        )
        cmd = signal(
            run,
            unit,
            "cmd",
            [
                "steer_body_deg",
                "steer_rate_dps",
                "steer_accel_dps2",
                "wheel_body_rpm",
                "wheel_accel_rpm_s",
                "duration_us",
            ],
        )
        obs = signal(run, unit, "state", ["wheel_body_rpm", "steer_body_deg"])
        t = np.arange(
            cmd[0, 0],
            min(steps[-1]["t"] + steps[-1]["seconds"] + 0.01, cmd[-1, 0] + 0.02),
            0.001,
        )
        c = cmd[np.searchsorted(cmd[:, 0], t, side="right") - 1]
        age = t - c[:, 0]
        dt = np.minimum(age, c[:, 6] * 1e-6)
        moving = age < c[:, 6] * 1e-6
        target = np.column_stack(
            [
                c[:, 1] + dt * c[:, 2] + 0.5 * dt * dt * c[:, 3],
                (c[:, 2] + dt * c[:, 3]) * moving,
                c[:, 3] * moving,
                c[:, 4] + dt * c[:, 5],
            ]
        )
        a = np.empty_like(t)
        w = np.empty_like(t)
        api(
            target.ravel(),
            len(t),
            4,
            d,
            p,
            450 if alternate or tag == "73b11c18" else 600,
            a,
            w,
        )
        np.savez_compressed(
            work / f"{output_name}-{unit}-{run.name}.npz",
            time=t,
            wheel=w,
            angle=a,
            targets=target,
        )
        for step in steps:
            if step["kind"] == "rest":
                continue
            b = obs[
                (obs[:, 0] >= step["t"])
                & (obs[:, 0] < min(t[-1], step["t"] + step["seconds"]))
            ]
            time = b[:, 0] - step["t"]
            delay = drive["delay_ms"] if step["kind"] == "drive" else steer["delay_ms"]
            pred = np.interp(b[:, 0] - delay * 0.001, t, w)
            angle = np.interp(b[:, 0] - steer["delay_ms"] * 0.001, t, a)
            sign = np.sign(step["rpm"]) or 1
            peak = lambda x: max(sign * x) if step["kind"] == "drive" else max(abs(x))
            rms = lambda x: np.mean(x * x) ** 0.5
            tail = time >= step["seconds"] - 1
            mid = (time >= 0.5) & (time < 1.5)
            rows.append(
                dict(
                    run=run.name,
                    tag=tag,
                    unit=unit,
                    step=step["index"],
                    kind=step["kind"],
                    target=step["rpm"] or step["deg"],
                    wheel_rmse=rms(pred - b[:, 1]),
                    angle_rmse=rms(angle - b[:, 2]),
                    launch_rmse=rms((pred - b[:, 1])[time < 0.5]),
                    peak_sim=peak(pred),
                    peak_real=peak(b[:, 1]),
                    tail_sim=np.mean(pred[tail]),
                    tail_real=np.mean(b[tail, 1]),
                    mid_sim=np.mean(pred[mid]),
                    mid_real=np.mean(b[mid, 1]),
                )
            )
with (work / f"{output_name}.csv").open("w") as f:
    w = csv.DictWriter(f, fieldnames=rows[0])
    w.writeheader()
    w.writerows(rows)
