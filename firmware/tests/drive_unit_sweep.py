"""Run from repo root after building central_firmware in firmware/build/host."""
import itertools
import json
import subprocess
import sys
from pathlib import Path

import numpy as np

build = Path("firmware/build/host")
exe = build / "drive_unit_sweep"
subprocess.run(["c++", "-std=c++17", "-O2", "-Wall", "-Wextra", "-Werror",
                "-Ifirmware/canonical", "-Ifirmware/include", "firmware/tests/drive_unit_sweep.cpp",
                "-Wl,--wrap=unit_controller_update", str(build / "libcanonical_drive.a"), "-o", str(exe)], check=True)
axes = json.loads(Path("simulation/isaac_sim/float_calibration/parameters.json").read_text())["axes"]


def cases():
    for i in ("1", "2", "3"):
        p, s = axes["plant"][i], axes["steer"][i]
        yield [i, s["inertia"], s["kinetic_friction"], s["viscosity"], s["current_lag_ticks"],
               s["differential_drag"], s["cross_inertia"], p["inertia"], p["positive_friction"],
               p["negative_friction"], p["viscosity"], p["current_lag_ticks"], p["static_friction"]]


def batch(variants, conditions):
    rows = [" ".join(map(str, [v, *p, *c])) for v, p, c in itertools.product(variants, cases(), conditions)]
    result = subprocess.run([exe], input="\n".join(rows)+"\n", text=True, check=True, stdout=subprocess.PIPE)
    (build / ("sweep-"+sys.argv[1]+".txt")).write_text(result.stdout)
    a = np.array([r.split() for r in result.stdout.splitlines()])
    assert len(a) == len(rows)
    valid = np.all(a[:, -1].reshape(len(variants), -1) == "0", axis=0)
    for v in variants:
        all_rows = a[a[:, 0] == v, 9:].astype(float)
        b = all_rows[valid, :-1]
        print("stops", int(sum(all_rows[:, -1]>0)), "all worst", np.round(all_rows.max(axis=0), 2))
        print(v, len(b), "mean sd worst", *(np.round(f(b, axis=0), 4) for f in (np.mean,np.std,np.max)))


if sys.argv[1] == "baseline":
    batch(["V3"], [(0, 17, 1, 1, 0, 0, 1)])

variants = ["V3", "port", "steer", "wheel", "noFF", "noBoost", "fixed", "hold4", "cross", "dob"]
if sys.argv[1] == "dev":
    batch(variants, [(0, 17, 1, 1, 0, 0, 1)])
if sys.argv[1] == "test":
    batch(variants, itertools.product((1, 2), (41, 73), (.5, 1, 2), (.5, 1, 2), (0, 3), (0, 1), (1,)))
if sys.argv[1] == "retry":
    batch(["V3", "boost", "shape"], itertools.product((1, 2), (41, 73), (.5, 1, 2), (.5, 1, 2), (0, 3), (0, 1), (1,)))
if sys.argv[1] == "smooth":
    batch(variants+["boost", "shape"], itertools.product((3,), (103, 107), (.5, 1, 2), (.5, 1, 2), (0, 3), (1,), (1,)))
if sys.argv[1] == "counter":
    batch(variants+["boost", "shape"], itertools.product((1, 2), (97,), (.5, 1, 2), (.5, 1, 2), (0, 3), (1,), (0, -1)))
