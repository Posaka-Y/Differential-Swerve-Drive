"""Offline R5 current-driven replay and blue four-trench sensitivity study."""

import argparse
import csv
import ctypes as ct
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from pathlib import Path

import numpy as np
from scipy.ndimage import maximum_filter1d, uniform_filter1d
from v3_field_lab import library

from tools.fullrate import bus_errors as bus
from tools.fullrate.identify_response import DRIVE, ROTOR_RATIO, load
from tools.fullrate.trench_delay import register

OUT = Path("output/sim-review/wheel-load-20261223")
CACHE = Path("tmp/ff")
TRAIN = ["220140", "231608"]
IDS = TRAIN + ["215255", "220807", "231832", "213856", "233056", "223157", "223812"]
R = DRIVE["drive_ratio"]


def extract(name, root):
    (folder,) = root.glob(f"trench_four_*_{name}_*/fullrate")
    r = load(folder)
    original = bus.drive
    bus.drive = lambda us, u, d: (us, u, *bus.TRACE.unpack(d))
    try:
        d = np.array(bus.load(folder)[0])
    finally:
        bus.drive = original
    tc = (r.time - r.time[0]) / 1000
    data = {"time": tc, "wheels": r.wheels, "mask": r.mask}
    for u, a in enumerate(r.motors):
        z = d[(d[:, 1] == u + 1) & (d[:, 3] >= r.seq[0]) & (d[:, 3] <= r.seq[-1])]
        m = z[:, 2]
        idx = (m - a[0, 0]).astype(int)
        assert np.array_equal(a[idx, 0], m) and np.array_equal(a[idx, 7:13], z[:, 6:12])
        k, b = np.polyfit(m, z[:, 0] / 1000, 1)
        b += np.percentile(z[:, 0] / 1000 - k * m - b, 2)
        t = k * a[:, 0] + b - r.time[0] / 1000
        data[f"a{u}"] = np.column_stack((t, a[:, 1] - r.seq[0], a[:, 2], a[:, 5:]))
        data[f"d{u}"] = np.column_stack(
            (idx, z[:, 3] - r.seq[0], z[:, 5], z[:, 25:28], z[:, 32])
        )
    np.savez(CACHE / f"{name}.npz", **data)
    print(name, r.mask, r.wheels[0, :, 0], r.epoch, len(tc), flush=True)


def save(file, rows):
    with (OUT / f"{file}.csv").open("w") as f:
        w = csv.DictWriter(f, rows[0], lineterminator="\n")
        w.writeheader()
        for row in rows:
            w.writerow(
                {k: round(v, 4) if isinstance(v, float) else v for k, v in row.items()}
            )


def real(name):
    with np.load(CACHE / f"{name}.npz") as f:
        assert f["mask"] == 2
        for u in range(3):
            yield f["time"], f["wheels"][:, u], f[f"a{u}"], f[f"d{u}"]


def expiry_signal(tc, w, a):
    t = a[:, 0]
    cmd = (a[:, 5] - a[:, 6]) / 2
    # Local minima aligned to the sign of the FF, tested against TRACE.
    acc = np.interp(t - 3, tc, w[:, 4])
    peak = np.max(abs(a[:, 5:7]), axis=1)
    use = (
        (t > 10)
        & (t < tc[-1] - 10)
        & (abs(acc) > 150)
        & (maximum_filter1d(peak, 5) < 3999)
        & (a[:, 3:5].min(axis=1) > 0)
    )
    signed = cmd * np.sign(acc)
    dip = np.zeros(len(cmd))
    for width in range(1, 4):
        edge = np.minimum(
            np.roll(signed, 1) - signed,
            np.roll(signed, -width) - np.roll(signed, 1 - width),
        )
        for offset in range(width):
            dip = np.maximum(dip, np.roll(edge, offset))
    score = dip / np.maximum(1, abs(acc) * 2 / R)
    return use, dip, score


