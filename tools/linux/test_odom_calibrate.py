#!/usr/bin/env python3
"""Unit and offline verification tests for tools/linux/odom_calibrate.py."""
from __future__ import annotations

import json
import math
import io
from contextlib import redirect_stdout
from types import SimpleNamespace
import unittest

from odom_calibrate import (
    DEFAULT_LOG_ROOT,
    DEFAULT_REAL_RIDGE,
    CalibrationParams,
    OdomDriftCompensator,
    PoseAnchor,
    XY_VALID,
    YAW_VALID,
    compose_pose,
    diagnose_runs,
    generate_synthetic_runs,
    inverse_pose,
    load_campaign_runs,
    main as cli_main,
    relative_pose,
    simulate_pose_anchor_session,
    wrap_deg,
)
from pose_feedback import PoseFeedback


class OdomCalibrateSyntheticTest(unittest.TestCase):
    def test_parameter_recovery_under_one_percent(self):
        truth = CalibrationParams(
            scale_x=1.012,
            scale_y=0.985,
            spin_cx_mm_per_rad=-5.2,
            spin_cy_mm_per_rad=2.8,
            diag_cx_mm_per_m=-2.1,
            diag_cy_mm_per_m=-11.5,
        )
        runs = generate_synthetic_runs(truth, noise_std_mm=0.0)
        comp = OdomDriftCompensator.fit(runs, ridge=1e-12)
        est = comp.params

        self.assertLess(abs(est.scale_x - truth.scale_x) / truth.scale_x, 0.001)
        self.assertLess(abs(est.scale_y - truth.scale_y) / truth.scale_y, 0.001)
        self.assertLess(abs(est.spin_cx_mm_per_rad - truth.spin_cx_mm_per_rad) / abs(truth.spin_cx_mm_per_rad), 0.01)
        self.assertLess(abs(est.spin_cy_mm_per_rad - truth.spin_cy_mm_per_rad) / abs(truth.spin_cy_mm_per_rad), 0.01)
        self.assertLess(abs(est.diag_cx_mm_per_m - truth.diag_cx_mm_per_m) / abs(truth.diag_cx_mm_per_m), 0.01)
        self.assertLess(abs(est.diag_cy_mm_per_m - truth.diag_cy_mm_per_m) / abs(truth.diag_cy_mm_per_m), 0.01)

        ev = comp.evaluate(runs)
        self.assertGreater(ev.raw_rms_2d_mm, 5.0)
        self.assertLess(ev.comp_rms_2d_mm, 1e-4)

        for run in runs:
            traj = comp.compensate_trajectory(run)
            fin = run.stops[-1]
            self.assertAlmostEqual(traj[-1][1], fin.lidar_mm_deg[0], places=4)
            self.assertAlmostEqual(traj[-1][2], fin.lidar_mm_deg[1], places=4)

    def test_synthetic_pose_anchor_session_and_cli(self):
        runs = generate_synthetic_runs()
        sim = simulate_pose_anchor_session(runs)
        self.assertGreater(sim["no_anchor_return_rms_mm"], 10.0)
        self.assertEqual(sim["with_anchor_start_rms_mm"], 0.0)
        self.assertLess(sim["with_anchor_return_rms_mm"], 1e-6)

        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = cli_main(["--synthetic", "--json"])
        self.assertEqual(rc, 0)
        payload = json.loads(buf.getvalue())
        self.assertEqual(payload["source"], "synthetic")
        self.assertEqual(payload["diagnosis"]["n_runs"], len(runs))


