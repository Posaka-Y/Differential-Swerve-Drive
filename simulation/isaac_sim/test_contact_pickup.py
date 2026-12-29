"""Regression checks for the optional LiDAR/hand-camera simulation."""

import json
import math
import os
import subprocess
import sys
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[1]))

from fast_four_ball import Robot
from rolling.approach import SCAN_END, Cue, bypass, first_returns, scan_path
from rolling.bench import GENERATION
from rolling.contact import BASE_HANDOFF, END_SOUTH, START_SOUTH, Impact, Push, opening
from rolling.driveby import Options, run
from rolling.driveby_trials import Passive
from rolling.intercept import BlockedStep, MovingArm, MovingFeedback
from rolling.lidar_tracks import ScanTracks, WallScale, distinct
from rolling.recorded import Replay
from rolling.running_guard import Audit
from rolling.sequence import Exposure
from rolling.transfer import SearchPickup, Transfer
from upper_sysid import CServoCore


class Contact(unittest.TestCase):
    def test_timing_and_mount(self):
        motion, _ = opening()
        base = Push(motion, Impact())
        t = np.linspace(0, BASE_HANDOFF, 4001)
        np.testing.assert_allclose(base.sample(t), motion.sample(t))
        c = Impact(dx_mm=25, yaw_deg=-2, speed=0.77, side_mm_s=15)
        changed = Push(motion, c)
        self.assertGreater(c.delay, 0.0)
        for old, new in zip(motion.events, changed.events):
            self.assertAlmostEqual(new["t"] - old["t"], c.delay if old["kind"] != "start" else 0.0)
        # A different chassis contact cannot move the later pickup waypoints.
        before = np.linspace(0, START_SOUTH, 100)
        after = np.linspace(END_SOUTH, BASE_HANDOFF, 100)
        np.testing.assert_allclose(changed.sample(before), motion.sample(before), atol=1e-10)
        np.testing.assert_allclose(changed.sample(after + c.delay), motion.sample(after), atol=1e-10)
        mid = 4.46
        t = mid + (mid - START_SOUTH) / (END_SOUTH - START_SOUTH) * c.delay
        offset = changed.sample([t])[0] - motion.sample([mid])[0]
        np.testing.assert_allclose(offset[:3], [0.025, 0.0, math.radians(-2)], atol=1e-8)

    def test_invalid_impacts(self):
        for kwargs in (
            {"speed": 0},
            {"speed": -1},
            {"speed": 1.1},
            {"cad": 3},
            {"damping": -0.01},
            {"restitution": 2},
            {"yaw_deg": np.inf},
            {"side_mm_s": np.nan},
        ):
            with self.assertRaises(ValueError):
                Impact(**kwargs)

    def test_fixed_cases_load(self):
        configs = list((HERE / "rolling/contacts").glob("*.json"))
        self.assertTrue(configs)
        for config in configs:
            self.assertTrue(Impact(**json.loads(config.read_text())).cad)


