"""Offline load-proxy check on converted 2026-12-02 grounded runs only."""
import csv
import gzip
import json
import sys
from pathlib import Path

import numpy as np
from scipy.optimize import nnls

axes = json.loads(Path("simulation/isaac_sim/float_calibration/parameters.json").read_text())["axes"]
root = Path(sys.argv[1])
runs = [next(root.glob("20261202-"+ts+"-grounded-*/converted/signals")) for ts in ("232303","232901","232958")]


def read(path, unit, channel, *cols):
    with gzip.open(path / f"u{unit}_{channel}.csv.gz", "rt") as stream:
        return np.array([[float(row[c]) for c in cols] for row in csv.DictReader(stream)
                         if all(row[c] for c in cols)]).T


def extract(path, unit):
    t, cmd = read(path, unit, "cmd", "t", "wheel_rpm")
    ts, node, wheel, rate, validity = read(path, unit, "state", "t", "t_node_s", "wheel_rpm",
                                         "steer_rate_dps", "validity")
    host, diag, i1, i2 = read(path, unit, "diag", "t", "t_node_s", "m1_current_raw", "m2_current_raw")
    valid = (validity.astype(int) & 6) == 6
    node, wheel, rate, ts = (a[valid] for a in (node, wheel, rate, ts))
    p, s = axes["plant"][unit], axes["steer"][unit]
    starts = np.flatnonzero((np.abs(cmd)>5) & np.r_[True, np.abs(cmd[:-1])<=5])
    for start in starts:
        # Node time for measured signals, host time for the command edge.
        age = host-t[start]
        ix = np.searchsorted(node, diag, side="right")-1
        good = (age>=0) & (age<4) & (ix>=1) & (diag-node[ix]<.03) & (np.diff(node,prepend=0)[ix]<.031)
        j = ix[good]
        v = wheel/(32/11)
        h = rate/(6*8/11)
        momentum = p["inertia"]*v + s["cross_inertia"]*h
        load = .5*(i1-i2)[good] - (momentum[j]-momentum[j-1])/(node[j]-node[j-1])
        launch = ts[(ts>=t[start]) & (ts<t[start]+.6) & (wheel*np.sign(cmd[start])>=5)]
        assert len(j)>20 and np.all(np.diff(diag[good])>0)
        yield age[good], diag[good], v[j], load, 1000*(launch[0]-t[start]) if len(launch) else 600


def features(row, kind, k):
    age, t, v, y, _ = row
    if kind=="static":
        return np.c_[v/(abs(v)+(.05,.3,1,2,3,5)[k]), v]
    if kind=="dob":
        alpha=(.05,.1,.2,.4,.6,.9)[k]
        z = np.zeros(len(t))
        for i in range(1,len(t)):
            z[i] = z[i-1]+alpha*(y[i-1]-z[i-1])
        return np.c_[z, v]
    # Normalized bristle state. Fs/Fc fixed at 1.5. Exact ZOH update
    # over the preceding interval, then evaluate derivative at current v.
    length = (.01,.1,1)[k//2]  # Fc/sigma0 in mode rpm seconds
    g = length*(1+.5*np.exp(-(v/(1,4)[k%2])**2))
    z = np.zeros(len(t))
    for i, dt in enumerate(np.diff(t), 1):
        inf = np.sign(v[i-1])*g[i-1]
        z[i] = inf+(z[i-1]-inf)*np.exp(-dt*abs(v[i-1])/g[i-1])
    return np.c_[z/length, v-abs(v)*z/g, v]


def rms(e):
    return np.sqrt(np.mean(e**2))


train, test = [[r for p in paths for u in "123" for r in extract(p, u)] for paths in (runs[:1],runs[1:])]
print("launch ms (first observed, host)", [round(r[4],1) for r in test])
for kind in ("zero", "static", "lugre", "dob"):
    def fit(k):
        return nnls(np.vstack([features(r,kind,k) for r in train]), np.hstack([r[3] for r in train]))
    if kind!="zero":
        k, (beta, _) = min(enumerate(map(fit,range(6))), key=lambda a:a[1][1])
        print(kind, k, beta)
    errors = [r[3] if kind=="zero" else r[3]-features(r,kind,k)@beta for r in test]
    for early in (False, True):
        series = [e[r[0]<.3] if early else e for e,r in zip(errors,test)]
        values = np.hstack(series)
        print(kind, "launch" if early else "all", len(values), rms(values),
              np.std(list(map(rms,series))), max(abs(values)))
