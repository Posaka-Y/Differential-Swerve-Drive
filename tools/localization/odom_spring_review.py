"""Offline 2026-12-18 comparison. Run from the repository root:

python -m tools.localization.odom_spring_review --json /tmp/spring.json

Compares motion at the wheel contact points with the independent timber map.
Only the first two axis cycles per condition fit radii. No change to poses,
calibration, controllers, or hardware. Raw data stays in the test folders.
"""
import argparse
import json
from pathlib import Path

import numpy as np

from tools.localization import imu_wheel_check as check
from tools.localization import outer_frame_map as ofm
from tools.localization.core import rotate
from tools.localization.f405_field_drift import MM_PER_COUNT, read_trial, scan_closure
from tools.localization.f405_floor_check import windows
from tools.localization.odom_recal import MAP, camera_return, profile_start
from tools.localization.outer_cycle_score import stop_pose

RADIUS = 29.0
THRESHOLD = .16
PAIR_MM = 25.
GROUPS = {
    "axis-dev12": ["a1", "a2", "a3"],
    "axis-spring2": ["c1", "c2", "c3"],
    "straight-spring2": ["s2", "s3", "s4"],
    "fig8-dev12": [f"g{i}_t420" for i in range(1, 5)],
    "fig8-spring2": ["h1r_t420", "h2_t420", "h2r_t420"],
}


def wheel_travel(points):
    """SE(2) log increments from LiDAR [m, m, rad] to J4/J5/J6 signed mm."""
    if len(points) < 2 or not np.isfinite(points).all():
        raise ValueError("unobserved reference axis")
    d = np.diff(points, axis=0)
    mid = points[:-1, 2] + d[:, 2] * .5
    motion = rotate(d[:, :2], -mid) / np.sinc(d[:, 2, None] / (2 * np.pi))
    x, y = motion.sum(axis=0) * 1000
    turn = d[:, 2].sum()
    return np.array([y + 200 * turn, x + 80 * turn, x - 80 * turn])


def replay_basis(counts, yaw):
    """Map displacement per unit change in each wheel scale, fixed gyro yaw."""
    da = np.diff(yaw)
    mid = yaw[:-1] + da * .5
    unit = np.column_stack((np.cos(mid), np.sin(mid))) * np.sinc(da[:, None] / (2 * np.pi))
    j4, j5, j6 = (np.diff(counts, axis=0) * MM_PER_COUNT).T
    return np.array([-j4 @ rotate(unit, np.pi / 2), -.5 * j5 @ unit, .5 * j6 @ unit])


def checkpoint(trial, stamps, poses, window):
    stop = trial.rest(*window)
    ref, n = stop_pose(stamps, poses, window)
    c = trial.counts
    samples = c[(c[:, 0] >= window[0]) & (c[:, 0] <= window[1]), 2:]
    if len(samples) < 20:
        raise ValueError("missing stationary counts")
    return stop, ref, n, np.median(samples, axis=0)


