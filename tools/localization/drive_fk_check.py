"""Offline check: drive-module forward kinematics (FK) against F405 ODOM and LiDAR.

Run from the repository root (NumPy required, no device access):

python -m tools.localization.drive_fk_check --json output/sim-review/odom-fk-20261219/drive-fk.json

Two questions on the 2026-12-18 logs:
1. Can the drive FK recover the small orthogonal motion the measuring wheels miss?
   Per-leg map displacement between static LiDAR checkpoints. A complex gain
   (scale and angle) is fitted on the first two cycles of a session only.
2. Can FK detect and bridge a gross measuring-wheel fault? 100 ms body-frame
   displacement difference FK - ODOM over every run, completed and aborted.

Translation only: with three modules on a ring centred on the body origin the
least-squares body velocity is the mean of the wheel vectors, independent of the
ring phase. FK yaw rate is not used (the figure-eight barely rotates and it is
weakly observed); heading comes from the F405 gyro pose.
"""
import argparse
import json
from pathlib import Path

import numpy as np

from tools.linux.runlog import decode_rx
from tools.localization import outer_frame_map as ofm
from tools.localization.core import rotate
from tools.localization.f405_field_drift import read_trial
from tools.localization.f405_floor_check import windows
from tools.localization.odom_recal import MAP, profile_start
from tools.localization.outer_cycle_score import stop_pose

WHEEL_RADIUS_M = 0.0325
# Module steering reading + offset = travel direction in the F405 body frame
# (X forward, Y left). Fitted per unit against F405 velocity: every 12/18 run with
# enough motion agrees within 2 deg (gains off 1 only where J5/J6 were faulty).
STEER_OFFSET_DEG = np.array([-120.0, 120.0, 180.0])
GRID_S = 0.005
WINDOW_S = 0.10
SESSIONS = {
    "axis-dev12": ["a1", "a2", "a3"],
    "axis-spring2": ["c1", "c2", "c3"],
}
# Held-out runs that use the c1/c2 calibration (same day, same spring).
EXTRA = {"axis-spring2": [("straight-spring2", n) for n in ("s2", "s3", "s4")]}


def read_drive(path):
    """Valid DRIVE_STATE rows per unit: host receipt s, steer deg, wheel rpm."""
    units = [[] for _ in range(3)]
    with Path(path).open(encoding="utf-8") as stream:
        for line in stream:
            if '"0x2b' not in line:
                continue
            row = json.loads(line)
            ident = row.get("id")
            if ident not in ("0x2b1", "0x2b2", "0x2b3"):
                continue
            j = int(ident[-1]) - 1
            _, v = decode_rx(0x2B1 + j, bytes.fromhex(row["data"]))
            if v["validity"] != 31 or v["errors"] or v["steer_deg"] is None or v["wheel_rpm"] is None:
                continue
            units[j].append((row["t"], v["steer_deg"], v["wheel_rpm"]))
    out = [np.array(u, float) for u in units]
    if any(len(u) < 50 or np.any(np.diff(u[:, 0]) <= 0) for u in out):
        raise ValueError("missing or unordered drive state")
    return out


def wheel_vectors(drive, grid):
    """Complex wheel ground velocities (m/s, body frame) resampled on grid."""
    z = []
    for j, u in enumerate(drive):
        v = u[:, 2] * (2 * np.pi / 60) * WHEEL_RADIUS_M * np.exp(1j * np.radians(u[:, 1] + STEER_OFFSET_DEG[j]))
        z.append(np.interp(grid, u[:, 0], v.real) + 1j * np.interp(grid, u[:, 0], v.imag))
    return np.array(z).T


def body_velocity(drive, gain=1.0):
    t0 = max(u[0, 0] for u in drive)
    t1 = min(u[-1, 0] for u in drive)
    grid = np.arange(t0, t1, GRID_S)
    return grid, gain * wheel_vectors(drive, grid).mean(axis=1)


def pose_host(poses):
    """F405 pose rows (receipt s, capture us, x mm, y mm, yaw rad) on the host clock."""
    capture = poses[:, 1] * 1e-6
    return capture + np.median(poses[:, 0] - capture)


