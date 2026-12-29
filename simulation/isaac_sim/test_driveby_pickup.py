"""Offline contracts for the approach, drive compensation and moving pickup."""

import math
import os
import subprocess
import sys
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[1]))

from fast_four_ball import Robot
from rolling.approach import (
    ACQUIRE,
    DIRECT_END,
    DIRECT_GATE,
    END,
    EXIT,
    GATE,
    SCAN_END,
    Cue,
    Route,
    bypass,
    first_returns,
    fit_cue,
    observe,
    scan_path,
)
from rolling.arm import THETA
from rolling.bench import GENERATION
from rolling.cup import ring_hulls, seat_shift
from rolling.driveby import IDX, Options, run
from rolling.driveby_trials import Passive
from rolling.intercept import MovingFeedback, RunningPickup, point_velocity
from rolling.running_report import wheel_check
from rolling.sequence import Pickup
from upper_sysid import CServoCore

from tools.localization.core import rotate

START = np.array([1.42065, 3.01458, 1.23462431, -3.488529, 0.199999, 0.302526])
CUE = Cue(np.array([0.788, 1.815]), np.array([0.0, 0.040]), 1.78, 38, 0.001)
RADIUS = 0.439974
SIDE = 0.0015


class Approach(unittest.TestCase):
    def test_direct_and_collect_share_the_scan_and_entry(self):
        scan = scan_path(START)
        direct = bypass()
        route = Route(scan, CUE, RADIUS, SIDE)
        for order in range(3):
            np.testing.assert_allclose(direct(SCAN_END, order), scan(SCAN_END, order), atol=1e-8)
            for t in np.linspace(0.0, END - GATE, 16):
                np.testing.assert_allclose(direct(DIRECT_GATE + t, order), route(GATE + t, order), atol=1e-8)
        t = np.linspace(0, DIRECT_END, round(DIRECT_END * 100) + 1)
        poses = np.array([scan(x) if x <= SCAN_END else direct(x) for x in t])
        self.assertLess(wheel_check(t, poses)["peak_steer_rpm"], 60)

    def test_body_runs_while_the_tip_follows_the_ball(self):
        plan = Route(scan_path(START), CUE, RADIUS, SIDE)
        for t in np.linspace(ACQUIRE, EXIT, 81):
            p, v = plan(t), plan(t, 1)
            tip = p[:2] + rotate([RADIUS, SIDE], p[2] + THETA + math.pi)
            np.testing.assert_allclose(tip, CUE.at(t), atol=1e-9)
            np.testing.assert_allclose(point_velocity(tip, p, v), CUE.velocity, atol=1e-9)
            self.assertGreater(np.linalg.norm(v[:2]), 0.19)

    def test_smooth_joins_and_entry(self):
        route = Route(scan_path(START), CUE, RADIUS, SIDE)
        for t in (SCAN_END, ACQUIRE, EXIT, GATE):
            for order in range(3):
                np.testing.assert_allclose(route(t - 1e-8, order), route(t + 1e-8, order), atol=1e-5)
        np.testing.assert_allclose(route(0.0), START[:3])
        np.testing.assert_allclose(route(END), [2.43, 2.481, -math.pi / 2])
        np.testing.assert_allclose(route(END, 1), [0.0, 0.0, 0.0], atol=1e-9)
        speeds = np.array([np.linalg.norm(route(t, 1)[:2]) for t in np.arange(0.8, GATE, 0.01)])
        self.assertGreater(speeds.min(), 0.08)

    def test_lidar_is_anonymous_and_motion_compensated(self):
        rng = np.random.default_rng(31)
        path = scan_path(START)
        scans = []
        for t in np.arange(0.75, SCAN_END - 0.01, 0.025):
            xyz = np.array([[0.488, CUE.at(t)[1], 0.0325], [*CUE.at(t), 0.0325]])
            vel = np.array([[0.0, 0.04, 0.0]] * 2)
            scene, bg = first_returns(path, t, xyz, vel, [], rng)
            scans.append(observe(path, t, scene, bg))
        cue = fit_cue(scans)
        self.assertIsNotNone(cue)
        self.assertLess(np.linalg.norm(cue.at(ACQUIRE) - CUE.at(ACQUIRE)), 0.009)
        self.assertLess(np.linalg.norm(cue.velocity - CUE.velocity), 0.003)
        self.assertIsNone(fit_cue(scans[:9]))
        self.assertIsNone(fit_cue(scans[:-10]))
        scans[-1] = [(1.78, CUE.xy), (1.78, CUE.xy + [0.067, 0.0])]
        self.assertIsNone(fit_cue(scans))

    def test_moving_contract_does_not_enable_stationary_bench(self):
        fb = MovingFeedback(
            CUE.xy,
            CUE.velocity,
            0.075,
            GENERATION,
            0.01,
            False,
            pose=START[:3],
            twist=np.array([0.2, 0.0, -0.53]),
            stamp=0.0,
        )
        old = Pickup(CUE.xy, GENERATION)
        old.tick(0.0, fb, None, None)
        self.assertEqual(old.reason, "interlock")
        for bad in (
            replace(fb, stamp=-0.05),
            replace(fb, stamp=0.1),
            replace(fb, stopped=True),
            replace(fb, twist=np.zeros(3)),
            replace(fb, twist=np.array([0.0, 0.2, 1.7])),
            replace(fb, permitted=False),
            replace(fb, pose=np.full(3, np.nan)),
        ):
            request = RunningPickup(CUE.xy, GENERATION)
            request.tick(0.0, bad, None, None)
            self.assertEqual(request.reason, "interlock")
            self.assertIsNone(request.tick(0.01, fb, None, None))
            self.assertTrue(request.finished)


