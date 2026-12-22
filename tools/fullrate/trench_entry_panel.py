"""Matched synthetic map sensitivity check alongside trench_night.py."""
import csv
import itertools
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

from simulation.isaac_sim.trench_night_plan import route
from tools.fullrate.step3_control import FIELDS, run, timber


def trial(case):
    seed, field, contact, speed, horizon, offset, scale = case
    plan = route(speed, offset, scale)
    entries = {}

    def observe(ref, path, trace):
        x, y = path[:, 0]+plan.home.real, path[:, 1]+plan.home.imag
        for j, (name, center) in enumerate(zip((3, 4, 2, 1), plan.trench_ys)):
            t = np.arange(len(x))*.005
            hits = np.flatnonzero((x[:-1] > 5.038) & (x[1:] <= 5.038)
                                  & (t[:-1] >= plan.starts[j]) & (t[:-1] < plan.starts[j]+plan.travel[j]))
            if name == 3:
                center = sum(timber(5.038, field))/2
            entries[f"entry{name}_mm"] = (y[hits[0]+1]-center)*1000 if len(hits) else None

    stats = run("blue", speed, field, "B", horizon, contact, seed, True, plan=plan, observe=observe)
    return dict(offset=offset, brake_scale=scale, **stats, **entries)


if __name__ == "__main__":
    cases = itertools.product((17, 91, 123, 481), FIELDS, ("contact", "weak-braking"),
                              (1.5, 2.), (40, 0, 20), (0., .08), (1., .85))
    with Path(sys.argv[1]).open("x") as f, ProcessPoolExecutor(4) as pool:
        writer = None
        for row in pool.map(trial, cases):
            if writer is None:
                writer = csv.DictWriter(f, fieldnames=row)
                writer.writeheader()
            writer.writerow(row)
            f.flush()
