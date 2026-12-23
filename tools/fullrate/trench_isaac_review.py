"""Recheck four-trench Isaac entries against simultaneous odometry and nominal timber."""
import csv
import json
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

from tools.fullrate.step3_control import clearance
from simulation.isaac_sim.trench_night_plan import FieldBrakeFour


def review(folder):
    groups = defaultdict(list)
    plan = FieldBrakeFour(1.5, "blue", field_margin=True)
    for path in sorted(folder.glob("*.npz")):
        phase, speed, preview, rotation = path.stem.split("-")
        lanes = json.loads(path.with_suffix(".json").read_text())["lanes"]
        with np.load(path) as data:
            meta = json.loads(str(data["meta"]))
            for lane, a, stop, failed in zip(lanes, data["trace"], meta["closed"], meta["failed"], strict=True):
                key = phase, speed, preview, lane["setting"]
                rows = groups[key]
                if failed or stop.get("rest_fault") or stop["reason"] != "settled":
                    rows.append(None)
                    continue
                a = a[:len(stop["phase"])]
                sign = 1 if lane["mirrored"] else -1
                x = plan.home.real - a[:, 1]/1000
                y = plan.home.imag + sign*a[:, 2]/1000
                hit = np.flatnonzero((x[:-1] > 5.038) & (x[1:] <= 5.038))+1
                if len(hit) != 4:
                    rows.append(None)
                    continue
                err = abs(y[hit] - plan.trench_ys)*1000
                odom = abs(plan.home.imag + sign*a[hit, 5]/1000 - plan.trench_ys)*1000
                gap = clearance(x, y, "nominal").min()*1000
                rows.append([stop["motion_s"], gap, err.max(), *err, *odom])
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(["phase", "speed", "preview_ms", "setting", "runs", "valid", "negative_gap",
                     "median_seconds", "median_min_gap_mm", "median_max_entry_mm",
                     *[f"median_{k}{i}_mm" for k in ("true", "odom") for i in (3,4,2,1)]])
    for key, rows in sorted(groups.items()):
        ok = np.array([v for v in rows if v is not None])
        vals = [sum(ok[:, 1] < 0), *np.median(ok, axis=0).round(2)] if len(ok) else [""]*12
        writer.writerow([*key, len(rows), len(ok), *vals])


if __name__ == "__main__":
    review(Path(sys.argv[1]))
