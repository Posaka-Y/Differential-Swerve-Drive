"""From repository root, after cmake --build tmp/host. Optional RUNS = Dec 2 runs only."""
import csv
import gzip
import itertools
import json
import os
from pathlib import Path
import subprocess

import numpy as np

b = Path("tmp/host")
app = "firmware/canonical/drive_v3_app.c"
source = "central_firmware/tests/review_axis.cpp"
axes = json.loads(Path("simulation/isaac_sim/float_calibration/parameters.json").read_text())["axes"]
includes = ["-Ifirmware/include", "-Icentral_firmware/include", "-Ifirmware/canonical"]
old = subprocess.check_output(["git", "show", "1a103b9:" + app])
subprocess.run(["cc", *includes, "-x", "c", "-c", "-", "-o", b/"old.o"], input=old, check=True)
for mode, flags in {
    "v2": ["-DREVIEW_V2", "-Itmp/host/sil/firmware/include", b/"sil/libsil_plant.a"],
    "old": [*includes, b/"old.o", b/"libcanonical_drive.a"],
    "new": [*includes, b/"libcanonical_drive.a"],
}.items():
    subprocess.run(["c++", "-O2", "-std=c++17", source, *flags, "-o", b/mode], check=True)


def logrun(path, unit):
    def read(kind, keys):
        with gzip.open(path / f"u{unit}_{kind}.csv.gz", "rt") as stream:
            return np.array([[float(r[k]) for k in keys] for r in csv.DictReader(stream)
                             if all(r[k] for k in keys)]).T
    t, seq, angle, rate, acc, wheel, slope = read(
        "cmd", "t seq steer_deg steer_rate_dps steer_accel_dps2 wheel_rpm wheel_accel_rpm_s".split())
    node, applied, actual, valid = read("state", "t_node_s applied_seq steer_deg validity".split())
    # Align the two clocks by the median observed node time minus host time
    # of the applied command, minus half a command interval (unknown phase).
    keep = (valid == 31) & np.isin(applied, seq)
    node, applied, actual = node[keep], applied[keep], actual[keep]
    assert np.all(np.diff(seq) > 0) and np.all(np.diff(t) >= 0)
    offset = np.median(node - t[np.searchsorted(seq, applied)]) - np.median(np.diff(t))/2
    times = np.arange(t[0], t[-1], .001)
    ix = np.searchsorted(t, times, side="right") - 1
    dt = np.minimum(.02, times - t[ix])
    truth = np.full(len(times), np.nan)
    index = np.rint((node - offset - t[0])*1000).astype(int)
    good = (index >= 0) & (index < len(times))
    truth[index[good]] = actual[good]
    return np.column_stack((angle[ix]+dt*(rate[ix]+dt*acc[ix]/2), rate[ix]+dt*acc[ix],
                            acc[ix], wheel[ix]+dt*slope[ix], slope[ix], truth))


def synthetic(route, stress_amp=70):
    t = np.arange(3500)*.001
    u = np.clip(t-.2, 0, 2)
    amp, hz, speed = [(0.25, .5, 5), (40, .5, 120), (stress_amp, 1, 550)][route]
    k = 2*np.pi*hz
    a = amp*(1-np.cos(k*u))
    moving = (u>0) & (u<2)
    return np.column_stack((a, amp*k*np.sin(k*u), moving*amp*k*k*np.cos(k*u),
                            speed*np.sin(k*u), moving*speed*k*np.cos(k*u), a))


def batch(name, rows, variants):
    def pack(unit, delay, bits, mass, mu, data, variant):
        p, s = axes["plant"][unit], axes["steer"][unit]
        loads = [mass*s["inertia"], mu*s["kinetic_friction"], mu*s["viscosity"], s["current_lag_ticks"],
                 mass*p["inertia"], mu*p["positive_friction"], mu*p["viscosity"], p["current_lag_ticks"],
                 mass*s["cross_inertia"]]
        count = data.count("\n")
        return " ".join(map(str, [count, delay, bits, variant, *loads])) + "\n" + data
    for mode, variant in variants:
        payload = "".join(pack(*r, variant) for r in rows)
        out = subprocess.check_output([b/mode], input=payload, text=True)
        values = np.array([r.split() for r in out.splitlines()], float)
        assert len(values) == len(rows)
        np.savetxt(b/f"{name}-{mode}-{variant}.txt", values)
        print(name, mode, variant, len(values), "n", int(sum(values[:,0])),
              "RMS mean/std", np.round([values[:,1].mean(), values[:,1].std()], 4),
              "max RMS/peak/sat/tail/I/wheel/stop", np.ma.masked_invalid(values[:,1:]).max(axis=0).filled(np.nan))


def serialize(a):
    return "".join("%.7g %.7g %.7g %.7g %.7g %.7g\n" % tuple(row) for row in a)


variants = [("old",0), ("new",0), ("new",1), ("v2",0), ("v2",1)]
for route in range(3):
    data = serialize(synthetic(route))
    for tag, delays in [("nominal", [0, 3, 6]), ("late", [10, 15, 19])]:
        rows = [(u, d, bits, mass, mu, data) for u,d,bits,(mass,mu) in itertools.product(
            "123", delays, [12, 14], [(1,1), (.75,.6), (1.3,1.5)])]
        batch(tag+str(route), rows, variants)
# Falsification: increase amplitude only, keeping the rate below 540 deg/s.
rows = [("3", 0, 12, 1.3, 1.5, serialize(synthetic(2, amp))) for amp in range(70, 86)]
batch("boundary", rows, variants + [("new",i) for i in (2,3,4)])
batch("load", [("3", 0, 12, m, f, serialize(synthetic(2, 71)))
               for m,f in itertools.product([1,1.3],[1,1.5])], variants)
batch("loss", [(u, -d, 12, m, f, serialize(synthetic(1))) for u,d,(m,f)
               in itertools.product("123",[10,15,19],[(1,1),(.75,.6),(1.3,1.5)])], variants)
if "RUNS" in os.environ:
    root = Path(os.environ["RUNS"])
    rows = [(u, 0, 12, 1, 1, serialize(logrun(
        next(root.glob(f"20261202-{ts}-grounded-*/converted/signals")), u)))
        for ts in ("232303","232901","232958") for u in "123"]
    batch("ground", rows, variants)
