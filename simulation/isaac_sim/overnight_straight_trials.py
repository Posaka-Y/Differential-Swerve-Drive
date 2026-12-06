"""Run paired F405 straight-line trials up to a wall-clock deadline (local simulation only)."""
import argparse
from contextlib import closing
from datetime import datetime
import fcntl
import gzip
import hashlib
from itertools import product
import json
from pathlib import Path
import random
import sqlite3
import tempfile
import time
import traceback

from drive import DEFAULT_ASSET, DEFAULT_LIBRARY, start_app
from heading_hold_trials import LIDAR_FORWARD_DEG, trial
from straight_f405_drive_trials import F405Yaw, IMU, STEER, load_f405, tune_drive, write_json

# Every group compares exactly the same case across all four profiles.
PROFILES = tuple(product(("50hz", "100hz"), ("stock", "steer")))
CASES = tuple(product((300, 600, 900, 1200), (1, -1), (.35, .45, .65, .80), (-10., 0., 10.)))
COMPATIBLE_WORKER_HASHES = {
    "f3c6dbfb636a0cfe6405e97445756a5aae49eb6821731aac72dbcd5ff011320b",
    "a502bb8b4670c1b11cf88b83d8a99743aabd8f8cf28a0a3dc4904d28e32f898e",
}


def create_optuna_pairs(db):
    db.execute("""CREATE TABLE IF NOT EXISTS optuna_pairs (
        group_id INTEGER PRIMARY KEY, phase TEXT NOT NULL, trial_number INTEGER NOT NULL,
        lane INTEGER NOT NULL, base_json TEXT NOT NULL, candidate_json TEXT NOT NULL,
        candidate_trace BLOB, UNIQUE(phase, trial_number, lane))""")


def conditions(group, seed):
    block, slot = divmod(group, len(CASES))
    order = list(CASES)
    random.Random(f"{seed}/{block}").shuffle(order)
    return order[slot], seed + group


def summary(db, path, status):
    groups = db.execute("""SELECT count(distinct group_id) FROM runs WHERE group_id NOT IN
        (SELECT group_id FROM optuna_pairs WHERE phase IN ('train','holdout'))""").fetchone()[0]
    pairs, extra_runs = db.execute("""SELECT count(*), count(candidate_trace) FROM optuna_pairs
        WHERE phase LIKE 'night-%'""").fetchone()
    rows = db.execute("""
        SELECT profile, direction, rpm, count(*) AS runs,
               avg(lateral)*100 AS mean_peak_lateral_cm, max(lateral)*100 AS worst_lateral_cm,
               avg(yaw) AS mean_peak_yaw_deg, max(yaw) AS worst_yaw_deg,
               min(distance) AS min_distance_m, max(measured_rpm) AS peak_measured_rpm
        FROM runs WHERE group_id NOT IN (SELECT group_id FROM optuna_pairs WHERE phase IN ('train','holdout'))
        GROUP BY profile, direction, rpm ORDER BY direction DESC, rpm, profile
    """)
    columns = [item[0] for item in rows.description]
    write_json(path, dict(status=status, completed_groups=groups, completed_runs=groups*len(PROFILES),
                          full_blocks=groups//len(CASES), by_direction_rpm=[dict(zip(columns,r)) for r in rows],
                          optuna_paired_groups=pairs, optuna_extra_runs=extra_runs))


