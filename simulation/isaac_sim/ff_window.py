"""Compare separately built canonical drives on identical loads and command streams."""

from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
from scipy.ndimage import uniform_filter1d

import v3_field_lab
import wheel_load as w

w.OUT = Path("output/sim-review/ff-window-20261223")
RUNS = ("220140", "223157", "223812")


def select(age):
    v3_field_lab.LIB = Path(f"firmware/build/ff{age}/sil/libdsd_v3_sim.so")


def excursions(angle, measured, stride):
    """Motion beyond a local target extremum over the following 50 ms."""
    peaks = []
    for i, x in enumerate(angle.T):
        for j in np.flatnonzero(np.diff(np.sign(np.diff(x)))) + 1:
            if abs(x[j] - x[max(0, j - 10)]) < 1:
                continue
            sign = np.sign(x[j] - x[j - 1])
            window = measured[stride * j : stride * (j + 10), i]
            peaks.append(max(0, (sign * (window - x[j])).max()))
    return np.percentile(peaks, 95), max(peaks)


def extra(y):
    cmd = y[:, :, 7:9].mean(axis=2)
    cur = y[:, :, 9:11].mean(axis=2)
    # Signed excursion past a local target extremum during the next 50 ms.
    angle = y[::5, :, 3] + np.round(y[::5, :, 16] * 4096 / 360) * 360 / 4096
    p95, peak = excursions(angle, y[:, :, 16], 5)
    return dict(
        steer_peak=abs(cmd).max(),
        actual_hp=w.hp(cur),
        actual_peak=abs(cur).max(),
        hp_peak=abs(cmd - uniform_filter1d(cmd, 11, axis=0)).max(),
        over95=p95,
        over_max=peak,
        steer_max=abs(y[:, :, 3]).max(),
    )


class Trace(w.Loaded):
    def summarize(self, z, stops):
        super().summarize(z, stops)
        self.row.update(extra(self.y[40 : self.count]))


def route(args):
    age, route, profile, scenario = args
    select(age)
    yaw6 = profile == "yaw6"
    case = (route, "both40" if yaw6 else profile, 2, scenario)
    row = w.route_trial(case, Trace, "kp6" if yaw6 else "base")
    row["lead"] = profile
    return dict(expiry=age, **row)


def fixed(args):
    age, name = args
    select(age)
    with np.load(w.CACHE / f"{name}.npz") as f:
        y = w.replay(w.BASE, f["wheels"])
    return dict(expiry=age, run=name, **w.metrics(y), **extra(y))


def compare():
    w.OUT.mkdir(parents=True, exist_ok=True)
    w.GAINS = (2,)
    with ProcessPoolExecutor(8) as pool:
        w.save(
            "routes",
            list(
                pool.map(
                    route,
                    [
                        (a, r, p, s)
                        for a in (5, 7)
                        for r in ("slow", "standard", "cap")
                        for p in ("b40", "both40")
                        for s in ("base", "jitter", "slick", "fresh")
                    ],
                )
            ),
        )
        w.save("fixed", list(pool.map(fixed, [(a, n) for a in (5, 7) for n in RUNS])))
    bench, stops = [], []
    for age in (5, 7):
        select(age)
        for lifted, m in ((False, 2.5), (True, 2.5), (True, 1.5)):
            bench.append(dict(expiry=age, **w.bench(2, lifted, m)))
        for n in w.IDS:
            if n not in w.TRAIN:
                for row in w.stops_trial(n):
                    if age == 5 or row["source"] == "load":
                        stops.append(
                            dict(expiry=age if row["source"] == "load" else 0, **row)
                        )
    w.save("bench", bench)
    w.save("stops", stops)


def signals(name):
    for unit, (tc, cmd, a, diag) in enumerate(w.real(name), 1):
        use, _, score = w.expiry_signal(tc, cmd, a)
        rate = np.interp(a[:, 0] - 3, tc, cmd[:, 1])

        def high(x):
            return x - uniform_filter1d(x, 11)

        y = high(a[:, 5:7].mean(axis=1))
        actual = high(a[:, 7:9].mean(axis=1))
        keep = (a[:, 0] >= 0) & (a[:, 0] < tc[-1]) & (a[:, 3:5].min(axis=1) > 0)
        run_y = high(a[keep, 5:7].mean(axis=1))
        for threshold in (0.35, 0.5, 0.65):
            hit = score > threshold
            x = high(rate * hit)

            # Compute uncentered R² for the signed dip with a single slope.
            # Train on one half and score on the other, then reverse.
            def fit(signal, offset):
                predictor = np.roll(x, offset)[use]
                obs = signal[use]
                pred = np.empty_like(obs)
                train = a[use, 0] < tc[-1] / 2
                for mask in (train, ~train):
                    beta = (obs[mask] @ predictor[mask]) / (
                        predictor[mask] @ predictor[mask]
                    )
                    pred[~mask] = beta * predictor[~mask]
                return 100 * (1 - w.rms(obs - pred) ** 2 / w.rms(obs) ** 2)

            idx = diag[:, 0].astype(int)
            zero = diag[:, 5] == 0
            yield dict(
                run=name,
                unit=unit,
                threshold=threshold,
                samples=use.sum(),
                duty=100 * hit[use].mean(),
                diag_n=use[idx].sum(),
                tp=sum(use[idx] & zero & hit[idx]),
                fp=sum(use[idx] & ~zero & hit[idx]),
                fn=sum(use[idx] & zero & ~hit[idx]),
                coverage=100 * (y[use] @ y[use]) / (run_y @ run_y),
                hp=w.rms(run_y),
                measured_hp=w.hp(a[keep, 7:9].mean(axis=1)),
                selected_hp=w.rms(y[use]),
                dip_hp=w.rms(y[use & hit]),
                other_hp=w.rms(y[use & ~hit]),
                **{f"lag{k}": fit(y, k) for k in range(-2, 6)},
                **{f"current{k}": fit(actual, k) for k in range(5)},
            )


