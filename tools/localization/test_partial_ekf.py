"""Unit tests for PartialObservationEKF (partial-wall projection, gating, gyro+odom)."""

import math
import unittest

import numpy as np

from tools.localization.core import GridMatcher, Match, Odom, Pose, Scan, rotate
from tools.localization.partial_ekf import (
    EKFConfig,
    GyroSample,
    PartialObservationEKF,
    imu_gyro_z_to_base,
)
from tools.localization.timber_lines import TimberMatch


def _corridor_matcher(length=10.0, width=1.6, resolution=0.02):
    cols = round(length / resolution)
    rows = round(width / resolution)
    pad = 15
    free = np.pad(np.ones((rows, cols), dtype=bool), pad)
    origin = (-0.5 * free.shape[1] * resolution, -0.5 * free.shape[0] * resolution)
    return GridMatcher(~free, free, origin, resolution)


def _corridor_scan(t, truth: Pose, mount: Pose, length=10.0, width=1.6, limit=3.0, noise_std=0.0, rng=None):
    angles = np.deg2rad(np.linspace(-135.0, 135.0, 541))
    rays = rotate(np.column_stack((np.cos(angles), np.sin(angles))), truth.yaw + mount.yaw)
    origin = rotate((mount.x, mount.y), truth.yaw) + (truth.x, truth.y)
    half = np.array([length / 2.0, width / 2.0])
    with np.errstate(divide="ignore", invalid="ignore"):
        dists = (np.copysign(half, rays) - origin) / rays
    ranges = np.min(dists, axis=1)
    ranges = np.where((ranges >= 0.05) & (ranges <= limit), ranges, np.inf)
    if noise_std > 0.0 and rng is not None:
        fin = np.isfinite(ranges)
        ranges[fin] += rng.normal(0.0, noise_std, fin.sum())
    return Scan(t, float(angles[0]), float(angles[1] - angles[0]), 0.0, 0.05, limit, ranges)


