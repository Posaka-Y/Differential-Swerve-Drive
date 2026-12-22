"""Pinned field references and scores for the Dec 13 chassis. No hardware access."""

import hashlib
import json
import math
import sys
from dataclasses import dataclass
from itertools import permutations, product
from pathlib import Path

import numpy as np
from curve_drive_replay import launch_response, load_run, sample
from drive import REPO
from figure_eight_steer import MODULES, WHEEL_SIGNS

sys.path.insert(0, str(REPO))
from tools.localization.f405_field_drift import MM_PER_COUNT, read_trial
from tools.localization.outer_cycle_score import coverage, stop_pose
from tools.localization.outer_frame_map import level_scans, load_dimensions, observe
from tools.localization.scan_map import relative, scan_frames

REVIEW = REPO / "output/sim-review/outer-frame-20261213"
DATA = REPO / ".local/sim-real-lab/20261213-field"
# Only complete outbound commands and their following rest. Never splice recoveries.
AXES = ("01-right", "03-back", "04-front", "02-left-arc-out", "02-right-arc-out")
TRAIN = ("01-right", "03-back", "02-left-arc-out", "02-right-arc-out", "s300b", "s450c")
CHECK = ("04-front", "s600")
EIGHTS = ("fig1", "fig2", "fig3", "cross17", "cross20")
FRONT = np.array([-60.0, 60.0, 0.0])
GATES = {
    "start_mm": 40.0,
    "end_mm": 30.0,
    "start_deg": 0.8,
    "end_deg": 1.0,
    "first_wheel_rpm": 30.0,
    "first_steer_deg": 4.0,
    "first_count_mm": 25.0,
    "speed_mps": 0.08,
    "wall_y_rms_mm": 45.0,
    "time_s": 0.35,
    "f405_end_mm": 20.0,
    "yaw_peak_deg": 2.0,
}
PACKAGE = DATA / "night-inputs"
LIBRARIES = {
    "drive.so": "82f5ba21fecc909a87e62d96aa05e47ef326cdfc3486071bcde01ccbe9af8586",
    "f405.so": "e745e107e3acb6c7cea2d92a1750fe0224f1e2d6406467a568633581b0cec912",
    "standard.so": "f2e6b02988c6b3d2d28a21e96dc8eeb7387657c6be94788a16ff72bac735611e",
    "substep.so": "c31c62dd23e17a61c5d857fcc9a1248fab653ba4904e8834b336006b5aec62a9",
}


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def paths(root=DATA):
    manifest = json.loads((root / "index.json").read_text())
    hashes = {p: h for h, p in (line.split("  ", 1) for line in (root / "SHA256SUMS").read_text().splitlines())}
    result = {}
    for name in TRAIN + CHECK + EIGHTS:
        (row,) = [r for r in manifest["recordings"] if Path(r["directory"]).name == name]
        folder = (root / row["directory"]).resolve()
        if not folder.is_relative_to(root.resolve()) or row["start_requests"] != 1:
            raise ValueError("Invalid recording " + name)
        for file in ("manual.jsonl", "lidar-raw.jsonl", "plan.json"):
            if digest(folder / file) != hashes[str(folder.relative_to(root.resolve()) / file)]:
                raise ValueError("Field file checksum mismatch " + name)
        result[name] = folder
    return result


def interpolate(x, times, values):
    return np.stack([np.interp(x, times, v) for v in values.T], axis=-1)


@dataclass
class Run:
    name: str
    spec: dict
    time: np.ndarray
    values: np.ndarray
    states: list
    motion_s: float
    end_s: float
    poses: np.ndarray
    counts: np.ndarray
    ref: dict
    wall: np.ndarray | None = None

    def command(self, t):
        """Use the same committed segment sampler as the single-run reference."""
        if min(t) < self.time[0]:
            raise ValueError("missing command pre-roll")
        return np.asarray([sample(self.time, self.values, x) for x in t], dtype=np.float32)

    def at(self, t):
        return interpolate(t, self.poses[:, 0], self.poses[:, 1:])

    def enc(self, t):
        return interpolate(t, self.counts[:, 0], self.counts[:, 1:])


