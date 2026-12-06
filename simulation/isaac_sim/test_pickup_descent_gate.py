import math
import unittest

import numpy as np

from pickup_descent_gate import (REASONS, DescentGate, GateResult, Odom, OdomBall, Pose,
                                 control_pose, hold_balls_in_odom, interpolate_odom_pose,
                                 nozzle_in_odom, pose_matrix, relative_speed,
                                 suction_target_in_base)

GEN = (1, 0, 0)
OTHER = (2, 0, 0)
BALL = np.array([.30, -.10, .0325])


def moving_history(start=0., stop=.5, dt=.01, v=(.2, .05), omega=.4, generation=GEN):
    """Odometry of a base moving at constant body-independent odom velocity."""
    out = []
    for t in np.arange(start, stop + dt/2, dt):
        out.append(Odom(float(t), generation, Pose(v[0]*t, v[1]*t, omega*t)))
    return out


class InterpolationTest(unittest.TestCase):
    def test_linear_within_generation(self):
        history = [Odom(0., GEN, Pose(0., 0., math.pi - .1)),
                   Odom(.01, GEN, Pose(.01, -.02, -math.pi + .1))]
        pose = interpolate_odom_pose(history, .0025)
        self.assertAlmostEqual(pose.x, .0025)
        self.assertAlmostEqual(pose.y, -.005)
        # Heading crosses ±pi through the short way.
        self.assertAlmostEqual(math.remainder(pose.yaw - (math.pi - .05), math.tau), 0.)
        self.assertEqual(interpolate_odom_pose(history, .01), history[1].pose)

    def test_generation_mismatch_rejected(self):
        history = [Odom(0., GEN, Pose(0., 0., 0.)), Odom(.01, OTHER, Pose(.01, 0., 0.))]
        self.assertIsNone(interpolate_odom_pose(history, .005))
        self.assertIsNone(interpolate_odom_pose(history, .005, GEN))
        self.assertIsNone(interpolate_odom_pose(history, 0., OTHER))

    def test_out_of_range_not_extrapolated(self):
        history = moving_history(0., .05)
        self.assertIsNone(interpolate_odom_pose(history, -.001))
        self.assertIsNone(interpolate_odom_pose(history, .0501))
        self.assertIsNone(interpolate_odom_pose([], .0))

    def test_invalid_pose_rejected(self):
        history = [Odom(0., GEN, Pose(0., 0., 0.)), Odom(.01, GEN, None),
                   Odom(.02, GEN, Pose(.02, 0., 0.))]
        self.assertIsNone(interpolate_odom_pose(history, .005))
        self.assertIsNone(interpolate_odom_pose(history, .01))
        self.assertIsNone(interpolate_odom_pose(history, .015))


class ControlTargetTest(unittest.TestCase):
    def setUp(self):
        self.history = moving_history()
        self.ball = OdomBall(BALL, .2, GEN)

    def truth(self, t):
        pose = Pose(.2*t, .05*t, .4*t)
        return pose, pose_matrix(pose)

    def expected_base_xy(self, pose):
        return (np.linalg.inv(pose_matrix(pose)) @ np.r_[BALL[:3], 1.])[:2]

    def test_target_follows_base_motion(self):
        t_ctrl = .5
        pose, _ = self.truth(t_ctrl)
        np.testing.assert_allclose(suction_target_in_base(self.ball, self.history, t_ctrl),
                                   self.expected_base_xy(pose), atol=1e-9)
        # Prediction beyond the last sample reuses predict_odom_pose (here, 20 ms ahead).
        ahead = suction_target_in_base(self.ball, self.history, t_ctrl + .02)
        np.testing.assert_allclose(ahead, self.expected_base_xy(self.truth(.52)[0]), atol=2e-4)

    def test_latency_and_drift_injection(self):
        t_ctrl = .5
        delayed = suction_target_in_base(self.ball, self.history, t_ctrl, latency_s=.05)
        np.testing.assert_allclose(delayed, self.expected_base_xy(self.truth(.45)[0]), atol=1e-9)
        drift = Pose(.004, -.003, 0.)
        drifted = suction_target_in_base(self.ball, self.history, t_ctrl, drift=drift)
        pose, _ = self.truth(t_ctrl)
        shifted = Pose(pose.x + .004, pose.y - .003, pose.yaw)
        np.testing.assert_allclose(drifted, self.expected_base_xy(shifted), atol=1e-9)

    def test_generation_change_or_invalid_is_stale(self):
        changed = self.history + [Odom(.51, OTHER, Pose(0., 0., 0.))]
        self.assertIsNone(suction_target_in_base(self.ball, changed, .51))
        invalid = self.history + [Odom(.51, GEN, None)]
        self.assertIsNone(suction_target_in_base(self.ball, invalid, .51))
        self.assertIsNone(control_pose(self.history, -.01, GEN))

    def test_nozzle_in_odom(self):
        pose = Pose(1., 2., math.pi/2)
        np.testing.assert_allclose(nozzle_in_odom((.1, 0.), pose), (1., 2.1), atol=1e-12)


