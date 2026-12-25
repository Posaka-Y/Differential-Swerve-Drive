"""Blue four-trench offline sweep. Reuse the baseline SIL harness and gap tests."""

import csv
import math
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from unittest.mock import patch

import numpy as np
import evaluate as base
from dsd_ros2.trajectory import TrenchFourSmooth

D = Path(__file__).resolve().parent
base.e.v3_field_lab.LIB = D / "build/probe.so"


def geometry(points, shape):
    """Sample each right turn in its local incoming/outgoing basis."""
    yield points[0], 0.0
    for a, b, c in zip(points, points[1:], points[2:]):
        incoming, outgoing = (b - a) / abs(b - a), (c - b) / abs(c - b)
        cut = min(
            0.32 if shape == "small" else 0.52 if shape == "tight" else 0.95,
            abs(b - a) / 2,
            abs(c - b) / 2,
        )
        u = np.linspace(0, 1, 321)
        v = 1 - u
        if shape == "G1":
            x, y = -incoming * cut, outgoing * cut
            p = b + x * v**3 * (1 + 0.8 * u) + y * u**3 * (1 + 0.8 * v)
            d = -x * v * v * (2.2 + 3.2 * u) + y * u * u * (2.2 + 3.2 * v)
            dd = x * v * (1.2 + 9.6 * u) + y * u * (1.2 + 9.6 * v)
            k = abs((d.conjugate() * dd).imag) / abs(d) ** 3
        else:
            # Linear curvature ramps spanning 16% at each end, circular middle.
            q = np.minimum(1, np.minimum(u, v) / 0.16)
            theta = np.r_[0, np.cumsum(q[1:] + q[:-1])]
            theta *= (math.pi / 2) / theta[-1]
            d = np.cos(theta) * incoming + np.sin(theta) * outgoing
            delta = (d[1:] + d[:-1]) / 2
            ds = cut / abs((delta.sum() * incoming.conjugate()).real)
            p = b - cut * incoming + ds * np.r_[0, np.cumsum(delta)]
            k = q * math.pi / (2 * sum(q) * ds)
        p[0], p[-1] = b - cut * incoming, b + cut * outgoing
        yield from zip(p, k)
    yield points[-1], 0.0


def route(case):
    name, cap, acc, brake, lat, inner = case
    shape = name[:2]
    tuned = name.startswith(("G3T", "G3S", "G3V", "G3W", "G3X", "G3Y"))
    wide = name.startswith(("G3W", "G3X", "G3Y"))
    short = name.startswith(("G3X", "G3Y"))
    step = 0.02 if name.startswith("G3Y") else 0.04
    variable = name.startswith("G3V")
    soft = name.startswith("G3S")
    if shape == "F2":
        return baseline(case)

    class Leg(TrenchFourSmooth.leg_type):
        def __init__(self, points, speed, entering, exiting):
            path, limits = [], []
            for p, k in geometry(
                points,
                ("small" if wide else "tight")
                if tuned and abs(points[1] - points[2]) > 5
                else shape,
            ):
                if path:
                    prev = path[-1]
                    n = math.ceil(abs(p - prev) / 0.012)
                    for j in range(1, n):
                        path.append(prev + (p - prev) * (j / n))
                        limits.append(cap**2)
                path.append(p)
                limits.append(
                    min(cap**2, lat / k, (self.rate_max / k) ** 2) if k else cap**2
                )
            for i, p in enumerate(path):
                if (entering and p.imag == points[-1].imag) or (
                    exiting and p.imag == points[0].imag
                ):
                    limits[i] = min(limits[i], inner**2)
            ds = abs(np.diff(path))
            limits[0] = limits[-1] = 0
            ns = abs(np.diff(path).imag) > abs(np.diff(path).real)
            for i, s in enumerate(ds):
                local = 1.3 if tuned and not ns[i] else acc
                if variable and ns[i] and limits[i] < 1.95**2:
                    local = float(name.split("-")[1]) / 10
                if wide and ns[i] and limits[i] >= 2.2**2:
                    local = float(name.split("-")[1]) / 10
                if soft and limits[i] >= 2.6**2:
                    local = float(name.split("-")[2]) / 10
                limits[i + 1] = min(limits[i + 1], limits[i] + 2 * local * s)
            remaining = 0
            for i in reversed(range(len(ds))):
                remaining += ds[i]
                if not entering and remaining <= 0.74:
                    limits[i] = min(limits[i], 0.2**2)
                dec = min(brake, 0.499) if not entering and remaining <= 1.4 else brake
                if tuned and not ns[i]:
                    dec = min(dec, 1.3)
                if variable and ns[i] and limits[i + 1] >= 2.05**2:
                    dec = float(name.split("-")[2]) / 10
                if wide and ns[i] and limits[i + 1] >= 2.0**2:
                    dec = float(name.split("-")[2]) / 10
                if soft and limits[i + 1] >= 2.65**2:
                    dec = float(name.split("-")[3]) / 10
                limits[i] = min(limits[i], limits[i + 1] + 2 * dec * ds[i])
            vel = np.sqrt(limits)
            dt = 2 * ds / (vel[1:] + vel[:-1])
            times = np.r_[0, np.cumsum(dt)]
            count = math.ceil(
                times[-1] / (step if short and abs(points[1] - points[2]) > 5 else 0.08)
            )
            self.step = times[-1] / count
            t = np.arange(1, count) * self.step
            i = np.searchsorted(times, t, side="right") - 1
            h = t - times[i]
            s = h * (vel[i] + 0.5 * h / dt[i] * (vel[i + 1] - vel[i]))
            ctrl = np.array(path)[i] + np.diff(path)[i] * (s / ds[i])
            self.controls = [points[0]] * 3 + ctrl.tolist() + [points[-1]] * 3
            self.duration = (count + 2) * self.step

    class Plan(TrenchFourSmooth):
        leg_type = Leg
        if shape == "G3":
            trench_ys = (2.481, 0.519, 6.405, 4.443)

    return Plan(2, field_margin=True)


