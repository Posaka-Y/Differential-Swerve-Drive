"""Compare the calibrated full-CAD bench and hardware at observed sample times."""

import csv
import json
import numpy as np
from common import WORK, signal

rows = []
for prefix, match in (("module-", "*000723*"), ("module450-", "*002743*")):
    (run,) = (WORK / "logs/2026-12-02/float").glob(match)
    trace = np.load(WORK / (prefix + run.name + ".npz"))
    assert np.isfinite(trace["feedback"]).all()
    events = list(
        map(json.loads, (run / "converted/events.jsonl").read_text().splitlines())
    )
    for unit in (1, 2, 3):
        obs = signal(run, unit, "state", ["wheel_body_rpm", "steer_body_deg"])
        drive = json.loads((WORK / f"plant-id{unit}.json").read_text())
        steer = json.loads((WORK / f"steer-id{unit}.json").read_text())
        angle = np.unwrap(trace["feedback"][:, 3 * (unit - 1)], period=360)
        for s in (e for e in events if e.get("kind") in ("drive", "steer")):
            sub = obs[(obs[:, 0] >= s["t"]) & (obs[:, 0] < s["t"] + s["seconds"])]
            delay = drive["delay_ms"] if s["kind"] == "drive" else steer["delay_ms"]
            wheel = np.interp(
                sub[:, 0] - 0.001 * delay,
                trace["time"],
                trace["feedback"][:, 3 * unit - 1],
            )
            pred = np.interp(
                sub[:, 0] - 0.001 * steer["delay_ms"], trace["time"], angle
            )
            angle_error = (pred - sub[:, 2] + 180) % 360 - 180
            sign = np.sign(s["rpm"])
            elapsed = sub[:, 0] - s["t"]
            tail = elapsed >= s["seconds"] - 1
            peak = lambda x: np.max(sign * x) if sign else np.max(abs(x))
            rows.append(
                dict(
                    run=run.name,
                    unit=unit,
                    step=s["index"],
                    kind=s["kind"],
                    target=s["rpm"] or s["deg"],
                    wheel_rmse=np.mean((wheel - sub[:, 1]) ** 2) ** 0.5,
                    angle_rmse=np.mean(angle_error**2) ** 0.5,
                    peak_real=peak(sub[:, 1]),
                    peak_sim=peak(wheel),
                    tail_real=np.mean(sub[tail, 1]),
                    tail_sim=np.mean(wheel[tail]),
                )
            )
with (WORK / "physx-full.csv").open("w") as f:
    writer = csv.DictWriter(f, fieldnames=rows[0])
    writer.writeheader()
    writer.writerows(rows)