def expiry(name):
    for u, (tc, w, a, d) in enumerate(real(name)):
        t = a[:, 0]
        use, dip, score = expiry_signal(tc, w, a)
        idx = d[:, 0].astype(int)
        ix = idx[use[idx]]
        zero = d[use[idx], 5] == 0
        hit = score[ix] > 0.5
        # Smoothed regression only on training runs.
        row = {
            "run": name,
            "unit": u + 1,
            "n": use.sum(),
            "diag": len(ix),
            "zero": zero.sum(),
            "tp": sum(hit & zero),
            "fp": sum(hit & ~zero),
            "fn": sum(~hit & zero),
            "diag_pct": zero.mean() * 100,
            "dip95": np.percentile(dip[use & (score > 0.5)], 95),
        }
        for q in (0.35, 0.5, 0.65):
            row[f"pct{int(q * 100)}"] = 100 * np.mean(score[use] > q)
        if name in TRAIN:
            for axis in (0, 1):
                s = 1 if axis else -1
                v = uniform_filter1d((a[:, 9] + s * a[:, 10]) / (2 * ROTOR_RATIO), 41)
                current = uniform_filter1d((a[:, 7] + s * a[:, 8]) / 2, 101)
                dv = (np.roll(v, -50) - np.roll(v, 50)) * 10
                mask = (
                    (t > 100)
                    & (t < tc[-1] - 100)
                    & (maximum_filter1d(peak, 201) < 3999)
                )
                mask &= abs(v) > (3 if axis else 80 / R)
                if not axis:
                    mask &= abs(np.interp(t, tc, w[:, 1])) < 10
                x = np.array([dv, np.sign(v), v, np.ones(len(t))]).T
                print(
                    name,
                    u,
                    axis,
                    np.linalg.lstsq(x[mask], current[mask], rcond=None)[0],
                )
        yield row


def model(q, angles):
    lib = library()
    ptr = ct.c_void_p
    lib.load_create.argtypes = [ptr, ptr]
    lib.load_create.restype = ptr
    lib.load_replay.argtypes = [ptr, ct.c_int, ptr, ptr]
    lib.load_tick.argtypes = [ptr, ptr, ct.c_uint64, ptr, ptr, ptr]
    lib.load_destroy.argtypes = [ptr]
    lib.load_destroy.restype = None
    x = np.ascontiguousarray(q, float)
    a = np.ascontiguousarray(angles, float)
    assert x.shape == (11,) and a.shape == (3,)
    plant = lib.load_create(x.ctypes.data, a.ctypes.data)
    if not plant:
        raise RuntimeError("prepare")
    return lib, plant


def replay(q, cmd, mass_properties=None):
    x = np.ascontiguousarray(cmd[:, :, :5], float)
    if x.shape != (len(x), 3, 5) or not len(x):
        raise ValueError("invalid replay shape")
    lib, plant = model(q, cmd[0, :, 0])
    y = np.empty((5 * len(x), 3, 17))
    try:
        if mass_properties is not None:
            lib.load_mass.argtypes = [ct.c_void_p] + [ct.c_double] * 4
            if not lib.load_mass(plant, *mass_properties):
                raise ValueError("invalid loaded chassis")
        count = lib.load_replay(plant, len(x), x.ctypes.data, y.ctypes.data)
        if count != len(x):
            raise RuntimeError(("drive inhibit", count))
        return y
    finally:
        lib.load_destroy(plant)


def rms(x):
    return np.mean(x * x) ** 0.5


def hp(x):
    return rms(x - uniform_filter1d(x, 11, axis=0))


