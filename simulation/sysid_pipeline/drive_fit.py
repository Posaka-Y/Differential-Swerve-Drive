"""Forward Euler regression and open-loop chronological evaluation."""

import itertools
import math
from collections import defaultdict


def solve(rows):
    # Pivoted elimination of a small, column-normalized Gram matrix.
    cols = list(zip(*rows))
    norms = [math.hypot(*c) for c in cols[:-1]]
    if not all(norms):
        return
    vectors = [[x / n for x in c] for c, n in zip(cols, norms)]
    a = [
        [
            math.sumprod(u, v)
            if hasattr(math, "sumprod")
            else math.fsum(x * y for x, y in zip(u, v))
            for v in vectors + [cols[-1]]
        ]
        for u in vectors
    ]
    for i in range(len(a)):
        p = max(range(i, len(a)), key=lambda j: abs(a[j][i]))
        if abs(a[p][i]) < 1e-9:
            return
        a[p], a[i] = a[i], a[p]
        a[i] = [x / a[i][i] for x in a[i]]
        for j in range(len(a)):
            if j != i:
                a[j] = [x - a[j][i] * y for x, y in zip(a[j], a[i])]
    return [r[-1] / n for r, n in zip(a, norms)]


def score(actual, pred):
    mean = sum(actual) / len(actual)
    total = sum((x - mean) ** 2 for x in actual)
    err = sum((x - y) ** 2 for x, y in zip(actual, pred))
    return {
        "rmse": math.sqrt(err / len(actual)),
        "r2": 1 - err / total if total > 1e-14 else None,
    }


def model(samples, cut, kt, width, max_gap):
    pairs = [
        (t, w, i, t2 - t, v)
        for (t, w, i), (t2, v, _) in itertools.pairwise(samples)
        if 0 < t2 - t <= max_gap
    ]
    train = [
        ((v - w) / h, w, math.tanh(w / width), kt * i)
        for t, w, i, h, v in pairs
        if t + h < cut
    ]
    test = [p for p in pairs if p[0] >= cut]
    if len(train) < 10 or len(test) < 5:
        return
    fit = solve(train)
    if not fit:
        return
    j, b, fc = fit
    if j <= 0 or min(b, fc) < -1e-10:
        return
    last = None
    actual, pred, pos, ref = [], [], [], []
    for t, w, i, h, v in test:
        if last is None or abs(last - t) > 1e-9:
            speed = w
            x = y = 0
        speed += h * (kt * i - b * speed - fc * math.tanh(speed / width)) / j
        if not math.isfinite(speed) or abs(speed) > 1e10:
            return
        x += speed * h
        y += v * h
        actual.append(v)
        pred.append(speed)
        pos.append(x)
        ref.append(y)
        last = t + h
    return {
        "J": j,
        "B": b,
        "Fc": fc,
        "train": len(train),
        "holdout": len(test),
        "velocity": score(actual, pred),
        "position": score(ref, pos),
    }


def fit(rows, cut, kt, width, gap):
    groups = defaultdict(list)
    last = {}
    for r in rows:
        unit = int(r["id"])
        t = r.get("source_t")
        if t is None or t == last.get(unit):
            continue
        last[unit] = t

        def add(name, w, i, unit=unit, t=t):
            if None not in (w, i):
                groups[f"ID{unit}/{name}"].append((t, w, i))

        # The standard bridge publishes |Ia|+|Ib|, which loses torque direction.
        add("wheel", r.get("wheel_rad_s"), r.get("current_cmd_a"))
        a, b, u, v = [
            r.get(key)
            for key in (
                "motor_a_rad_s",
                "motor_b_rad_s",
                "current_a_cmd_a",
                "current_b_cmd_a",
            )
        ]
        add("motor_a", a, u)
        add("motor_b", b, v)
        if None not in (a, b, u, v):
            add("drive", (a - b) / 2, (u - v) / 2)
            add("steer", (a + b) / 2, (u + v) / 2)
    return {
        name: model(samples, cut, kt, width, gap)
        for name, samples in groups.items()
        if any(w or i for _, w, i in samples)
    }
