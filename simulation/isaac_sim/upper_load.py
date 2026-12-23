"""Fixed-command validation of R5 and R6 with the stowed CAD assembly."""

import functools
import json
import operator
import os
import xml.etree.ElementTree as ET
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import v3_field_lab
import wheel_load as w
from upper_motion import DEFAULT_URDF, LINKS, UpperBody, origin

OUT = Path("output/sim-review/upper-load-20261223")
w.CACHE = Path("tmp/upper_replay")
TRAIN = ("220140", "223812")
TEST = ("220807", "223157", "230051", "232836")
POSE = (-180, -156, -65, 0)


def chassis(pose=POSE, scale=1, shift=0):
    profile = json.loads(
        Path(__file__).with_name("upper_limits_2026-11-28.json").read_text()
    )
    body = UpperBody(DEFAULT_URDF, {"limit_profile": profile})
    q = np.array(pose) * [np.pi / 180, 0.001, 0.001, 0.001]
    assert body.check_limits(q) and body.gap(q)[0] >= 0.005
    frames = body.world(q)
    tree = ET.parse(DEFAULT_URDF)
    for j in tree.findall("joint"):
        child = j.find("child").get("link")
        if child not in frames:
            frames[child] = frames[j.find("parent").get("link")] @ origin(
                j.find("origin")
            )
    parts = []
    for link in tree.findall("link"):
        name = link.get("name")
        node = link.find("inertial")
        if node is None:
            continue
        upper = name in LINKS[1:]
        mass = float(node.find("mass").get("value"))
        T = frames[name] @ origin(node.find("origin"))
        x, y, z = T[:3, 3]
        a = node.find("inertia")
        I = np.array(
            [
                [float(a.get("i" + "".join(sorted([i, j])))) for j in "xyz"]
                for i in "xyz"
            ]
        )
        iz = T[2, :3] @ I @ T[2, :3]
        if name == "139":  # 11/28 USD Physics/physics.usda, before the lidar revision
            mass = 9.984311
            x, y, z = (frames[name] @ [0.007245, -0.018463, -0.18313, 1])[:3]
            iz = 0.3448278  # local Y is vertical
        parts.append((upper, mass, -y, x, z, iz))

    def combine(p):
        m = p[:, 1]
        center = m @ p[:, 2:5] / m.sum()
        return np.r_[
            m.sum(),
            (p[:, 5] + m * np.sum((p[:, 2:4] - center[:2]) ** 2, axis=1)).sum(),
            center,
        ]

    p = np.array(parts)
    up = p[:, 0] > 0
    assert up.sum() == 4 and abs(p[up, 1].sum() - 6.402373) < 1e-5
    p[up, 2] += shift
    p[up, 1] *= scale
    p[up, 5] *= scale
    return combine(p[~up]), combine(p[up]), combine(p)


R6 = v3_field_lab.LIB


def simulate(name, B, body):
    v3_field_lab.LIB = R6 if name == "232836" else Path("tmp/r5.so")
    q = w.BASE.copy()
    q[1] = B
    with np.load(w.CACHE / f"{name}.npz") as f:
        tc, cmd = f["time"], f["wheels"]
    y = w.replay(q, cmd, None if body is None else body[:4])
    ts = np.interp(np.arange(len(y)) / 5, np.arange(len(tc)), tc)
    return ts, y


def fit(job):
    name, B = job
    cache = Path(f"tmp/upper_replay/fit/{name}_{B}.json")
    if cache.exists():
        return json.loads(cache.read_text())
    ts, y = simulate(name, B, chassis()[2])
    rows = []
    for u, (tc, cmd, a, d) in enumerate(w.real(name)):
        h = (a[:, 0] >= 0) & (a[:, 0] < tc[-1]) & (a[:, 3:5].min(axis=1) > 0)
        v = (a[h, 9] - a[h, 10]) * w.R / (2 * w.ROTOR_RATIO)
        lag = w.register(tc * 1000, cmd[:, 3], a[h, 0] * 1000, v)[1]
        pred = w.register(tc * 1000, cmd[:, 3], ts * 1000, y[:, u, 2])[1]
        rows.append(
            {
                "run": name,
                "unit": u + 1,
                "B": B,
                "lag": lag,
                "pred": pred,
                "error": abs(lag - pred),
            }
        )
    cache.with_suffix(".tmp").write_text(json.dumps(rows))
    cache.with_suffix(".tmp").replace(cache)
    return rows