def validation(name, q):
    with np.load(CACHE / f"{name}.npz") as f:
        y = replay(q, f["wheels"])
    for u, (tc, w, a, d) in enumerate(real(name)):
        t = a[:, 0]
        idx = d[:, 0].astype(int)
        j = d[:, 1].astype(int)
        acc = w[j, 4] * np.sign(d[:, 2])
        moving = abs(d[:, 2]) > 60
        up = moving & (acc > 150)
        down = moving & (acc < -150)
        flat = moving & (maximum_filter1d(abs(w[:, 4]), 101, origin=50)[j] < 30)
        keep = (t >= 0) & (t < tc[-1]) & (a[:, 3:5].min(axis=1) > 0)
        for source in ("log", "load"):
            if source == "log":
                vel = (a[:, 9] - a[:, 10]) * R / (2 * ROTOR_RATIO)
                times = t[keep]
                v = vel[keep]
                diag = vel[idx]
                terms = d[:, 3:6]
                err = w[:, 0] - w[:, 6]
                current = a[keep, 5:7]
                sat = np.mean((d[:, 6].astype(int) & 32) > 0)
                actual = a[keep, 7:9]
            else:
                b = y[:, u]
                times = np.interp(np.arange(len(b)) / 5, np.arange(len(tc)), tc)
                v = b[:, 2]
                diag = np.interp(t[idx], times, v)
                # Average within each 5 ms command to avoid diagnostic phase bias.
                terms = b[:, 4:7].reshape(-1, 5, 3).mean(axis=1)[j]
                err = w[:, 0] - b[np.maximum(0, np.arange(len(tc)) * 5 - 3), 16]
                current = b[:, 7:9]
                actual = b[:, 9:11]
                sat = np.mean(b[:, 11])
            row = {
                "run": name,
                "unit": u + 1,
                "train": int(name in TRAIN),
                "source": source,
                "lag": register(tc * 1000, w[:, 3], times * 1000, v)[1],
                "steer95": np.percentile(abs(err), 95),
                "sat_pct": sat * 100,
                "clip_pct": 100 * np.mean(abs(current).max(axis=1) >= 3999),
                "rms": rms(current),
                "actual_rms": rms(actual),
                "steer_hp": hp(current.mean(axis=1)),
                "drive_hp": hp((current[:, 0] - current[:, 1]) / 2),
                "wheel_hp": hp(v),
            }
            for phase, h in (("up", up), ("down", down), ("flat", flat)):
                for key, value in zip(
                    ("p", "i", "ff", "rpm_error"), [*terms.T, diag - d[:, 2]]
                ):
                    row[f"{phase}_{key}"] = (
                        np.mean(value[h] * np.sign(d[h, 2])) if h.any() else np.nan
                    )
            yield row


BASE = [2, 9.6, 2.5, 440, 0.3, 1.6, 3, 20, 0.45, 0, 1]


def validate(name):
    return list(validation(name, BASE))


def metrics(z):
    cmd = z[:, :, 7:9]
    actual = z[:, :, 9:11]
    diff = (cmd[:, :, 0] - cmd[:, :, 1]) / 2
    ff = z[:, :, 6]
    edges = (abs(ff[:-1]) > 100) & (ff[1:] == 0)
    steps = abs(np.diff(diff, axis=0))[edges]
    n = len(z)
    t = np.arange(0, n, 5) * 1000
    lag = [register(t, x[::5, 0], t, x[::5, 2])[1] for x in z.transpose(1, 0, 2)]
    return {
        "lag": np.median(lag),
        "steer95": np.percentile(abs(z[:, :, 3]), 95),
        "sat_ms": int(z[:, :, 11].sum()),
        "peak": abs(cmd).max(),
        "rms": rms(cmd),
        "act_peak": abs(actual).max(),
        "act_rms": rms(actual),
        "steer_hp": hp(cmd.mean(axis=2)),
        "drive_hp": hp(diff),
        "wheel_hp": hp(z[:, :, 2]),
        "slip95": np.percentile(abs(z[:, :, 12]), 95),
        "slip_max": abs(z[:, :, 12]).max(),
        "step95": np.percentile(steps, 95) if len(steps) else 0,
        "ff_step": abs(np.diff(ff, axis=0)).max(),
        "hold_pct": z[:, :, 13].mean() * 100,
    }