def run(args, db):
    api = load_f405(args.f405_library)
    group = db.execute("SELECT coalesce(max(group_id)+1,0) FROM runs").fetchone()[0]
    regular = group - db.execute("SELECT count(*) FROM optuna_pairs WHERE phase IN ('train','holdout')").fetchone()[0]
    optimizer = None
    if args.rolling_optuna:
        from rolling_optuna import RollingOptuna
        from straight_optuna import steer_blend

        optimizer = RollingOptuna(args.rolling_optuna, args.output.name, db, len(CASES))
    elif args.paired_optuna:
        from paired_optuna import PairedOptuna
        from straight_optuna import steer_blend

        optimizer = PairedOptuna(args.paired_optuna, db, args.until.timestamp(), args.seed)
    with tempfile.TemporaryDirectory(dir=args.output) as work:
        trace = Path(work)/"trace.json"
        while args.groups is None or group < args.groups:
            if (args.output / "drain").exists():
                return "drained"
            (rpm, direction, friction, steer), seed = conditions(regular, args.seed)
            if args.rolling_optuna:
                pair = optimizer.next(regular, dict(rpm=rpm, direction=direction, friction=friction,
                                                     offset_deg=steer, seed=seed))
            else:
                pair = optimizer.next() if optimizer else None
            if pair is not None and not args.rolling_optuna:
                case = pair.case
                rpm, direction, friction, steer, seed = (case[k] for k in
                    ("rpm", "direction", "friction", "offset_deg", "seed"))
            rows = []
            results = {}

            def simulate(sensor, tuning):
                def setup(driver, resources):
                    firmware = driver.bench.plant.firmware
                    if tuning == "optuna":
                        steer_blend(firmware, pair.blend)
                    else:
                        tune_drive(firmware, None, tuning == "steer")
                    observer = F405Yaw(api, driver, IMU[sensor], seed, resources)
                    driver.heading_hold.observe = observer.observe
                    return observer.sample

                result = trial(args, "current", (rpm, direction, friction), trace, setup,
                               initial_steer_deg=LIDAR_FORWARD_DEG+steer)
                return result, gzip.compress(trace.read_bytes(), compresslevel=1)

            for sensor, tuning in PROFILES:
                if time.time() >= args.until.timestamp():
                    return
                result, wave = simulate(sensor, tuning)
                results[sensor, tuning] = result
                rows.append((group, f"{sensor}_{tuning}", seed, rpm, direction, friction, steer,
                             result["peak_left_m"], result["peak_yaw_deg"], result["distance_m"],
                             result["peak_measured_rpm"], json.dumps(result, allow_nan=False),
                             wave))
            if pair is not None:
                stock = results["50hz", "stock"]
                if pair.blend in (0., 1.):
                    candidate, extra_trace = results["50hz", "steer" if pair.blend else "stock"], None
                else:
                    if time.time() >= args.until.timestamp():
                        return
                    candidate, extra_trace = simulate("50hz", "optuna")
            # Reference profiles and the optional fifth profile become visible together.
            with db:
                db.executemany("INSERT INTO runs VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", rows)
                if pair is not None:
                    optimizer.record(group, pair, stock, candidate, extra_trace)
            if args.rolling_optuna:
                optimizer.after_commit(pair)
            if pair is None or args.rolling_optuna:
                regular += 1
            group += 1
            if group % 12 == 0 or group == 1:
                summary(db, args.output/"summary.json", "running")
                print(f"{group} groups / {group*len(PROFILES)} runs committed", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--until", type=datetime.fromisoformat, required=True, help="ISO timestamp with UTC offset")
    parser.add_argument("--seed", type=int, default=4051201)
    parser.add_argument("--groups", type=int, help="optional total group cap for a short run")
    parser.add_argument("--cpu-threads", type=int, help="Isaac Kit thread limit per process")
    tuning = parser.add_mutually_exclusive_group()
    tuning.add_argument("--paired-optuna", type=Path, help="run the earlier fixed comparison suite")
    tuning.add_argument("--rolling-optuna", type=Path, help="use the shared study for all ordinary comparisons")
    args = parser.parse_args()
    if args.cpu_threads is not None and args.cpu_threads < 1:
        parser.error("Supply a positive thread limit")
    if args.until.tzinfo is None or (args.groups is not None and args.groups <= 0):
        parser.error("Supply a time zone and a positive group cap")
    args.usd, args.library = DEFAULT_ASSET, DEFAULT_LIBRARY
    args.f405_library = args.library.with_name("libdsd_sim_f405.so")
    args.output.mkdir(parents=True, exist_ok=True)
    with (args.output/"campaign.lock").open("a") as lock, closing(sqlite3.connect(args.output/"runs.sqlite3")) as db:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        manifest = dict(cpu_threads=args.cpu_threads, seed=args.seed, cases=CASES, profiles=PROFILES, steer_gains=STEER,
                        usd=str(args.usd), until=args.until.isoformat(),
                        hashes={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in (
                            args.library, args.f405_library, args.usd, Path(__file__),
                            Path(__file__).with_name("heading_hold_trials.py"),
                            Path(__file__).with_name("straight_f405_drive_trials.py"))})
        metadata = args.output/"manifest.json"
        if metadata.exists():
            previous = json.loads(metadata.read_text())
            name = Path(__file__).name
            if previous["hashes"].get(name) in COMPATIBLE_WORKER_HASHES:
                previous["hashes"][name] = manifest["hashes"][name]
            if previous != json.loads(json.dumps(manifest)):
                raise ValueError("Campaign inputs changed; use a fresh output directory")
        write_json(metadata, manifest)
        db.execute("""CREATE TABLE IF NOT EXISTS runs (
            group_id INTEGER, profile TEXT, seed INTEGER, rpm INTEGER, direction INTEGER,
            friction REAL, initial_steer_offset_deg REAL, lateral REAL, yaw REAL, distance REAL,
            measured_rpm REAL, metrics_json TEXT, trace_json_gzip BLOB, PRIMARY KEY(group_id,profile))""")
        create_optuna_pairs(db)
        path = args.output/"summary.json"
        if time.time() >= args.until.timestamp():
            summary(db, path, "deadline_reached")
            return
        app = start_app(cpu_threads=args.cpu_threads)
        status = 1
        try:
            reason = run(args, db)
            summary(db, path, reason or ("deadline_reached" if time.time() >= args.until.timestamp() else "group_cap_reached"))
            status = 0
        except Exception:
            traceback.print_exc()
            summary(db, path, "failed")
        finally:
            app.close(exit_code=status)
        return status


if __name__ == "__main__":
    raise SystemExit(main())