class Tracks(unittest.TestCase):
    def test_measured_errors_preserve_the_start_frame_and_time_order(self):
        replay = Replay(
            "fixture", np.array([0.0, 0.5, 1.0]), np.array([[0.0, 0.0], [0.01, -0.002], [0.02, -0.004]]), 0.0
        )
        np.testing.assert_allclose(replay.at(0.75), [0.0, 0.0])
        np.testing.assert_allclose(replay.at(1.50), [-0.003, -0.015])

    def test_motion_prior_rejects_noisy_drift_and_keeps_clear_motion(self):
        for speed in (0.010, 0.040):
            bank = ScanTracks(motion_prior=True)
            for k, stamp in enumerate(np.arange(41) * 0.025):
                bank.update(stamp, [(stamp, np.array([0.72 + stamp * speed, 1.2 + 0.0036 * (-1) ** k]))])
            cue = bank.candidates(1.01)[0].cue
            self.assertAlmostEqual(cue.velocity[0], 0.0 if speed == 0.010 else speed, delta=0.0001)

    def test_range_scale_needs_consistent_sectors_and_scans(self):
        path = scan_path(opening()[0].pose[-1], wide=True)
        for scale in (0.98, 1.0, 1.02):
            fit = WallScale()
            changed = WallScale()
            rng = np.random.default_rng(28)
            for k, stamp in enumerate(0.35 + np.arange(16) * 0.025):
                ranges, bg = first_returns(
                    path,
                    stamp,
                    np.array([[1.0, 1.2, 0.0325], [0.18, 1.0, 0.0325]]),
                    np.zeros((2, 3)),
                    [[1.787, 3.462, 0.0]],
                    rng,
                )
                fit.add(stamp, ranges * scale, bg)
                changed.add(stamp, ranges * (0.98 if k % 2 else 1.02), bg)
                if k < 7:
                    self.assertEqual(fit.finish(), 1.0)
            self.assertAlmostEqual(fit.finish(), scale, delta=0.0005)
            self.assertEqual(changed.finish(), 1.0)
        fit = WallScale()
        for stamp in 0.35 + np.arange(16) * 0.025:
            fit.add(stamp, np.full(721, 0.98), np.ones(721))
        self.assertEqual(fit.finish(), 1.0)

    def test_multiple_targets_cross_lane_and_stop(self):
        bank = ScanTracks()
        p = np.array([[0.29, 0.77], [1.25, 1.56], [0.96, 2.1]])
        v = np.array([[0.035, -0.020], [-0.038, 0.014], [0.0, 0.0]])
        for k in range(41):
            t = 0.7 + 0.025 * k
            hits = [(t, a.copy()) for a in p + t * v]
            hits.append((t, p[1] + t * v[1] + [0.002, -0.001]))
            bank.update(t, hits[:: 1 if k % 2 else -1])
        tracks = bank.candidates(1.72)
        self.assertEqual(len(tracks), 3)
        for i, row in enumerate(p + v * 3.0):
            best = min(tracks, key=lambda a: np.linalg.norm(a.cue.at(3.0) - row))
            np.testing.assert_allclose(best.cue.at(3.0), row, atol=0.002)
            np.testing.assert_allclose(best.cue.velocity, v[i], atol=0.0001)
        self.assertFalse(bank.candidates(1.81))
        bank.update(1.90, [])
        self.assertFalse(bank.items)

    def test_invalid_arcs_and_chained_fragments(self):
        hits = [(0.82, np.array([0.70 + x, 1.10])) for x in [0.0, 0.012, 0.024, np.nan, 2.0]]
        self.assertEqual(len(distinct(hits)), 2)

    def test_crossing_is_latched_and_outlier_cannot_refresh_track(self):
        bank = ScanTracks()
        p = np.array([0.70, 1.0])
        for t in np.arange(21) * 0.025:
            bank.update(t, [(t, p)])
        (tr,) = bank.candidates(0.50)
        bank.update(0.525, [(0.525, p + [0.016, 0.0])])
        self.assertEqual(tr.cue.stamp, 0.50)
        bank.update(0.55, [(0.55, p + [0.016, 0.0]), (0.55, p - [0.016, 0.0])])
        self.assertTrue(tr.ambiguous)
        bank.update(0.575, [(0.575, p)])
        self.assertFalse(tr.usable(0.575))
        bank.update(0.8, [(0.8, p)])
        self.assertNotEqual(bank.items[0].key, tr.key)
        self.assertFalse(bank.candidates(0.8))

    def test_sparse_or_excessive_speed(self):
        for n, v in [(5, 0.02), (16, 0.18)]:
            bank = ScanTracks()
            for t in np.arange(n) * 0.025:
                bank.update(t, [(t, np.array([1 + t * v, 1.0]))])
            self.assertFalse(bank.candidates(t))

    def test_disappearing_track_is_only_an_obstacle(self):
        bank = ScanTracks()
        for t in np.arange(20) * 0.025:
            bank.update(t, [(t, np.array([1.0 + 0.03 * t, 1.1]))])
        bank.update(0.70, [])
        self.assertFalse(bank.candidates(0.70))
        (obstacle,) = bank.obstacles()
        self.assertGreater(obstacle.margin, 0.0)
        np.testing.assert_allclose(obstacle.at(1.0), [1.03, 1.1])
        bank.update(1.7, [])
        self.assertFalse(bank.obstacles())


