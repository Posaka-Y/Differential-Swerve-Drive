"""Offline four-trench response fit. Run as a module from the repository root."""
import argparse
from pathlib import Path

import numpy as np

from tools.fullrate.brake_replay import read_chunks
from tools.fullrate.identify_response import load, reference_at
from tools.link import dsd_link as link

TRAIN = ('192819', '204604', '231608', '205029', '221108', '233056')
CHECK = ('231832', '213856')


def measured(folder):
    run = load(folder / 'fullrate', require_motors=False)
    chunks = read_chunks(folder, run.epoch)
    rows = []
    for state in run.states:
        if not state[-1]:
            continue
        data = chunks[int(state[-1])]
        _, _, start, count = link.CHUNK.unpack_from(data)
        dt = state[0] - start
        for i in range(count):
            seg = link.SEGMENT.unpack_from(data, link.CHUNK.size + i*link.SEGMENT.size)
            if 0 <= dt < seg[0]:
                break
            dt -= seg[0]
        error = complex(*state[1:3]) - reference_at(state, chunks)
        t = dt*1e-6
        v, a, j = (complex(seg[k], seg[k+4]) for k in (2, 3, 4))
        rot = -np.exp(-1j*seg[9])
        rows.append([state[0], rot*(v+t*(a+j*t/2)), rot*(a+t*j), rot*j, rot*error*1000])
    data = np.asarray(rows).T
    time = (data[0].real-data[0, 0].real)*1e-6
    return np.array([np.interp(np.arange(0, time[-1], .01), time, x) for x in data[1:]])


def segments(v, a, j, error):
    """Peak response per dominant axis, grouping trench entry/hold/exit."""
    from scipy.signal import lfilter

    def low(x, tau):
        p = np.exp(-.01/tau)
        return lfilter([1-p], [1, -p], x)

    power = (v.conj()*a).real
    features = np.array([
        abs(low(a, .16)), abs(low(j, .16))/5, abs(v),
        np.maximum(0, -low(power, .1)), np.maximum(0, low(power, .1)),
        abs(low(a, .5)), np.maximum(0, -low((v.conj()*j).real, .2))/5,
    ])
    along = (error*v.conj()/np.maximum(abs(v), 1e-6)).real
    ns = abs(v.imag) > abs(v.real)
    for idx in np.split(np.arange(len(v)), np.flatnonzero(np.diff(ns))+1):
        if len(idx) < 12:
            continue
        yield features[:, idx].max(axis=1), np.array([
            max(along[idx]), -min(along[idx]), max(abs(error[idx]))])


def fit(rows):
    from scipy.optimize import nnls

    x, y = map(np.array, zip(*rows))
    # Ridge penalty 0.25. Separate overshoot, lag and Euclidean peaks.
    design = np.vstack([x, np.eye(x.shape[1])*.5])
    return np.stack([nnls(design, np.r_[target, np.zeros(x.shape[1])])[0]
                     for target in y.T], axis=1)


def predict(plan, model):
    from scipy.interpolate import BSpline
    blocks = []
    for leg in plan.legs:
        knots = (np.arange(len(leg.controls)+4)-3)*leg.step
        spline = BSpline(knots, leg.controls, 3)
        t = np.arange(round(leg.duration*100))*.01
        blocks.append(np.array([np.r_[spline(t, nu=n), np.zeros(100)] for n in (1, 2, 3)]))
    v, a, j = np.hstack(blocks)
    peaks = np.array([x@model for x, _ in segments(v, a, j, np.zeros_like(v))])
    if len(peaks) != 11:
        raise ValueError("expected 5 north/south legs and 6 east/west sections")
    return peaks, max(abs(j))


def sweep(model, margin):
    from itertools import product
    from dsd_ros2.trajectory import FieldBrakeFour
    passed = []
    for params in product((1., 1.1, 1.2, 1.3), (.65, .75, .85), (.45, .55, .60),
                          (.55, .70, .85), (1, 5, 7, 9, 11, 13)):
        for ew in ((.95, .65), (.85, .65), (.75, .60)):
            total = 0.
            for cap, count in ((1.2, 2), (1., 1)):
                class Leg(FieldBrakeFour.leg_type):
                    high_speed_tan_max, high_speed_brake_max = ew
                    high_speed_trench_cap = cap
                    corridor = params

                class Plan(FieldBrakeFour):
                    leg_type = Leg

                plan = Plan(2., field_margin=True)
                peaks, _ = predict(plan, model)
                if np.max(peaks+margin) > 45:
                    break
                total += count*plan.duration
            else:
                passed.append((round(total+3, 2), params, ew))
    print("passed", len(passed), sorted(passed)[:5])


def main():
    from dsd_ros2.trajectory import FieldLaps
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("logs", type=Path)
    parser.add_argument("--sweep", action="store_true")
    parser.add_argument("--plot", type=Path)
    args = parser.parse_args()
    runs = {}
    for key in TRAIN+CHECK:
        folder, = args.logs.glob('trench_four_*_'+key+'*')
        runs[key] = list(segments(*measured(folder)))
    model = fit([row for key in TRAIN for row in runs[key]])
    residuals = []
    for key, rows in runs.items():
        x, y = map(np.array, zip(*rows))
        residuals.extend(y-x@model)
        print(key, len(rows), "actual / predicted (overshoot, lag, distance)")
        print(np.round(np.c_[y, x@model], 2))
    margin = np.ceil(np.max(residuals, axis=0))
    print("allowance", margin, "coefficients", model)
    if args.sweep:
        sweep(model, margin)
    if args.plot:
        import matplotlib.pyplot as plt
        fig, axes = plt.subplots(2, 1, figsize=(10, 6), sharex=True, layout="constrained")
    for i, cap in enumerate((1., 1.2)):
        for gentle in (False, True):
            plan = FieldLaps((cap,), None, gentle=gentle).laps[0]
            peaks, jerk = predict(plan, model)
            bound = (peaks+margin).max(axis=1)
            print(cap, gentle, plan.duration, jerk, np.round(np.c_[peaks, bound], 2))
            if args.plot:
                axes[i].plot(bound, "o-", label="Gentle" if gentle else "Standard",
                             color="#00786b" if gentle else "#ad5924")
        if args.plot:
            axes[i].axhline(45, color="#343f50", ls="--", label="45 mm design target")
            axes[i].set(ylabel="Peak + allowance (mm)", ylim=(20, 88),
                        title=f"Blue course   /   trench cap {cap:.2f} m/s")
            axes[i].grid(axis="y", alpha=.2)
    if args.plot:
        axes[0].legend(ncol=3, loc="upper left")
        axes[1].set_xticks(range(11), ["Start", "S", "T3", "S", "T4", "N", "T2", "N", "T1", "S", "Home"])
        fig.savefig(args.plot, dpi=160)


if __name__ == "__main__":
    main()
