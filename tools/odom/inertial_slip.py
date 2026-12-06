"""Offline lateral odometry correction using clock-aligned, interval-mean IMU measurements."""
import numpy as np
from scipy.spatial.transform import Rotation

from prepare_route_capture import rotate


def gravity_and_bias(stationary_accel, stationary_gyro):
    """Infer initial pitch/roll and gyro bias from a stationary body-frame reference."""
    accel = np.asarray(stationary_accel, dtype=float)
    gyro = np.asarray(stationary_gyro, dtype=float)
    if (accel.ndim != 2 or accel.shape[1] != 3 or not len(accel) or gyro.shape != accel.shape
            or not np.isfinite(accel).all() or not np.isfinite(gyro).all()):
        raise ValueError("Expected paired finite stationary acceleration and gyro samples")
    x, y, z = accel.mean(axis=0)
    if np.linalg.norm([x, y, z]) < 1e-6:
        raise ValueError("Stationary reference has no gravity direction")
    pitch = np.arctan2(-x, np.hypot(y, z))
    roll = np.arctan2(y, z)
    return Rotation.from_euler("ZYX", [0., pitch, roll]), gyro.mean(axis=0)


def level_interval_acceleration(stamps_ms, specific_force, gyro, initial_attitude, gyro_bias):
    """Remove tilt at interval midpoint. Output planar acceleration in heading-aligned axes."""
    t = np.asarray(stamps_ms, dtype=float)
    force = np.asarray(specific_force, dtype=float)
    rates = np.asarray(gyro, dtype=float)
    if (t.ndim != 1 or not len(t) or force.shape != (len(t), 3) or rates.shape != force.shape
            or not np.isfinite(t).all() or not np.isfinite(force).all() or not np.isfinite(rates).all()
            or not np.all(np.diff(t) > 0)):
        raise ValueError("Expected increasing timestamps and finite 3-axis interval means")
    bias = np.asarray(gyro_bias, dtype=float)
    if bias.shape != (3,) or not np.isfinite(bias).all():
        raise ValueError("Expected a finite 3-axis gyro bias in rad/s")
    attitude = initial_attitude
    out = np.empty((len(t), 2))
    for i, dt in enumerate(np.diff(t, prepend=t[0]) * .001):
        delta = (rates[i] - bias) * dt
        middle = attitude * Rotation.from_rotvec(.5 * delta)
        attitude = attitude * Rotation.from_rotvec(delta)
        forward = middle.apply([1., 0., 0.])
        yaw = np.arctan2(forward[1], forward[0])
        out[i] = rotate(middle.apply(force[i])[None, :2], -yaw)[0]
    return out