def wall_delta(folder, zero, motion, poses):
    """Independent wall observation. Preserve gaps and never use an inferred X to construct Y."""
    from tempfile import TemporaryDirectory

    with TemporaryDirectory() as cache:
        scratch = Path(cache)
        (scratch / "lidar-raw.jsonl").symlink_to((folder / "lidar-raw.jsonl").resolve())
        with level_scans(scratch).open() as stream:
            header = json.loads(next(stream))
            angles = header["angle_min"] + np.arange(header["n_ranges"]) * header["angle_increment"]
            scans = scan_frames(stream, len(angles), zero - 2.6, zero + motion + 2.7)
    t = np.array([stamp - zero for stamp, _ in scans])
    lidar = observe([ranges for _, ranges in scans], angles).poses(load_dimensions(REVIEW / "map.json"))
    origin, _ = stop_pose(t, lidar, (-2.35, -0.45))
    good = np.isfinite(lidar[:, 1]) & (t >= 0) & (t <= motion)
    if good.sum() < 0.60 * np.count_nonzero((t >= 0) & (t <= motion)) or good.sum() < 180:
        raise ValueError("too few simultaneous sidewall observations")
    field = interpolate(t[good], poses[:, 0], poses[:, 1:3])
    y_axis = np.array([math.sin(origin[2]), math.cos(origin[2])])
    gap = (lidar[good, 1] - origin[1]) * 1000 - field @ y_axis
    return np.c_[t[good], gap, np.tile(y_axis, (len(gap), 1))]


def load_field(name, folder):
    time, values, states, end, _ = load_run(folder, through_first_rest=True)
    spec = json.loads((folder / "plan.json").read_text())
    log = folder / "manual.jsonl"
    trial = read_trial(log, odometry_only=True)
    steps = [r for r in trial.events if r["event"] == "float_step"]
    # The COMMIT lookup in load_run is relative. Reconstruct its absolute timestamp
    # from the first trajectory step, not the decimated trajectory_fb clock.
    with log.open() as f:
        zero = next(r["t"] for r in map(json.loads, f) if r.get("tx_id") == "0x21" and r["t"] >= steps[1]["t"])
    motion = steps[2]["t"] - zero
    if abs(end - motion - 2.95) > 0.001 or np.max(abs(values[0, :, 1] - FRONT)) > 0.5:
        raise ValueError("unexpected start or stop " + name)
    coverage(folder, zero - 0.25, zero + motion + 2.6)
    poses, counts = trial.poses, trial.counts
    start = trial.rest(zero - 2.3, zero - 0.45, require_lidar=False)
    mm = relative(start.pose, poses[:, 2:])
    mm[:, 2] = np.rad2deg(mm[:, 2])
    poses = np.c_[poses[:, 0] - zero, mm]
    raw = np.unwrap(counts[:, 2:], period=2**32, axis=0)
    c = counts[:, 0] - zero
    counts = np.c_[c, raw - np.median(raw[(c >= -2.3) & (c <= -0.45)], axis=0)]
    if any(a[0, 0] > -0.1 or a[-1, 0] < end - 0.1 for a in (poses, counts, *states)):
        raise ValueError("incomplete recorded state interval " + name)
    ref = {}
    wall = None
    if name in EIGHTS:
        wall = wall_delta(folder, zero, motion, poses)
        source = "crossing-score.json" if name.startswith("cross") else "figure-eight-score.json"
        data = json.loads((REVIEW / source).read_text())
        (ref,) = [r for r in data["runs"] if r["trial"] == name]
        if (
            ref["plan_sha256"] != digest(folder / "plan.json")
            or data["map_sha256"] != digest(REVIEW / "map.json")
            or abs(ref["duration_s"] - ref["commit_offset_ms"] / 1000 - motion) > 0.002
        ):
            raise ValueError("field summary disagrees with " + name)
    return Run(name, spec, time, values, states, motion, end, poses, counts, ref, wall)