class CameraHoldTest(unittest.TestCase):
    def test_exposure_pose_holds_ball_in_odom(self):
        from keyboard_arm import KeyboardArm
        from pickup_braking_trials import BALLS, camera_frame
        from upper_motion import DEFAULT_ASSET, DEFAULT_URDF, LINKS

        body = KeyboardArm(DEFAULT_URDF, DEFAULT_ASSET).body
        q = [np.deg2rad(-270), .186, .26, 0.]
        base_T_link = body.world(q)[LINKS[-2]].copy()
        base_T_link[2, 3] += .0338
        history = [Odom(.90, GEN, Pose(0., -.95, -.02)), Odom(1.10, GEN, Pose(0., -.85, .02))]
        pose = interpolate_odom_pose(history, 1.)
        odom_T_link = pose_matrix(pose) @ base_T_link
        frame, _ = camera_frame(odom_T_link, 1.)
        held = hold_balls_in_odom(frame.rgb, 1., base_T_link, history, 'red', .0325)
        self.assertEqual(len(held), 2)
        for ball in held:
            self.assertEqual((ball.stamp, ball.generation), (1., GEN))
        for target in BALLS:
            self.assertTrue(any(np.linalg.norm(b.position - target) <= .003 for b in held))
        # Exposure outside the odometry history is not extrapolated.
        self.assertIsNone(hold_balls_in_odom(frame.rgb, 1.2, base_T_link, history, 'red', .0325))
        mixed = [history[0], Odom(1.10, OTHER, history[1].pose)]
        self.assertIsNone(hold_balls_in_odom(frame.rgb, 1., base_T_link, mixed, 'red', .0325,
                                             generation=GEN))


class RelativeSpeedTest(unittest.TestCase):
    def test_least_squares_slope(self):
        t = np.arange(11)*.01
        offsets = np.column_stack((.003 + .01*t, -.02*t))
        self.assertAlmostEqual(relative_speed(t, offsets), math.hypot(.01, .02))
        # Alternating ±0.5 mm noise: first difference ~0.1 m/s, LSQ slope stays small.
        noisy = offsets + np.where(np.arange(11) % 2, .0005, -.0005)[:, None]*[1, 0]
        self.assertGreater(np.linalg.norm(noisy[1]-noisy[0])/.01, .09)
        self.assertLess(relative_speed(t, noisy), .03)
        self.assertIsNone(relative_speed(t[:2], offsets[:2]))