class PickupBench(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        work = tempfile.TemporaryDirectory()
        cls.addClassCleanup(work.cleanup)
        folder = Path(work.name)
        library = os.environ.get("UPPER_ARM_PATH")
        if library is None:
            subprocess.run(
                ["cmake", "-S", str(HERE), "-B", str(folder), "-DCMAKE_BUILD_TYPE=Release"],
                check=True,
                stdout=subprocess.DEVNULL,
            )
            subprocess.run(
                ["cmake", "--build", str(folder), "--target", "upper_arm_path"],
                check=True,
                stdout=subprocess.DEVNULL,
            )
            library = folder / "libupper_arm_path.so"
        cls.robot = Robot(Path(library))
        cls.core = CServoCore(folder)
        # A synthetic sensor/control fixture only. Full-stage integration
        # uses running_field.py and never feeds this fixture to the plant.
        p = np.zeros((1400, 15, 3))
        t = np.arange(len(p)) * 0.01
        p[:, :, 0] = 6.0
        p[:, :, 1] = 5.5
        p[:, :, 2] = 0.0325
        p[:, IDX, 0] = 0.788
        p[:, IDX, 1] = 1.74 + 0.04 * t
        cls.field = Passive(cls.robot, p)

    def trial(self, **kwargs):
        self.field.reset()
        return run(self.field, self.robot, START, self.core, options=Options(**kwargs))

    def test_full_tracking_and_trench(self):
        q = self.trial()
        self.assertTrue(q["success"], q)
        self.assertEqual(q["final"], "enter")
        self.assertGreater(q["contact_body_m_s"], 0.2)
        self.assertGreater(q["contact_ball_m_s"], 0.03)
        self.assertLessEqual(q["peak_error_mm"], 5.0)
        self.assertLessEqual(q["peak_relative_mm_s"], 25.0)
        self.assertGreater(q["min_body_m_s"], 0.09)
        self.assertGreaterEqual(q["raised_mm"], 99.0)
        self.assertAlmostEqual(q["end_s"], END)
        self.assertAlmostEqual(q["end_pose"][0], 2.43)

    def test_bounded_policy_does_not_change_stop_or_bypass(self):
        from rolling_rl.departure import load_departure
        from rolling_rl.policy import Policy, load

        folder = HERE / "rolling_rl/policies"
        weights = load(folder / "arm-31.json")
        turn = load_departure(folder / "return.json")
        for fault in ("no_lidar", "no_candidate", "generation", "stop", "occlusion", "empty", "ambiguous"):
            self.field.reset()
            q = run(
                self.field,
                self.robot,
                START,
                self.core,
                residual=Policy(weights),
                departure=turn,
                options=Options(fault=fault),
            )
            self.assertFalse(q["success"], fault)
            self.assertEqual(q["bypassed"], fault == "no_candidate")
        for bad in ((np.nan, 0.0), (0.03, 0.0), (0.0,)):
            self.field.reset()
            q = run(self.field, self.robot, START, self.core, residual=lambda *_, bad=bad: bad)
            self.assertEqual(q["reason"], "invalid_residual")
            self.assertFalse(q["success"])

    def test_departure_preserves_interception_and_reaches_same_goal(self):
        from rolling_rl.departure import load_departure

        original = self.trial()
        for name in ("fixed", "return"):
            self.field.reset()
            turn = load_departure(HERE / f"rolling_rl/policies/{name}.json")
            q = run(self.field, self.robot, START, self.core, departure=turn)
            self.assertTrue(q["success"] and q["departure"]["accepted"], q)
            self.assertLess(q["end_s"], original["end_s"])
            self.assertEqual(q["contact_s"], original["contact_s"])
            self.assertEqual(q["dwell_error_mm"], original["dwell_error_mm"])
            np.testing.assert_allclose(q["end_pose"][:3], original["end_pose"][:3], atol=1e-10)

    def test_loss_stops_but_preplanned_bypass_is_possible(self):
        for fault in ("stop", "generation", "occlusion", "ambiguous", "empty", "no_lidar", "no_compensation"):
            with self.subTest(fault=fault):
                q = self.trial(fault=fault)
                self.assertFalse(q["success"])
                self.assertTrue(q["reason"])
                self.assertFalse(q["bypassed"])
        self.assertEqual(self.trial(latency=0.12)["reason"], "stale")
        direct = self.trial(direct=True)
        self.assertTrue(direct["bypassed"])
        self.assertTrue(self.trial(fault="no_candidate")["bypassed"])
        self.assertEqual(self.trial(loss=1.0)["reason"], "missing_scan")
        self.assertFalse(direct["success"])
        self.assertAlmostEqual(END - direct["end_s"], 5.88)

    def test_contact_uses_cad_throat(self):
        from camp_deposit_bench import CATCHER_BALL, DEFAULT_ASSET, RADIUS
        from pxr import Usd, UsdGeom
        from upper_motion import link_paths

        stage = Usd.Stage.Open(str(DEFAULT_ASSET))
        link = link_paths(stage.GetDefaultPrim().GetPath())["r_link_3"]
        mesh = UsdGeom.Mesh.Get(stage, link.AppendPath("r_link_3/r_link_3"))
        cache = UsdGeom.XformCache()
        m = np.asarray(cache.ComputeRelativeTransform(mesh.GetPrim(), stage.GetPrimAtPath(link))[0])
        pts = np.asarray(mesh.GetPointsAttr().Get()) @ m[:3, :3] + m[3, :3] - CATCHER_BALL
        ids = stage.GetPrimAtPath(mesh.GetPath().AppendChild("GeomSubset_022")).GetAttribute("indices").Get()
        faces = pts[np.asarray(mesh.GetFaceVertexIndicesAttr().Get()).reshape(-1, 3)[np.asarray(ids)]]
        hulls = ring_hulls(faces)
        actual = seat_shift(faces, RADIUS)
        simulated = seat_shift(np.vstack([v[f] for v, f in hulls]), RADIUS)
        self.assertGreater(actual, 0.0)
        self.assertGreaterEqual(simulated, actual)
        self.assertLess(simulated - actual, 0.00030)
        self.assertGreater(RADIUS + faces[:, :, 0].max(), 0.020)


if __name__ == "__main__":
    unittest.main()
