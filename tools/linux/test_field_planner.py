import math
import unittest
from unittest.mock import patch

from field_planner import (
    PRESETS, CircleObstacle, FieldMap, PathPlanningError, RectObstacle,
    plan_trajectory, plan_waypoints,
)
from path_planner import PathConstraints, TimeOptimalTrajectory, Waypoint


class FieldMapTest(unittest.TestCase):
    def test_wall_buffer_and_contact(self):
        field = FieldMap((0, 4, 0, 3))
        self.assertFalse(field.is_point_free(0.35, 1))
        self.assertFalse(field.is_point_free(2, 2.65))
        self.assertTrue(field.is_point_free(0.351, 1))
        self.assertFalse(field.is_segment_free((0.1, 1), (2, 1)))

    def test_rectangle_round_expansion_and_segment_crossing(self):
        field = FieldMap((0, 4, 0, 4), (RectObstacle(1, 2, 1, 2, 'box'),))
        self.assertFalse(field.is_point_free(0.75, 1.5))
        self.assertTrue(field.is_point_free(0.70, 0.70))
        self.assertFalse(field.is_segment_free((0.5, 1.5), (3, 1.5)))
        self.assertFalse(field.is_segment_free((0.5, 0.65), (3, 0.65)))
        self.assertTrue(field.is_segment_free((0.5, 0.64), (3, 0.64)))

    def test_circle_tangency_and_segment_crossing(self):
        field = FieldMap((0, 4, 0, 4), (CircleObstacle(2, 2, 0.25, 'post'),))
        self.assertFalse(field.is_point_free(2, 2.6))
        self.assertFalse(field.is_segment_free((1, 2.6), (3, 2.6)))
        self.assertFalse(field.is_segment_free((1, 2), (3, 2)))
        self.assertTrue(field.is_segment_free((1, 2.601), (3, 2.601)))

    def test_json_round_trip(self):
        field = FieldMap((0, 4, 0, 3), (
            RectObstacle(1, 2, 1, 2, '箱'), CircleObstacle(3, 1, 0.1, 'post'),
        ), robot_radius_m=0.2, margin_m=0.1)
        self.assertEqual(FieldMap.from_json(field.to_json()), field)


class FieldPlanningTest(unittest.TestCase):
    def test_empty_field_uses_exact_endpoints_and_yaw(self):
        field = FieldMap((0, 4, 0, 3))
        waypoints = plan_waypoints(field, (0.41, 0.63), (2.38, 1.27),
                                   start_yaw_deg=170, goal_yaw_deg=-170)
        self.assertEqual([(w.x_m, w.y_m, w.yaw_deg) for w in waypoints],
                         [(0.41, 0.63, 170), (2.38, 1.27, 190)])

    def test_obstacle_detour_has_no_redundant_vertices(self):
        field = FieldMap((0, 4, 0, 3), (RectObstacle(1.6, 2.4, 1, 2),))
        waypoints = plan_waypoints(field, (0.5, 1.5), (3.5, 1.5))
        points = [(w.x_m, w.y_m) for w in waypoints]
        self.assertGreater(len(points), 2)
        self.assertTrue(all(field.is_segment_free(a, b) for a, b in zip(points, points[1:])))
        self.assertFalse(any(field.is_segment_free(a, c) for a, c in zip(points, points[2:])))

    def test_invalid_endpoints_and_blocked_route(self):
        field = FieldMap((0, 4, 0, 3), (RectObstacle(1.8, 2.2, 0, 3),))
        for start, goal, error in [
            ((2, 1), (3, 1), 'start'), ((1, 1), (2, 1), 'goal'),
            ((1, 1), (3, 1), 'no collision-free route'),
        ]:
            with self.subTest(start=start, goal=goal):
                with self.assertRaisesRegex(PathPlanningError, error):
                    plan_waypoints(field, start, goal)

    def test_presets_preserve_clearance_and_trajectory_constraints(self):
        for name, (field, start, goal) in PRESETS.items():
            with self.subTest(preset=name):
                trajectory = plan_trajectory(field, start, goal)
                limits = trajectory.constraints
                self.assertIsInstance(limits, PathConstraints)
                self.assertGreater(len(trajectory.path.waypoints), 2)
                self.assertTrue(any(0 < c.effective_radius_m for c in trajectory.path.corner_infos))
                first = trajectory.sample(0)
                last = trajectory.sample(trajectory.duration_s)
                for sample, pose in ((first, start), (last, goal)):
                    self.assertAlmostEqual(sample.x_m, pose[0])
                    self.assertAlmostEqual(sample.y_m, pose[1])
                    self.assertAlmostEqual(math.remainder(sample.yaw_deg - pose[2], 360), 0)
                    self.assertEqual(sample.speed_mps, 0)
                for i in range(5001):
                    sample = trajectory.sample(trajectory.duration_s * i / 5000)
                    self.assertGreater(field.clearance_m(sample.x_m, sample.y_m), 0)
                    self.assertLessEqual(sample.speed_mps, limits.v_max_mps + 1e-8)
                    self.assertLessEqual(abs(sample.omega_rad_s), limits.omega_max_rad_s + 1e-8)
                    lateral = sample.speed_mps ** 2 * abs(sample.curvature)
                    self.assertLessEqual(lateral, limits.a_lat_max_mps2 + 1e-3)
                for v0, v1, t0, t1 in zip(trajectory.v_grid, trajectory.v_grid[1:],
                                          trajectory.t_grid, trajectory.t_grid[1:]):
                    self.assertGreater(t1, t0)
                    accel = (v1 - v0) / (t1 - t0)
                    self.assertLessEqual(accel, limits.a_acc_mps2 + 1e-8)
                    self.assertGreaterEqual(accel, -limits.a_dec_mps2 - 1e-8)

    def test_unsafe_fillet_is_reduced(self):
        field = FieldMap((-1, 2, -1, 2), (CircleObstacle(0.85, 0.15, 0.05),),
                         robot_radius_m=0, margin_m=0)
        route = [Waypoint(0, 0), Waypoint(1, 0), Waypoint(1, 1)]
        original = TimeOptimalTrajectory(route, PathConstraints(default_corner_radius_m=0.5))
        self.assertFalse(field.is_point_free(*original.path.eval(original.path.waypoint_s[1])[:2]))
        with patch('field_planner.plan_waypoints', return_value=route):
            trajectory = plan_trajectory(field, (0, 0, 0), (1, 1, 0),
                                         default_corner_radius_m=0.5)
        self.assertEqual(trajectory.path.waypoints[1].corner_radius_m, 0.25)
        for i in range(1001):
            sample = trajectory.sample(trajectory.duration_s * i / 1000)
            self.assertTrue(field.is_point_free(sample.x_m, sample.y_m))


if __name__ == '__main__':
    unittest.main()