def convention_check(drive, poses):
    """Per-unit complex gain against F405 translation. Guards the offset table."""
    host = pose_host(poses)
    xy = (poses[:, 2] + 1j * poses[:, 3]) / 1000
    k = 2
    v = (xy[2 * k:] - xy[:-2 * k]) / (host[2 * k:] - host[:-2 * k]) * np.exp(-1j * poses[k:-k, 4])
    t = host[k:-k]
    out = []
    for j in range(3):
        u = drive[j][(drive[j][:, 0] > t[0]) & (drive[j][:, 0] < t[-1])]
        z = u[:, 2] * (2 * np.pi / 60) * WHEEL_RADIUS_M * np.exp(1j * np.radians(u[:, 1] + STEER_OFFSET_DEG[j]))
        body = np.interp(u[:, 0], t, v.real) + 1j * np.interp(u[:, 0], t, v.imag)
        moving = abs(body) > .05
        if moving.sum() < 50:
            raise ValueError("too little motion for the convention check")
        g = np.vdot(z[moving], body[moving]) / np.vdot(z[moving], z[moving])
        if not (.9 < abs(g) < 1.1 and abs(np.degrees(np.angle(g))) < 5):
            raise ValueError(f"unit {j + 1} steering/sign convention mismatch: {g}")
        out.append([abs(g), np.degrees(np.angle(g))])
    return out


def leg_displacements(path):
    """Leg-start body-frame displacement [fwd, left] mm: LiDAR, ODOM and raw FK."""
    path = Path(path)
    ofm.level_scans(path)
    trial = read_trial(path / "rc.jsonl", expected_revision=6)
    drive = read_drive(path / "rc.jsonl")
    first, rest = windows(trial.events)
    intervals = [first, *rest.values()]
    times = np.array([t for t, _ in trial.scans])
    obs = ofm.observe([r for _, r in trial.scans], trial.angles, 0)
    lidar = obs.poses(ofm.load_dimensions(MAP))
    ref = [stop_pose(times, lidar, w)[0] for w in intervals]
    host = pose_host(trial.poses)

    def odom(w):
        keep = (host >= w[0]) & (host <= w[1])
        return np.median(trial.poses[keep, 2:5], axis=0)

    f405 = [odom(w) for w in intervals]
    orient = ref[0][2] - f405[0][2]
    grid, v = body_velocity(drive)
    yaw = np.interp(grid, host, trial.poses[:, 4]) + orient
    path_map = np.r_[0, np.cumsum(v * np.exp(1j * yaw) * GRID_S)][:-1]

    def fk(w):
        keep = (grid >= w[0]) & (grid <= w[1])
        return np.median(path_map[keep].real), np.median(path_map[keep].imag)

    fk_at = [np.array(fk(w)) for w in intervals]
    legs = []
    for i in range(1, len(intervals)):
        turn = -ref[i - 1][2]
        a = (ref[i][:2] - ref[i - 1][:2]) * 1000
        b = rotate((f405[i][:2] - f405[i - 1][:2])[None], orient)[0]
        c = (fk_at[i] - fk_at[i - 1]) * 1000
        legs.append({k: rotate(x[None], turn)[0] for k, x in (("lidar", a), ("odom", b), ("fk_raw", c))})
    return legs, convention_check(drive, trial.poses)


def complex_gain(legs):
    f = np.array([x["fk_raw"][0] + 1j * x["fk_raw"][1] for x in legs])
    ref = np.array([x["lidar"][0] + 1j * x["lidar"][1] for x in legs])
    return np.vdot(f, ref) / np.vdot(f, f)