def audit_axes(runs):
    """Independent 100 ms body increments vs measured wheel vectors, no PhysX tuning."""
    vectors = {}
    for name in AXES:
        r = runs[name]
        t = np.arange(0.1, r.motion_s - 0.05, 0.04)
        yaw = np.deg2rad(r.at(t)[:, 2])
        dx, dy, w = ((r.at(t + 0.05) - r.at(t - 0.05)) / 0.1).T
        v = np.column_stack((dx * np.cos(yaw) + dy * np.sin(yaw), dy * np.cos(yaw) - dx * np.sin(yaw))) / 1000
        wheels = np.stack([interpolate(t, a[:, 0], a[:, 1:3]) for a in r.states], axis=1)
        vectors[name] = (
            t,
            v,
            np.deg2rad(w),
            np.deg2rad(wheels[:, :, 0] - FRONT),
            wheels[:, :, 1] * math.tau * 0.0325 / 60,
        )
    ranked = []
    for positions, signs, direction in product(permutations(MODULES), product((1, -1), repeat=3), (1, -1)):
        phi = np.deg2rad(positions)
        tangent = np.column_stack((-np.sin(phi), np.cos(phi))) * 0.26997
        cases = {}
        for key, (t, v, w, theta, rpm) in vectors.items():
            q = (rpm * signs)[:, :, None] * np.stack((np.cos(theta), direction * np.sin(theta)), axis=2)
            difference = q - v[:, None, :] - w[:, None, None] * tangent
            rate = np.sum(q * tangent, axis=(1, 2)) / np.sum(tangent**2)
            cases[key] = {
                "rms_mps": float(np.sqrt(np.mean(np.sum(difference**2, axis=2)))),
                "wheel_turn_deg": float(np.degrees(np.trapezoid(rate, t))),
                "f405_turn_deg": float(np.degrees(np.trapezoid(w, t))),
            }
        ranked.append(
            {
                "rms_mps": float(np.mean([c["rms_mps"] for c in cases.values()])),
                "positions_deg": list(positions),
                "signs": list(signs),
                "steer_direction": direction,
                "cases": cases,
            }
        )
    ranked.sort(key=lambda a: a["rms_mps"])
    best = ranked[0]
    matched = (
        best["positions_deg"] == list(MODULES)
        and best["signs"] == list(WHEEL_SIGNS)
        and best["steer_direction"] == 1
        and ranked[1]["rms_mps"] > best["rms_mps"] * 1.1
        and all(
            best["cases"][k]["wheel_turn_deg"] * sgn > 60 and best["cases"][k]["f405_turn_deg"] * sgn > 60
            for k, sgn in zip(AXES[-2:], (1, -1))
        )
    )
    return {"matched": matched, "combinations": len(ranked), "best": best, "second": ranked[1]}


def rms(data, axis=0):
    return np.sqrt(np.mean(np.square(data), axis=axis))


def wrap(deg):
    return (deg + 180) % 360 - 180


