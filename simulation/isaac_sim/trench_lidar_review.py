"""Summarize saved closed-loop runs; do not use controller-frame errors as clearance."""
import csv
import json
import sys
from pathlib import Path

import numpy as np

from trench_night_plan import route
from trench_lidar import BOX, TIMBER_BOXES


def metrics(a, lane, stop, failed):
    plan = route(**lane["trench"])
    a = a[:len(stop["phase"])]
    x, y = plan.home.real-a[:, 1]/1000, plan.home.imag-a[:, 2]/1000
    crossings = np.flatnonzero((x[:-1] > 5.038) & (x[1:] <= 5.038))+1
    shift = lane.get("timber_shift_m", 0.)
    gap = np.inf
    for name, (left, bottom, right, top) in zip(TIMBER_BOXES, BOX, strict=True):
        if name.startswith("Bay1_"):
            bottom += shift
            top += shift
        dx = np.maximum(0., np.maximum(left-x, x-right))
        dy = np.maximum(0., np.maximum(bottom-y, y-top))
        gap = min(gap, np.hypot(dx, dy).min()-.400)
    matches = stop.get("matches", {})
    row = dict(case=lane["case"], correction=lane["setting"], rotation=lane["rotation"],
               speed=lane["trench"]["speed"], shift_mm=shift*1000, stop=stop["reason"],
               failed=failed, rest=stop.get("rest_fault", ""), entries=len(crossings),
               seconds=stop["motion_s"], min_gap_mm=round(gap*1000, 2),
               scans=sum(matches.values()), full=matches.get("accepted", 0),
               partial=matches.get("accepted_partial", 0), updates=stop.get("updates", 0))
    # Bay1 borders trench 3 on one side and trench 4 on the other.
    for i, (name, center) in enumerate(zip((3, 4, 2, 1), plan.trench_ys)):
        key = f"entry{name}_mm"
        row[key] = None
        if i < len(crossings):
            j = crossings[i]
            leg = plan.entry_legs[i] if hasattr(plan, "entry_legs") else i
            if plan.starts[leg] <= a[j, 0] <= plan.starts[leg]+plan.travel[leg]+.05:
                row[key] = round((y[j]-center-(shift/2 if i < 2 else 0))*1000, 2)
    if hasattr(plan, "station"):
        # Measure the actual centre at the end of each one-second loading dwell.
        # Use trajectory phase, not wall time (includes the command lead).
        phase = np.asarray(stop["phase"])[:, 1]
        for name, leg in zip((3, 4, 2, 1), plan.entry_legs, strict=True):
            arrival = plan.starts[leg+1]+plan.travel[leg+1]
            at = np.flatnonzero((phase >= arrival+.90) & (phase < arrival+1.))
            row[f"return{name}_mm"] = row[f"cycle{name}_s"] = None
            if len(at) and phase[-1] >= arrival+.99:
                err = np.hypot(x[at]-plan.station.real, y[at]-plan.station.imag)
                row[f"return{name}_mm"] = round(err.max()*1000, 2)
                row[f"cycle{name}_s"] = round(arrival+1.-plan.starts[leg], 3)
    return row


def review(folder):
    writer = None
    for path in sorted(folder.glob("*.npz")):
        lanes = json.loads(path.with_suffix(".json").read_text())["lanes"]
        with np.load(path) as data:
            meta = json.loads(str(data["meta"]))
            for args in zip(data["trace"], lanes, meta["closed"], meta["failed"], strict=True):
                row = metrics(*args)
                if writer is None:
                    writer = csv.DictWriter(sys.stdout, fieldnames=row, lineterminator="\n")
                    writer.writeheader()
                writer.writerow(row)
    if writer is None:
        raise ValueError("no complete batches")


if __name__ == "__main__":
    review(Path(sys.argv[1]))