def lateral_correction(times_ms, pose, imu_ms, ready_ms, horizontal_accel):
    """Compare wheel and inertial interval velocities after removing slow integration drift.

    Both clocks must already be mapped to the same epoch. Each IMU vector is the
    mean over the interval ending at its timestamp. The first vector is an anchor.
    Returns body-frame velocity correction and cumulative world XY offset.
    """
    times = np.asarray(times_ms, dtype=float)
    stamps = np.asarray(imu_ms, dtype=float)
    ready = np.asarray(ready_ms, dtype=float)
    pose = np.asarray(pose, dtype=float)
    accel = np.asarray(horizontal_accel, dtype=float)
    if (times.ndim != 1 or stamps.ndim != 1 or not len(times) or not len(stamps)
            or pose.shape != (len(times), 3) or ready.shape != stamps.shape or accel.shape != (len(stamps), 2)
            or not all(np.isfinite(a).all() for a in (times, stamps, ready, pose, accel))
            or np.any(np.diff(times) <= 0) or np.any(np.diff(stamps) <= 0)
            or np.any(ready < stamps) or np.any(np.diff(ready) < 0)):
        raise ValueError("Expected finite aligned pose and FIFO IMU samples with valid receipt times")
    imu_dt = np.diff(stamps, prepend=stamps[0])
    mid_yaw = np.interp(stamps - .5 * imu_dt, times, np.unwrap(pose[:, 2]))
    velocity = np.cumsum(rotate(accel, mid_yaw) * imu_dt[:, None] * .001, axis=0)
    displacement = np.vstack((np.zeros(2), np.cumsum(
        .5 * (velocity[:-1] + velocity[1:]) * imu_dt[1:, None] * .001, axis=0)))
    # Never use an interpolation endpoint until its measurement has arrived.
    upper = np.searchsorted(stamps, times)
    lower = np.maximum(0, np.searchsorted(stamps, times, side="right") - 1)
    sampled = np.column_stack([np.interp(times, stamps, axis) for axis in displacement.T])
    # The 50 Hz interval-mean model aliases steering motion at 10 Hz.
    # Restart after a missing IMU interval before fitting drift again.
    max_imu_gap_ms = 30.
    imu_segment = np.cumsum(imu_dt > max_imu_gap_ms)
    last_received = np.searchsorted(ready, times, side="right") - 1
    rates = np.zeros((len(times), 2))
    begin = end = np.searchsorted(times, stamps[0])
    centers, history = [], []
    last_rate = 0.
    for i, now in enumerate(times):
        while end <= i and upper[end] < len(stamps) and ready[upper[end]] <= now:
            interval = times[end] - times[begin]
            if interval >= 40:
                if interval > 100 or imu_segment[lower[begin]] != imu_segment[upper[end]]:
                    history.clear()
                    centers.clear()
                    last_rate = 0.
                else:
                    mismatch = ((sampled[end] - sampled[begin]) - (pose[end, :2] - pose[begin, :2])) / (interval * .001)
                    mid = .5 * (times[begin] + times[end])
                    while centers and centers[0] < mid - 1400:
                        centers.pop(0)
                        history.pop(0)
                    centers.append(mid)
                    history.append(mismatch)
                    if len(centers) >= 6:
                        t = np.asarray(centers)
                        m = np.asarray(history)
                        slope = np.median((m[2:] - m[:-2]) / ((t[2:] - t[:-2])[:, None] * .001), axis=0)
                        baseline = np.median(m[:-1] + (mid-t[:-1])[:, None] * .001 * slope, axis=0)
                        error = rotate((mismatch-baseline)[None, :], -pose[end, 2])[0, 1]
                        last_rate = error if .016 < abs(error) < .16 else 0.
                begin = end
            end += 1
        fresh = last_received[i] >= 0 and now - ready[last_received[i]] <= max_imu_gap_ms
        if fresh and begin <= i and now - times[begin] <= 120:
            rates[i, 1] = last_rate
    dt = np.diff(times, prepend=times[0])
    rates[dt > 100] = 0.
    return rates, np.cumsum(rotate(rates, pose[:, 2]) * dt[:, None] * .001, axis=0)


def combine_drive(times_ms, pose, inertial_rates, drive_velocity, drive_valid):
    """Prefer guarded drive feedback once recent diagonal travel has a stable direction."""
    from compare_drive_feedback import lateral_correction as drive_correction
    times = np.asarray(times_ms)
    direct, _ = drive_correction(times, pose, drive_velocity, "guarded", drive_valid)
    rates = np.array(inertial_rates, copy=True)
    if rates.shape != direct.shape or not np.isfinite(rates).all():
        raise ValueError("Expected finite inertial correction rates aligned with drive samples")
    valid = np.flatnonzero(drive_valid)
    stamps = times[valid]
    for i, stamp in enumerate(times):
        start = np.searchsorted(stamps, stamp-650)
        stop = np.searchsorted(stamps, stamp, side="right")
        if start == stop or stamps[start] > stamp-400 or stamps[stop-1] < stamp-240:
            continue
        track = drive_velocity[valid[start:stop]]
        direction = np.unwrap(np.arctan2(track[:, 1], track[:, 0]))
        if np.min(np.abs(track)) > 1. and np.ptp(direction) < np.deg2rad(.5):
            rates[i] = direct[i]
    dt = np.diff(times, prepend=times[0]) * .001
    return rates, np.cumsum(rotate(rates, pose[:, 2]) * dt[:, None], axis=0)