def train():
    Path("tmp/upper_replay/fit").mkdir(exist_ok=True)
    grid = np.arange(5.0, 15.01, 0.25)
    with ProcessPoolExecutor(16) as pool:
        rows = functools.reduce(
            operator.iadd, pool.map(fit, [(n, b) for b in grid for n in TRAIN]), []
        )
    w.OUT = OUT
    w.save("fit", rows)
    return min((np.mean([r["error"] for r in rows if r["B"] == b]), b) for b in grid)


def stops(name, u, source, t, shaft, tc, cmd, a):
    idle = (cmd[:, :, 1:5] == 0).all(axis=(1, 2))
    for i, j in np.flatnonzero(np.diff(np.r_[0, idle, 0])).reshape(-1, 2):
        if j - i < 60:
            continue
        assert not np.ptp(cmd[i:j, :, 0], axis=0).any()
        speed = (
            abs(shaft[(t >= tc[i] + 5) & (t < tc[j - 1] + 5)]).max(axis=1)
            / w.ROTOR_RATIO
        )
        quiet = np.flatnonzero(
            np.convolve((speed < 3).astype(int), np.ones(50), "valid") == 50
        )
        tail = speed[quiet[0] + 50 :] if quiet.size else np.array([])
        spans = np.flatnonzero(np.diff(np.r_[0, tail >= 3, 0])).reshape(-1, 2)
        delta = [np.nan] * 2
        if source == "log" and spans.size:
            lo, hi = spans[np.argmax(spans[:, 1] - spans[:, 0])]
            first = np.searchsorted(t, tc[i] + 5) + quiet[0] + 50 + lo
            sub = a[first : first + hi - lo]
            if (sub[:, 3:5] > 0).all():
                delta = (((np.diff(sub[:, 11:13], axis=0) + 4096) % 8192) - 4096).sum(
                    axis=0
                )
        yield {
            "run": name,
            "unit": u,
            "source": source,
            "delta1": delta[0],
            "delta2": delta[1],
            "start_ms": tc[i],
            "duration_ms": 5 * (j - i),
            "settled": int(bool(quiet.size)),
            "restart": int(bool(spans.size)),
            "peak": tail.max(initial=0),
            "longest_ms": (spans[:, 1] - spans[:, 0]).max(initial=0),
        }


def measurement(name, u, a, keep):
    # Require 11 consecutive fresh pairs. No interpolation across missing replies.
    from scipy.ndimage import minimum_filter1d

    h = minimum_filter1d(keep.astype(int), 11, mode="constant") > 0
    ang = a[:, 11:13]
    still = (
        w.maximum_filter1d(ang, 11, axis=0) == minimum_filter1d(ang, 11, axis=0)
    ).all(axis=1)
    v = (a[:, 9] - a[:, 10]) * w.R / (2 * w.ROTOR_RATIO)
    residual = v - w.uniform_filter1d(v, 11)
    diff = (np.diff(ang, axis=0) + 4096) % 8192 - 4096
    vel = np.r_[0, (diff[:, 0] - diff[:, 1]) * 60000 / 8192 * w.R / (2 * w.ROTOR_RATIO)]

    # Centered 10 ms difference compared with matching time-averaged reported RPM.
    def avg(x):
        return w.uniform_filter1d(x, 10, origin=-1)

    return {
        "run": name,
        "unit": u,
        "fresh11": h.sum(),
        "hp_fresh": w.rms(residual[h]),
        "still11": (h & still).sum(),
        "hp_still": w.rms(residual[h & still]),
        "encoder10_rms": w.rms(avg(vel)[h]),
        "report10_rms": w.rms(avg(v)[h]),
        "difference10_rms": w.rms((avg(vel) - avg(v))[h]),
    }


