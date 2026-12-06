"""Evaluate a trailing-window lateral correction on synchronized flat-floor sim logs."""
import argparse
import json
from pathlib import Path

import numpy as np

from prepare_route_capture import calibrated_odometry, rotate


def body_speed(feedback, layout):
    """Solve rigid-body twist in forward/left axes from measured steering and wheel RPM."""
    steer = np.deg2rad(feedback[:, :, 0] + 90)
    speed = feedback[:, :, 1] * (2 * np.pi / 60) * layout[:, 2]
    vectors = speed[:, :, None] * np.stack((np.cos(steer), np.sin(steer)), axis=-1)
    # USD chassis axes rotated into the initial odometry frame give pivots (-y, x).
    matrix = np.zeros((3, 2, 3))
    matrix[:, 0, 0] = matrix[:, 1, 1] = 1
    matrix[:, 0, 2] = -layout[:, 0]
    matrix[:, 1, 2] = -layout[:, 1]
    return vectors.reshape(-1, 6) @ np.linalg.pinv(matrix.reshape(6, 3)).T


def _guard_lateral_rate(times, dt, pose, velocity, drive_valid, warm, rates):
    """Use a recent diagonal direction only while the passive wheels indicate stable travel."""
    body = np.zeros_like(velocity)
    heading = .5 * (pose[:-1, 2] + pose[1:, 2])
    body[1:] = rotate(np.diff(pose[:, :2], axis=0), -heading) / dt[1:, None]
    direction = np.arctan2(body[:, 1], body[:, 0])
    moving = np.min(np.abs(body), axis=1) > .65
    starts = np.searchsorted(times, times - 100)
    min_direction_cos = np.cos(np.deg2rad(1.6))
    last_motion_change = times[0]
    last_drive = None
    for i, stamp in enumerate(times):
        if dt[i] > .030:
            last_drive = None
        if drive_valid[i]:
            last_drive = i
        angle_delta = direction[starts[i]:i+1] - direction[i]
        if dt[i] > .1 or not moving[i] or np.any(np.cos(angle_delta) < min_direction_cos):
            last_motion_change = stamp
        limit = .035 * abs(body[i, 1])
        if not warm[i] and last_drive is not None and stamp - times[last_drive] <= 240:
            vx, vy = velocity[last_drive]
            if abs(vx) >= 1 and abs(vy) >= 1 and abs(vy/vx) < 2:
                error = body[i, 0] * vy/vx - body[i, 1]
                rates[i] = error if .02 < abs(error) <= limit else 0.
        if dt[i] > .030 or stamp - last_motion_change < 450 or abs(rates[i]) > limit:
            rates[i] = 0.


def lateral_correction(times_ms, pose, velocity, method="direct", drive_valid=None):
    """Return body-frame lateral velocity and accumulated world XY correction at receipt frames."""
    times = np.asarray(times_ms)
    if times.ndim != 1 or not len(times) or np.any(np.diff(times) <= 0):
        raise ValueError("Expected strictly increasing capture times")
    dt = np.diff(times, prepend=times[0]) * .001
    if pose.shape != (len(times), 3) or velocity.shape != (len(times), 2):
        raise ValueError("Expected aligned poses and planar velocities")
    if drive_valid is None:
        drive_valid = np.ones(len(times), dtype=bool)
    drive_valid = np.asarray(drive_valid)
    if drive_valid.dtype != bool or drive_valid.shape != times.shape:
        raise ValueError("Expected a drive validity flag for each capture time")
    if not all(np.isfinite(x).all() for x in (times, pose, velocity[drive_valid])):
        raise ValueError("Nonfinite drive or pose sample")
    velocity = np.where(drive_valid[:, None], velocity, 0.)
    world = rotate(velocity, pose[:, 2])
    drive = np.vstack((np.zeros(2), np.cumsum(.5 * dt[1:, None] * (world[:-1] + world[1:]), axis=0)))
    difference = drive - pose[:, :2]
    # Interpolate at the beginning of each trailing window. Restart after a missing frame burst.
    past = times - 100
    restart = (dt > .030) | ~drive_valid | np.r_[False, ~drive_valid[:-1]]
    last_gap = np.maximum.accumulate(np.where(restart, times, times[0]))
    warm = drive_valid & (past >= last_gap)

    def previous(values):
        return np.column_stack([np.interp(past, times, axis) for axis in values.T])

    if method not in ("direct", "direction", "hybrid", "guarded"):
        raise ValueError(f"Unknown correction method {method}")
    residual = rotate(difference - previous(difference), -pose[:, 2])[:, 1] / .1
    acceleration = np.linalg.norm(velocity - previous(velocity), axis=1) / .1
    direct_valid = warm & (acceleration < .5) & (np.abs(velocity[:, 1]) > 1.)
    if method == "direct":
        valid = direct_valid
    else:
        # During diagonal travel, scale drive displacement by the independent
        # passive forward measurement to cancel common longitudinal wheel slip.
        driven = rotate(drive - previous(drive), -pose[:, 2])
        passive = rotate(pose[:, :2] - previous(pose[:, :2]), -pose[:, 2])
        direction_valid = warm & (np.abs(driven[:, 0]) > .10) & (np.abs(driven[:, 1]) > .10)
        ratio = np.divide(driven[:, 1], driven[:, 0], out=np.zeros(len(times)), where=direction_valid)
        direction_valid &= np.abs(ratio) < 2.
        direction_residual = (ratio * passive[:, 0] - passive[:, 1]) / .1
        if method == "direction":
            residual, valid = direction_residual, direction_valid
        else:
            accelerating = acceleration >= .5
            residual = np.where(accelerating, direction_residual, residual)
            valid = np.where(accelerating, direction_valid, direct_valid)
    enabled = valid & (np.abs(residual) > .02)
    correction = np.zeros_like(velocity)
    correction[:, 1] = np.where(enabled, residual, 0.)
    if method == "guarded":
        _guard_lateral_rate(times, dt, pose, velocity, drive_valid, warm, correction[:, 1])
    return correction, np.cumsum(rotate(correction, pose[:, 2]) * dt[:, None], axis=0)


