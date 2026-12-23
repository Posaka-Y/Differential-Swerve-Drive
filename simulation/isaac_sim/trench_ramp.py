"""LiDAR-on, blue side. Screen ramp and trench limits, then validate on new floors."""
import argparse
import csv
import json
import os
import sys
from pathlib import Path

import numpy as np

from trench_night import HERE, DEFAULT, data_root, layout, validation_cases, run_simulation, score
from control_cases import training_cases
from trench_lidar_review import metrics
from trench_night_plan import route

BASE = (.95, .65, 1.)
GRID = [BASE, (1.05,.65,1.), (1.15,.65,1.), (.95,.72,1.), (.95,.78,1.),
        *[(.95,.65,v) for v in (1.1,1.2,1.35,1.5)],
        (1.05,.72,1.), (1.05,.72,1.1), (1.05,.72,1.2), (1.05,.72,1.35),
        (1.15,.78,1.2), (1.15,.78,1.35), (1.30,.90,1.5)]


def batch(out, label, cases, configs, shift, seed, rotation=0, *, supply=False):
    settings = {str(GRID.index(c)): c for c in configs}
    lanes = layout(cases, dict.fromkeys(settings, DEFAULT), rotation)
    for lane in lanes:
        a, b, cap = settings[lane["setting"]]
        lane.update(arch="v3", preview_ms=0, lidar=True, seed=seed, rotation=rotation,
                    timber_shift_m=shift, trench=dict(speed=2., accel=a, brake=b, cap=cap, supply=supply))
    horizon = max(route(**lane["trench"]).duration for lane in lanes) + 6.
    job = dict(rig="rollers", gyro_hz=1000, closed=True, duration_s=int(np.ceil(horizon)) if supply else 56,
               lanes=lanes, data_root=str(data_root(None)))
    return execute(out, label, job)


def execute(out, label, job):
    path = out/f"{label}.json"
    lanes = job["lanes"]
    with path.open("x") as f:
        json.dump(job, f)
    env = dict(os.environ, OMNI_KIT_ACCEPT_EULA="YES", ACCEPT_EULA="Y", OPENBLAS_NUM_THREADS="1")
    env.pop("OPENAI_API_KEY", None)
    print("launch", label, len(lanes), flush=True)
    with path.with_suffix(".log").open("w") as f:
        run_simulation([sys.executable, str(HERE/"v3_field_lab.py"), str(path)], timeout=1800,
                       env=env, stdout=f, stderr=-2)
    rows = []
    with np.load(path.with_suffix(".npz")) as data:
        meta = json.loads(str(data["meta"]))
        for args in zip(data["trace"], lanes, meta["closed"], meta["failed"], strict=True):
            rows.append(evaluate(*args))
    with path.with_suffix(".csv").open("w") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(rows)
    print("saved", label, flush=True)
    return rows


def passage(a):
    # Linear interpolation at the timber face. Longitudinal speed over centred 50 ms.
    t, x = a[:, 0], 6.452-a[:, 1]*.001
    inside = x <= 5.038
    i = np.flatnonzero(inside[:-1] != inside[1:])
    if len(i) != 8 or inside[0] or inside[-1]:
        return None
    times = t[i]+(5.038-x[i])*np.diff(t)[i]/np.diff(x)[i]
    if times[0] < t[0]+.025 or times[-1] > t[-1]-.025:
        return None
    speed = (np.interp(times+.025,t,x)-np.interp(times-.025,t,x))/.05
    return -speed[::2], speed[1::2], times[1::2]-times[::2]


def evaluate(a, lane, stop, failed):
    row = metrics(a, lane, stop, failed)
    s = score(lane, a, stop, failed)
    row.update(**lane["trench"], peak_mm=s["peak_mm"], peak_deg=s["peak_deg"],
               guard_mm=stop["guard_mm"], guard_deg=stop["guard_deg"])
    p = passage(a[:len(stop["phase"])])
    for j, key in enumerate(("in_mps", "out_mps", "inside_s")):
        for i, n in enumerate((3,4,2,1)):
            row[f"{key}_{n}"] = round(p[j][i], 4) if p else None
    row["total_inside_s"] = round(sum(p[2]), 4) if p else None
    row["ok"] = bool(p and not failed and not row["rest"] and row["stop"] == "settled"
                     and row["updates"] and min(*p[0], *p[1]) > 0
                     and row["min_gap_mm"] >= 50 and row["guard_mm"] <= 60
                     and row["guard_deg"] <= 5 and row["peak_mm"] <= 60 and row["peak_deg"] <= 5
                     and all(row[f"entry{n}_mm"] is not None for n in (3,4,2,1)))
    if lane["trench"].get("supply"):
        row["ok"] = row["ok"] and all(row[f"return{n}_mm"] is not None
                                         and row[f"return{n}_mm"] <= 60 for n in (3,4,2,1))
    return row


def rank(rows):
    valid = {}
    for k in {r["correction"] for r in rows}:
        group = [r for r in rows if r["correction"] == k]
        if all(r["ok"] for r in group):
            valid[int(k)] = (max(r["total_inside_s"] for r in group),
                             max(r["seconds"] for r in group), -min(r["min_gap_mm"] for r in group))
    return sorted(valid, key=valid.get)


def main(out, *, supply=False):
    cases = training_cases()
    train = [cases[0], cases[3], dict(cases[5], mirrored=False)]
    screen = batch(out, "screen", train, GRID, 0., 20261223, supply=supply)
    order = rank(screen)
    picks = [BASE] + [GRID[i] for i in order if i][:3]
    print("screen", order, "finalists", picks, flush=True)
    validate(out, picks, supply=supply)


def validate(out, picks, *, supply=False):
    hold = [c for c in validation_cases(20261223, 2) if not c["mirrored"]]
    rows = []
    for mm in (0, 15):
        for rot in range(len(picks)):
            rows.extend(batch(out, f"hold-{mm}-{rot}", hold, picks, mm*.001, 20261224, rot, supply=supply))
    ranking = rank(rows)
    (out/"ranking.json").write_text(json.dumps([GRID[k] for k in ranking]))
    print("holdout", ranking, flush=True)


def replay(out, source):
    """Repeat the same candidates and lane slots, including failed runs."""
    rows = []
    for label in ["hold-15-0", "hold-15-1", "hold-15-2", "hold-15-3", "screen",
                  "hold-0-0", "hold-0-1", "hold-0-2", "hold-0-3"]:
        job = json.loads((source/f"{label}.json").read_text())
        batch_rows = execute(out, label, job)
        if label.startswith("hold-"):
            rows.extend(batch_rows)
    (out/"ranking.json").write_text(json.dumps([GRID[k] for k in rank(rows)]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--replay", type=Path, help="repeat a completed 4-finalist panel")
    mode.add_argument("--finalists", nargs=3, metavar="ACCEL,BRAKE,CAP",
                      help="validate three listed GRID settings beside BASE without screening")
    mode.add_argument("--supply", action="store_true",
                        help="return to blue (6.400, 3.462) after each trench")
    args = parser.parse_args()
    if args.replay:
        replay(args.out.resolve(), args.replay)
    elif args.finalists:
        picks = [BASE] + [tuple(map(float, v.split(","))) for v in args.finalists]
        if len(set(picks)) != 4 or not set(picks) <= set(GRID):
            parser.error("choose three distinct GRID settings other than BASE")
        validate(args.out.resolve(), picks)
    else:
        main(args.out.resolve(), supply=args.supply)