class PoseAnchorTest(unittest.TestCase):
    def test_se2_compose_inverse_relative(self):
        a = (120.0, -350.0, 37.5)
        b = (-420.0, 80.0, -110.25)
        ab = compose_pose(a, b)
        roundtrip = compose_pose(ab, inverse_pose(b))
        self.assertAlmostEqual(roundtrip[0], a[0], places=7)
        self.assertAlmostEqual(roundtrip[1], a[1], places=7)
        self.assertAlmostEqual(roundtrip[2], a[2], places=7)

        rel = relative_pose(a, ab)
        self.assertAlmostEqual(rel[0], b[0], places=7)
        self.assertAlmostEqual(rel[1], b[1], places=7)
        self.assertAlmostEqual(wrap_deg(rel[2] - b[2]), 0.0, places=7)

    def test_rotated_offset_update_and_motion_consistency(self):
        # F405 world pose has arbitrary initial yaw (~162 deg) and offset
        anchor = PoseAnchor()
        odom_start = SimpleNamespace(
            x_mm=40.5,
            y_mm=-998.3,
            yaw_deg=1601.762,
            validity=XY_VALID | YAW_VALID,
            generation=(1, 2, 3),
        )
        lidar_start = (-18.0, 42.5, 1.02)
        ok = anchor.observe(odom_start, lidar_start, observable=(True, True, True))
        self.assertTrue(ok)

        anchored_start = anchor.apply(odom_start)
        self.assertAlmostEqual(anchored_start.x_mm, lidar_start[0], places=5)
        self.assertAlmostEqual(anchored_start.y_mm, lidar_start[1], places=5)
        self.assertAlmostEqual(wrap_deg(anchored_start.yaw_deg - lidar_start[2]), 0.0, places=5)

        # Simulate moving +500 mm along body X in F405's frame (at yaw=1601.762 -> 161.762 deg)
        rad_odom = math.radians(odom_start.yaw_deg)
        odom_moved = SimpleNamespace(
            x_mm=odom_start.x_mm + 500.0 * math.cos(rad_odom),
            y_mm=odom_start.y_mm + 500.0 * math.sin(rad_odom),
            yaw_deg=odom_start.yaw_deg,
            validity=XY_VALID | YAW_VALID,
            generation=(1, 2, 3),
        )
        anchored_moved = anchor.apply(odom_moved)
        rad_ref = math.radians(lidar_start[2])
        self.assertAlmostEqual(anchored_moved.x_mm, lidar_start[0] + 500.0 * math.cos(rad_ref), places=5)
        self.assertAlmostEqual(anchored_moved.y_mm, lidar_start[1] + 500.0 * math.sin(rad_ref), places=5)
        self.assertAlmostEqual(anchored_moved.yaw_deg, anchored_start.yaw_deg, places=5)

    def test_one_face_observation_preserves_y_axis(self):
        anchor = PoseAnchor()
        odom_dep = SimpleNamespace(x_mm=100.0, y_mm=-200.0, yaw_deg=160.0, validity=XY_VALID | YAW_VALID)
        self.assertTrue(anchor.observe(odom_dep, (0.0, 25.0, 0.0), observable=(True, True, True)))

        # Robot moved to far wall: F405 thinks (-1500, 300, -0.5) in reference frame
        rad_odom = math.radians(160.0)
        odom_far = SimpleNamespace(
            x_mm=odom_dep.x_mm + (-1500.0) * math.cos(rad_odom) - (275.0) * math.sin(rad_odom),
            y_mm=odom_dep.y_mm + (-1500.0) * math.sin(rad_odom) + (275.0) * math.cos(rad_odom),
            yaw_deg=159.5,
            validity=XY_VALID | YAW_VALID,
        )
        before_far = anchor.apply(odom_far)
        self.assertAlmostEqual(before_far.x_mm, -1500.0, places=4)
        self.assertAlmostEqual(before_far.y_mm, 300.0, places=4)

        # 1-face back-wall update: Y is unobservable (even if bogus value -62.49 is passed!)
        ok_nan = anchor.observe(odom_far, (-1508.5, float("nan"), -0.8), observable=(True, False, True))
        self.assertTrue(ok_nan)
        after_nan = anchor.apply(odom_far)
        self.assertAlmostEqual(after_nan.x_mm, -1508.5, places=4)
        self.assertAlmostEqual(after_nan.y_mm, 300.0, places=4)
        self.assertAlmostEqual(wrap_deg(after_nan.yaw_deg - (-0.8)), 0.0, places=4)

        ok_bogus = anchor.observe(odom_far, (-1509.0, -62.49, -0.7), observable=(True, False, True))
        self.assertTrue(ok_bogus)
        after_bogus = anchor.apply(odom_far)
        self.assertAlmostEqual(after_bogus.x_mm, -1509.0, places=4)
        self.assertAlmostEqual(after_bogus.y_mm, 300.0, places=4)

    def test_smooth_blending_and_guards_and_pose_feedback_interop(self):
        anchor = PoseAnchor(smooth_tau_s=0.2, max_jump_mm=100.0)
        odom = SimpleNamespace(x_mm=0.0, y_mm=0.0, yaw_deg=0.0, validity=XY_VALID | YAW_VALID)
        # First observation snaps immediately
        self.assertTrue(anchor.observe(odom, (0.0, 0.0, 0.0)))
        # Glitch > max_jump_mm is rejected
        self.assertFalse(anchor.observe(odom, (250.0, 0.0, 0.0)))
        # Invalid pose is rejected
        bad_odom = SimpleNamespace(x_mm=0.0, y_mm=0.0, yaw_deg=0.0, validity=0)
        self.assertFalse(anchor.observe(bad_odom, (5.0, 5.0, 0.0)))

        # Valid 20 mm update blends smoothly toward target
        self.assertTrue(anchor.observe(odom, (20.0, -10.0, 2.0)))
        mid = anchor.apply(odom, dt_s=0.2)
        expected_alpha = 1.0 - math.exp(-1.0)
        self.assertAlmostEqual(mid.x_mm, 20.0 * expected_alpha, places=4)
        self.assertAlmostEqual(mid.y_mm, -10.0 * expected_alpha, places=4)
        self.assertAlmostEqual(mid.yaw_deg, 2.0 * expected_alpha, places=4)

        # Drop-in interop with PoseFeedback
        fb = PoseFeedback([{"kind": "rest", "seconds": 1.0}], {"mode": "on"})
        fb.start(mid)
        self.assertIsNotNone(fb.heading_target_deg())


@unittest.skipUnless(DEFAULT_LOG_ROOT.is_dir(), "real u-frame-20261207 logs not present")
class RealCampaignIntegrationTest(unittest.TestCase):
    def test_real_15_runs_diagnosis_and_anchor_session(self):
        runs = load_campaign_runs(DEFAULT_LOG_ROOT)
        self.assertEqual(len(runs), 15)

        diag = diagnose_runs(runs, ridge=DEFAULT_REAL_RIDGE)
        rc = diag["ridge_cv"]
        self.assertLess(rc["fit_rms_2d_mm"], rc["raw_rms_2d_mm"])
        self.assertLess(rc["overfit_ratio_2d"], 1.5)

        comp = OdomDriftCompensator.fit(runs, ridge=DEFAULT_REAL_RIDGE)
        sim = simulate_pose_anchor_session(runs, compensator=comp)
        self.assertEqual(sim["n_runs"], 10)
        self.assertGreater(sim["no_anchor_start_max_mm"], 60.0)
        self.assertEqual(sim["with_anchor_start_rms_mm"], 0.0)
        self.assertLess(sim["with_anchor_return_rms_mm"], 0.5 * sim["no_anchor_return_rms_mm"])


if __name__ == "__main__":
    unittest.main()