class Loaded:
    def __init__(self, q):
        self.lib, self.plant = model(q, [90, 90, 270])
        self.y = np.empty((80000, 3, 17))
        self.count = 0

    def tick(self, plant, ctx, us, u, y):
        i = us // 1000
        assert i == self.count and i + 5 <= len(self.y)
        self.count += 5
        return self.lib.load_tick(plant, ctx, us, u, y, self.y[i:].ctypes.data)

    def summarize(self, z, stops):
        t = z[:, 0]
        v = z[:, 7]
        acc = z[:, -1]
        a = self.y[40 : self.count]
        assert len(a) == 5 * len(t)
        self.row = metrics(a)
        # End of acceleration with >=100 ms of subsequent cruising.
        ends = np.flatnonzero((acc[:-1] > 0.08) & (acc[1:] <= 0.08) & (v[1:] > 0.3)) + 1
        ends = [
            j for j in ends if j + 20 < len(t) and max(abs(acc[j : j + 20])) <= 0.08
        ]
        speed = a[::5, :, 2] * np.sign(a[::5, :, 0]) - abs(a[::5, :, 0])
        rest = t[:, None] - stops
        stop = ((rest >= 0) & (rest < 0.3)).any(axis=1)
        hold = ((rest >= 0.5) & (rest < 1)).any(axis=1)
        self.row.update(
            up_end_mm=max(z[j : j + 60, 5].max() for j in ends) * 1000,
            up_end_rpm=max(speed[j : j + 60].max() for j in ends),
            i_end=np.mean(abs(a[np.array(ends) * 5, :, 5])),
            down_end_mm=z[stop, 3].max() * 1000,
            rest_rpm=abs(a[np.repeat(hold, 5), :, 2]).max(),
            rest_hold=100 * a[np.repeat(hold, 5), :, 13].mean(),
            restart=restart(a, stops),
        )


def restart(a, stops):
    # Count any shaft exceeding 3 output rpm after 50 quiet ms in the first second.
    count = 0
    for t in stops:
        for w in (
            abs(a[int(t * 1000) : int(t * 1000) + 1000, :, 14:16]).reshape(-1, 6).T
            / ROTOR_RATIO
        ):
            quiet = np.flatnonzero(
                np.convolve((w < 3).astype(int), np.ones(50), mode="valid") == 50
            )
            count += int(len(quiet) > 0 and np.any(w[quiet[0] + 50 :] >= 3))
    return count


def route_trial(case, plant_type=Loaded, tuning="base"):
    from trench_lead import trial

    route, lead, gain, scenario = case
    q = params(gain, scenario)
    b = plant_type(q)
    try:
        r = trial((route, lead, 0, False, 5), b, tuning=tuning)
        return dict(
            route=route,
            lead=lead,
            gain=gain,
            scenario=scenario,
            **{
                k: r[k]
                for k in (
                    "min",
                    "max",
                    "cross",
                    "guard",
                    "stop",
                    "hold",
                    "home",
                    "used",
                )
            },
            **b.row,
        )
    finally:
        b.lib.load_destroy(b.plant)


GAINS = (2, 2.5, 3, 4, 5)
SCENARIOS = {
    "base": {},
    "light": {1: 6},
    "spread": {9: 0.35},
    "slick": {8: 0.08},
    "fresh": {10: 0},
    "jitter": {10: 2},
    "heavy": {1: 11},
}


def params(gain, scenario):
    q = BASE.copy()
    q[0] = gain
    for i, v in SCENARIOS[scenario].items():
        q[i] = v
    return q


def bench(gain, lifted, inertia):
    # Direction in body axes is +X. All modules are aligned from the first tick.
    ts = np.arange(0, 6000, 5)
    speed = np.interp(
        ts,
        [0, 200, 300, 1000, 1400, 1900, 2700, 3200, 3600, 6000],
        [0, 0, 18.36, 18.36, 120, 120, -120, -120, 0, 0],
    )
    cmd = np.zeros((len(ts), 3, 5))
    cmd[:, :, 0] = [-60, 60, 0]
    cmd[:, :, 3] = speed[:, None] * [1, -1, -1]
    cmd[:-1, :, 4] = np.diff(cmd[:, :, 3], axis=0) * 200
    q = params(gain, "base")
    q[2] = inertia
    if lifted:
        q[8] = 0
    z = replay(q, cmd)
    v = z[:, :, 2] * [1, -1, -1]
    first = np.flatnonzero(v[200:1000, 0] > 1)
    reverse = np.flatnonzero(v[2300:3200, 0] < -1)
    return dict(
        gain=gain,
        lifted=int(lifted),
        inertia=inertia,
        onset_ms=first[0] if len(first) else -1,
        low_max=v[200:1000].max(),
        reverse_ms=reverse[0] if len(reverse) else -1,
        overshoot=abs(v[1000:3200]).max() - 120,
        stop_min=v[3600:].min(),
        stop_max=v[3600:].max(),
        residual=abs(v[4100:]).max(),
        holding=z[-1, :, 13].sum(),
        restart=restart(z, [3.6]),
        **metrics(z),
    )


