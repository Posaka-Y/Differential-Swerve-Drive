"""Offline config 6 consistency check for the three measuring wheels and IMU.

Only the F405 streams enter the detector. Thresholds are candidates for
recording diagnostics, never instructions to drive, brake, or resume motion.
All times are seconds. Captures and host receipts are different clocks.
"""
from dataclasses import dataclass
import json

import numpy as np

from tools.localization.f405_field_drift import MM_PER_COUNT


@dataclass
class Stream:
    capture: np.ndarray
    receipt: np.ndarray
    seq: np.ndarray
    values: np.ndarray

    def breaks(self, max_dt):
        # Device stamps have microsecond resolution, represented here as float seconds.
        return ((np.diff(self.seq) % 2**32 != 1) | (np.diff(self.capture) > max_dt + 1e-9)
                | (np.diff(self.receipt) > .100 + 1e-9))


def load_signals(path, *, revision=6):
    """Reject invalid or mixed sensor data. Keep gaps visible in the replay."""
    data = {key: [] for key in ("0x304", "0x314", "0x344")}
    events, generation = [], set()
    with path.open() as stream:
        for line in stream:
            if '"odom_rec"' not in line and '"event"' not in line:
                continue
            row = json.loads(line)
            if "event" in row:
                events.append(row)
            r = row.get("odom_rec") or {}
            key = r.get("id")
            if key not in data:
                continue
            generation.add((r["boot"], r["frame_epoch"], r["config_revision"]))
            v = r["value"]
            if key == "0x304":
                if v["validity"] & 63 != 63 or v["flags"] & 7 != 7:
                    raise ValueError("expected valid wheel, gyro and bias fusion")
                x = (v["x_mm"], v["y_mm"], v["yaw_deg"])
            elif key == "0x314":
                if v["validity"] & 63 != 63 or v["frame"] != 1:
                    raise ValueError("invalid IMU axes")
                x = (*v["gyro_degps"], *v["accel_mps2"])
            else:
                x = v["counts"]
                if len(x) != 3 or any(type(n) is not int for n in x):
                    raise ValueError("expected signed J4/J5/J6 counts")
            data[key].append((r["capture_us"], r["received_monotonic_s"], r["sequence"], x))
    if revision not in (5, 6) or len(generation) != 1 or next(iter(generation))[2] != revision:
        raise ValueError(f"expected one config {revision} generation")
    signals = []
    for key, rows in data.items():
        if len(rows) < 2:
            raise ValueError(f"missing stream {key}")
        stamp, receipt, seq, values = map(np.asarray, zip(*rows))
        if (not all(np.isfinite(x).all() for x in (stamp, receipt, seq, values))
                or np.any(np.diff(stamp) <= 0) or np.any(np.diff(receipt) < 0)):
            raise ValueError(f"invalid data or clock {key}")
        signals.append(Stream(stamp * 1e-6, receipt, seq, values))
    return (*signals, events)


def rest_reference(pose, imu, start):
    """One second after initial steering has settled, before the first leg."""
    def selected(s):
        return (s.receipt >= start - 1.4) & (s.receipt <= start - .4)

    p, m = selected(pose), selected(imu)
    if (p.sum() < 90 or m.sum() < 45
            or np.any(np.ptp(pose.values[p], axis=0) > [2., 2., .15])
            or np.any(imu.breaks(.030)[m[:-1] & m[1:]])
            or np.any(pose.breaks(.020)[p[:-1] & p[1:]])):
        raise ValueError("missing stationary reference")
    # Only for matching host events/scans. Sensor-to-sensor timing uses capture_us.
    origin = start + np.median(pose.capture[p] - pose.receipt[p])
    return imu.values[m].mean(axis=0), origin


@dataclass
class Comparison:
    time: np.ndarray
    ready: np.ndarray
    velocity: np.ndarray
    accel: np.ndarray
    yaw_rate: np.ndarray
    pair_error: np.ndarray
    valid: np.ndarray


def align(imu, counts, reference):
    """Compare velocities at the IMU, 236 mm forward. Body X forward, Y left.

    Config 6 timestamps the IMU at the centre of its averaging interval.
    For config 5 interpolate point samples at their reported capture times.
    Use the midpoint of each encoder interval and wait for BOTH bracketing
    IMU samples. A missing interval invalidates any window spanning it.
    """
    t = .5 * (counts.capture[1:] + counts.capture[:-1])
    k = np.searchsorted(imu.capture, t).clip(1, len(imu.capture) - 1)
    dt = np.diff(counts.capture)
    valid = ((t >= imu.capture[0]) & (t <= imu.capture[-1])
             & ~counts.breaks(.030) & ~imu.breaks(.030)[k - 1])
    # A sparsely sampled wheel interval can skip an IMU gap or dropped sequence.
    segment = np.r_[0, np.cumsum(imu.breaks(.030))]
    valid[1:] &= segment[k[1:]] == segment[k[:-1]]
    ready = np.maximum(counts.receipt[1:], imu.receipt[k])
    m = np.column_stack([np.interp(t, imu.capture, col) for col in imu.values.T]) - reference
    # Static offset includes gravity at the initial attitude. The short-window
    # diagnostic deliberately does not attempt long-term tilt/position estimation.
    yaw_rate = -np.deg2rad(m[:, 2])
    j4, j5, j6 = (np.diff(counts.values, axis=0) * (MM_PER_COUNT * .001) / dt[:, None]).T
    vx = (j6 - j5) * .5
    vy = -j4 + (.236 - .200) * yaw_rate
    # Derivative in rotating body coordinates = acceleration - omega cross v.
    derivative = np.column_stack((m[:, 4] + yaw_rate * vy, m[:, 3] - yaw_rate * vx))
    pair_error = (-j5 - j6) - .160 * yaw_rate
    return Comparison(t, ready, np.column_stack((vx, vy)), derivative, yaw_rate, pair_error, valid)