def compare_capture(capture, replay, wire, distance_gain, delay_ms, drive_lag_ms=None, drive_gap_ms=None):
    """Score synchronized simulation records with the stationary second before motion as reference."""
    from prepare_route_capture import calibrated_odometry
    imu = capture['imu']
    if imu.get('axes') != 'forward_left_up' or not np.isfinite(delay_ms) or delay_ms < 0:
        raise ValueError("Expected forward/left/up IMU data and nonnegative receipt delay")
    stamps = np.asarray(imu['time_ms'])
    rest = (stamps > -1000) & (stamps <= 0)
    moving = stamps >= 0
    force = np.asarray(imu['specific_force_mps2'])
    gyro = np.asarray(imu['gyro_rad_s'])
    attitude, bias = gravity_and_bias(force[rest], gyro[rest])
    accel = level_interval_acceleration(stamps[moving], force[moving], gyro[moving], attitude, bias)
    truth = np.asarray(replay['truth'])
    raw = np.asarray(replay['f405'])
    dt = replay['dt']
    step = round(.01 / dt)
    if (not np.isclose(dt, capture['dt']) or step < 1 or not np.isclose(dt*step, .01)
            or not np.array_equal(truth, capture['truth']) or raw.shape != truth.shape
            or wire.shape != (len(truth), 2, 6)
            or not np.array_equal(np.rint(raw[:, :2]*10000), wire[:, 0, :2])):
        raise ValueError("Replay, wire and IMU capture must share a trajectory and a 10 ms evaluation grid")
    rows = [dict(value=dict(validity=63, yaw_degps=v*.001)) for v in wire[::step, 0, 5]]
    pose = calibrated_odometry(raw[::step], rows, 10., distance_gain)
    times = np.arange(len(pose))*10.
    rates, offset = lateral_correction(times, pose, stamps[moving], stamps[moving]+delay_ms, accel)
    if drive_lag_ms is not None:
        from compare_drive_feedback import sample_drive_feedback
        feedback, valid = sample_drive_feedback(times, np.asarray(capture['drive_feedback']),
                                                np.asarray(capture['layout']), dt, drive_lag_ms, drive_gap_ms)
        rates, offset = combine_drive(times, pose, rates, feedback, valid)
    error = pose[:, :2] - truth[::step, :2]
    return dict(stationary_samples=int(rest.sum()), imu_samples=int(moving.sum()),
                corrected_samples=int(np.count_nonzero(rates[:, 1])),
                passive_peak_mm=float(1000*np.linalg.norm(error, axis=1).max()),
                corrected_peak_mm=float(1000*np.linalg.norm(error+offset, axis=1).max()))


if __name__ == "__main__":
    import argparse
    import json
    from pathlib import Path

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path, help="Flat-floor speed capture made with --record-imu")
    parser.add_argument("replay", type=Path, help="Matching native-window F405 replay directory")
    parser.add_argument("--distance-gain", required=True, type=float)
    parser.add_argument("--imu-delay-ms", type=float, default=0.)
    parser.add_argument("--drive-lag-ms", type=float, help="Include guarded drive feedback at this simulated delay")
    parser.add_argument("--drive-gap-ms", type=float, nargs=3, metavar=("START","WIDTH","PERIOD"))
    args = parser.parse_args()
    if args.drive_gap_ms is not None and args.drive_lag_ms is None:
        parser.error("--drive-gap-ms requires --drive-lag-ms")
    result = compare_capture(json.loads(args.capture.read_text())['straight'],
                             json.loads((args.replay/'native-window-motion.json').read_text()),
                             np.load(args.replay/'native-window-wire.npy'), args.distance_gain, args.imu_delay_ms,
                             args.drive_lag_ms, args.drive_gap_ms)
    print(json.dumps(result, indent=2, allow_nan=False))
