"""No hardware, GPU or server required. Behavior of the two simulation-only actors."""

import json
import math
import sys
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

import numpy as np
from scipy.interpolate import BPoly

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[1]))
from diamond_planner import (
    DRIVE_RATIO,
    RADII,
    RPM_PER_RAD_S,
    STEER_RATIO,
    wheel_vectors,
)
from rolling.approach import END, EXIT, GATE, Cue, Route
from rolling.intercept import MovingFeedback
from rolling.sequence import Reference
from rolling_rl.departure import (
    DURATION,
    coefficients,
    demand,
    departure,
    load_departure,
)
from rolling_rl.evaluate import paired
from rolling_rl.policy import (
    FEATURES,
    HIDDEN,
    LIMIT,
    Policy,
    load,
    mean,
    observation,
    save,
)
from rolling_rl.train import advantages

from tools.localization.core import rotate


def line():
    cue = Cue(np.array([0.788, 1.815]), np.array([0.0, 0.040]), 1.78, 38, 0.001)
    return Route(None, cue, 0.4399742, 0.00150057)


def signals():
    fb = MovingFeedback(
        np.array([0.78, 1.95]),
        np.array([0.0, 0.04]),
        0.075,
        (1, 0, 0),
        0.01,
        False,
        pose=np.array([0.64, 2.398, -2.56]),
        twist=np.array([0.2, -0.01, -0.53]),
        stamp=4.7,
    )
    target = Reference(fb.xy + [0.002, -0.004], np.array([-0.001, 0.039]), 0.075, False)
    return fb, target


def weights():
    rng = np.random.default_rng(713)
    return [
        rng.normal(0, 0.16, shape).astype(np.float32)
        for shape in [(HIDDEN, len(FEATURES)), (HIDDEN, HIDDEN), (2, HIDDEN)]
    ]


class Actor(unittest.TestCase):
    def test_features_are_independent_of_world_origin_and_heading(self):
        fb, ref = signals()
        x, axes = observation(fb, ref, -1.9)
        h = 1.24
        d = np.array([1.6, -0.6])
        other = replace(
            fb,
            xy=rotate(fb.xy, h) + d,
            velocity=rotate(fb.velocity, h),
            pose=np.r_[rotate(fb.pose[:2], h) + d, fb.pose[2] + h],
            twist=np.r_[rotate(fb.twist[:2], h), fb.twist[2]],
        )
        new = replace(ref, xy=rotate(ref.xy, h) + d, velocity=rotate(ref.velocity, h))
        y, new_axes = observation(other, new, -1.9)
        np.testing.assert_allclose(y, x, atol=1e-6)
        np.testing.assert_allclose(rotate(axes, h), new_axes, atol=1e-12)

    def test_limits_clock_and_phase(self):
        fb, ref = signals()
        p = Policy(weights())
        action = p(4.7, fb, ref, -1.9, "align")
        next_action = p(4.74, fb, ref, -1.8, "align")
        np.testing.assert_allclose(rotate(action, 0.1), next_action, atol=1e-8)
        self.assertEqual(len(p.samples), 1)
        p(4.75, fb, ref, -1.9, "align")
        z = p(4.76, fb, ref, -1.9, "descend")
        self.assertLessEqual(np.linalg.norm(z), math.sqrt(2) * LIMIT["descend"])
        self.assertEqual(len(p.samples), 3)

    def test_actor_artifact_and_odd_symmetry(self):
        w = weights()
        x = observation(*signals(), -2.0)[0]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "actor.json"
            save(path, w)
            np.testing.assert_array_equal(mean(load(path), x), mean(w, x))
            np.testing.assert_array_equal(mean(w, x), -mean(w, -x))
            np.testing.assert_array_equal(mean(w, x * 0), np.zeros(2))
            obj = json.loads(path.read_text())
            obj["features"].reverse()
            path.write_text(json.dumps(obj))
            with self.assertRaises(ValueError):
                load(path)
            path.write_text('{"format":"wrong"}')
            with self.assertRaises(ValueError):
                load(path)

    def test_terminal_advantage(self):
        actual = advantages([1.0, -2.0, 3.0], [0.5, 0.7, 0.2], gamma=0.5, lam=1.0)
        np.testing.assert_allclose(actual, [0.25, -1.2, 2.8], atol=1e-6)
        np.testing.assert_allclose(advantages([1.0], [1.0]), [0.0])