def score_stops(path, group, trial, t, obs, gains):
    """Independent static XY/yaw. Incomplete profiles cannot enter this function."""
    w, rest = windows(trial.events)
    intervals = [w, *rest.values()]
    expected = 5 if group.startswith("axis") else 3 if group.startswith("straight") else 2
    if len(intervals) != expected:
        raise ValueError("unexpected rest sequence")
    # g1 included a polarity probe. Its first rest was still settling.
    if path.name == "g1_t420":
        intervals[0] = (w[1] - .9, w[1])
    dims = ofm.load_dimensions(MAP)
    q = obs.poses(dims)
    stops, ref, n, counts = zip(*(checkpoint(trial, t, q, w) for w in intervals))
    with (path / "cam.log").open() as f:
        lens = next(json.loads(line)["locked_lens_h_mm"] for line in f if '"camera_ready"' in line)
    result = dict(scans=n, start_map_mm_deg=ref[0] * [1000, 1000, 180 / np.pi],
                  recorded_lens_height_mm=lens, legs=[], returns=[])
    orientation = ref[0][2] - stops[0].pose[2]
    for j, (a, b) in enumerate(zip(intervals, intervals[1:])):
        i = j + 1
        if expected > 2:
            # No interpolation through missing longitudinal observations.
            use = (t > a[1]) & (t < b[0])
            if not use.any() or np.diff(np.r_[a[1], t[use], b[0]]).max() > .1:
                raise ValueError("LiDAR gap during axis leg")
            truth = wheel_travel(np.vstack((ref[j], q[use], ref[i])))
            measured = (counts[i] - counts[j]) * [-1, -1, 1] * MM_PER_COUNT
            main = [0] if expected == 5 and i <= 2 else [1, 2]
            if np.any(abs(measured[main]) < 600):
                raise ValueError("insufficient primary wheel travel")
            leg = dict(reference_mm=truth, nominal_mm=measured,
                       radius_mm=RADIUS * truth[main] / measured[main],
                       adjusted_error_mm=truth - measured * gains)
            if main == [0]:
                # Repeat the calculation with each wall to show sensitivity to wall choice.
                left, right = obs.distance[:, 2:].T
                sides = []
                for side in (dims[1] / 2 - left, right - dims[1] / 2):
                    if not np.isfinite(side[use]).all():
                        raise ValueError("side wall missing")
                    pts = np.vstack((ref[j], q[use], ref[i]))
                    pts[:, 1] = np.r_[np.median(side[(t >= a[0]) & (t <= a[1])]), side[use],
                                      np.median(side[(t >= b[0]) & (t <= b[1])])]
                    sides.append(RADIUS * wheel_travel(pts)[0] / measured[0])
                leg["wall_radius_mm"] = sides
            result["legs"].append(leg)
        if i % 2 and expected != 2:
            continue
        base, end = stops[0], stops[i]
        lidar = (ref[i] - ref[0]) * [1000, 1000, 180 / np.pi]
        odom = np.r_[rotate(end.pose[:2] - base.pose[:2], orientation),
                     np.degrees(end.pose[2] - base.pose[2])]
        c = trial.counts
        section = c[(c[:, 0] >= np.mean(intervals[0])) & (c[:, 0] <= np.mean(b))]
        yaw = np.interp(section[:, 1], trial.poses[:, 1], trial.poses[:, 4]) + orientation
        basis = replay_basis(section[:, 2:], yaw)
        change = (gains - 1.) @ basis
        # Independent check without the rectangle dimensions.
        icp = scan_closure(base, end)
        camera = camera_return(path, intervals[0], b)
        result["returns"].append(dict(
            lidar_mm_deg=lidar, odom_mm_deg=odom, lidar_minus_odom=lidar - odom,
            adjusted_error_mm=lidar[:2] - odom[:2] - change,
            camera_raw_mm_deg=[float(x) if np.isfinite(x) else None for x in camera],
            icp_map_mm=rotate(icp["xy_mm"], ref[0][2]) if "xy_mm" in icp else None,
        ))
    return result


def fit_first_two(axis):
    """Each wheel uses both directions of the first two cycles, equal weights."""
    if len(axis) != 2 or axis[0]["run"] == axis[1]["run"]:
        raise ValueError("expected two distinct calibration cycles")
    radii = []
    for row in axis:
        legs = row["stops"]["legs"]
        if len(legs) != 4:
            raise ValueError("expected two lateral and two longitudinal legs")
        radii.extend([np.r_[legs[i]["radius_mm"], legs[i + 2]["radius_mm"]] for i in range(2)])
    return np.mean(radii, axis=0) / RADIUS


def trajectory_mask(t, events, finish):
    steps = [e for e in events if e["event"] == "float_step"] + [finish]
    return np.any([(a["t"] <= t) & (t < b["t"]) for a, b in zip(steps, steps[1:])
                   if a["kind"] == "trajectory"], axis=0)


def compare_gyro(pose, c, active):
    """100 ms yaw change from wheels alone and gyro alone vs onboard fused yaw."""
    mid = c.time
    rate = c.yaw_rate
    angle = np.unwrap(np.deg2rad(pose.values[:, 2]))
    yaw = np.interp(mid, pose.capture, angle)
    # A yaw change is comparable only over complete sensor windows.
    ok = np.lib.stride_tricks.sliding_window_view(c.valid & active, 6).all(axis=1)
    idx = np.searchsorted(pose.capture, mid).clip(1, len(angle) - 1)
    epochs = np.r_[0, np.cumsum(pose.breaks(.020))]
    ok &= (epochs[idx[5:]] == epochs[idx[:-5] - 1]) & (mid[5:] <= pose.capture[-1])
    ok &= mid[:-5] >= pose.capture[0]
    out = {}
    for name, velocity in (("gyro", rate), ("wheel", rate + c.pair_error / .160)):
        increments = .5 * (velocity[:-1] + velocity[1:]) * np.diff(mid)
        motion = np.lib.stride_tricks.sliding_window_view(increments, 5).sum(axis=1)
        error = np.rad2deg(motion - (yaw[5:] - yaw[:-5]))[ok]
        out[name + "_p95_deg"] = float(np.percentile(abs(error), 95))
    return out


