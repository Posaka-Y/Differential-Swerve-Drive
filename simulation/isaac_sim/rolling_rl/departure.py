"""One bounded chassis action per accepted LiDAR cue. All units m, rad, s.

Only the C2 return segment between EXIT and GATE changes. The incoming
arc, pickup clock, trench pose and traversal after the gate stay fixed.
"""

import json
import math
from functools import lru_cache, partial
from pathlib import Path

import numpy as np
from diamond_planner import DRIVE_RATIO, PIVOTS, RADII, RPM_PER_RAD_S, STEER_RATIO
from rolling.approach import EXIT, GATE, STAGE
from scipy.interpolate import BPoly

FORMAT = "turn-to-trench-1"
DURATION = GATE - EXIT
MEAN = np.array([1.13, 2.31, 0.149, -0.14])
SCALE = np.array([0.05, 0.10, 0.015, 0.025])
# Study-specific limits for the retimed piece only. No production limits change.
KEYS = ("steer_rpm", "motor_rpm", "base_m_s", "yaw_rad_s", "accel_m_s2", "yaw_accel_rad_s2")
LIMITS = np.array([60.0, 100.0, 0.75, 1.5, 0.70, 1.90])


def encode(starts):
    features = starts[:, :2, :2].reshape(-1, 4)
    return np.clip((features - MEAN) / SCALE, -3.0, 3.0)


def coefficients(starts, z):
    """Batch of seventh-degree Bernstein curves. First and last three
    coefficients enforce the fixed position, velocity and acceleration.
    Only two interior control points and duration are learned.
    """
    a = np.tanh(z)
    seconds = np.round(3.06 + 0.62 * a[:, 0], 2)
    d = seconds[:, None]
    p, v, acc = starts.transpose(1, 0, 2)
    end = np.broadcast_to(STAGE, p.shape)
    v1 = np.array([0.12, 0.0, 0.0])
    # Degree elevate the quintic Hermite polynomial to 7.
    b = np.stack(
        (p, p + v * d / 5, p + 2 * v * d / 5 + acc * d * d / 20, end - 2 * v1 * d / 5, end - v1 * d / 5, end),
        axis=1,
    )
    for n in (6, 7):
        k = np.arange(1, n)[None, :, None] / n
        b = np.concatenate((b[:, :1], k * b[:, :-1] + (1 - k) * b[:, 1:], b[:, -1:]), axis=1)
    center = [0.055, -0.020, 0.415] + a[:, 1:4] * [0.07, 0.075, 0.27]
    skew = a[:, 4:7] * [0.11, 0.12, 0.52]
    b[:, 3] += (center - skew) * (64 / 35)
    b[:, 4] += (center + skew) * (64 / 35)
    return seconds, b


@lru_cache(maxsize=4)
def basis(n):
    u = np.linspace(0.0, 1.0, n)
    result = []
    for order in (0, 1, 2):
        degree = 7 - order
        a = np.stack(
            [math.comb(degree, i) * (1 - u) ** (degree - i) * u**i for i in range(degree + 1)], axis=1
        )
        result.append((1, 7, 42)[order] * a @ np.diff(np.eye(8), n=order, axis=0))
    return tuple(result)


def demand(seconds, b, n):
    """Analytic derivatives and the existing three differential-swerve pivots."""
    p, v, a = [(matrix @ b) / seconds[:, None, None] ** i for i, matrix in enumerate(basis(n))]
    c, s = np.cos(p[:, :, 2]), np.sin(p[:, :, 2])
    wx, wy, wa = v.transpose(2, 0, 1)
    ax, ay, aa = a.transpose(2, 0, 1)
    forward, lateral = c * wx + s * wy, c * wy - s * wx
    df, dl = c * ax + s * ay + wa * lateral, c * ay - s * ax - wa * forward
    steer, motor = np.zeros((2, len(b)))
    for (rx, ry), radius in zip(PIVOTS, RADII):
        vx, vy = forward - ry * wa, lateral + rx * wa
        speed_sq = vx * vx + vy * vy
        rate = np.abs(vx * (dl + rx * aa) - vy * (df - ry * aa)) / np.maximum(speed_sq, 1e-15)
        steer = np.maximum(steer, rate.max(axis=1) * RPM_PER_RAD_S)
        motor = np.maximum(
            motor, (np.sqrt(speed_sq) / radius / DRIVE_RATIO + rate / STEER_RATIO).max(axis=1) * RPM_PER_RAD_S
        )
    speed = np.sqrt(wx * wx + wy * wy)
    peaks = np.stack(
        (steer, motor, speed.max(1), abs(wa).max(1), np.sqrt(ax * ax + ay * ay).max(1), abs(aa).max(1)),
        axis=1,
    )
    return peaks, speed.min(axis=1)


class ReturnPath:
    def __init__(self, route, gate, points):
        self.original, self.gate = route, gate
        self.finish = BPoly(points[:, None, :], [EXIT, gate])

    def __call__(self, t, order=0):
        if t < EXIT:
            return self.original(t, order)
        if t < self.gate:
            return self.finish(t, order)
        return self.original(t - self.gate + GATE, order)


def predict(layers, x):
    for i, (weight, bias) in enumerate(layers):
        x = x @ weight.T + bias
        if i + 1 < len(layers):
            x = np.tanh(x)
    return x


def departure(route, *, layers=None, fixed=None):
    start = np.stack([route.arc(EXIT, i) for i in range(3)])[None]
    x = predict(layers, encode(start)) if fixed is None else fixed
    seconds, points = coefficients(start, x)
    peaks, speed = demand(seconds, points, math.ceil(seconds[0] / 0.002) + 1)
    ok = bool((peaks[0] <= LIMITS).all() and speed[0] >= 0.080)
    meta = {
        "accepted": ok,
        "minimum_m_s": float(speed[0]),
        "candidate_s": float(seconds[0]),
        **dict(zip(KEYS, peaks[0].tolist())),
    }
    if not ok:
        return route, GATE, meta
    gate = round(EXIT + float(seconds[0]), 2)
    return ReturnPath(route, gate, points[0]), gate, meta


def read_layers(path):
    obj = json.loads(Path(path).read_text())
    if obj["format"] != FORMAT:
        raise ValueError("unrecognized departure policy")
    layers = [(np.array(w, float), np.array(b, float)) for w, b in obj["layers"]]
    if [(w.shape, b.shape) for w, b in layers] != [
        ((32, 4), (32,)),
        ((32, 32), (32,)),
        ((7, 32), (7,)),
    ] or not all(np.isfinite(w).all() and np.isfinite(b).all() for w, b in layers):
        raise ValueError("invalid departure policy")
    return layers


def load_departure(path):
    obj = json.loads(Path(path).read_text())
    if obj.get("format") == FORMAT + "-fixed":
        action = np.array(obj["action"], float)
        if action.shape != (1, 7) or not np.isfinite(action).all():
            raise ValueError("invalid fixed departure")
        return partial(departure, fixed=action)
    return partial(departure, layers=read_layers(path))
