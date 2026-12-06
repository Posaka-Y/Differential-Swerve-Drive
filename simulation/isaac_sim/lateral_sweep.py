"""Paired CUDA trials across speed, course angle and contact friction."""
import gzip
import json
import random
import time
from types import SimpleNamespace

from night_resources import save

SPEEDS = (.20, .30, .45, .55, .70)
FRICTIONS = (.35, .40, .45, .55, .65)
ANGLES = (-4., -2., 2., 4.)
GAINS = (0., .25, .50, .70)


def run_sweep(directory, api, metrics, progress, *, speeds=SPEEDS, frictions=FRICTIONS, gains=GAINS):
    conditions = [(sign*v, angle) for v in speeds for sign in (1,-1) for angle in ANGLES]
    blocks = [(f"mu-{f:.2f}-all-speeds", f, f, conditions, None) for f in frictions]
    run_blocks(directory, api, metrics, progress, blocks, gains)


def random_blocks(seeds, width=8):
    if width not in (8, 16, 32, 64, 128):
        raise ValueError("Unsupported lane count")
    blocks = []
    for seed in seeds:
        rng = random.Random(seed)
        # The shared scene has one floor. Each lane has its own speed and heading.
        friction, roller = rng.uniform(.35,.65), rng.uniform(.35,.65)
        cases = [(sign*rng.uniform(.20,.70), side*rng.uniform(2.,4.))
                 for sign in (1,-1) for side in (-1,1) for _ in range(width//4)]
        rng.shuffle(cases)
        blocks.append((f"seed-{seed}", friction, roller, cases, seed))
    return blocks


def run_randomized(directory, api, metrics, progress, *, seeds=range(2026120400,2026120416), gains=GAINS, width=8, deadline=None):
    run_blocks(directory, api, metrics, progress, random_blocks(seeds, width), gains, deadline)


def run_blocks(directory, api, metrics, progress, blocks, gains, deadline=None):
    from lab_straight_compare import run_batch
    directory.mkdir(exist_ok=True)
    stats = {"planned_runs": sum(len(b[3]) for b in blocks)*len(gains),
             "completed_runs": 0, "skipped_runs": 0, "improved": 0, "worsened": 0, "equal": 0, "by_gain": {}}
    wave_seconds = 0.
    for name, friction, roller_mu, conditions, seed in blocks:
        block = directory / name
        block.mkdir(exist_ok=True)
        if seed is not None:
            manifest = dict(seed=seed, floor_friction=friction, roller_mu=roller_mu,
                            lanes=[dict(speed_m_s=v, angle_deg=a) for v,a in conditions], gains=list(gains))
            manifest_path = block/"domain.json"
            if manifest_path.exists() and json.loads(manifest_path.read_text()) != manifest:
                raise ValueError(f"Domain changed on resume: {block}")
            save(manifest_path, manifest)
        columns = 16 if len(conditions) > 64 else 8
        center_column = (columns-1)//2
        center_row = ((len(conditions)-1)//columns)//2
        offsets = [(4.*(i%columns-center_column), 6.*(i//columns-center_row), 0.) for i in range(len(conditions))]
        active = list(range(len(conditions)))
        for gain in gains:
            path = block / f"gain-{gain:.2f}.json"
            if path.exists():
                rows = json.loads(path.read_text())
            else:
                if deadline is not None and time.time()+max(60., wave_seconds*1.3) >= deadline:
                    stats["time_limited"] = True
                    progress(stats.copy())
                    return
                started = time.monotonic()
                rows = []
                if active:
                    lanes = [conditions[i] for i in active]
                    wave = run_batch(SimpleNamespace(device="cuda:0", poses=None), lanes, (0,0,friction),
                                     lane_offsets=[offsets[i] for i in active], bulk=True,
                                     lateral_cases=[(*case,gain) for case in lanes], lateral_api=api, roller_mu=roller_mu)
                    for i, data in zip(active, wave, strict=True):
                        v, angle = conditions[i]
                        name = f"lane-{i}-gain-{gain:.2f}.json.gz"
                        with gzip.open(block/name, "wt") as out:
                            json.dump(data, out, allow_nan=False)
                        rows.append(dict(lane=i, speed_m_s=v, angle_deg=angle, friction=friction,
                                         gain=gain, seed=seed, roller_mu=roller_mu, trace=name, **metrics(data,angle)))
                    del wave, data
                save(path, rows)
                if active:
                    wave_seconds = time.monotonic()-started
            stats["completed_runs"] += len(rows)
            stats["skipped_runs"] += len(conditions)-len(rows)
            if gain == 0:
                reference = {r["lane"]: r for r in rows}
                active = [r["lane"] for r in rows if abs(r["drive_end_lateral_m"]) >= .010
                          and r["drive_end_lateral_m"]*r["estimated_drive_end_m"] > 0
                          and r["peak_estimation_error_m"] <= .025]
            else:
                for r in rows:
                    delta = 1000*(r["peak_lateral_m"]-reference[r["lane"]]["peak_lateral_m"])
                    stats["improved" if delta < 0 else "worsened" if delta > 0 else "equal"] += 1
                    group = stats["by_gain"].setdefault(str(gain), dict(pairs=0, mean_change_mm=0.,
                                                                      worsened=0, max_change_mm=delta))
                    group["pairs"] += 1
                    group["mean_change_mm"] += (delta-group["mean_change_mm"])/group["pairs"]
                    group["worsened"] += int(delta > 0)
                    group["max_change_mm"] = max(group["max_change_mm"], delta)
                    condition = dict(delta_mm=delta, speed_m_s=r["speed_m_s"], angle_deg=r["angle_deg"],
                                     friction=friction, roller_mu=roller_mu, gain=gain, seed=seed, lane=r["lane"])
                    for key, better in (("minimum_change", min), ("maximum_change", max)):
                        stats[key] = better(stats.get(key, condition), condition, key=lambda c:c["delta_mm"])
            progress(stats.copy())