class DescentGateTest(unittest.TestCase):
    def setUp(self):
        self.gate = DescentGate(vel_tol_mps=.02)
        self.ball = np.array([.3, .1, .0325])

    def run_ticks(self, gate, ticks, *, start=0., camera_ticks=5, lag=.03, nozzle=None,
                  matches=None, clearance=.01):
        """100 Hz control with a 20 Hz camera; stamps lag by ``lag``."""
        results = []
        for k in range(ticks):
            now = start + k*.01
            frame = (k // camera_ticks) * camera_ticks
            stamp = start + frame*.01 - lag
            new = k % camera_ticks == 0
            xy = self.ball[:2] if nozzle is None else nozzle(now)
            results.append(gate.update(now, stamp, new,
                                       [self.ball] if matches is None else matches,
                                       xy, clearance))
        return results

    def test_vel_tol_required(self):
        with self.assertRaises(TypeError):
            DescentGate()

    def test_20hz_camera_100hz_control_permits_after_hold(self):
        results = self.run_ticks(self.gate, 12)
        self.assertEqual([r.reason for r in results[:10]], ['holding']*10)
        self.assertEqual(results[10], GateResult(True, 'ok', results[10].held_s))
        self.assertAlmostEqual(results[10].held_s, .10)
        self.assertTrue(results[11].permit)

    def test_held_frame_ages_out(self):
        # Camera stops after the first frame: the held stamp must not be refreshed.
        gate = DescentGate(vel_tol_mps=.02)
        results = [gate.update(k*.01, 0., k == 0, [self.ball], self.ball[:2], .01)
                   for k in range(13)]
        self.assertEqual(results[9].reason, 'holding')  # age 0.09 s
        self.assertEqual(results[11], GateResult(False, 'stale', 0.))  # age 0.11 s
        self.assertEqual(results[12].reason, 'stale')

    def test_future_stamp_is_stale(self):
        self.assertEqual(self.gate.update(0., .001, True, [self.ball], self.ball[:2], .01).reason,
                         'stale')

    def test_duplicate_or_regressed_new_frame(self):
        self.run_ticks(self.gate, 3)
        self.assertEqual(self.gate.update(.03, -.03, True, [self.ball], self.ball[:2], .01),
                         GateResult(False, 'non_monotonic', 0.))
        self.assertEqual(self.gate.update(.04, -.04, False, [self.ball], self.ball[:2], .01).reason,
                         'non_monotonic')
        self.assertEqual(self.gate.update(.05, .02, True, [self.ball], self.ball[:2], .01).reason,
                         'holding')

    def test_control_time_non_monotonic_and_gap(self):
        self.run_ticks(self.gate, 3)
        self.assertEqual(self.gate.update(.02, -.03, False, [self.ball], self.ball[:2], .01).reason,
                         'non_monotonic')
        self.assertEqual(self.gate.update(.0501, -.03, False, [self.ball], self.ball[:2], .01),
                         GateResult(False, 'gap', 0.))
        self.assertEqual(self.gate.update(.06, .05, True, [self.ball], self.ball[:2], .01),
                         GateResult(False, 'holding', 0.))

    def test_match_and_clearance_reasons(self):
        cases = [(dict(matches=[]), 'no_match'),
                 (dict(matches=[self.ball, self.ball + .01]), 'ambiguous'),
                 (dict(clearance=None), 'clearance'),
                 (dict(clearance=-.001), 'clearance')]
        for kwargs, reason in cases:
            with self.subTest(reason=reason):
                gate = DescentGate(vel_tol_mps=.02, min_margin_m=0.)
                self.assertEqual(self.run_ticks(gate, 1, **kwargs)[0],
                                 GateResult(False, reason, 0.))
        gate = DescentGate(vel_tol_mps=.02, min_margin_m=.005)
        self.assertEqual(self.run_ticks(gate, 1, clearance=.004)[0].reason, 'clearance')

    def test_position_error(self):
        result = self.run_ticks(self.gate, 1, nozzle=lambda t: self.ball[:2] + [.0051, 0.])[0]
        self.assertEqual(result, GateResult(False, 'pos_error', 0.))
        accepts_odom_ball = self.gate.update(.01, -.03, False, [OdomBall(self.ball, -.03, GEN)],
                                             self.ball[:2] + [.0049, 0.], .01)
        self.assertEqual(accepts_odom_ball.reason, 'holding')

    def test_relative_speed_from_nozzle_minus_ball(self):
        # 3 cm/s drift stays inside 5 mm for the first ticks but exceeds vel_tol.
        results = self.run_ticks(self.gate, 5, nozzle=lambda t: self.ball[:2] + [.03*t - .004, 0.])
        self.assertEqual([r.reason for r in results[:2]], ['holding']*2)
        self.assertEqual(results[2], GateResult(False, 'rel_speed', 0.))
        slow = DescentGate(vel_tol_mps=.02)
        results = self.run_ticks(slow, 11, nozzle=lambda t: self.ball[:2] + [.01*t - .004, 0.])
        self.assertTrue(results[10].permit)

    def test_not_latched_and_timer_resets(self):
        results = self.run_ticks(self.gate, 11)
        self.assertTrue(results[-1].permit)
        lost = self.gate.update(.11, .07, False, [], self.ball[:2], .01)
        self.assertEqual(lost, GateResult(False, 'no_match', 0.))
        back = self.gate.update(.12, .07, False, [self.ball], self.ball[:2], .01)
        self.assertEqual(back, GateResult(False, 'holding', 0.))

    def test_all_reason_codes_covered(self):
        self.assertEqual(len(REASONS), 10)
        self.assertEqual(set(REASONS), {'ok', 'holding', 'pos_error', 'rel_speed', 'stale',
                                        'non_monotonic', 'no_match', 'ambiguous', 'clearance',
                                        'gap'})


if __name__ == '__main__':
    unittest.main()
