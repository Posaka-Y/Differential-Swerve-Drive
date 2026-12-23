"""Exploratory paired contrasts only. See plan/exploration.md before interpreting."""

import csv
import ctypes as ct
import itertools
import json
import math
import os
import sys
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
from pathlib import Path

import numpy as np
import trench_lead as tr
import upper_load as ul
import v3_field_lab
import wheel_load as w

from tools.fullrate.trench_yaw import heading, read_chunks, reference_at

OUT = ul.OUT
CACHE = Path("tmp/upper_explore")
BASE = (2.0, 40, 1.0, 1.0)
ROUTES = ("slow", "standard", "cap", "fast")
CASES = (
    "base",
    "light",
    "heavy",
    "front",
    "back",
    "B7",
    "B13",
    "roll80",
    "roll120",
    "slick",
    "delay",
    "drop",
    "spread",
    "reverse",
)
OPTIONS = list(
    itertools.product((2.0, 2.5, 3.0, 3.5, 4.0), (20, 30, 40), (0.8, 0.9, 1.0), (1.0,))
) + [(2.0, 40, 1.0, 0.8)]
KEYS = ("route", "case", "ff", "lead", "steer", "accel")


@lru_cache
def properties(case):
    return ul.chassis(
        scale={"light": 0.9, "heavy": 1.1}.get(case, 1),
        shift={"front": 0.03, "back": -0.03}.get(case, 0),
    )[2]


class Plant(w.Loaded):
    def __init__(self, ff, steer, case, initial):
        body = properties(case)
        q = w.BASE.copy()
        q[0] = ff
        q[1] = {"B7": 7, "B13": 13}.get(case, 2.5 + 7.75 * body[0] / 18.516652)
        q[3] *= {"roll80": 0.8, "roll120": 1.2}.get(case, 1.0)
        q[8] = 0.08 if case == "slick" else 0.45
        q[9] = {"spread": 0.35, "reverse": -0.35}.get(case, 0)
        self.lib, self.plant = w.model(q, initial)
        self.lib.load_mass.argtypes = [ct.c_void_p] + [ct.c_double] * 4
        self.lib.load_steer_ff.argtypes = [ct.c_void_p, ct.c_double]
        if not self.lib.load_mass(self.plant, *body[:4]) or not self.lib.load_steer_ff(
            self.plant, steer
        ):
            self.lib.load_destroy(self.plant)
            raise ValueError("Invalid chassis or steering multiplier")
        self.x, self.y0 = map(float, body[2:4])
        self.y = np.empty((80000, 3, 17))
        self.count = 0
        self.position_samples = []

    def tick(self, plant, ctx, us, u, y):
        ok = super().tick(plant, ctx, us, u, y)
        c, s = math.cos(y[2]), math.sin(y[2])
        # COM displacement + initial lever - rotated lever.
        y[0] += self.x * (1 - c) + self.y0 * s
        y[1] += self.y0 * (1 - c) - self.x * s
        y[3] += self.y0 * y[5]
        y[4] -= self.x * y[5]
        return ok

    def summarize(self, z, stops):
        a = self.y[40 : self.count]
        t = z[:, 0] * 1000
        angle = a[::5, :, 3] + np.round(a[::5, :, 16] * 4096 / 360) * 360 / 4096
        obs = a[np.maximum(0, np.arange(len(t)) * 5 - 3), :, 16]
        err = np.percentile(abs(angle - obs), 95, axis=0)
        lag = [
            w.register(t * 1000, b[::5, 0], t * 1000, b[::5, 2])[1]
            for b in a.transpose(1, 0, 2)
        ]
        idle = z[:, 9] > 0
        windows = hits = 0
        for i, j in np.flatnonzero(np.diff(np.r_[0, idle, 0])).reshape(-1, 2):
            if j - i < 60 or np.ptp(angle[i:j], axis=0).max() > 1e-6:
                continue
            for v in abs(a[5 * i + 5 : 5 * j, :, 14:16]).max(axis=2).T / w.ROTOR_RATIO:
                windows += 1
                quiet = np.flatnonzero(
                    np.convolve((v < 3).astype(int), np.ones(50), "valid") == 50
                )
                hits += int(len(quiet) > 0 and (v[quiet[0] + 50 :] >= 3).any())

        def hp(x):
            return np.mean([w.hp(b) for b in x.T])

        self.row = {
            "lag": np.median(lag),
            "position": 1000 * max(self.position_samples[::2]),
            "yaw": np.degrees(abs(z[::2, 17]).max()),
            "steer95": err.mean(),
            "steer_hp": hp(a[:, :, 7:9].mean(axis=2)),
            "actual_hp": hp(a[:, :, 9:11].mean(axis=2)),
            "sat_pct": 100 * a[:, :, 11].mean(),
            "restart": hits if windows else None,
            "windows": windows,
            "scheduled_axes": w.restart(a, stops),
            "wheel_hp": hp(a[:, :, 2]),
            "slip95": np.percentile(abs(a[:, :, 12]), 95),
        }