def disagreement(path, gain):
    """FK - ODOM body displacement over 100 ms windows from profile start to stop."""
    trial = read_trial(Path(path) / "rc.jsonl", odometry_only=True, expected_revision=6)
    drive = read_drive(Path(path) / "rc.jsonl")
    start = profile_start(trial.events)
    ends = [e["t"] for e in trial.events if e["event"] == "float_profile_done"]
    host = pose_host(trial.poses)
    grid, v = body_velocity(drive, gain)
    n = int(round(WINDOW_S / GRID_S))
    xy = (np.interp(grid, host, trial.poses[:, 2]) + 1j * np.interp(grid, host, trial.poses[:, 3])) / 1000
    yaw = np.interp(grid, host, trial.poses[:, 4])
    odom = (xy[n:] - xy[:-n]) * np.exp(-.5j * (yaw[n:] + yaw[:-n]))
    s = np.r_[0, np.cumsum(v * GRID_S)]
    fk = s[n:len(grid)] - s[:len(grid) - n]
    t = grid[n:]
    stop = ends[0] if ends else host[-1]
    keep = (t >= start + .2) & (t <= min(stop, host[-1]))
    return t[keep] - start, (fk - odom)[keep] * 1000, fk[keep] * 1000


def first_over(t, x, limit):
    hit = np.flatnonzero(np.abs(x) > limit)
    return float(t[hit[0]]) if len(hit) else None


def evaluate(root, limit_mm=15.0):
    out = {"steer_offset_deg": STEER_OFFSET_DEG, "window_s": WINDOW_S, "limit_mm": limit_mm,
           "sessions": {}, "runs": {}}
    for session, names in SESSIONS.items():
        rows = {}
        for name in names:
            rows[name] = leg_displacements(root / f"2026-12-18_{session}" / name)
        for group, name in EXTRA.get(session, []):
            rows[name] = leg_displacements(root / f"2026-12-18_{group}" / name)
        gain = complex_gain([leg for n in names[:2] for leg in rows[n][0]])
        result = {"fit_runs": names[:2], "gain_abs": abs(gain), "gain_deg": np.degrees(np.angle(gain)), "held_out": {}}
        for name, (legs, conv) in rows.items():
            if name in names[:2]:
                continue
            result["held_out"][name] = {"convention_gain_abs_deg": conv, "legs": [{
                "lidar_mm": x["lidar"],
                "odom_error_mm": x["odom"] - x["lidar"],
                "fk_error_mm": (lambda z: np.array([z.real, z.imag]))(
                    gain * (x["fk_raw"][0] + 1j * x["fk_raw"][1])) - x["lidar"],
            } for x in legs]}
        out["sessions"][session] = result
    gain = out["sessions"]["axis-spring2"]["gain_abs"] * np.exp(1j * np.radians(out["sessions"]["axis-spring2"]["gain_deg"]))
    for folder in sorted(root.glob("2026-12-18_*/*/rc.jsonl")):
        name = folder.parent.name
        try:
            t, d, _ = disagreement(folder.parent, gain)
        except ValueError as error:
            out["runs"][name] = {"skipped": str(error)}
            continue
        out["runs"][name] = {
            "group": folder.parent.parent.name,
            "max_abs_fwd_left_mm": [float(np.max(abs(d.real))), float(np.max(abs(d.imag)))],
            "first_over_limit_fwd_left_s": [first_over(t, d.real, limit_mm), first_over(t, d.imag, limit_mm)],
        }
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--root", type=Path, default=Path(".local/firmware/tests"))
    parser.add_argument("--json", type=Path, required=True)
    args = parser.parse_args()
    result = evaluate(args.root)
    for session, s in result["sessions"].items():
        print(session, "gain", round(s["gain_abs"], 4), "angle", round(s["gain_deg"], 2))
        for name, r in s["held_out"].items():
            for k, leg in enumerate(r["legs"], 1):
                print(f"  {name} leg{k} odom {np.round(leg['odom_error_mm'], 1)} fk {np.round(leg['fk_error_mm'], 1)}")
    for name, r in result["runs"].items():
        print(name, r)

    def encode(x):
        if isinstance(x, np.ndarray):
            return x.tolist()
        if isinstance(x, (np.generic,)):
            return x.item()
        raise TypeError(type(x))

    args.json.parent.mkdir(parents=True, exist_ok=True)
    args.json.write_text(json.dumps(result, indent=2, default=encode, allow_nan=False) + "\n")


if __name__ == "__main__":
    main()