def score(run, trace, *, invalid=False, closed=None):
    """Evaluate the same time windows for every candidate. Never extend a short run."""
    t = trace[:, 0]
    if not np.isfinite(trace).all() or t[0] != 0 or len(t) < 2 or not np.allclose(np.diff(t), 0.01, atol=1e-7):
        raise ValueError("invalid trace grid")
    stop = run.motion_s if closed is None else closed["motion_s"]
    valid = not invalid and stop >= 1.0 and t[-1] >= 1.0
    if closed is not None:
        valid = valid and closed["reason"] in ("settled", "timeout")
    if not valid:
        return {"trial": run.name, "valid": False, "stop": closed or {}, "drive_loss": 1e4, "odom_loss": 1e4}
    active = t <= min(stop, run.motion_s)
    moving = trace[active]
    wall_stop = stop + 0.65
    full = t[-1] >= stop + 2.55
    wheels = []
    initial_t = t[t <= 1]
    initial_cmd = run.command(initial_t)
    # Host receipt includes transport latency. Do not optimize clocks separately per wheel.
    for i, state in enumerate(run.states):
        mask = (state[:, 0] >= 0) & (state[:, 0] <= moving[-1, 0])
        ts, angle, speed = state[mask, :3].T
        if len(ts) < 35 or max(np.diff(ts)) > 0.06:
            raise ValueError("incomplete wheel observation")
        delta = np.column_stack(
            (wrap(np.interp(ts, t, trace[:, 10 + i]) - angle), np.interp(ts, t, trace[:, 13 + i]) - speed)
        )
        launch = {}
        for key, j, k, values in (("steer_deg", 0, 10 + i, angle), ("wheel_rpm", 3, 13 + i, speed)):
            target = initial_cmd[:, i, j]
            launch[key] = {
                "field": launch_response(initial_t, target, ts[ts <= 1], values[ts <= 1]),
                "sim": launch_response(initial_t, target, initial_t, trace[t <= 1, k]),
            }
        wheels.append(
            {
                "launch": launch,
                "first_rms_deg_rpm": rms(delta[ts <= 1]).tolist(),
                "rms_deg_rpm": rms(delta).tolist(),
                "field_peak_rpm": float(max(abs(speed))),
                "sim_peak_rpm": float(max(abs(moving[:, 13 + i]))),
            }
        )
    f = rms(np.array([w["first_rms_deg_rpm"] for w in wheels]))
    all_w = rms(np.array([w["rms_deg_rpm"] for w in wheels]))
    peak_error = rms(np.array([w["sim_peak_rpm"] - w["field_peak_rpm"] for w in wheels]))
    gt = run.at(moving[:, 0])
    enc = run.enc(moving[:, 0])
    count_delta = (moving[:, 7:10] - enc) * MM_PER_COUNT
    encoder_rms = rms(count_delta)
    f405_rms = rms(moving[:, 4:6] - gt[:, :2])
    turn = rms(wrap(moving[:, 3] - gt[:, 2]))
    # Compare contact kinematics with momentum integrated on the *same simulated body*.
    # This is a diagnostic, never a replacement for measured J4..6.
    angle = np.radians(moving[:, 3])
    dtheta = np.diff(angle)
    mid = angle[:-1] + dtheta / 2
    dx, dy = np.diff(moving[:, 1:3], axis=0).T
    forward = dx * np.cos(mid) + dy * np.sin(mid)
    left = dy * np.cos(mid) - dx * np.sin(mid)
    ideal = np.cumsum(np.c_[-left - 200 * dtheta, -forward - 80 * dtheta, forward - 80 * dtheta], axis=0)
    slip_rms = rms(moving[1:, 7:10] * MM_PER_COUNT - ideal)
    # A short 1st-stage probe cannot compete with a longer study.
    drive_loss = 0.35 * (f[0] / 3 + f[1] / 25) + 0.65 * (all_w[0] / 1.5 + all_w[1] / 15) + 0.2 * peak_error / 25
    odom_loss = np.mean(encoder_rms) / 25 + np.mean(f405_rms) / 40 + turn / 2 + 0.3 * drive_loss
    result = {
        "trial": run.name,
        "valid": True,
        "duration_s": float(t[-1]),
        "full": bool(full),
        "drive_loss": float(drive_loss),
        "odom_loss": float(odom_loss),
        "wheels": wheels,
        "first_rms_deg_rpm": f.tolist(),
        "wheel_rms_deg_rpm": all_w.tolist(),
        "encoder_rms_mm": encoder_rms.tolist(),
        "slip_rms_mm": slip_rms.tolist(),
        "f405_rms_mm": f405_rms.tolist(),
        "yaw_rms_deg": float(turn),
        "load_n": np.mean(moving[:, 16:19], axis=0).tolist(),
        "contact_fraction": np.mean(moving[:, 16:19] > 0.1, axis=0).tolist(),
        "truth_1s_mm_deg": trace[100, 1:4].tolist(),
        "field_1s_mm_deg": run.at(1.0).tolist(),
        "sim_1s_counts": trace[100, 7:10].tolist(),
        "field_1s_counts": run.enc(1.0).tolist(),
        "count_1s_error_mm": ((trace[100, 7:10] - run.enc(1.0)) * MM_PER_COUNT).tolist(),
        "gyro_minus_truth_deg": float(np.trapezoid(moving[:, 22], moving[:, 0]) - moving[-1, 3]),
        "yaw_peak_error_deg": float(max(abs(wrap(moving[:, 3] - gt[:, 2])))),
    }
    if closed is not None:
        result["stop"] = closed
    if not full:
        return result
    rest = trace[(t >= wall_stop) & (t < stop + 2.55)]
    final = np.median(rest, axis=0)
    result.update(
        truth_end_mm_deg=final[1:4].tolist(),
        f405_end_mm_deg=final[4:7].tolist(),
        sim_end_counts=final[7:10].tolist(),
        field_end_counts=run.enc(run.motion_s + 2.1).tolist(),
        rest_span_mm=np.ptp(rest[:, 1:3], axis=0).tolist(),
    )
    if not run.ref:
        # These are F405-to-F405 comparisons, not unobserved floor truth at the rear.
        observed = run.at(run.motion_s + 2.1)
        result["field_f405_end_mm_deg"] = observed.tolist()
        result["estimated_endpoint_error_mm"] = float(np.linalg.norm(observed[:2] - final[4:6]))
        result["estimated_endpoint_error_deg"] = float(abs(wrap(observed[2] - final[6])))
        return result
    ref = run.ref
    expected = np.array(ref["closure"]["map_mm_deg"])
    first = np.array(ref["first_second_lidar_mm_deg"])[1]
    estimate_end = np.array(ref["closure"]["f405_mm_deg"])
    metrics = {
        "start_mm": float(np.linalg.norm(trace[100, 1:3] - first[:2])),
        "end_mm": float(np.linalg.norm(final[1:3] - expected[:2])),
        "start_deg": float(abs(wrap(trace[100, 3] - first[2]))),
        "end_deg": float(abs(wrap(final[3] - expected[2]))),
        "first_count_mm": float(max(abs(np.array(result["count_1s_error_mm"])))),
        "first_wheel_rpm": max(w["first_rms_deg_rpm"][1] for w in wheels),
        "first_steer_deg": max(w["first_rms_deg_rpm"][0] for w in wheels),
        "f405_end_mm": float(np.linalg.norm(final[4:6] - estimate_end[:2])),
        "time_s": abs(stop - run.motion_s),
        "yaw_peak_deg": result["yaw_peak_error_deg"],
    }
    result["field_end_mm_deg"] = expected.tolist()
    result["field_yaw_1s_deg"] = float(first[2])
    result["field_terminal"] = ref["terminal"]
    result["matched_terminal"] = closed is None or closed["reason"] == ref["terminal"]
    # No LiDAR speed claim. In the extended crossing use the same F405 100 ms window.
    if "crossings" in ref:
        speed = np.linalg.norm(trace[10:, 4:6] - trace[:-10, 4:6], axis=1) / 100
        peaks = []
        for segment in ref["crossings"]:
            valid = (t[5:-5] >= segment["start_s"] + 0.05) & (t[5:-5] <= segment["end_s"] - 0.05)
            if not valid.any():
                raise ValueError("missing crossing samples")
            peaks.append(float(max(speed[valid])))
        result["crossing_mps"] = peaks
        metrics["speed_mps"] = max(
            abs(v - c["window_100ms"]["peak_mps"]) for v, c in zip(peaks, ref["crossings"])
        )
    if run.wall is not None:
        # Compare the lateral estimation error, not the two trajectories' absolute Y.
        wall = run.wall[run.wall[:, 0] < min(stop, t[-1]) - 0.026]
        if len(wall) > 100:
            times = wall[:, 0]
            errors = trace[:, 1:3] - trace[:, 4:6]
            deltas = [
                interpolate(times + offset, t, errors) @ wall[0, 2:] - wall[:, 1]
                for offset in (-0.025, 0.0, 0.025)
            ]
            result["wall_y_rms_at_offsets_mm"] = [float(rms(d)) for d in deltas]
            result["wall_samples"] = len(times)
            metrics["wall_y_rms_mm"] = result["wall_y_rms_at_offsets_mm"][1]
    result["errors"] = metrics
    result["misses"] = [k for k, v in metrics.items() if v > GATES[k]]
    if not result["matched_terminal"]:
        result["misses"].append("terminal")
    return result