def simulate(job, initial=(90, 90, 270), r5=False):
    route, case, ff, lead, steer, scale = job
    v3_field_lab.LIB = Path("tmp/r5.so") if r5 else ul.R6
    b = Plant(ff, steer, case, initial)
    try:
        r = tr.trial(
            (route, f"both{lead}", 0, case == "drop", 15 if case == "delay" else 5),
            b,
            tuning="base" if r5 else "kp6",
            initial=initial,
            accel_scale=scale,
        )
        return dict(zip(KEYS, job)) | dict(
            seconds=r["seconds"], guard=r["guard"], **b.row
        )
    finally:
        b.lib.load_destroy(b.plant)


def check(name):
    (folder,) = Path(os.environ["LOGS"]).glob(f"trench_four_*_{name}_*")
    run = w.load(folder / "fullrate")
    chunks = read_chunks(folder, run.epoch)
    s = run.states
    target = np.array([reference_at(x, chunks) for x in s])
    ref = np.array([heading(chunks[int(x[-1])]) for x in s])
    pos = 1000 * abs(s[:, 1] + 1j * s[:, 2] - target).max()
    yaw = np.degrees(abs(np.angle(np.exp(1j * (s[:, 3] - ref)))).max())
    r5 = name == "223812"
    sim = simulate(
        ("standard" if r5 else "slow", "base", *BASE), run.wheels[0, :, 0], r5
    )
    with (OUT / "summary.csv").open() as f:
        log = next(
            r for r in csv.DictReader(f) if r["run"] == name and r["source"] == "log"
        )
    actual = {
        "position": pos,
        "yaw": yaw,
        "lag": float(log["lag_median"]),
        "steer95": float(log["steer95"]),
    }
    return [
        {
            "run": name,
            "metric": k,
            "actual": v,
            "model": sim[k],
            "error": abs(v - sim[k]),
        }
        for k, v in actual.items()
    ]


def run(job):
    path = CACHE / ("_".join(map(str, job)) + ".json")
    if path.exists():
        return json.loads(path.read_text())
    try:
        row = simulate(job)
    except ValueError as e:
        print(job, e, flush=True)
        return dict(zip(KEYS, job)) | {"failed": str(e)}
    path.with_suffix(".tmp").write_text(json.dumps(row))
    path.with_suffix(".tmp").replace(path)
    return row


if __name__ == "__main__":
    if sys.argv[1:] not in (["check"], ["sweep"]):
        raise SystemExit("upper_explore.py check|sweep")
    w.OUT = OUT
    CACHE.mkdir(exist_ok=True)
    with ProcessPoolExecutor(22) as pool:
        if sys.argv[1] == "check":
            w.save(
                "closed_check",
                [r for rows in pool.map(check, ("232836", "223812")) for r in rows],
            )
        else:
            jobs = [
                (r, c, *o)
                for c in CASES
                for r in ROUTES
                for o in [BASE] + [x for x in OPTIONS if x != BASE]
            ]
            rows = list(pool.map(run, jobs))
            w.save("failed", [r for r in rows if "failed" in r] or [{"failed": "none"}])
            w.save("explore", [r for r in rows if "failed" not in r])