class Optical(unittest.TestCase):
    def setUp(self):
        self.p = np.array([0.70, 1.2])
        self.tr = Transfer()
        self.tr.route = SimpleNamespace(focus=4.0, neighbors=[])
        self.tr.cue = Cue(self.p, np.zeros(2), 1.78, 36, 0.0008)
        self.request = SearchPickup(self.p, GENERATION)
        self.arm = SimpleNamespace(view_r=0.266)
        self.empty = Exposure(4.0, GENERATION, (), self.p, 0.145)
        self.valid = replace(self.empty, points=(self.p,))
        self.fb = MovingFeedback(
            self.p,
            np.zeros(2),
            0.145,
            GENERATION,
            0.01,
            False,
            pose=np.array([1.0, 1.0, 0.0]),
            twist=np.array([0.11, 0.0, -0.2]),
            stamp=4.0,
        )

    def send(self, now, frame):
        fb = replace(self.fb, stamp=now)
        obs = self.tr.optical(self.request, frame, self.arm, now)
        self.assertIsNone(self.request.tick(now, fb, obs, None))

    def test_fresh_empty_only_before_first_match(self):
        self.send(4.05, self.empty)
        self.assertGreater(self.arm.view_r, 0.266)
        self.assertFalse(self.request.finished)
        self.send(4.06, replace(self.valid, stamp=4.01))
        self.send(4.07, replace(self.empty, stamp=4.02))
        self.assertEqual(self.request.reason, "lost")
        self.assertIsNone(self.request.tick(4.08, self.fb, self.valid, None))
        self.assertEqual(self.request.reason, "lost")

    def test_no_blind_descent_on_colour_loss(self):
        for tick in range(60):
            t = 4.05 + tick * 0.01
            self.send(t, replace(self.empty, stamp=t - 0.05) if tick % 3 == 0 else None)
            if self.request.finished:
                break
        self.assertEqual(self.request.reason, "no_colour")
        self.assertLessEqual(self.arm.view_r, 0.290)
        self.assertFalse(self.request.track.points)

    def test_first_match_is_fresh_high_unique_and_near(self):
        for changes, reason in [
            ({"points": (self.p, self.p + [0.065, 0.0])}, "ambiguous"),
            ({"points": (self.p + [0.070, 0.0],)}, "handoff_miss"),
            ({"stamp": 3.7}, "invalid_handoff"),
            ({"gap": 0.060}, "invalid_handoff"),
            ({"points": (np.array([0.0, np.nan]),)}, "invalid_handoff"),
            ({"generation": (3, 0, 1)}, "generation"),
        ]:
            self.setUp()
            self.send(4.05, replace(self.valid, **changes))
            self.assertEqual(self.request.reason, reason)
            self.assertEqual(self.request.phase, "skip")

    def test_second_known_ball_even_if_only_one_coloured_patch(self):
        self.tr.route.neighbors = [replace(self.tr.cue, xy=self.p + [0.067, 0.0])]
        self.send(4.05, self.valid)
        self.assertEqual(self.request.reason, "ambiguous")

    def test_no_stale_extension_for_blank_images(self):
        self.send(4.05, self.empty)
        for i in range(1, 9):
            self.send(4.05 + 0.01 * i, None)
        self.assertEqual(self.request.reason, "stale")

    def test_high_observation_cannot_authorize_descent_or_switch_balls(self):
        self.tr.route.update = lambda *args, **kwargs: True
        for tick in range(10):
            t = 3.0 + tick / 30.0
            frame = replace(self.valid, stamp=t)
            self.assertIsNone(self.tr.look_ahead(self.request, frame, t + 0.05))
        self.assertTrue(self.tr.log["preview_replan"])
        self.assertFalse(self.request.track.ready)
        self.assertEqual(self.request.phase, "acquire")
        self.assertEqual(
            self.tr.look_ahead(self.request, replace(self.empty, stamp=3.34), 3.39), "preview_lost"
        )
        self.assertEqual(
            self.tr.look_ahead(self.request, replace(self.valid, stamp=3.34, gap=0.05), 3.39),
            "invalid_preview",
        )

    def test_ambiguous_initial_preview_is_terminal(self):
        q = replace(self.valid, points=(self.p, self.p + [0.065, 0]))
        self.assertEqual(self.tr.look_ahead(self.request, q, 4.05), "ambiguous_preview")
        self.assertIsNone(self.tr.visual_seed)

    def test_larger_visual_correction_must_settle_before_lowering(self):
        for tick in range(87):
            t = 4.05 + 0.01 * tick
            # Both are inside the in-motion guard but outside the new
            # settling band for the first 700 ms.
            offset = 0.0036 if tick < 70 else 0.0005
            speed = 0.018 if tick < 70 else 0.003
            fb = replace(self.fb, stamp=t, xy=self.p + [offset, 0.0], velocity=np.array([speed, 0.0]))
            frame = replace(self.valid, stamp=t - 0.05, tip_xy=fb.xy) if tick % 3 == 0 else None
            obs = self.tr.optical(self.request, frame, self.arm, t)
            self.request.tick(t, fb, obs, lambda *_: None)
            if 30 < tick < 80:
                self.assertEqual(self.request.phase, "align")
        self.assertEqual(self.request.phase, "descend")