def reproduction_gate(rows, axes_ok):
    """Require a complete independent replay AND current closed-loop check on every eight."""
    issues = []
    if not axes_ok:
        issues.append("module mapping or turn polarity unresolved")
    for mode in ("replay", "feedback"):
        group = rows.get(mode, [])
        if sorted(r["trial"] for r in group) != sorted(EIGHTS):
            issues.append(mode + ": incomplete field set")
            continue
        for r in group:
            misses = []
            if not r["valid"] or not r.get("full"):
                misses.append("short/incomplete")
            else:
                for metric, limit in GATES.items():
                    if metric == "speed_mps" and not r["trial"].startswith("cross"):
                        continue
                    value = r.get("errors", {}).get(metric)
                    if value is None or not math.isfinite(value) or not 0 <= value <= limit:
                        misses.append(metric)
                if mode == "feedback":
                    stop = r.get("stop", {})
                    if (
                        stop.get("arm") != "current"
                        or stop.get("reason") not in ("settled", "timeout")
                        or stop["reason"] != r["field_terminal"]
                        or stop.get("rest_fault")
                    ):
                        misses.append("terminal")
            if misses:
                issues.append(f"{mode}/{r['trial']}: " + ", ".join(misses))
    return {"passed": not issues, "issues": issues}


def paired_tracking(run, trace, stop):
    """Report candidate performance separately from matching the old field trajectory."""
    from curve_validation import cross_track
    from path_planner import plan_from_dict

    if not stop["phase"] or stop["reason"] != "settled" or stop.get("rest_fault"):
        return None
    trajectory = plan_from_dict(run.spec["trajectory"])
    times, phase = np.array(stop["phase"]).T
    rows = trace[(trace[:, 0] <= times[-1]) & (trace[:, 0] >= times[0])]
    cross = []
    error = []
    for row, u in zip(rows, np.interp(rows[:, 0], times, phase), strict=True):
        ref = trajectory.sample(float(u))
        x, y = row[1:3] * 0.001
        cross.append(cross_track(trajectory.path, ref.s_m, x, y))
        error.append(1000 * math.hypot(ref.x_m - x, ref.y_m - y))
    return {
        "truth_cross_rms_mm": float(rms(np.array(cross))),
        "truth_position_peak_mm": float(max(error)),
        "rpm_peak": float(abs(rows[:, 13:16]).max()),
    }


