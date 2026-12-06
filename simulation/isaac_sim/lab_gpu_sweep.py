"""Benchmark matched F405 cases with one batched CUDA/host exchange per field."""
import argparse
from contextlib import closing
import gzip
import hashlib
import json
from pathlib import Path
import sqlite3
import time
import traceback

import drive
from lab_straight_compare import run_batch

FIELDS = ("left_m", "yaw_deg", "measured_rpm", "targets_rpm", "forward_m")


def load_records(database):
    manifest = json.loads((database.parent / "manifest.json").read_text())
    for path in (drive.DEFAULT_ASSET, drive.DEFAULT_LIBRARY, drive.DEFAULT_LIBRARY.with_name("libdsd_sim_f405.so")):
        if hashlib.sha256(path.read_bytes()).hexdigest() != manifest["hashes"][path.name]:
            raise ValueError(f"Reference inputs changed: {path.name}")
    query = """
        SELECT group_id, profile, rpm, direction, friction, initial_steer_offset_deg, seed, trace_json_gzip
        FROM runs WHERE group_id IN
          (SELECT min(group_id) FROM runs WHERE friction=0.65 GROUP BY direction, rpm)
        ORDER BY direction DESC, rpm, profile
    """
    with closing(sqlite3.connect(database.resolve().as_uri()+"?mode=ro", uri=True)) as db:
        rows = db.execute(query).fetchall()
    if len(rows) != 32:
        raise ValueError("Expected four profiles in each of eight direction/RPM cases")
    return [(group, profile, tuple(case), json.loads(gzip.decompress(blob)))
            for group, profile, *case, blob in rows]


def measure(args, records, width, origin=False):
    import numpy as np
    observed = []
    start = time.monotonic()
    for lo in range(0, len(records), width):
        chunk = records[lo:lo+width]
        cases = [r[2] for r in chunk]
        # Separate paths across the direction of travel; retain the same lane at every batch width.
        lanes = [(0 if origin else (1 if i % 2 else -1) * ((i+1)//2) * 3., 0., 0.)
                 for i in range(lo, lo+len(chunk))]
        traces = run_batch(args, [r[1] for r in chunk], cases[0], cases=cases,
                           lane_offsets=lanes, bulk=True)
        for record, lane, trace in zip(chunk, lanes, traces, strict=True):
            values = {field: np.asarray([r[field] for r in trace]) for field in FIELDS}
            observed.append((record, lane, values))
    duration = time.monotonic() - start
    result = []
    for (group, profile, case, ref), lane, values in observed:
        diffs = {}
        peaks = {}
        for field, arr in values.items():
            base = np.asarray([r[field] for r in ref])
            delta = arr-base
            diffs[field] = {"max": float(np.max(np.abs(delta))), "rms": float(np.sqrt(np.mean(delta**2)))}
            peaks[field] = [float(np.abs(a[:300]).max()) for a in (base, arr)]
        if float(np.abs(values["left_m"]).max()) > 1.:
            raise ValueError("Trajectory exceeds reserved lane clearance")
        result.append(dict(group=group, profile=profile, case=case, lane=lane,
                           diffs=diffs, peaks=peaks, trace={k:v.tolist() for k,v in values.items()}))
    return dict(envs=width, seconds=duration, runs=len(result), records=result)


def main():
    from isaaclab.app import AppLauncher
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("database", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--widths", type=int, nargs="+", default=[1,4,8,16,32])
    p.add_argument("--resume", action="store_true", help="Resume completed widths for the same reference and configuration")
    p.add_argument("--repeat", type=int, default=2)
    AppLauncher.add_app_launcher_args(p)
    args = p.parse_args()
    if not args.device.startswith("cuda") or args.repeat < 1 or any(w not in (1,2,4,8,16,32) for w in args.widths):
        p.error("Use CUDA, a positive repeat count, and batch widths that divide 32")
    args.poses = None
    records = load_records(args.database)
    args.output.mkdir(parents=True, exist_ok=args.resume)
    config = dict(database=str(args.database.resolve()), sha256=hashlib.sha256(args.database.read_bytes()).hexdigest(),
                  widths=args.widths, repeat=args.repeat, device=args.device)
    config_path = args.output / "sweep-config.json"
    if config_path.exists() and json.loads(config_path.read_text()) != config:
        raise ValueError("Output directory belongs to a different configuration")
    config_path.write_text(json.dumps(config, indent=2))
    app = AppLauncher(args).app
    try:
        measure(args, records[:1], 1)
        for repeat in range(args.repeat):
            for width in args.widths[::1 if repeat % 2 == 0 else -1]:
                target = args.output / f"rep{repeat+1}-env{width}.json.gz"
                if args.resume and target.exists():
                    with gzip.open(target, "rt") as saved:
                        previous = json.load(saved)
                    if (previous["envs"] != width or [(r["group"], r["profile"], tuple(r["case"])) for r in previous["records"]]
                            != [(g, p, c) for g, p, c, _ in records]):
                        raise ValueError(f"Saved batch mismatch: {target}")
                    continue
                print(f"start repeat={repeat+1} width={width}",flush=True)
                data = measure(args, records, width)
                pending = target.with_suffix(".tmp")
                with gzip.open(pending, "wt", compresslevel=1) as f:
                    json.dump(data,f,allow_nan=False)
                pending.replace(target)
                print(f"repeat={repeat+1} width={width} runs=32 seconds={data['seconds']:.3f}",flush=True)
        print("start origin controls",flush=True)
        data = measure(args, records, 1, origin=True)
        with gzip.open(args.output/"origin.json.gz","wt",compresslevel=1) as f:
            json.dump(data,f,allow_nan=False)
        if 32 in args.widths:
            # Capture visualization separately so it does not affect timing.
            args.poses = args.output / "gpu32-poses.npz"
            measure(args, records, 32)
    except BaseException:
        traceback.print_exc()
        app.close(exit_code=1)
        raise
    app.close()


if __name__ == "__main__":
    main()
