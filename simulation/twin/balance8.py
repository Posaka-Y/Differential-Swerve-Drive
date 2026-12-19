"""1 ms, angle-derived longitudinal balance. Run from repository root."""

import json
from pathlib import Path

import numpy as np
from scipy.ndimage import gaussian_filter1d as smooth

ROOT = Path(".local/twin")
MODEL = Path(__file__).parent / "models/straight-v2"
AXES = list(
    json.loads(
        Path("simulation/isaac_sim/float_calibration/parameters.json").read_text()
    )["axes"]["plant"].values()
)
GAIN = 0.006197
MODE = 60 / (2 * np.pi * 0.0325) / (32 / 11)
MASS = 18.5 + GAIN * MODE * sum(x["inertia"] for x in AXES)


def balance(a, leg):
    sign = 1 if leg == "out" else -1
    ids = np.flatnonzero(a["phase"] == leg)
    b, e = a["cmd_t"][[ids[0], ids[-1] + 1]]
    t = np.arange(b - 0.3, e + 1.5, 0.001)
    q, force, prior = [], [], []
    for i, s in enumerate([sign, -sign, -sign], 1):
        u = lambda k, i=i: a[f"full{i}_{k}"]
        ang = np.unwrap(u("angle") * 2 * np.pi / 8192, axis=0)
        q.append(
            np.interp(t, u("t"), ang @ [0.5, -0.5])
            * s
            * 0.0325
            * (32 / 11)
            / (3591 / 187)
        )
        valid = u("valid").all(axis=1)
        force.append(np.interp(t, u("t")[valid], u("current")[valid] @ [0.5, -0.5]) * s)
        x = AXES[i - 1]
        prior.append(x["positive_friction" if s > 0 else "negative_friction"])
    v = np.gradient(smooth(np.mean(q, axis=0), 40), 0.001)
    acc = np.gradient(v, 0.001)
    f = smooth(np.sum(force, axis=0), 40) * GAIN
    speed = abs(a["cmd_twist"][:, 0]).max()
    cruise = (t > b + 1) & (t < e - 1) & (abs(v - speed) < 0.1 * speed)
    delta = (
        np.mean(force, axis=1, where=cruise[None, :])
        - prior
        - v[cruise].mean() * MODE * np.array([x["viscosity"] for x in AXES])
    )
    floor = sign * np.interp(t, a["odom_t"], a["odom_pose"][:, 0])
    start = (t >= b) & (t < b + 1.6)
    rows = {}

    def put(key, m):
        if m.sum() >= 20:
            rows[key] = [
                int(m.sum()),
                *[
                    round(float(z[m].mean()), 4)
                    for z in (
                        v * 1000,
                        f,
                        acc,
                        *(f - r * MASS * acc for r in (0.8, 1, 1.2)),
                    )
                ],
            ]

    put("launch", start & (v < 0.005))
    put("cruise", cruise)
    put("hold", (t > e + 0.5) & (t < e + 1.4))
    for lo in range(0, 220, 20):
        for name, m in (("acc", acc > 0.06), ("dec", acc < -0.06)):
            put(
                name + str(lo),
                m
                & (t > b)
                & (t < e + 0.6)
                & (v >= lo * 0.001)
                & (v < (lo + 20) * 0.001),
            )
    return {
        "curve": rows,
        "excess_raw": delta.round(2).tolist(),
        "gap_mm": round(float(np.ptp((np.mean(q, axis=0) - floor)[start]) * 1000), 3),
    }


if __name__ == "__main__":
    results = {}
    for run in ["064212", "064521", "064806", "065121"]:
        a = dict(np.load(ROOT / run / "run.npz"))
        for leg in ("out", "back"):
            r = results[run + leg] = balance(a, leg)
            print(run, leg, r["curve"]["cruise"], r["excess_raw"], r["gap_mm"])
    (MODEL / "balance.json").write_text(
        json.dumps({"kg": MASS, "legs": results}, indent=2) + "\n"
    )
