"""Compare same-tag repeated hardware runs and sample short-term wheel ripple."""

import csv
import json
from itertools import combinations

import numpy as np
from common import WORK, signal

rng = np.random.default_rng(234)
runs = sorted((WORK / "logs/2026-12-02/float").iterdir())


def windows(run, unit):
    obs = signal(run, unit, "state", ["wheel_body_rpm", "steer_body_deg"])
    steps = [
        e
        for e in map(
            json.loads, (run / "converted/events.jsonl").read_text().splitlines()
        )
        if e.get("event") == "float_step" and e["kind"] in ("drive", "steer")
    ]
    sim = np.load(WORK / f"full-{unit}-{run.name}.npz")
    drive_delay = json.loads((WORK / f"plant-id{unit}.json").read_text())["delay_ms"]
    steer_delay = json.loads((WORK / f"steer-id{unit}.json").read_text())["delay_ms"]
    for step in steps:
        start = step["t"]
        sub = obs[(obs[:, 0] >= start) & (obs[:, 0] < start + step["seconds"])]
        elapsed = sub[:, 0] - start
        delay = drive_delay if step["kind"] == "drive" else steer_delay
        wave = np.interp(sub[:, 0] - delay * 0.001, sim["time"], sim["wheel"])
        yield step, elapsed, sub[:, 1], wave


repeat = []
peaks = []
for unit in (1, 2, 3):
    cases = [list(windows(r, unit)) for r in runs]
    for a, b in combinations(range(3), 2):
        for x, y in zip(cases[a][:2], cases[b][:2]):
            step, ta, wa, _ = x
            _, tb, wb, _ = y
            ts = np.arange(max(ta[0], tb[0]), min(0.5, ta[-1], tb[-1]), 0.02)
            repeat.append(
                dict(
                    unit=unit,
                    run1=runs[a].name,
                    run2=runs[b].name,
                    target=step["rpm"],
                    launch_rmse=np.mean(
                        (np.interp(ts, ta, wa) - np.interp(ts, tb, wb)) ** 2
                    )
                    ** 0.5,
                )
            )
    # Blocks preserve adjacent-sample correlation. Drive noise is estimated
    # on the two stock drive runs; steering noise on the stock steer run.
    pools = {}

    def bands(kind, t):
        return np.digitize(t, [0.15, 0.5, 1.5] if kind == "drive" else [0.1, 0.4, 0.7])

    for i, case in enumerate(cases[:3]):
        for step, t, real, pred in case:
            kind = step["kind"]
            if (kind == "drive") != (i < 2):
                continue
            for band in range(4):
                v = (real - pred)[bands(kind, t) == band]
                if len(v) >= 3:
                    blocks = np.lib.stride_tricks.sliding_window_view(v - v.mean(), 3)
                    pools.setdefault((kind, band), []).extend(blocks.tolist())
    for i, case in enumerate(cases[2:], 2):
        for step, t, real, pred in case:
            kind = step["kind"]
            if i == 2 and kind == "steer":
                continue
            draws = np.tile(pred, (512, 1))
            for band in range(4):
                j = np.where(bands(kind, t) == band)[0]
                if not len(j):
                    continue
                blocks = np.asarray(pools[kind, band])
                chosen = blocks[
                    rng.integers(len(blocks), size=(len(draws), (len(j) + 2) // 3))
                ]
                draws[:, j] += chosen.reshape(len(draws), -1)[:, : len(j)]
            direction = np.sign(step["rpm"])
            ensemble = np.max(direction * draws if direction else abs(draws), axis=1)
            q = np.quantile(ensemble, [0.05, 0.5, 0.95])
            peaks.append(
                dict(
                    unit=unit,
                    run=runs[i].name,
                    kind=kind,
                    step=step["index"],
                    observed=max(direction * real if direction else abs(real)),
                    low=q[0],
                    median=q[1],
                    high=q[2],
                )
            )
for name, rows in [("repeatability", repeat), ("peak-intervals", peaks)]:
    with (WORK / f"{name}.csv").open("w") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(rows)