def evaluate(job):
    name, source, B, body = job
    with np.load(w.CACHE / f"{name}.npz") as f:
        cmd = f["wheels"]
    log = source == "log"
    if not log:
        ts, y = simulate(name, B, body)
    rows, events, sensors = [], [], []
    for u, (tc, c, a, d) in enumerate(w.real(name)):
        t = a[:, 0]
        keep = (t >= 0) & (t < tc[-1]) & (a[:, 3:5].min(axis=1) > 0)
        idx = d[:, 0].astype(int)
        j = d[:, 1].astype(int)
        acc = c[j, 4] * np.sign(d[:, 2])
        moving = abs(d[:, 2]) > 60
        if log:
            sensors.append(measurement(name, u + 1, a, keep))
            shaft = a[:, 9:11]
            time = t
            vel = (shaft[:, 0] - shaft[:, 1]) * w.R / (2 * w.ROTOR_RATIO)
            v = vel[keep]
            times = t[keep]
            terms = d[:, 3:6]
            sat = (d[:, 6].astype(int) & 32) > 0
            err = c[:, 0] - c[:, 6]
            current = a[keep, 5:7]
            actual = a[keep, 7:9]
        else:
            b = y[:, u]
            time = ts
            shaft = b[:, 14:16]
            times = ts
            v = b[:, 2]
            k = np.rint(
                np.interp(t[idx], tc, np.arange(len(tc)) * 5, right=len(ts) - 1)
            ).astype(int)
            terms = b[k, 4:7]
            sat = b[k, 11]
            err = c[:, 0] - b[np.maximum(0, np.arange(len(tc)) * 5 - 3), 16]
            current = b[:, 7:9]
            actual = b[:, 9:11]
        ev = list(stops(name, u + 1, source, time, shaft, tc, cmd, a))
        events.extend(ev)
        phase = (
            [100 * np.mean(sat)]
            if log
            else [
                100 * np.mean(b[np.clip(k + offset, 0, len(b) - 1), 11])
                for offset in range(-2, 3)
            ]
        )
        row = {
            "run": name,
            "sat_min": min(phase),
            "sat_max": max(phase),
            "unit": u + 1,
            "split": "train" if name in TRAIN else "test",
            "source": source,
            "lag": w.register(tc * 1000, c[:, 3], times * 1000, v)[1],
            "steer95": np.percentile(abs(err), 95),
            "diagnostics": len(d),
            "sat_pct": 100 * np.mean(sat),
            "clip_pct": 100 * np.mean(abs(current).max(axis=1) >= 3999),
            "steer_hp": w.hp(current.mean(axis=1)),
            "actual_hp": w.hp(actual.mean(axis=1)),
            "wheel_hp": w.hp(v),
            "restart": sum(e["restart"] for e in ev),
            "windows": len(ev),
        }
        for phase, h in (("up", moving & (acc > 150)), ("down", moving & (acc < -150))):
            for key, column in zip(("p", "i", "ff"), terms.T):
                row[phase + "_" + key] = np.mean(column[h] * np.sign(d[h, 2]))
        rows.append(row)
    return rows, events, sensors


def main():
    w.OUT = OUT
    w.CACHE.mkdir(exist_ok=True)
    with ProcessPoolExecutor(6) as p:
        list(
            p.map(
                w.extract,
                [n for n in TRAIN + TEST if not (w.CACHE / f"{n}.npz").exists()],
                [Path(os.environ["LOGS"])] * 6,
            )
        )
    mae, B = train()
    print("train", mae, B)
    lower, upper, total = chassis()
    assert np.allclose(lower[:2], [12.114279, 0.473544], atol=1e-6)
    bodies = {
        "loaded": total,
        "light": chassis(scale=0.9)[2],
        "heavy": chassis(scale=1.1)[2],
        "forward": chassis(shift=0.03)[2],
        "back": chassis(shift=-0.03)[2],
        "turned": chassis((-150, -130, -45, 0))[2],
        "other": chassis((-210, -130, -45, 0))[2],
    }
    props = []
    for label, (m, I, x, y, z) in dict(lower=lower, upper=upper, **bodies).items():
        theta = np.deg2rad([60, -60, 180])
        xy = 0.25 * np.array([np.cos(theta), np.sin(theta)])
        N = m * 9.81 * (1 + 2 * np.array([x, y]) @ xy / 0.25**2) / 3
        assert np.allclose(xy @ N, m * 9.81 * np.array([x, y])) and np.isclose(
            N.sum(), m * 9.81
        )
        props.append(
            {
                "model": label,
                "kg": m,
                "Izz": I,
                "x": x,
                "y": y,
                "z": z,
                "N1": N[0],
                "N2": N[1],
                "N3": N[2],
            }
        )
    w.save("mass", props)
    jobs = []
    for n in TRAIN + TEST:
        jobs.extend([(n, "log", 0, None), (n, "old", 9.6, None)])
        for label, body in bodies.items():
            if label == "loaded" or n in TEST[-2:]:
                jobs.append((n, label, 2.5 + (B - 2.5) * body[0] / total[0], body))
    with ProcessPoolExecutor(12) as pool:
        for key, groups in zip(
            ("validation", "stops", "measurement"), zip(*pool.map(evaluate, jobs))
        ):
            w.save(key, functools.reduce(operator.iadd, groups, []))