def sample_drive_feedback(times, feedback, layout, dt, drive_lag_ms, drive_gap_ms):
    if not np.isfinite(drive_lag_ms) or drive_lag_ms < 0:
        raise ValueError("Drive lag must be finite and nonnegative")
    # Select the latest physical sample available under the simulated delay.
    indices = np.searchsorted(np.arange(len(feedback)) * (dt * 1000), times-drive_lag_ms, side='right') - 1
    valid = indices >= 0
    velocity = body_speed(feedback[np.maximum(0, indices)], layout)[:, :2]
    if drive_gap_ms is not None:
        start, width, period = drive_gap_ms
        if not np.isfinite(drive_gap_ms).all() or not (0 <= start < period and 0 < width <= period):
            raise ValueError("Expected a gap start in [0, period) and width in (0, period]")
        valid &= (times - start) % period >= width
    return velocity, valid


def compare(capture, replay, wire, distance_gain, method="direct", drive_lag_ms=0., drive_gap_ms=None):
    dt = capture["dt"]
    step = round(.01 / dt)
    if step < 1 or not np.isclose(step * dt, .01) or not np.isclose(replay["dt"], dt):
        raise ValueError("Expected synchronized simulation samples on a 10 ms grid")
    truth = np.asarray(capture["truth"])
    feedback = np.asarray(capture["drive_feedback"])
    pose = np.asarray(replay["f405"])
    if (not np.array_equal(truth, replay["truth"]) or feedback.shape != (len(truth), 3, 2)
            or pose.shape != truth.shape or wire.shape != (len(truth), 2, 6)):
        raise ValueError("Capture, replay and wire samples must cover the same trajectory")
    if not np.array_equal(np.rint(pose[:, :2] * 10000), wire[:, 0, :2]):
        raise ValueError("Wire and replay positions disagree")

    yaw_rates = [dict(value=dict(validity=63, yaw_degps=v * .001)) for v in wire[::step, 0, 5]]
    pose = calibrated_odometry(pose[::step], yaw_rates, 10., distance_gain)
    times = np.arange(len(pose)) * 10
    velocity, valid = sample_drive_feedback(times, feedback, np.asarray(capture["layout"]), dt, drive_lag_ms, drive_gap_ms)
    correction, offset = lateral_correction(times, pose, velocity, method, valid)
    fused = pose[:, :2] + offset
    reference = truth[::step, :2]

    def peak(path):
        return float(1000 * np.max(np.linalg.norm(path - reference, axis=1)))

    return dict(samples=len(pose), corrected_samples=int(np.count_nonzero(correction[:, 1])),
                passive_peak_mm=peak(pose[:, :2]), candidate_peak_mm=peak(fused))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path)
    parser.add_argument("replay", type=Path, help="Directory with matching native-window motion and wire")
    parser.add_argument("--distance-gain", required=True, type=float)
    parser.add_argument("--method", choices=("direct", "direction", "hybrid", "guarded"), default="direct")
    parser.add_argument("--drive-lag-ms", type=float, default=0.)
    parser.add_argument("--drive-gap-ms", nargs=3, type=float, metavar=("START", "WIDTH", "PERIOD"),
                        help="Mask drive feedback over a recurring interval on the replay clock")
    args = parser.parse_args()
    result = compare(json.loads(args.capture.read_text())["straight"],
                     json.loads((args.replay / "native-window-motion.json").read_text()),
                     np.load(args.replay / "native-window-wire.npy"), args.distance_gain, args.method,
                     args.drive_lag_ms, args.drive_gap_ms)
    print(json.dumps(result, indent=2, allow_nan=False))