class PartialEKFTest(unittest.TestCase):
    def test_oblique_partial_wall_preserves_tangent_state_and_variance(self):
        ekf = PartialObservationEKF(None, Pose(0.275, 0.0, 0.0))
        # Strong off-diagonal cross-covariance between X and Y.
        cov0 = np.array(
            [
                [0.04**2, 0.0009, 0.0002],
                [0.0009, 0.05**2, -0.0001],
                [0.0002, -0.0001, math.radians(2.0) ** 2],
            ],
            dtype=float,
        )
        start = Pose(1.0, 2.0, 0.2)
        ekf.initialize(Odom(0.0, (1, 0, 0), Pose(0.0, 0.0, 0.0)), start, cov=cov0)

        theta_n = math.radians(37.0)
        normal = (math.cos(theta_n), math.sin(theta_n))
        tangent = np.array([-normal[1], normal[0], 0.0])
        u_normal = np.array([normal[0], normal[1], 0.0])

        var_t_before = float(tangent @ ekf.covariance @ tangent)
        var_n_before = float(u_normal @ ekf.covariance @ u_normal)

        # Even if raw matcher correction has a spurious tangent component (0.04 m),
        # partial update must project strictly onto the normal + yaw subspace.
        corr = Pose(
            0.025 * normal[0] + 0.040 * (-normal[1]),
            0.025 * normal[1] + 0.040 * normal[0],
            math.radians(1.0),
        )
        match = Match("accepted_partial", inliers=120, rms_m=0.010, correction=corr, wall_normal_xy=normal)
        res = ekf.update_from_match(match, 0.0, start, Pose(0.0, 0.0, 0.0))

        self.assertTrue(res.accepted)
        self.assertEqual(res.mode, "partial_wall")
        self.assertEqual(res.dof, 2)

        # Exact zero state update along tangent.
        applied = np.array([res.applied_delta.x, res.applied_delta.y, res.applied_delta.yaw])
        self.assertAlmostEqual(float(tangent @ applied), 0.0, places=12)
        # Nonzero positive update along normal.
        self.assertGreater(float(u_normal @ applied), 0.005)
        # Exact preservation of tangent variance, strict reduction of normal variance.
        var_t_after = float(tangent @ ekf.covariance @ tangent)
        var_n_after = float(u_normal @ ekf.covariance @ u_normal)
        self.assertAlmostEqual(var_t_after, var_t_before, places=12)
        self.assertLess(var_n_after, var_n_before)
        # Positive-definite symmetric covariance.
        eigvals = np.linalg.eigvalsh(ekf.covariance)
        self.assertTrue(np.all(eigvals > 0.0))

    def test_front_only_timber_match_preserves_y_and_yaw(self):
        ekf = PartialObservationEKF(None, Pose(0.0, -0.275, -math.pi / 2))
        start = Pose(2.0, 2.48, -math.pi / 2)
        ekf.initialize(Odom(0.0, (1, 0, 0), Pose(0.0, 0.0, 0.0)), start)
        cov_before = ekf.covariance

        match = TimberMatch(
            "accepted_partial",
            inliers=80,
            rms_m=0.008,
            correction=Pose(0.030, 0.0, 0.0),
            mode="front_only",
            constrained=(True, False, False),
            segments=("West:x+",),
        )
        res = ekf.update_from_match(match, 0.0, start, Pose(0.0, 0.0, 0.0))
        self.assertTrue(res.accepted)
        self.assertEqual(res.mode, "partial_axis")
        self.assertEqual(res.dof, 1)
        self.assertAlmostEqual(res.applied_delta.y, 0.0, places=12)
        self.assertAlmostEqual(res.applied_delta.yaw, 0.0, places=12)
        self.assertGreater(res.applied_delta.x, 0.01)
        self.assertAlmostEqual(ekf.covariance[1, 1], cov_before[1, 1], places=12)
        self.assertAlmostEqual(ekf.covariance[2, 2], cov_before[2, 2], places=12)
        self.assertLess(ekf.covariance[0, 0], cov_before[0, 0])

    def test_mahalanobis_gate_rejects_outliers_without_jump(self):
        cfg = EKFConfig(init_pos_std_m=0.015, init_yaw_std_rad=math.radians(0.8))
        ekf = PartialObservationEKF(None, Pose(0.275, 0.0, 0.0), config=cfg)
        start = Pose(1.0, 1.0, 0.0)
        ekf.initialize(Odom(0.0, (1, 0, 0), Pose(0.0, 0.0, 0.0)), start)
        cov_before = ekf.covariance

        # 150 mm sudden jump vs ~19 mm innovation std -> d^2 >> 12.84.
        outlier_full = Match("accepted", inliers=180, rms_m=0.010, correction=Pose(0.15, -0.08, 0.0))
        res = ekf.update_from_match(outlier_full, 0.0, start, Pose(0.0, 0.0, 0.0))
        self.assertFalse(res.accepted)
        self.assertEqual(res.reason, "mahalanobis_rejected")
        self.assertGreater(res.mahalanobis_sq, res.chi2_threshold)
        self.assertEqual(ekf.pose, start)
        np.testing.assert_allclose(ekf.covariance, cov_before)
        self.assertEqual(ekf.stats["rejected_mahalanobis"], 1)

        # Partial outlier (120 mm wall jump).
        outlier_partial = Match(
            "accepted_partial",
            inliers=120,
            rms_m=0.010,
            correction=Pose(0.0, 0.12, 0.0),
            wall_normal_xy=(0.0, 1.0),
        )
        res2 = ekf.update_from_match(outlier_partial, 0.0, start, Pose(0.0, 0.0, 0.0))
        self.assertFalse(res2.accepted)
        self.assertEqual(res2.reason, "mahalanobis_rejected")
        self.assertEqual(ekf.pose, start)

    def test_quality_gate_rejects_high_rms_and_low_inliers(self):
        ekf = PartialObservationEKF(None, Pose(0.275, 0.0, 0.0))
        start = Pose(0.0, 0.0, 0.0)
        ekf.initialize(Odom(0.0, (1, 0, 0), start), start)

        bad_rms = Match("accepted", inliers=100, rms_m=0.050, correction=Pose(0.01, 0.0, 0.0))
        res = ekf.update_from_match(bad_rms, 0.0, start, start)
        self.assertFalse(res.accepted)
        self.assertEqual(res.reason, "quality_rejected")

        few_inliers = Match("accepted", inliers=10, rms_m=0.010, correction=Pose(0.01, 0.0, 0.0))
        res2 = ekf.update_from_match(few_inliers, 0.0, start, start)
        self.assertFalse(res2.accepted)
        self.assertEqual(res2.reason, "quality_rejected")

    def test_gyro_odom_prediction_fusion_and_sign(self):
        # Verify robot_constants.json imu_link Z inversion.
        self.assertEqual(imu_gyro_z_to_base(1.0), -1.0)

        cfg = EKFConfig(gyro_weight=1.0)
        ekf = PartialObservationEKF(None, Pose(0.275, 0.0, 0.0), config=cfg)
        ekf.initialize(Odom(0.0, (1, 0, 0), Pose(0.0, 0.0, 0.0)), Pose(0.0, 0.0, 0.0))

        # True robot rotates at +0.5 rad/s while odom yaw falsely stays at 0.
        for k in range(1, 51):
            t = k * 0.02
            ekf.add_gyro(GyroSample(t - 0.02, 0.5))
            ekf.add_gyro(GyroSample(t, 0.5))
            ekf.add_odom(Odom(t, (1, 0, 0), Pose(0.0, 0.0, 0.0)))

        self.assertAlmostEqual(ekf.pose.yaw, 0.5, places=3)
        self.assertGreater(ekf.stats["gyro_fused_predictions"], 40)

    def test_corridor_end_to_end_converges_normal_and_yaw_without_along_drift(self):
        matcher = _corridor_matcher(length=10.0, width=1.6, resolution=0.02)
        mount = Pose(0.275, 0.0, 0.0)
        cfg = EKFConfig(init_pos_std_m=0.06, init_yaw_std_rad=math.radians(4.0))
        ekf = PartialObservationEKF(matcher, mount, config=cfg)

        start = Pose(-0.8, 0.12, 0.05)
        # Initial error: +80 mm along X (unobserved), -50 mm along Y (observed), +3 deg yaw.
        biased = Pose(start.x + 0.08, start.y - 0.05, start.yaw + math.radians(3.0))
        odom_T_map = biased.compose(start.inverse())
        ekf.initialize(Odom(0.0, (1, 0, 0), biased), biased)

        def truth_at(t):
            return Pose(start.x + 0.6 * t, start.y, start.yaw)

        rng = np.random.default_rng(42)
        tick = 0
        for i in range(1, 21):
            t_scan = i * 0.05
            while tick * 0.01 < t_scan:
                tick += 1
                now = tick * 0.01
                ekf.add_odom(Odom(now, (1, 0, 0), odom_T_map.compose(truth_at(now))))
            scan = _corridor_scan(t_scan, truth_at(t_scan), mount, noise_std=0.003, rng=rng)
            match = ekf.match_scan(scan, tick * 0.01)
            self.assertEqual(match.reason, "accepted_partial")

        est = ekf.estimate(tick * 0.01)
        ref = truth_at(tick * 0.01)
        self.assertEqual(est.status, "partially_localized")
        # Observed Y and yaw converge tightly.
        self.assertLess(abs(est.map_T_base.y - ref.y), 0.008)
        self.assertLess(abs(math.degrees(est.map_T_base.yaw - ref.yaw)), 0.3)
        # Unobserved X stays at initial +80 mm offset (zero spurious drift from parallel walls).
        self.assertLess(abs((est.map_T_base.x - ref.x) - 0.08), 0.002)

    def test_generation_change_and_gap_handling(self):
        ekf = PartialObservationEKF(None, Pose(0.275, 0.0, 0.0))
        ekf.initialize(Odom(0.0, (1, 0, 0), Pose(0.0, 0.0, 0.0)), Pose(1.0, 2.0, 0.0))
        self.assertTrue(ekf.add_odom(Odom(0.01, (1, 0, 0), Pose(0.01, 0.0, 0.0))))
        # Gap > 50 ms clears match and inflates covariance.
        cov_before_gap = ekf.covariance[0, 0]
        self.assertTrue(ekf.add_odom(Odom(0.20, (1, 0, 0), Pose(0.05, 0.0, 0.0))))
        self.assertGreater(ekf.covariance[0, 0], cov_before_gap)
        # Generation change invalidates filter until re-initialized.
        self.assertFalse(ekf.add_odom(Odom(0.21, (2, 0, 0), Pose(0.05, 0.0, 0.0))))
        self.assertEqual(ekf.estimate(0.21).status, "needs_initialization")

    def test_anti_lockout_recovers_persistent_drift_but_rejects_noisy_outliers(self):
        cfg = EKFConfig(
            init_pos_std_m=0.015,
            init_yaw_std_rad=math.radians(0.8),
            lockout_streak=4,
            lockout_consistency_m=0.025,
            lockout_inflate_factor=4.0,
        )
        ekf = PartialObservationEKF(None, Pose(0.275, 0.0, 0.0), config=cfg)
        start = Pose(1.0, 1.0, 0.0)
        ekf.initialize(Odom(0.0, (1, 0, 0), Pose(0.0, 0.0, 0.0)), start)

        # Inconsistent random outlier burst (5 scans) must never trigger recovery.
        for dx, dy in ((0.18, 0.0), (-0.15, 0.12), (0.05, -0.17), (0.20, 0.10), (-0.12, -0.14)):
            m = Match("accepted", inliers=150, rms_m=0.010, correction=Pose(dx, dy, 0.0))
            res = ekf.update_from_match(m, 0.0, start, Pose(0.0, 0.0, 0.0))
            self.assertFalse(res.accepted)
        self.assertEqual(ekf.stats["lockout_recoveries"], 0)
        self.assertEqual(ekf.pose, start)

        # Persistent consistent drift (+100 mm) across consecutive low-RMS scans triggers smooth re-lock.
        ekf._rejected_streak.clear()
        accepted_any = False
        for i in range(10):
            pred = ekf.pose
            err_x = (start.x + 0.10) - pred.x
            m = Match("accepted", inliers=150, rms_m=0.008, correction=Pose(err_x, 0.0, 0.0))
            res = ekf.update_from_match(m, 0.0, pred, Pose(0.0, 0.0, 0.0))
            if res.accepted:
                accepted_any = True
        self.assertTrue(accepted_any)
        self.assertGreaterEqual(ekf.stats["lockout_recoveries"], 1)
        self.assertLess(abs(ekf.pose.x - (start.x + 0.10)), 0.025)

    def test_step_slew_cap_prevents_large_single_step_jump(self):
        cfg = EKFConfig(
            init_pos_std_m=0.10,
            init_yaw_std_rad=math.radians(5.0),
            max_step_pos_m=0.030,
            max_step_yaw_rad=math.radians(2.0),
        )
        ekf = PartialObservationEKF(None, Pose(0.275, 0.0, 0.0), config=cfg)
        start = Pose(0.0, 0.0, 0.0)
        ekf.initialize(Odom(0.0, (1, 0, 0), start), start)
        m = Match("accepted", inliers=200, rms_m=0.008, correction=Pose(0.12, 0.0, math.radians(4.0)))
        res = ekf.update_from_match(m, 0.0, start, start)
        self.assertTrue(res.accepted)
        step_xy = math.hypot(res.applied_delta.x, res.applied_delta.y)
        self.assertLessEqual(step_xy, 0.030 + 1e-9)
        self.assertLessEqual(abs(res.applied_delta.yaw), math.radians(2.0) + 1e-9)
        self.assertTrue(np.all(np.linalg.eigvalsh(ekf.covariance) > 0.0))


if __name__ == "__main__":
    unittest.main()