def first_signal(c, start, end, thresholds=(.10, .16, .20, .30)):
    ready, wheel, inertial = check.velocity_changes(c)
    take = (ready >= start) & (ready <= end)
    times = ready[take] - start
    diff = (wheel - inertial)[take]
    score = check.sustained(diff)
    # Same history, windows, masks and threshold, with only J4 rolling velocity.
    raw = c.velocity[:, 1] - .036 * c.yaw_rate
    change = .5 * (raw[6:] + raw[5:-1] - raw[1:-5] - raw[:-6])
    change[~np.isfinite(inertial[:, 1])] = np.nan
    count_score = check.sustained(change[take])
    triggered = {}
    for limit in thresholds:
        idx = np.flatnonzero(score[:, 1] > limit)
        triggered[f"{limit:.2f}"] = float(times[idx[0]]) if len(idx) else None
    return dict(max_two_mps=np.nanmax(score, axis=0), peak_mps=np.nanmax(abs(diff), axis=0),
                count_only_max_two_mps=float(np.nanmax(count_score)),
                y_first_s=triggered, excluded_windows=int(np.isnan(diff[:, 0]).sum()))


def freeze_replay(c, active):
    """Isolated J4 freezes for 10 intervals. No command or closed-loop simulation.

    Use disjoint test windows at regular intervals. Keep IMU and orthogonal
    velocity unchanged. Only the Y derivative is used by the lateral detector.
    """
    from dataclasses import replace

    groups = {"low": [0, 0], "mid": [0, 0], "high": [0, 0]}
    for i in range(8, len(c.time) - 10, 10):
        sl = slice(i - 8, i + 10)
        if not (c.valid[sl] & active[sl]).all():
            continue
        velocity = c.velocity[sl].copy()
        roll = velocity[:, 1] - .036 * c.yaw_rate[sl]
        speed = abs(np.mean(roll[6:8]))
        group = "high" if speed >= .30 else "mid" if speed >= .15 else "low"
        velocity[8:, 1] -= roll[8:]
        test = replace(c, time=c.time[sl], ready=c.ready[sl], velocity=velocity,
                       accel=c.accel[sl], valid=c.valid[sl], yaw_rate=c.yaw_rate[sl],
                       pair_error=c.pair_error[sl])
        ready, wheel, inertial = check.velocity_changes(test)
        score = check.sustained(wheel[:, 1] - inertial[:, 1])
        detected = np.any(score[ready >= c.ready[i]] > THRESHOLD)
        groups[group][0] += int(detected)
        groups[group][1] += 1
    return groups


def motion_summary(signals, events, finish, controls):
    pose, imu, counts = signals
    start = profile_start(events)
    end = finish["t"]
    if start is None or start >= end:
        raise ValueError("trajectory did not start")
    reference, origin = check.rest_reference(pose, imu, start)
    c = check.align(imu, counts, reference)
    moving = trajectory_mask(imu.receipt, events, finish)
    active = trajectory_mask(c.ready, events, finish)
    common = moving & (imu.capture - origin < 12.)
    pair_times, pair = check.pair_disagreement(c, counts)
    pair[(pair_times < start) | (pair_times > end)] = np.nan
    pair_score = check.sustained(pair)
    alerts = np.flatnonzero(pair_score > PAIR_MM)
    def rms(values):
        return np.sqrt(np.mean(values ** 2, axis=0))
    data = dict(
        elapsed_s=end - start, outcome=finish["reason"],
        pair_peak_two_mm=float(np.nanmax(pair_score)),
        pair_first_s=float(pair_times[alerts[0]] - start) if len(alerts) else None,
        sensor_gaps=[int((s.breaks(dt) & (s.receipt[1:] >= start) & (s.receipt[1:] <= end)).sum())
                     for s, dt in zip(signals, [.02, .03, .03])],
        rms_vertical_mps2=float(rms(imu.values[moving, 5] - reference[5])),
        rms_pitch_degps=float(rms(imu.values[moving, 0] - reference[0])),
        rms_vertical_first12_mps2=float(rms(imu.values[common, 5] - reference[5])) if end-start >= 12 else None,
        yaw100=compare_gyro(pose, c, active), **first_signal(c, start, end))
    if controls:
        data["freeze_detected_total"] = freeze_replay(c, active)
        ready, wheel, inertial = check.velocity_changes(c, lag=25)
        use = trajectory_mask(ready, events, finish)
        error = np.linalg.norm((wheel - inertial)[use], axis=1)
        data["dv500_median_p95_mps"] = np.nanpercentile(error, [50, 95])
    return data