class Departure(unittest.TestCase):
    def test_unmodified_segment_and_kinematic_oracle(self):
        route = line()
        start = np.array([route.arc(EXIT, i) for i in range(3)])
        z = np.zeros((3, 7))
        z[0, 0] = 10.0
        z[1] = [0.55, 0.4, -0.2, 0.1, -0.12, 0.07, -0.05]
        z[2] = [-0.4, -0.2, -0.3, 0.3, 0.65, -0.31, 0.16]
        seconds, b = coefficients(np.repeat(start[None], len(z), axis=0), z)
        peaks, low = demand(seconds, b, 401)
        for idx, d in enumerate(seconds):
            curve = BPoly(b[idx, :, None, :], [EXIT, EXIT + d])
            t = np.linspace(EXIT, EXIT + d, 401)
            if not idx:
                self.assertAlmostEqual(d, DURATION)
                np.testing.assert_allclose(curve(t), route.finish(t), atol=1e-12)
            for order in (0, 1, 2):
                np.testing.assert_allclose(curve(EXIT, order), route.arc(EXIT, order), atol=1e-10)
                np.testing.assert_allclose(curve(EXIT + d, order), route.trench(GATE, order), atol=1e-10)
            v, a = wheel_vectors(curve, t)
            speed = np.linalg.norm(v, axis=2)
            steer = np.abs(v[:, :, 0] * a[:, :, 1] - v[:, :, 1] * a[:, :, 0]) / np.maximum(speed**2, 1e-15)
            rpm = RPM_PER_RAD_S * (speed / RADII / DRIVE_RATIO + steer / STEER_RATIO)
            np.testing.assert_allclose(peaks[idx, :2], [steer.max() * RPM_PER_RAD_S, rpm.max()], atol=1e-8)
            self.assertAlmostEqual(low[idx], np.linalg.norm(curve(t, 1)[:, :2], axis=1).min())

    def test_rejected_or_malformed_curve(self):
        original = line()
        too_fast = np.array([[-10.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0]])
        path, gate, decision = departure(original, fixed=too_fast)
        self.assertFalse(decision["accepted"])
        self.assertIs(path, original)
        self.assertEqual(gate, GATE)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "shape.json"
            path.write_text('{"format":"turn-to-trench-1-fixed","action":[1,2]}')
            with self.assertRaises(ValueError):
                load_departure(path)

    def test_frozen_policy_preserves_phase_boundaries(self):
        policy = HERE / "rolling_rl/policies/return.json"
        original = line()
        route, gate, meta = load_departure(policy)(original)
        self.assertTrue(meta["accepted"])
        self.assertLess(gate, GATE)
        for order in range(3):
            for t in np.arange(2.0, EXIT, 0.2):
                np.testing.assert_array_equal(route(t, order), original(t, order))
            for t in np.linspace(0.0, END - GATE, 8):
                np.testing.assert_allclose(route(gate + t, order), original(GATE + t, order), atol=1e-10)

    def test_statistics_require_pairs(self):
        row = {
            "seed": 1,
            "group": "rough",
            "success": False,
            "reason": "stale",
            "departure": None,
            "bypassed": False,
        }
        with self.assertRaises(ValueError):
            paired([row], [{**row, "seed": 2}])
        with self.assertRaises(ValueError):
            paired([row, row], [row, row])
        self.assertEqual(paired([row], [row])["interval_pp"], [0.0, 0.0])


if __name__ == "__main__":
    unittest.main()