def timing():
    # 1 kHz local clock. Constant 200 rpm/s; isolate FF current from PI and saturation.
    for first in (0, 1):
        for name in ("4", "5", "6", "4/6", "miss", "fast", "slow"):
            if name in ("fast", "slow"):
                ratio = 1 + (0.0001 if name == "fast" else -0.0001)
                ticks = np.diff(np.floor(0.25 + np.arange(10001) * 5 * ratio)).astype(
                    int
                )
            elif name == "miss":
                ticks = [5] * 49 + [10] + [5] * 50
            elif name == "4/6":
                ticks = [4, 6] * 50
            else:
                ticks = [int(name)] * 100
            for scheme in ("5", "6", "7", "8", "fade5", "tail7", "tail9", "immediate"):
                start = 0 if scheme == "immediate" else first
                age = (
                    np.arange(sum(ticks))
                    - np.repeat(np.cumsum(ticks) - ticks, ticks)
                    + start
                )
                end = 5 if scheme == "immediate" else int(scheme[-1])
                scale = (
                    np.clip((end - age) / 3, 0, 1)
                    if scheme.startswith(("fade", "tail"))
                    else (age < end) * 1.0
                )
                steps = abs(scale - np.roll(scale, 1)) * 400 / w.R
                yield dict(
                    first=first,
                    schedule=name,
                    scheme=scheme,
                    packets=len(ticks),
                    ticks=len(age),
                    expired=sum(scale == 0),
                    partial=sum((scale > 0) & (scale < 1)),
                    gaps=sum((scale == 0) & (np.roll(scale, 1) > 0)),
                    steps=np.count_nonzero(steps),
                    max_raw=steps.max(),
                    fall_raw=((np.roll(scale, 1) - scale) * 400 / w.R).max(),
                    stale=sum((age >= 5) & (scale > 0)),
                    mean=scale.mean(),
                )


def yaw_comparison(names):
    variants = (5, "split", "rate5", 7)
    cases = [
        (a, r, "yaw6", s)
        for a in variants
        for r in ("slow", "standard", "cap")
        for s in ("base", "jitter", "slick")
    ]
    with ProcessPoolExecutor(8) as pool:
        w.save("yaw_routes", list(pool.map(route, cases)))
    w.GAINS = (2,)
    rows, stops, validation = [], [], []
    for name in names:
        with np.load(w.CACHE / f"{name}.npz") as f:
            cmd = f["wheels"]
        for a in variants:
            select(a)
            for row in w.stops_trial(name):
                if a == 5 or row["source"] == "load":
                    stops.append(
                        dict(expiry=a if row["source"] == "load" else 0, **row)
                    )
            y = w.replay(w.BASE, cmd)
            # Match the same reported-angle sample times used by validation().
            sample = y[np.maximum(0, np.arange(len(cmd)) * 5 - 3), :, 16]
            obs = cmd[:, :, 6]
            for source, measured in (("log", obs), ("load", sample)):
                if source == "log" and a != 5:
                    continue
                over, peak = excursions(cmd[:, :, 0], measured, 1)
                rows.append(
                    dict(
                        run=name,
                        expiry=a if source == "load" else 0,
                        over95=over,
                        over_max=peak,
                        err95=np.percentile(abs(cmd[:, :, 0] - measured), 95),
                    )
                )
            for row in w.validation(name, w.BASE):
                if row["source"] == "log" and a != 5:
                    continue
                u = row["unit"] - 1
                if row["source"] == "log":
                    tc, _, m, _ = list(w.real(name))[u]
                    keep = (
                        (m[:, 0] >= 0)
                        & (m[:, 0] < tc[-1])
                        & (m[:, 3:5].min(axis=1) > 0)
                    )
                    current = m[keep, 7:9]
                else:
                    current = y[:, u, 9:11]
                validation.append(
                    dict(
                        expiry=a if row["source"] == "load" else 0,
                        actual_hp=w.hp(current.mean(axis=1)),
                        **row,
                    )
                )
    w.save("yaw_validation", validation)
    w.save("yaw_excursion", rows)
    w.save("yaw_fixed", [fixed((a, n)) for n in names for a in variants])
    w.save("yaw_stops", stops)


if __name__ == "__main__":
    import sys

    w.OUT.mkdir(parents=True, exist_ok=True)
    if sys.argv[1:2] == ["--yaw6"]:
        yaw_comparison(sys.argv[2:])
        sys.exit()
    w.save("timing", list(timing()))
    w.save("signals", [row for n in RUNS for row in signals(n)])
    if "--signals-only" not in sys.argv:
        compare()