baseline = base.route


def evaluate(job):
    case, ff = job
    plan = route(case)
    # Bench inherits the original Plant. Override the constructor argument locally.
    original = base.e.Plant.__init__

    def init(self, unused, *args):
        original(self, ff, *args)

    with (
        patch.object(base.e.Plant, "__init__", init),
        patch.object(base, "route", return_value=plan),
    ):
        out = base.evaluate(case)
    out["ff"] = ff
    out["plan_3_s"] = 0.005 * sum(
        abs(plan.sample(t).velocity) >= 3 - 1e-9
        for t in np.arange(0, plan.duration, 0.005)
    )
    return out


def jobs():
    yield ("F20", 3, 1.3, 1.3, 1.3, 2), 2
    for shape in ["G1", "G2", "G3"]:
        for a in [1.8, 2.2, 2.6, 3.0]:
            for inner in [1.5, 2.0, 2.5]:
                case = (f"{shape}-{a * 10:.0f}-{inner * 10:.0f}", 3, a, a, a, inner)
                yield case, 2
                if inner == 2:
                    yield case, 4

    for a, b in [
        (1.8, 1.8),
        (2, 1.6),
        (2.2, 1.5),
        (2.4, 1.4),
        (2.6, 1.4),
        (2.2, 1.8),
        (2.6, 1.6),
    ]:
        for ff in [2, 4]:
            yield (f"G3T-{a * 10:.0f}-{b * 10:.0f}", 3, a, b, 1.3, 1.5), ff

    for a, b in [(3, 2.2), (3, 2.6), (2.6, 2.6), (3, 3)]:
        for high, low in [(1.5, 1.1), (1.8, 1.2), (1.4, 1.4), (2, 1.0)]:
            for ff in [2, 4]:
                yield (
                    (
                        f"G3S-{a * 10:.0f}{b * 10:.0f}-{high * 10:.0f}-{low * 10:.0f}",
                        3,
                        a,
                        b,
                        1.3,
                        1.5,
                    ),
                    ff,
                )

    for a in [1.6, 1.8, 2, 2.2]:
        for b in [1.2, 1.3, 1.4, 1.5]:
            for ff in [2, 4]:
                yield (f"G3V-{a * 10:.0f}-{b * 10:.0f}", 3, 3, 2.2, 1.3, 1.5), ff

    for a in [1.4, 1.6, 1.8, 2]:
        for b in [1.1, 1.2, 1.3, 1.4]:
            for ff in [2, 4]:
                yield (f"G3W-{a * 10:.0f}-{b * 10:.0f}", 3, 2.6, 2.2, 1.3, 1.5), ff

    for start in [2.1, 2.3, 2.5]:
        for a in [1.8, 2.1, 2.4]:
            for b in [1.1, 1.2, 1.3, 1.4]:
                yield (
                    (
                        f"G3X-{a * 10:.0f}-{b * 10:.0f}-{start * 10:.0f}",
                        3,
                        start,
                        2.2,
                        1.3,
                        1.5,
                    ),
                    4,
                )

    for start in [2.1, 2.2, 2.3]:
        for a in [1.8, 2, 2.2]:
            for b in [1.1, 1.15, 1.2, 1.25]:
                yield (
                    (
                        f"G3Y-{a * 10:.0f}-{b * 10:g}-{start * 10:.0f}",
                        3,
                        start,
                        2.2,
                        1.3,
                        1.5,
                    ),
                    4,
                )

    for a, b, start in [
        (1.8, 1.2, 2.2),
        (2, 1.1, 2.2),
        (1.8, 1.15, 2.3),
        (2.2, 1.1, 2.2),
    ]:
        yield (
            (f"G3Y-{a * 10:.0f}-{b * 10:g}-{start * 10:.0f}", 3, start, 2.2, 1.3, 1.5),
            2,
        )


if __name__ == "__main__":
    with ProcessPoolExecutor(8) as pool, (D / "results.csv").open("w") as f:
        for i, row in enumerate(pool.map(evaluate, jobs())):
            if i == 0:
                w = csv.DictWriter(f, row, lineterminator="\n")
                w.writeheader()
            w.writerow(row)
            f.flush()
            print(
                *(
                    row[k]
                    for k in "name ff peak sil_peak ideal_mm sil_mm true_mm applied_mm".split()
                ),
                flush=True,
            )