def fixed(name):
    with np.load(CACHE / f"{name}.npz") as f:
        return [
            dict(run=name, gain=g, **metrics(replay(params(g, "base"), f["wheels"])))
            for g in GAINS
        ]


def stops_trial(name):
    with np.load(CACHE / f"{name}.npz") as f:
        w = f["wheels"]
        tc = f["time"]
        idle = (w[:, :, 1:5] == 0).all(axis=(1, 2))
        intervals = [
            (i, j)
            for i, j in np.flatnonzero(np.diff(np.r_[0, idle, 0])).reshape(-1, 2)
            if j - i >= 60
        ]
        assert all(np.all(np.ptp(w[i:j, :, 0], axis=0) == 0) for i, j in intervals)
        for gain in (0, *GAINS):
            if gain:
                b = replay(params(gain, "base"), w)
            for i, j in intervals:
                if gain:
                    v = b[i * 5 + 5 : j * 5, :, 14:16].reshape(-1, 6) / ROTOR_RATIO
                else:
                    v = []
                    for u in range(3):
                        a = f[f"a{u}"]
                        ix = (a[:, 0] >= tc[i] + 5) & (a[:, 0] < tc[j - 1] + 5)
                        v.extend(a[ix, 9:11].T / ROTOR_RATIO)
                    v = np.array([x[: min(map(len, v))] for x in v]).T
                # Both shafts of a unit must settle before counting either as restarted.
                quiet = 0
                peaks = []
                for x in v.reshape(-1, 3, 2).transpose(1, 0, 2):
                    speed = abs(x).max(axis=1)
                    hit = np.flatnonzero(
                        np.convolve((speed < 3).astype(int), np.ones(50), mode="valid")
                        == 50
                    )
                    if len(hit):
                        quiet += 1
                        peaks.append(speed[hit[0] + 50 :].max(initial=0))
                yield {
                    "run": name,
                    "source": "load" if gain else "log",
                    "gain": gain or 2,
                    "start_ms": tc[i],
                    "duration_ms": 5 * (j - i),
                    "settled_units": quiet,
                    "restarted_units": sum(x >= 3 for x in peaks),
                    "peak_after": max(peaks, default=np.nan),
                }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "command", choices=("extract", "expiry", "validate", "bench", "stops", "routes")
    )
    parser.add_argument("root", type=Path, nargs="?")
    args = parser.parse_args()
    if args.command == "extract" and not args.root:
        parser.error("extract requires the logs directory")
    OUT.mkdir(exist_ok=True, parents=True)
    if args.command == "extract":
        CACHE.mkdir(parents=True, exist_ok=True)
        with ProcessPoolExecutor(5) as pool:
            list(pool.map(partial(extract, root=args.root), IDS))
    if args.command == "expiry":
        save("expiry", [r for name in IDS for r in expiry(name)])
    if args.command == "validate":
        with ProcessPoolExecutor(8) as pool:
            save("validation", [r for rows in pool.map(validate, IDS) for r in rows])
    if args.command == "routes":
        from trench_lead import ROUTES

        cases = [
            (r, l, g, "base")
            for r in ROUTES
            for l in ("b40", "both20", "both30", "both40")
            for g in GAINS
        ]
        cases.extend(
            ("standard", "both40", g, s) for s in list(SCENARIOS)[1:] for g in GAINS
        )
        with ProcessPoolExecutor(12) as pool:
            save("routes", list(pool.map(route_trial, cases)))
    if args.command == "bench":
        save(
            "bench",
            [
                bench(g, l, m)
                for l, m in ((False, 2.5), (True, 2.5), (True, 1.5))
                for g in GAINS
            ],
        )
        with ProcessPoolExecutor(8) as pool:
            save("fixed", [r for rows in pool.map(fixed, IDS) for r in rows])
    if args.command == "stops":
        save("stops", [r for n in IDS for r in stops_trial(n)])


if __name__ == "__main__":
    main()