def prediction_check(signals, events, finish, t, obs):
    """Test the short IMU extrapolation on rolling windows of completed runs."""
    pose, imu, counts = signals
    start = profile_start(events)
    ref, origin = check.rest_reference(pose, imu, start)
    c = check.align(imu, counts, ref)
    active = trajectory_mask(c.ready, events, finish)
    q = obs.poses(ofm.load_dimensions(MAP))
    initial = np.median(pose.values[(pose.receipt >= start - 1.4) & (pose.receipt <= start - .4)], axis=0)
    yaw0 = np.median(q[(t >= start - 1.4) & (t <= start - .4), 2])
    offset = yaw0 - np.deg2rad(initial[2])
    odom_y = rotate(pose.values[:, :2] - initial[:2], offset)[:, 1]
    times = t - start + origin
    errors = []
    for i in range(1, len(c.time) - 21, 20):
        if not active[i-1:i+21].all():
            continue
        # Same ~80 ms offset as the real anomaly, then about 300 ms.
        a, b = np.searchsorted(times, c.time[i] + np.array([.06, .36]))
        if (b >= len(times) or not np.isfinite(q[[a, b], 1]).all()
                or not .27 <= t[b] - t[a] <= .33 or times[b] > c.time[i] + .42):
            continue
        predicted = check.predict_y(c, imu, ref, pose, offset, i, times[a], times[b])
        wheel = np.diff(np.interp(times[[a, b]], pose.capture, odom_y))[0]
        errors.append(np.r_[predicted, wheel] - 1000 * (q[b, 1] - q[a, 1]))
    if not errors:
        raise ValueError("no independent Y reference")
    return dict(n=len(errors), median_p95_abs_mm=np.percentile(np.abs(errors), [50, 95], axis=0))


def failure_detail(signals, events, finish, t, obs):
    """Compare the last part of the interrupted figure-eight, in the map frame."""
    pose, imu, counts = signals
    start = profile_start(events)
    ref, origin = check.rest_reference(pose, imu, start)
    c = check.align(imu, counts, ref)
    ready, wheel, inertial = check.velocity_changes(c)
    p = obs.poses(ofm.load_dimensions(MAP))
    first = (t >= start - 1.4) & (t <= start - .4)
    yaw0 = np.median(p[first, 2])
    initial = np.median(pose.values[(pose.receipt >= start - 1.4) & (pose.receipt <= start - .4)], axis=0)
    xy = rotate(pose.values[:, :2] - initial[:2], yaw0 - np.deg2rad(initial[2]))
    # Select actual scans. No commanded trajectory is used as ground truth.
    scans = np.flatnonzero((t >= start + 12.05) & (t <= finish["t"]) & np.isfinite(p[:, 1]))
    if len(scans) < 8:
        raise ValueError("incomplete scan reference")
    a, b = scans[0], scans[-1]
    odom_y = np.interp(t[scans] - start + origin, pose.capture, xy[:, 1])
    walls = (obs.distance[b, 2:] - obs.distance[a, 2:]) * [-1000, 1000]
    sel = (counts.receipt >= start + 12.08) & (counts.receipt <= finish["t"])
    delta = counts.values[sel][-1] - counts.values[sel][0]
    trace = (ready >= start + 11.85) & (ready <= finish["t"])
    n = np.nanargmax(abs(wheel[trace, 1] - inertial[trace, 1]))
    first_alert = np.flatnonzero((ready >= start) & (check.sustained(wheel[:, 1] - inertial[:, 1]) > THRESHOLD))
    if not len(first_alert):
        raise ValueError("no alert for prediction anchor")
    # Use the PREVIOUS velocity window of the first alert, not the near-zero
    # encoder speed observed by the time of detection.
    anchor = first_alert[0] + 1
    offset = yaw0 - np.deg2rad(initial[2])
    prediction = check.predict_y(c, imu, ref, pose, offset, anchor, t[a] - start + origin, t[b] - start + origin)
    late = check.predict_y(c, imu, ref, pose, offset, anchor + 3, t[a] - start + origin, t[b] - start + origin)
    selected = (imu.capture >= origin + 12.05) & (imu.receipt <= finish["t"])
    imu_motion = (imu.values[selected] - ref)[:, [1, 0, 2, 5]]
    return dict(
        anchor_s=c.time[anchor] - origin, imu_constant_mm=prediction, later_anchor_mm=late,
        scan_window_s=t[[a, b]] - start, wall_delta_y_mm=walls,
        lidar_dy_mm=1000 * (p[b, 1] - p[a, 1]), odom_dy_mm=odom_y[-1] - odom_y[0],
        counts_window_s=counts.receipt[sel][[0, -1]] - start, delta_counts=delta,
        peak_dv_wheel_imu_mps=[wheel[trace, 1][n], inertial[trace, 1][n]],
        peak_at_s=ready[trace][n] - start,
        peak_abs_roll_pitch_yaw_degps_z_mps2=np.max(abs(imu_motion), axis=0),
        trace_time_wheel_imu=np.column_stack((ready[trace] - start, wheel[trace, 1], inertial[trace, 1])),
        trace_time_lidar_odom=np.column_stack((t[scans] - start, 1000 * (p[scans, 1] - p[a, 1]),
                                               odom_y - odom_y[0])),
    )


