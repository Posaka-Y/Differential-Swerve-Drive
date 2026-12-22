"""Read-only Stage 2 replay. Build central_firmware/build/host first, requires NumPy/SciPy."""
import argparse
import io
import json
from pathlib import Path
import subprocess
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tools.constants.robot_constants import ODOMETRY as ODOM
from tools.localization import imu_wheel_check as check
from tools.localization.odom_recal import profile_start

LOGS = Path("/home/posaka/Desktop/Differential-Swerve-Drive/.local/firmware/tests")
REVIEW = ROOT / "output/sim-review/odom-recal-20261218/imu-odom.json"


def replay(binary, path, info, *, revision=6):
    pose, imu, counts, events = check.load_signals(path, revision=revision)
    start = profile_start(events)
    ends = [e["t"] for e in events if e["event"] == "manual_end"]
    if start is None or len(ends) != 1 or ends[0] <= start:
        raise ValueError("no bounded motion interval")
    end = ends[0]
    ref, origin = check.rest_reference(pose, imu, start)
    # Align on the sensor clock and keep receipt times for detection latency.
    c = check.align(imu, counts, ref)
    m = np.column_stack([np.interp(c.time, imu.capture, x) for x in imu.values.T]) - ref
    scale = np.pi * ODOM["wheel_diameter_m"] / ODOM["counts_per_rev"]
    signs = [ODOM[key]["count_sign"] for key in ("j4", "j5", "j6")]
    wheels = np.diff(counts.values, axis=0) * signs * scale / np.diff(counts.capture)[:, None]
    rows = np.column_stack((np.rint(c.time * 1e6), wheels, m[:, 3:], np.deg2rad(m[:, 2])))
    active = (c.ready >= start) & (c.ready <= end)
    indices = np.flatnonzero(active & c.valid)
    # Never infer motion across lost samples. Restart diagnostic windows after a gap.
    if len(indices) < 2:
        raise ValueError("insufficient valid input")
    outputs = []
    for segment in np.split(indices, np.flatnonzero(np.diff(indices) > 1) + 1):
        buf = io.StringIO()
        np.savetxt(buf, rows[segment], fmt=["%.0f"] + ["%.10g"] * 7)
        result = subprocess.run([binary], input=buf.getvalue(), capture_output=True, check=True, text=True)
        outputs.append(np.loadtxt(io.StringIO(result.stdout), ndmin=2))
    table = np.vstack(outputs)
    flags, bridge, raw_y, fused_y, lat, pair = table.T
    if len(flags) != len(indices) or not np.isfinite(table).all():
        raise ValueError("incomplete replay")
    hits = np.flatnonzero(flags)
    fatal = np.flatnonzero(bridge.astype(int) & 0x8000)
    stop = f"{c.ready[indices[fatal[0]]]-start:.6f}" if len(fatal) else "-"
    first = c.ready[indices[hits[0]]] - start if len(hits) else None
    label = {1: "J4", 2: "pair", 3: "both"}
    alert = f"{label[int(flags[hits[0]])]} {first:.6f}" if len(hits) else "-"
    print(f"{info['run']:<10} {end-start:9.6f} {alert:<15} {max(abs(lat)):.4f} "
          f"{max(abs(pair))*1000:6.2f} {len(outputs)-1:4d} {stop:>10}")
    if "failure" in info:
        # Start-heading frame, signed Y. LiDAR and recorded F405 pose are
        # independent review values, never passed into the estimator.
        f = info["failure"]
        window = f["scan_window_s"]
        # An interval-average speed advances pose through its right endpoint.
        t = counts.capture[1:][indices] - origin
        if len(outputs) != 1 or t[-1] < window[1] or (len(fatal) and fatal[0] <= np.searchsorted(t, window[1])):
            raise ValueError("incomplete bridge interval")
        raw, fused = [1000*np.diff(np.interp(window, t, y))[0] for y in (raw_y, fused_y)]
        print(f"  Y mm {window[0]:.6f}..{window[1]:.6f}s  LiDAR {f['lidar_dy_mm']:.2f}  "
              f"F405 {f['odom_dy_mm']:.2f}  shadow {raw:.2f}  bridge {fused:.2f}")
        if first is None or flags[hits[0]] != 1 or end-start-first < .250:
            raise ValueError("J4 detection missed deadline")
        print(f"  lead {(end-start-first)*1000:.3f} ms")
    return first is not None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary", type=Path, default=ROOT / "central_firmware/build/host/fusion_replay")
    args = parser.parse_args()
    runs = json.loads(REVIEW.read_text())["runs"]
    print("run          end(s)   first ready(s)  lat(m/s) pair(mm) gaps   fatal(s)")
    for control, expected in ((True, 14), (False, 7)):
        group = [r for r in runs.values() if r["control"] == control]
        if len(group) != expected:
            raise ValueError("incomplete review manifest")
        hits = sum(replay(args.binary, LOGS / ("2026-12-18_"+r["group"]) / r["run"] / "rc.jsonl", r)
                   for r in group)
        print(f"{'control' if control else 'fault'} alerts {hits}/{expected}")
        if control and hits:
            raise ValueError("false positives")


if __name__ == "__main__":
    main()