def velocity_changes(c, lag=5):
    """Compare two 2-sample mean velocities, nominally 100 ms apart.

    Integrate only within the comparison window. Invalid windows are NaN,
    so a missing sample also breaks the two-sample persistence test.
    """
    if lag < 1 or len(c.time) < lag + 2:
        raise ValueError("insufficient history")
    increments = .5 * (c.accel[1:] + c.accel[:-1]) * np.diff(c.time)[:, None]
    dv = np.lib.stride_tricks.sliding_window_view(increments, lag, axis=0).sum(axis=-1)
    inertial = .5 * (dv[:-1] + dv[1:])
    wheel = c.velocity[lag:] - c.velocity[:-lag]
    wheel = .5 * (wheel[:-1] + wheel[1:])
    ok = np.lib.stride_tricks.sliding_window_view(c.valid, lag + 2).all(axis=1)
    wheel[~ok] = inertial[~ok] = np.nan
    return c.ready[lag + 1:], wheel, inertial


def sustained(error):
    """The smaller magnitude of two consecutive, same-sign differences."""
    x = np.asarray(error)
    score = np.zeros_like(x)
    score[1:] = np.where(x[1:] * x[:-1] > 0, np.minimum(abs(x[1:]), abs(x[:-1])), 0.)
    score[~np.isfinite(x)] = np.nan
    return score


def pair_disagreement(c, counts, length=10):
    """Signed J5 minus J6 travel not explained by gyro yaw, in mm."""
    residual = c.pair_error * np.diff(counts.capture) * 1000
    residual[~c.valid] = np.nan
    return c.ready[length - 1:], np.lib.stride_tricks.sliding_window_view(residual, length).sum(axis=1)


def predict_y(c, imu, reference, pose, offset, anchor, begin, end):
    """Offline Y displacement [mm] from an earlier velocity and subsequent IMU only.

    anchor is the last index of a two-interval velocity estimate. All remaining
    times are on the capture clock. No encoder velocity after anchor is used.
    Also return the prediction for constant chassis velocity in the map frame.
    """
    if anchor < 1 or not c.valid[anchor - 1:anchor + 1].all():
        raise ValueError("invalid velocity anchor")
    idx = slice(anchor - 1, anchor + 1)
    t0 = np.mean(c.time[idx])
    if not t0 <= begin < end:
        raise ValueError("prediction must follow anchor")
    for stream, limit in [(imu, .030), (pose, .020)]:
        first = np.searchsorted(stream.capture, c.time[anchor - 1], side="right") - 1
        last = np.searchsorted(stream.capture, end)
        if first < 0 or last >= len(stream.capture) or stream.breaks(limit)[first:last].any():
            raise ValueError("prediction crosses gap or missing endpoint")
    yaw = np.unwrap(np.deg2rad(pose.values[:, 2])) + offset
    angle = np.interp(c.time[idx], pose.capture, yaw)
    vx, vy = c.velocity[idx].T
    speed = np.sin(angle) * vx + np.cos(angle) * vy
    constant = np.mean(speed - .236 * np.cos(angle) * c.yaw_rate[idx]) * (end - begin)
    inside = imu.capture[(imu.capture > t0) & (imu.capture < end)]
    t = np.unique(np.r_[t0, inside, begin, end])
    angle = np.interp(t, pose.capture, yaw)
    ax = np.interp(t, imu.capture, imu.values[:, 4]) - reference[4]
    ay = np.interp(t, imu.capture, imu.values[:, 3]) - reference[3]
    lateral = np.sin(angle) * ax + np.cos(angle) * ay
    v = speed.mean() + np.r_[0., np.cumsum(.5 * (lateral[1:] + lateral[:-1]) * np.diff(t))]
    # The accelerometer follows an arc relative to the chassis centre.
    y = np.r_[0., np.cumsum(.5 * (v[1:] + v[:-1]) * np.diff(t))] - .236 * np.sin(angle)
    return 1000 * np.array([y[-1] - y[np.searchsorted(t, begin)], constant])