class MovingSearch(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        workspace = tempfile.TemporaryDirectory()
        cls.addClassCleanup(workspace.cleanup)
        folder = Path(workspace.name)
        lib = os.environ.get("UPPER_ARM_PATH")
        if not lib:
            subprocess.run(
                ["cmake", "-S", str(HERE), "-B", str(folder)], check=True, stdout=subprocess.DEVNULL
            )
            subprocess.run(
                ["cmake", "--build", str(folder), "--target", "upper_arm_path"],
                check=True,
                stdout=subprocess.DEVNULL,
            )
            lib = folder / "libupper_arm_path.so"
        cls.robot = Robot(Path(lib))
        cls.core = CServoCore(folder)
        cls.start = opening()[0].pose[-1]

    def trial(self, p, v=(0.0, 0.0), index=0, **kwargs):
        xyz = np.tile([6.5, 6.2, 0.0325], (2201, 15, 1))
        xyz[:, index, :2] = np.array(p) + np.outer(0.01 * np.arange(len(xyz)), v)
        plant = Passive(self.robot, xyz)
        plant.reset()
        trace = {"frames": [], "camera": []}
        q = run(
            plant,
            self.robot,
            self.start,
            self.core,
            options=Options(adaptive=True, **kwargs),
            audit=Audit(self.robot),
            trace=trace,
        )
        if q["reason"] == "missing_scan":
            self.assertFalse(trace.get("lidar"))
        else:
            self.assertNotIn("target", trace["lidar"][0])
        return q

    def test_no_identity_dependency_and_lateral_interception(self):
        p, v = (1.206, 1.49), (0.028, 0.035)
        a = self.trial(p, v)
        b = self.trial(p, v, index=1)
        self.assertEqual(a["target"], "Red01")
        self.assertEqual(b["target"], "Red02")
        self.assertTrue(a["moving_ball"] and b["moving_ball"], (a, b))
        self.assertEqual(a["search"], b["search"])
        self.assertEqual(a["events"], b["events"])
        self.assertEqual(a["end_pose"], b["end_pose"])
        self.assertTrue(a["identity_valid"])
        self.assertGreater(a["min_body_m_s"], 0.05)
        self.assertLess(a["peak_error_mm"], 5.0)
        self.assertLess(a["peak_relative_mm_s"], 25.0)

    def test_original_return_lane_still_works_around_the_south_marks(self):
        q = self.trial((0.788, 1.789), (0.0, 0.041), index=2)
        self.assertTrue(q["success"], q)
        self.assertTrue(q["moving_ball"])
        self.assertEqual(q["target"], "Red03")

    def test_stopped_ball_remains_a_moving_base_test(self):
        q = self.trial((1.34, 1.53), index=2)
        self.assertTrue(q["success"], q)
        self.assertFalse(q["moving_ball"])
        self.assertGreater(q["contact_body_m_s"], 0.05)
        self.assertGreater(q["audit"]["entry_depth_mm"], 0.0)

    def test_early_fix_still_requires_a_fresh_full_approach(self):
        q = self.trial((1.206, 1.49), (0.028, 0.035), early_camera=True, motion_prior=True)
        self.assertTrue(q["moving_ball"], q)
        search = q["search"]
        self.assertLess(search["preview"]["stamp"], search["focus"])
        self.assertGreaterEqual(q["descent_s"], search["first_rgb_s"] + 0.45)
        self.assertGreaterEqual(search["first_height_mm"], 100.0)
        self.assertLess(q["peak_error_mm"], 5.0)

    def test_rejected_joint_reference_never_reaches_the_plant(self):
        real_move = MovingArm.move

        def guarded(arm, *args, **kwargs):
            if arm.t >= 2.0:
                raise BlockedStep("guard fixture")
            return real_move(arm, *args, **kwargs)

        with patch.object(MovingArm, "move", guarded):
            q = self.trial((1.34, 1.53))
        self.assertEqual(q["end_s"], 2.0)
        self.assertEqual(q["reason"], "arm_clearance")
        self.assertEqual(q["final"], "stop")
        self.assertEqual(q["rejected_step"], "guard fixture")
        self.assertFalse(q["success"])

    def test_early_planning_has_no_future_beams(self):
        q = self.trial((1.34, 1.53), index=2, plan_ahead_ms=300, wall_fit=True, range_bias=-0.02)
        self.assertTrue(q["success"], q)
        self.assertEqual(q["search"]["plan_at_s"], 1.5)
        self.assertLess(q["cue"]["stamp"], 1.50)
        self.assertGreater(q["solve_ms"], 0.0)
        self.assertIn((1.8, "approach"), q["events"])
        self.assertAlmostEqual(q["wall_fit"]["scale"], 0.98, delta=0.001)
        with self.assertRaises(ValueError):
            self.trial((1.34, 1.53), plan_ahead_ms=305)

    def test_c2_and_rejected_jump(self):
        scout = scan_path(self.start, wide=True)
        direct = bypass(scout)
        tr = Transfer()
        for t in 0.75 + np.arange(42) * 0.025:
            tr.scan(t, [(t, np.array([1.34, 1.53]))], t + 0.015)
        tr.plan(scout, self.robot)
        route = tr.route
        self.assertIsNotNone(route)
        self.assertTrue(route.update(2.4, route.focus, replace(tr.cue, xy=tr.cue.xy + [0.002, -0.001])))
        before = route(route.focus).copy()
        self.assertFalse(
            route.update(route.focus + 0.2, route.focus + 1, replace(tr.cue, xy=tr.cue.xy + [0.1, 0.0]))
        )
        np.testing.assert_array_equal(before, route(route.focus))
        for i in range(3):
            np.testing.assert_allclose(scout(SCAN_END, i), direct(SCAN_END, i), atol=1e-8)
            for stamp in (SCAN_END, 2.4, route.focus, route.exit, route.gate):
                np.testing.assert_allclose(route(stamp - 1e-7, i), route(stamp + 1e-7, i), atol=1e-5)
        conflict = tr.scan(1.80, [(1.80, tr.cue.xy + [0.016, 0.0]), (1.80, tr.cue.xy - [0.016, 0.0])], 1.82)
        self.assertEqual(conflict, "ambiguous_scan")

    def test_bypass_or_latched_stop(self):
        for fault, reason in [
            ("no_candidate", None),
            ("wrong_colour", "no_colour"),
            ("no_lidar", "missing_scan"),
        ]:
            q = self.trial((1.34, 1.53), fault=fault)
            self.assertEqual(q["bypassed"], reason is None)
            self.assertFalse(q["success"])
            self.assertEqual(q["reason"], reason)
            self.assertNotIn("descent_s", q)
            if q["bypassed"]:
                self.assertIsNone(q["target"])

    def test_no_blind_bypass_through_known_ball(self):
        tr = Transfer()
        for t in np.arange(18) * 0.025 + 1.25:
            tr.scan(t, [(t, np.array([1.18, 2.405]))], t + 0.015)
        self.assertFalse(tr.tracks.candidates(SCAN_END))
        route = bypass(scan_path(self.start, wide=True))
        self.assertFalse(tr.can_bypass(route, self.robot))

    def test_single_return_then_blind_spot_vetoes_only_an_intersecting_exit(self):
        tr = Transfer()
        route = bypass(scan_path(self.start, wide=True))
        tr.scan(1.60, [(1.61, np.array([1.124, 2.52]))], 1.62)
        tr.scan(1.775, [], 1.79)
        self.assertFalse(tr.tracks.candidates(SCAN_END))
        self.assertFalse(tr.can_bypass(route, self.robot))
        self.assertEqual(tr.log["unconfirmed_nearby"], 1)
        clear = Transfer()
        clear.scan(1.60, [(1.61, np.array([0.40, 0.65]))], 1.62)
        self.assertTrue(clear.can_bypass(route, self.robot))


if __name__ == "__main__":
    unittest.main()
