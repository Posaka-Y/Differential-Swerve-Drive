"""Run paired straight-line Optuna trials on Isaac Lab CUDA environments."""
import argparse
from contextlib import closing
from datetime import datetime
import fcntl
import hashlib
import json
from pathlib import Path
import random
import shutil
import sqlite3
import time
import traceback
import zlib

import drive
from lab_straight_compare import run_batch
from overnight_straight_trials import CASES, PROFILES, create_optuna_pairs
from rolling_optuna import RollingOptuna
from straight_f405_drive_trials import write_json

PROFILES = ["_".join(parts) for parts in PROFILES]
FRICTIONS = sorted({case[2] for case in CASES})
WIDTH = len(CASES) // len(FRICTIONS)
LANES = [((1 if i % 2 else -1) * ((i+1)//2) * 4., 0., 0.) for i in range(WIDTH)]
COLUMNS = ["forward_m", "left_m", "yaw_deg", "rpm0", "rpm1", "rpm2", "target0", "target1", "target2"]


def conditions(batch, seed):
    friction = FRICTIONS[batch % len(FRICTIONS)]
    choices = [case for case in CASES if case[2] == friction]
    result = []
    for lane in range(WIDTH):
        block, slot = divmod(batch // len(FRICTIONS) * WIDTH + lane, len(choices))
        order = choices.copy()
        random.Random(f"{seed}/{friction}/{block}").shuffle(order)
        result.append((*order[slot], seed + batch * WIDTH + lane))
    return result


def publish(db, directory, status):
    count = db.execute("SELECT count(*) FROM runs").fetchone()[0]
    rows = db.execute("""
        SELECT profile,direction,rpm,count(*) AS runs,avg(lateral)*100 AS mean_peak_lateral_cm,
               max(lateral)*100 AS worst_lateral_cm,avg(yaw) AS mean_peak_yaw_deg,
               max(yaw) AS worst_yaw_deg,min(distance) AS min_distance_m,max(speed) AS peak_measured_rpm
        FROM runs GROUP BY profile,direction,rpm ORDER BY direction DESC,rpm,profile
    """)
    columns = [col[0] for col in rows.description]
    pairs, extra = db.execute("SELECT count(*), count(candidate_trace) FROM optuna_pairs").fetchone()
    optuna_summary = directory / "rolling-optuna" / "summary.json"
    progress = json.loads(optuna_summary.read_text()) if optuna_summary.exists() else {}
    groups = count // len(PROFILES)
    write_json(directory/"summary.json", dict(status=status, backend=f"Isaac Lab GPU {WIDTH}", completed_runs=count+extra,
               completed_groups=groups, full_blocks=groups//len(CASES),
               high_rpm_optuna=dict(progress, paired_groups=pairs, extra_runs=extra),
               comparison="既存4設定とOptuna候補を同一レーン・同一seedで比較。",
               by_direction_rpm=[dict(zip(columns, r)) for r in rows]))


def measure(trace):
    import numpy as np

    arr = np.asarray([(row["forward_m"], row["left_m"], row["yaw_deg"],
                       *row["measured_rpm"], *row["targets_rpm"]) for row in trace], dtype="<f8")
    if arr.shape != (360, len(COLUMNS)) or not np.isfinite(arr).all():
        raise ValueError("Invalid waveform")
    if abs(arr[:, 1]).max() > 1.5:
        raise ValueError("Trajectory exceeds reserved lane clearance")
    result = dict(peak_left_m=float(abs(arr[:300, 1]).max()), peak_yaw_deg=float(abs(arr[:300, 2]).max()),
                  distance_m=float(arr[299, 0]), peak_measured_rpm=float(abs(arr[:, 3:6]).max()),
                  peak_target_rpm=float(abs(arr[:, 6:]).max()))
    return result, zlib.compress(arr.tobytes(), level=1)


def run(args, db, seed, optimizer):
    batch = db.execute("SELECT count(*) FROM runs").fetchone()[0] // (WIDTH*len(PROFILES))
    while args.batches is None or batch < args.batches:
        if shutil.disk_usage(args.output).free < 5 * 1024**3:
            raise RuntimeError("Less than 5 GiB available")
        cases = conditions(batch, seed)
        pairs = []
        for lane, (rpm, direction, friction, steer, trial_seed) in enumerate(cases):
            pairs.append(optimizer.next(batch*WIDTH+lane, dict(
                rpm=rpm, direction=direction, friction=friction, offset_deg=steer, seed=trial_seed)))
        blend = pairs[0].blend
        waves = [*range(len(PROFILES))]
        if blend not in (0., 1.):
            waves.append(None)
        rows = []
        blobs = []
        results = [{} for _ in cases]
        for wave in waves:
            if time.time() >= args.until.timestamp():
                return "deadline_reached"
            profiles = (["50hz_optuna"] * WIDTH if wave is None else
                        [PROFILES[(wave+i) % len(PROFILES)] for i in range(WIDTH)])
            traces = run_batch(args, profiles, cases[0], cases=cases, lane_offsets=LANES, bulk=True,
                               steering_blend=blend)
            for lane, (case, profile, trace) in enumerate(zip(cases, profiles, traces, strict=True)):
                metrics, blob = measure(trace)
                results[lane][profile] = (metrics, blob if wave is None else None)
                if wave is None:
                    continue
                rpm, direction, friction, steer, trial_seed = case
                group = batch*WIDTH+lane
                rows.append((group, profile, trial_seed, rpm, direction, friction, steer, lane,
                             metrics["peak_left_m"], metrics["peak_yaw_deg"],
                             metrics["distance_m"], metrics["peak_measured_rpm"]))
                blobs.append((group, profile, blob))
        with db:
            db.executemany("INSERT INTO runs VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", rows)
            db.executemany("INSERT INTO traces VALUES (?,?,?)", blobs)
            candidate = {0.: "50hz_stock", 1.: "50hz_steer"}.get(blend, "50hz_optuna")
            for lane, (pair, comparison) in enumerate(zip(pairs, results, strict=True)):
                optimizer.record(batch*WIDTH+lane, pair, comparison["50hz_stock"][0], *comparison[candidate])
        optimizer.after_commit(pairs[-1])
        batch += 1
        publish(db, args.output, "running")
    return "batch_cap_reached"


def main():
    from isaaclab.app import AppLauncher
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output", required=True, type=Path)
    p.add_argument("--until", required=True, type=datetime.fromisoformat)
    p.add_argument("--batches", type=int)
    AppLauncher.add_app_launcher_args(p)
    args = p.parse_args()
    if args.until.tzinfo is None or args.device != "cuda:0" or (args.batches is not None and args.batches < 1):
        p.error("Use a timezone-aware deadline, cuda:0 and a positive batch cap")
    args.poses = None
    args.output.mkdir(parents=True, exist_ok=True)
    seed = args.until.date().toordinal()*1000000
    here = Path(__file__).parent
    sources = [Path(__file__), drive.DEFAULT_ASSET, drive.DEFAULT_LIBRARY, drive.DEFAULT_LIBRARY.with_name("libdsd_sim_f405.so")]
    sources.extend(here/name for name in ("drive.py", "lab_straight_compare.py", "lab_batch.py", "overnight_straight_trials.py",
                                          "heading_hold_trials.py", "straight_f405_drive_trials.py",
                                          "rolling_optuna.py", "straight_optuna.py"))
    config = dict(seed=seed, until=args.until.isoformat(), lanes=LANES, profiles=PROFILES, cases=CASES,
                  waveform=dict(columns=COLUMNS, encoding="zlib little-endian float64 [360,9]", step_s=.01),
                  hashes={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in sources})
    with (args.output/"campaign.lock").open("a") as lock, closing(sqlite3.connect(args.output/"runs.sqlite3")) as db:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        manifest = args.output/"lab.json"
        if manifest.exists() and json.loads(manifest.read_text()) != json.loads(json.dumps(config)):
            raise ValueError("Campaign inputs changed")
        write_json(manifest, config)
        db.execute("""CREATE TABLE IF NOT EXISTS runs (group_id INTEGER,profile TEXT,seed INTEGER,rpm INTEGER,
                   direction INTEGER,friction REAL,steer REAL,lane INTEGER,lateral REAL,yaw REAL,distance REAL,
                   speed REAL,PRIMARY KEY(group_id,profile))""")
        db.execute("CREATE TABLE IF NOT EXISTS traces (group_id INTEGER,profile TEXT,data BLOB,PRIMARY KEY(group_id,profile))")
        create_optuna_pairs(db)
        optimizer = RollingOptuna(args.output/"rolling-optuna", "worker-01", db, len(CASES))
        publish(db, args.output, "starting")
        app = AppLauncher(args).app
        try:
            publish(db, args.output, run(args, db, seed, optimizer))
        except BaseException:
            publish(db, args.output, "failed")
            traceback.print_exc()
            app.close(exit_code=1)
            raise
        app.close()


if __name__ == "__main__":
    main()
