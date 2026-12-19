"""Frozen straight-v2 experiment. Run from repository root."""

import json
import sys
from pathlib import Path

import numpy as np

from . import fit6, lab, replay, score

ROOT = Path(".local/twin")
MODEL = Path(__file__).parent / "models/straight-v2"
TRAIN = ["045244", "060349", "064521", "065121"]
TEST = ["064212", "064806", "034034", "042214", "065940", "070136", "070302"]
GRID = list(range(0, 1201, 200))


def candidate(x):
    c = fit6.candidate((1.4, 0.5, 1, 1))
    c["parameters"]["adhesion_raw"] = x
    return c


def batch(run, name, xs):
    root = ROOT / name
    paths = lab.evaluate(
        ROOT / run / "run.npz", [candidate(x) for x in xs], root, short=True
    )
    for i, p in enumerate(paths):
        if not p:
            raise RuntimeError((root / f"lane_{i:03}/run.json").read_text())
    return paths


def features(path, leg):
    a = fit6.read(path)
    f = score.features(a, leg)
    sign = 1 if leg == "out" else -1
    ids = np.flatnonzero((a["phase"] == leg) & (sign * a["cmd_twist"][:, 0] > 0))
    start = a["cmd_t"][ids[0]]
    end = a["cmd_t"][ids[-1] + 1]
    speed = np.max(abs(a["cmd_twist"][:, 0]))
    t = a["odom_t"]
    hits = t[
        (t >= start)
        & (t < end)
        & (a["odom_twist"][:, 0] * sign * 1000 >= 51 * speed / replay.SPEED)
    ]
    f["start51_ms"] = (hits[0] - start) * 1000 if len(hits) else np.nan
    if "full1_t" in a or "launch_t" in a:
        hit = start + f["start5_ms"] * 0.001
        currents = []
        for k in range(3):
            if "full1_t" in a:
                prefix = f"full{k + 1}_"
                t = a[prefix + "t"]
                pair = np.where(a[prefix + "valid"], a[prefix + "current"], np.nan)
            else:
                j = int(leg == "back")
                t, pair = a["launch_t"][j], a["launch_current"][j, :, k]
            d = pair[(t >= hit - 0.020) & (t < hit)] @ [0.5, -0.5]
            currents.append(np.nanmean(d) if np.isfinite(d).sum() >= 16 else np.nan)
        f["breakaway_raw"] = sign * np.dot(currents, [1, -1, -1])
    return f


def errors(real, sim):
    return {
        k: float(score.distance(real[k], sim[k]))
        for k in fit6.KEYS
        if np.isfinite(real[k]).all()
    }


def loss(real, sim):
    d = errors(real, sim)
    x = np.mean([v / score.PHASE_LIMITS[k] for k, v in d.items()])
    return float(x) if np.isfinite(x) else float("inf")


def profile(paths, target):
    values = np.array([loss(target, features(p, "out")) for p in paths]).reshape(3, -1)
    costs = values.mean(axis=0)
    print(costs, flush=True)
    return costs


def synthetic():
    paths = sorted((ROOT / "syn").glob("lane_*/run.npz"))
    costs = profile(paths[1:], features(paths[0], "out"))
    assert abs(GRID[costs.argmin()] - 700) <= 200 and np.isfinite(costs.min())
    return costs.tolist()


def train():
    result = {"synthetic": synthetic()}
    for i in (0, 2):
        for run, paths in together(
            "train" + str(i), TRAIN[i : i + 2], GRID * 3
        ).items():
            result[run] = profile(
                paths, features(ROOT / run / "run.npz", "out")
            ).tolist()
    costs = np.mean([result[r] for r in TRAIN], axis=0)
    best = GRID[costs.argmin()]
    width = np.array(GRID)[costs <= costs.min() + 0.05].tolist()
    result.update(grid=GRID, mean=costs.tolist(), width=width, best=best)
    save("fit", result)
    save("params", candidate(best))


def save(name, obj):
    (MODEL / (name + ".json")).write_text(
        json.dumps(obj, indent=2, allow_nan=False) + "\n"
    )


