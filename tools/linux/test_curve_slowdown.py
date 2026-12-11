"""Regression checks for the optional trajectory clock and curve speed reduction."""
import math
from types import SimpleNamespace
import unittest

from path_planner import CURVE_SLOWDOWN_MIN_SCALE, build_plan, plan_from_dict, preset_spec
from trajectory_follower import TrajectoryFollower, TrajectoryStop


def pose(x_m=0.0, y_m=0.0):
    return SimpleNamespace(x_mm=x_m * 1000, y_mm=y_m * 1000, yaw_deg=0.0, validity=3)


class CurveSlowdownTest(unittest.TestCase):
    def setUp(self):
        self.spec = preset_spec('nonstop_box')
        self.trajectory = plan_from_dict(self.spec)
        self.follower = TrajectoryFollower(self.trajectory, {'curve_slowdown': True})
        self.follower.start(pose())

    def test_only_outward_error_slows_the_active_clock(self):
        traj = self.trajectory
        t = max(
            (traj.duration_s * i / 500 for i in range(1, 500)),
            key=lambda t: traj.sample(t).curvature,
        )
        ref = traj.sample(t)
        self.assertGreater(ref.curvature, 0.25)
        self.follower.update(t, pose(ref.x_m, ref.y_m))
        dt = 0.01
        for step in range(1, 31):
            ref = traj.sample(t + step * dt)
            inside = pose(ref.x_m - 0.07 * ref.ty, ref.y_m + 0.07 * ref.tx)
            self.follower.update(t + step * dt, inside)
        self.assertEqual(self.follower.last['curve_speed_scale'], 1.0)
        for step in range(31, 61):
            phase = self.follower.last['phase_s']
            ref = traj.sample(phase)
            outside = pose(ref.x_m + 0.09 * ref.ty, ref.y_m - 0.09 * ref.tx)
            self.follower.update(t + step * dt, outside)
        self.assertLess(self.follower.last['curve_speed_scale'], 0.90)
        self.assertGreaterEqual(self.follower.last['curve_speed_scale'], CURVE_SLOWDOWN_MIN_SCALE)
        self.assertLess(self.follower.last['phase_s'], t + 60 * dt - 0.02)
        self.follower.start(pose())
        self.follower.update(0.0, pose())
        self.assertEqual(self.follower.last['curve_speed_scale'], 1.0)
        self.assertEqual(self.follower.last['phase_s'], 0.0)

    def test_guard_still_stops_on_large_deviation(self):
        with self.assertRaisesRegex(TrajectoryStop, 'position error'):
            self.follower.update(0.0, pose(0.2))

    def test_along_track_lag_alone_does_not_slow(self):
        traj = self.trajectory
        for step in range(1, math.floor(traj.duration_s / 0.01)):
            elapsed = step * 0.01
            ref = traj.sample(max(0.0, elapsed - 0.15))
            self.follower.update(elapsed, pose(ref.x_m, ref.y_m))
            self.assertEqual(self.follower.last['curve_speed_scale'], 1.0)

    def test_planner_allows_for_slower_reference(self):
        self.spec['follower']['curve_slowdown'] = True
        plan = build_plan(self.spec, pre_rest_s=0.0)
        self.assertGreater(plan['steps'][0]['seconds'], self.trajectory.duration_s / CURVE_SLOWDOWN_MIN_SCALE + 1)


if __name__ == '__main__':
    unittest.main()