def report():
    import matplotlib.pyplot as plt

    data = np.genfromtxt(
        OUT / "validation.csv", delimiter=",", names=True, dtype=None, encoding="utf8"
    )

    def get(n, s):
        return data[(data["run"] == int(n)) & (data["source"] == s)]

    limits = {
        "lag": 2.5,
        "steer95": 0.05,
        "sat_pct": 0.1,
        "steer_hp": 20,
        "actual_hp": 20,
        "wheel_hp": 0.2,
    }
    summary = []
    for n in TRAIN + TEST:
        ref = get(n, "log")
        for source in dict.fromkeys(data["source"]):
            x = get(n, source)
            if not len(x):
                continue
            row = {
                "run": n,
                "source": source,
                "lag_median": np.median(x["lag"]),
                "restarts": x["restart"].sum(),
                "windows": x["windows"].sum(),
            }
            for field in (
                "lag",
                "steer95",
                "sat_pct",
                "sat_min",
                "sat_max",
                "steer_hp",
                "actual_hp",
                "wheel_hp",
                "up_p",
                "up_i",
                "up_ff",
                "down_p",
                "down_i",
                "down_ff",
            ):
                row[field] = x[field].mean()
                row[field + "_mae"] = np.mean(abs(x[field] - ref[field]))
            summary.append(row)
    w.save("summary", summary)
    gate = []
    for r in summary:
        if r["run"] in TEST and r["source"] == "loaded":
            for f, limit in limits.items():
                err = r[f + "_mae"]
                gate.append(
                    {
                        "run": r["run"],
                        "metric": f,
                        "error": err,
                        "limit": limit,
                        "passed": int(err <= limit),
                    }
                )
            err = abs(r["restarts"] - get(r["run"], "log")["restart"].sum())
            gate.append(
                {
                    "run": r["run"],
                    "metric": "restart",
                    "error": err,
                    "limit": 0,
                    "passed": int(err == 0),
                }
            )
    for f in ("lag_median", "sat_pct", "restart_rate"):
        signs = []
        for s in ("log", "loaded"):
            a, b = [r for r in summary if r["source"] == s and r["run"] in TEST[-2:]]

            def value(r, f=f):
                return r[f] if f != "restart_rate" else r["restarts"] / r["windows"]

            signs.append(np.sign(value(b) - value(a)))
        err = int(signs[0] != signs[1])
        gate.append(
            {"run": "change", "metric": f, "error": err, "limit": 0, "passed": 1 - err}
        )
    w.save("gate", gate)
    print("gate", all(row["passed"] for row in gate))
    for s in ("log", "old", "loaded"):
        sub = [r for r in summary if r["run"] in TEST and r["source"] == s]
        print(s, sum(r["restarts"] for r in sub), sum(r["windows"] for r in sub))
        print(
            {
                f: round(float(np.mean([r[f] for r in sub])), 3)
                for f in sub[0]
                if f not in ("run", "source")
            }
        )
    fig, axs = plt.subplots(2, 2, figsize=(10, 6.3), layout="constrained")
    for ax, (field, title) in zip(
        axs.flat,
        [
            ("lag", "Wheel delay (ms)"),
            ("sat_pct", "Combined saturation (%)"),
            ("actual_hp", "Steering current ripple (raw RMS)"),
            ("restart", "Restart flags per unit"),
        ],
    ):
        x = np.arange(6)
        for s, label, color, offset in [
            ("old", "Chassis only", "#a3abb7", -0.23),
            ("loaded", "Loaded", "#087d84", 0),
            ("log", "Measured", "#c45829", 0.23),
        ]:
            v = np.concatenate([get(n, s)[field] for n in TEST[-2:]])
            ax.bar(
                x + offset,
                v - (110 if field == "lag" else 0),
                bottom=110 if field == "lag" else 0,
                width=0.22,
                label=label,
                color=color,
            )
        ax.set_xticks(x, ["U1", "U2", "U3"] * 2)
        ax.axvline(2.5, color="#c5ccd6", lw=1)
        ax.set_title(title, loc="left", fontsize=12)
        ax.spines[["top", "right"]].set_visible(False)
        ax.set_xlabel("R5   /   230051                 R6   /   232836")
        ax.set_axisbelow(True)
        ax.grid(axis="y", alpha=0.22)
    axs[1, 1].legend(frameon=False, fontsize=9)
    fig.suptitle("Blue four-trench  1.0    |    Held-out command replay", fontsize=15)
    fig.savefig(OUT / "holdout.png", dpi=150)


if __name__ == "__main__":
    main()
    report()