def together(name, runs, xs):
    """Share one PhysX scene across independent schedules with equal pre-roll."""
    root = ROOT / name
    groups, lanes, columns, windows, drives = {}, [], [], [], []
    duration = 0
    for run in runs:
        sub = root / run
        sub.mkdir(parents=True, exist_ok=True)
        prep = lab.prepare(ROOT / run / "run.npz", sub, [], True, False, 4)
        job = json.loads((sub / "batch.json").read_text())
        schedule = fit6.read(sub / "schedule.npz")
        ticks = [20 * np.flatnonzero(schedule["direction"] == d)[0] for d in (1, -1)]
        assert ticks[0] == 3000
        window = np.concatenate([t + np.arange(-100, 2000) for t in ticks])
        windows.append(window)
        drives.append(schedule["drive"])
        duration = max(duration, job["duration_s"])
        groups[run] = (sub, prep, schedule, window, len(lanes))
        for x in xs:
            lane = lab.lane(candidate(x), len(lanes))
            lane["initial_deg"] = job["initial_deg"]
            lanes.append(lane)
            columns.append(schedule["vx"])
    assert len(lanes) <= 48
    union = np.unique(np.concatenate(windows))
    drive = np.unique(np.concatenate(drives))
    length = max(map(len, columns))
    commands = np.stack([np.pad(v, (0, length - len(v))) for v in columns], axis=1)
    job.update(lanes=lanes, duration_s=duration, windows=union.tolist())
    (root / "batch.json").write_text(json.dumps(job))
    schedule = {**schedule, "commands": commands, "drive": drive}
    np.savez(root / "schedule.npz", **schedule)
    lab.launch(root.resolve())
    data = fit6.read(root / "batch.npz")
    result = {}
    for run, (sub, prep, schedule, window, offset) in groups.items():
        j = np.searchsorted(drive, schedule["drive"])
        local = dict(
            data,
            drive=data["drive"][j],
            measured=data["measured"][j],
            cmd=data["cmd"][: len(schedule["vx"])],
            burst_ticks=window,
            burst=data["burst"][np.searchsorted(union, window)],
        )
        paths = []
        for i in range(len(xs)):
            p = sub / f"lane_{i:03}.npz"
            np.savez(p, **lab.export(local, i + offset, prep))
            paths.append(p)
        result[run] = paths
    return result


def validate():
    params = json.loads((MODEL / "params.json").read_text())
    best = params["parameters"]["adhesion_raw"]
    assert params == candidate(best)
    if (ROOT / "validation").exists():
        raise FileExistsError("validation has already started")
    paths = together("validation", TRAIN + TEST, [0, best])
    scores = {}
    for run, pair in paths.items():
        for leg in ("out", "back"):
            real = features(ROOT / run / "run.npz", leg)
            row = {
                "training": run in TRAIN and leg == "out",
                "wheel_windows": len(real["wheel_flow_rpm"]),
                "missing": [k for k in fit6.KEYS if not np.isfinite(real[k]).all()],
            }
            for tag, p in zip(("v1", "v2"), pair):
                sim = features(p, leg)
                d = errors(real, sim)
                row[tag] = {
                    "errors": {k: v if np.isfinite(v) else None for k, v in d.items()},
                    "loss": loss(real, sim)
                    if np.isfinite(list(d.values())).all()
                    else None,
                    "rejected": [
                        k
                        for k, v in d.items()
                        if not np.isfinite(v) or v > score.PHASE_LIMITS[k]
                    ],
                    "values": {
                        k: [
                            float(real[k]),
                            float(sim[k]) if np.isfinite(sim[k]) else None,
                        ]
                        for k in d
                        if np.ndim(sim[k]) == 0
                    },
                }
            scores[run + leg] = row
    save("scores", scores)


if __name__ == "__main__":
    if sys.argv[1] == "synthetic":
        batch("060349", "syn", [700] + GRID * 3)
        synthetic()
    elif sys.argv[1] == "train":
        train()
    elif sys.argv[1] == "validate":
        validate()
    else:
        raise SystemExit("expected synthetic, train or validate")
