"""Small CPU actor for the moving pickup simulator. Units are m, rad, s."""

import json
import math
from pathlib import Path

import numpy as np
from rolling.intercept import point_velocity

FEATURES = ("radial_error", "tangent_error", "radial_dv", "tangent_dv", "radial_feed", "tangent_feed")
HIDDEN = 32
PERIOD = 0.050
LIMIT = {"align": 0.014, "descend": 0.005}
FORMAT = "driveby-velocity-1"


def observation(fb, ref, theta):
    """Only the accepted odom-frame reference and measured kinematics."""
    angle = fb.pose[2] + theta + math.pi
    c, s = math.cos(angle), math.sin(angle)
    axes = np.array([[c, s], [-s, c]])
    error = axes @ (ref.xy - fb.xy)
    delta = axes @ (ref.velocity - fb.velocity)
    feed = axes @ (ref.velocity - point_velocity(fb.xy, fb.pose, fb.twist))
    values = np.concatenate((error / 0.010, delta / 0.050, feed / 0.018))
    return np.clip(values, -3.0, 3.0).astype(np.float32), axes


def mean(weights, obs):
    h = obs
    for w in weights[:-1]:
        h = np.tanh(w @ h)
    return weights[-1] @ h


def save(path, weights, **details):
    obj = {
        "format": FORMAT,
        "features": FEATURES,
        "period": PERIOD,
        "limit": LIMIT,
        "weights": [w.tolist() for w in weights],
        "training": details,
    }
    Path(path).write_text(json.dumps(obj, separators=(",", ":"), allow_nan=False) + "\n")


def load(path):
    obj = json.loads(Path(path).read_text())
    if (
        obj["format"] != FORMAT
        or tuple(obj["features"]) != FEATURES
        or obj["period"] != PERIOD
        or obj["limit"] != LIMIT
    ):
        raise ValueError("wrong residual observation or action contract")
    layers = [np.asarray(w, dtype=np.float32) for w in obj["weights"]]
    if [w.shape for w in layers] != [(HIDDEN, len(FEATURES)), (HIDDEN, HIDDEN), (2, HIDDEN)] or not all(
        np.isfinite(w).all() for w in layers
    ):
        raise ValueError("invalid actor weights")
    return layers


class Policy:
    """Actions live in the rotating tool frame. Reproject at every 100 Hz tick."""

    def __init__(self, weights, *, rng=None, std=0.0):
        self.weights, self.rng, self.std = weights, rng, std
        self.samples = []
        self.phase = None
        self.last = -math.inf

    def __call__(self, now, fb, ref, theta, phase):
        if phase != self.phase or now - self.last >= PERIOD - 1e-9:
            x, axes = observation(fb, ref, theta)
            mu = mean(self.weights, x)
            z = mu if not self.std else mu + self.rng.normal(0.0, self.std, 2).astype(np.float32)
            self.action = np.tanh(z).astype(float) * LIMIT[phase]
            self.samples.append((now, x, z, mu))
            self.phase, self.last = phase, now
        else:
            angle = fb.pose[2] + theta + math.pi
            c, s = math.cos(angle), math.sin(angle)
            axes = np.array([[c, s], [-s, c]])
        return axes.T @ self.action
