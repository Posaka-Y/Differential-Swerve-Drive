"""Reproduce the rejected experiment from its independent commit, outside release builds."""
import itertools
import json
import subprocess
import sys
from pathlib import Path

import numpy as np

build = Path("firmware/build/host")
build.mkdir(parents=True, exist_ok=True)
exe = build / "drive_unit_sweep"
# Keep the rejected controller out of current firmware. Use the exact tested
# drive sources and headers for both baseline and candidates.
revision = "bd5cc3c0a96985294cd097404e185f6e3bed49dc"
src = build / revision
src.mkdir(exist_ok=True)
files = ["firmware/canonical/drive_v3_app.c", "firmware/src/control/unit_controller.c",
         "firmware/src/control/can_fault_policy.c", "firmware/src/config/unit_control_defaults.c",
         "firmware/src/protocol/drive_v2.c", "firmware/src/protocol/sensor_codec.c"]
archive = build / "drive-sources.tar"
subprocess.run(["git", "archive", "-o", archive, revision, "firmware/include", "central_firmware/include",
                "firmware/canonical/drive_v3_app.h", *files], check=True)
subprocess.run(["tar", "-xf", archive, "-C", src], check=True)
includes = [f"-I{src}/{d}" for d in ("firmware/canonical", "firmware/include", "central_firmware/include")]
objects = []
for file in files:
    obj = src / (Path(file).name+".o")
    subprocess.run(["cc", "-std=c11", *includes, "-c", src / file, "-o", obj], check=True)
    objects.append(obj)
subprocess.run(["c++", "-std=c++17", "-O2", "-Wall", "-Wextra", "-Werror", *includes,
                "firmware/tests/drive_unit_sweep.cpp", "-Wl,--wrap=unit_controller_update",
                *objects, "-o", exe], check=True)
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