def wheel_alignment_hypothesis(runs):
    """Estimated effective rolling-vector direction, not a firmware zero correction.

    Fit displacement at each pivot to signed wheel travel in complex XY. Equal weight
    for each field run, regardless of length. Slip and gyro error are indistinguishable
    from mounting error here. No evaluation data participates in this calculation.
    """
    table = {}
    arm = 1j * np.exp(1j * np.deg2rad(MODULES)) * 269.97
    for name in TRAIN:
        r = runs[name]
        t = np.arange(0.05, r.motion_s - 0.05, 0.02)
        step = r.at(t + 0.05) - r.at(t - 0.05)
        heading = np.deg2rad(r.at(t)[:, 2])
        travel = ((step[:, 0] + 1j * step[:, 1]) * np.exp(-1j * heading))[:, None]
        displacement = travel + np.deg2rad(step[:, 2, None]) * arm
        angles = []
        for shift in (-0.02, 0.0, 0.02):
            state = np.stack([interpolate(t + shift, s[:, 0], s[:, 1:3]) for s in r.states], axis=1)
            wheel = (
                state[:, :, 1]
                * WHEEL_SIGNS
                * math.pi
                * 0.1
                / 30
                * np.exp(1j * np.deg2rad(state[:, :, 0] - FRONT))
            )
            use = (abs(wheel) > 0.7 * np.max(abs(wheel), axis=0)) & (abs(displacement) > 3)
            if np.min(use.sum(axis=0)) < 10:
                raise ValueError("insufficient rolling observations " + name)
            vector = np.sum(np.where(use, np.conjugate(wheel) * displacement, 0.0), axis=0)
            fit = vector / np.sum(np.where(use, abs(wheel) ** 2, 0.0), axis=0)
            angles.append(np.angle(fit, deg=True).tolist())
        table[name] = angles
    center = np.median([row[1] for row in table.values()], axis=0)
    return {
        "offsets_ms": [-20, 0, 20],
        "angle_deg": table,
        "candidate": {f"toe{i + 1}": round(float(a), 1) for i, a in enumerate(center)},
    }