def evaluate(root):
    runs, gains = {}, {}
    # Historical faults are checked against the diagnostic only. Even s1
    # completed the plan with a faulty J5 and cannot be used as a control.
    excluded = {"axis-spring2": ["b1", "b2", "b3", "b4"], "straight-spring2": ["s1"]}
    for group, names in GROUPS.items():
        fit = group.split("-")[-1]
        samples = []
        for name in names + excluded.get(group, []):
            path = root / f"2026-12-18_{group}" / name
            signals = check.load_signals(path / "rc.jsonl")
            events = signals[-1]
            start = profile_start(events)
            finish, = [e for e in events if e["event"] == "manual_end"]
            done = finish["reason"] == "float profile completed"
            complete = [e for e in events if e["event"] == "float_profile_done"]
            ends = [e for e in events if e["event"] == "trajectory_step_end"]
            if done and (len(complete) != 1 or not ends or not all(e["done"] for e in ends)
                         or len(ends) != sum(e["event"] == "float_step" and e["kind"] == "trajectory" for e in events)
                         or sum(e["event"] == "manual_power_requested" for e in events) != 1):
                raise ValueError(f"unexpected completion sequence in {name}")
            control = done and name in names
            row = motion_summary(signals[:3], events, finish, control)
            row.update(run=name, group=group, control=control)
            runs[name] = row
            if not control and name != "h2r_t420":
                continue
            if control and any(row["sensor_gaps"]):
                raise ValueError(f"F405 continuity failure in {name}")
            ofm.level_scans(path)
            trial = read_trial(path / "rc.jsonl", expected_revision=6)
            scans = [(t, r) for t, r in trial.scans if start - 3 <= t <= finish["t"]]
            times = np.array([t for t, r in scans])
            obs = ofm.observe([r for t, r in scans], trial.angles, 0)
            if not control:
                row["failure"] = failure_detail(signals[:3], events, finish, times, obs)
                continue
            row["stops"] = score_stops(path, group, trial, times, obs, gains.get(fit, np.ones(3)))
            row["prediction"] = prediction_check(signals[:3], events, finish, times, obs)
            if group.startswith("axis") and name in names[:2]:
                samples.append(row)
                # Avoid reporting nominal data as held-out predictions on the fitting runs.
                for entry in row["stops"]["legs"] + row["stops"]["returns"]:
                    entry.pop("adjusted_error_mm")
                if len(samples) == 2:
                    gains[fit] = fit_first_two(samples)
    return dict(threshold_mps=THRESHOLD, pair_threshold_mm=PAIR_MM,
                fitted_radii_mm={k: v * RADIUS for k, v in gains.items()}, runs=runs)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(".local/firmware/tests"))
    parser.add_argument("--json", type=Path, required=True)
    args = parser.parse_args()
    result = evaluate(args.root)
    for name, r in result["runs"].items():
        print(name, "peak sustained (X,Y)", np.round(r["max_two_mps"], 3),
              "first lateral alert", r["y_first_s"][f"{THRESHOLD:.2f}"])
    def encode(x):
        if isinstance(x, np.ndarray):
            return x.tolist()
        if isinstance(x, np.generic):
            return x.item()
        raise TypeError(type(x))
    args.json.write_text(json.dumps(result, indent=2, default=encode, allow_nan=False) + "\n")


if __name__ == "__main__":
    main()
