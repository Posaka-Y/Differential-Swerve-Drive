"""Replay the 100 rpm ground logs; fit two run-level domains, then evaluate the held-out run."""
import csv
import json
from pathlib import Path
import subprocess
import sys

import numpy as np

from ground_ramp_check import DT, MODEL, REV, ROOT, RUNS, main as scan_check, write_csv
from ground_sweep_sync import blob, filtered, signal
from night_resources import save


def record(folder, unit):
    events = [json.loads(s) for s in blob(folder + "/events.jsonl", REV).splitlines()]
    legs = [e for e in events if e.get("event") == "float_step" and e["kind"] == "drive"]
    cmd = signal(folder, f"u{unit}_cmd", "wheel_body_rpm", rev=REV)
    obs = signal(folder, f"u{unit}_state", "wheel_body_rpm", rev=REV)
    diag = signal(folder, f"u{unit}_diag", "drive_mode_cmd_raw", rev=REV)
    grid = np.arange(legs[0]["t"]-.5, legs[-1]["t"]+legs[-1]["seconds"]+.5, DT)
    command = cmd[np.maximum(0, cmd[:, 0].searchsorted(grid, side="right")-1), 1]
    windows = []
    for e in legs:
        start = e["t"]
        ramp = e["ramp_rpm_s"]
        duration = min(e["seconds"], (100/ramp if ramp else 0)+.5)
        cut = obs[(obs[:, 0] >= start) & (obs[:, 0] < start+duration)]
        windows.append((e, cut))
    return grid, command, windows, diag, cmd


def fit(data):
    grid, command, windows, _, _ = data
    samples = np.concatenate([cut for _, cut in windows])
    best = None
    for frequency in (12, 20, 35, 50, 65, 80):
        for damping in (.15, .25, .4, .65, .85):
            for delay in (0., .02, .04, .06):
                params = (frequency, damping, delay)
                pred = np.interp(samples[:, 0], grid, filtered(command, params))
                gain = float(np.clip(pred @ samples[:, 1] / (pred @ pred), .8, 1.2))
                error = float(np.mean((gain*pred-samples[:, 1])**2))
                if best is None or error < best[0]:
                    best = error, (*params, gain)
    return best[1]


def run(out):
    out.mkdir(parents=True, exist_ok=True)
    scan_check(out)
    names = subprocess.check_output(["git", "ls-tree", "--name-only", REV+":"+ROOT], text=True).splitlines()
    folders = [next(ROOT+"/"+n+"/converted" for n in names if n.split("-")[1] == stamp) for stamp in RUNS]
    domains = [[fit(record(folder, u)) for u in (1, 2, 3)] for folder in folders[:2]]
    rows = []
    trace = []
    for unit in (1, 2, 3):
        grid, command, windows, diag, cmd = record(folders[2], unit)
        samples = np.array([d[unit-1] for d in domains])
        models = [[*MODEL["parameters"][2*(unit-1)], 1.], samples.mean(axis=0), *samples]
        curves = [gain*filtered(command, (freq, damp, delay)) for freq,damp,delay,gain in models]
        for e, cut in windows:
            sign = np.sign(e["rpm"])
            t = cut[:, 0]
            wave = sign*cut[:, 1]
            peaks = [float(max(sign*np.interp(t, grid, curve))) for curve in curves]
            actual = float(max(wave))
            baseline = sign*np.interp(t, grid, curves[0])
            exceed = np.flatnonzero(np.abs(wave-baseline) > 5)
            for at, real, sim in zip(t, wave, baseline):
                j = diag[:, 0].searchsorted(at, side="right")-1
                k = cmd[:, 0].searchsorted(at, side="right")-1
                trace.append(dict(unit=unit, rpm=e["rpm"], ramp=e["ramp_rpm_s"],
                                  ms=(at-e["t"])*1000, command_rpm=cmd[k, 1] if k>=0 else None,
                                  observed_rpm=sign*real, baseline_rpm=sign*sim,
                                  drive_output_raw=diag[j, 1] if j>=0 else None,
                                  diag_age_ms=(at-diag[j, 0])*1000 if j>=0 else None))
            rows.append(dict(unit=unit, rpm=e["rpm"], ramp=e["ramp_rpm_s"], observed_peak=actual,
                             baseline_peak=peaks[0], fitted_peak=peaks[1], domain_peaks=peaks[2:],
                             first_abs_error_over_5rpm_ms=float(1000*(t[exceed[0]]-e["t"])) if len(exceed) else None,
                             covered=min(peaks[2:]) <= actual <= max(peaks[2:])))
    write_csv(out/"launch-trace.csv", trace)
    with (out/"scan-matches.csv").open() as f:
        scans = [r for r in csv.DictReader(f) if int(r["rep"]) == 3]
    lidar_mae = np.mean([abs(float(r["lidar_x"])-float(r["matched_x"])) for r in scans])
    metrics = dict(baseline_peak_mae_rpm=float(np.mean([abs(r["observed_peak"]-r["baseline_peak"]) for r in rows])),
                   fitted_peak_mae_rpm=float(np.mean([abs(r["observed_peak"]-r["fitted_peak"]) for r in rows])),
                   covered_peaks=int(sum(r["covered"] for r in rows)), total_peaks=len(rows),
                   model_lidar_x_mae_mm=float(lidar_mae))
    save(out/"result.json", dict(status="completed", revision=REV, training=RUNS[:2], validation=RUNS[2],
         domain_method="Two equally weighted whole-run domains, enumerated exactly. Per-wheel frequency, damping, delay_s and gain stay together.",
         domains=domains, metrics=metrics, cases=rows))


if __name__ == "__main__":
    run(Path(sys.argv[1]))
