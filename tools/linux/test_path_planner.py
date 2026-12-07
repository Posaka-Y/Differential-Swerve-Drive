import json
import math
import os
import tempfile
import unittest

from path_planner import (
    DEFAULT_BRIDGE_SO,
    PRESETS,
    PathConstraints,
    TimeOptimalTrajectory,
    Waypoint,
    build_plan,
    check_trajectory_rc_bridge,
    main as cli_main,
    plan_from_dict,
    preset_spec,
)


class PathPlannerTest(unittest.TestCase):
    def test_fillet_geometry_continuity_and_inside_bounds(self):
        wps = [
            Waypoint(0.0, 0.0, 0.0),
            Waypoint(1.0, 0.0, 0.0),
            Waypoint(1.0, 1.0, 0.0),
        ]
        c = PathConstraints(default_corner_radius_m=0.20)
        traj = TimeOptimalTrajectory(wps, c, ds_m=0.002)
        path = traj.path

        # Expected arc length: (1 - 0.2) + (pi/2 * 0.2) + (1 - 0.2)
        expected_len = 1.6 + 0.5 * math.pi * 0.20
        self.assertAlmostEqual(path.total_length_m, expected_len, places=6)

        # Tangent continuity and staying inside [0, 1] x [0, 1] without overshooting corners
        prev_tx, prev_ty = None, None
        for k in range(1001):
            s = path.total_length_m * (k / 1000.0)
            x, y, tx, ty, kappa = path.eval(s)
            self.assertAlmostEqual(math.hypot(tx, ty), 1.0, places=9)
            self.assertGreaterEqual(x, -1e-9)
            self.assertLessEqual(x, 1.0 + 1e-9)
            self.assertGreaterEqual(y, -1e-9)
            self.assertLessEqual(y, 1.0 + 1e-9)
            # Corner region x + y <= 1.0? No, for (0,0)->(1,0)->(1,1) interior is x >= y!
            self.assertGreaterEqual(x + 1e-9, y)
            if prev_tx is not None:
                self.assertGreater(tx * prev_tx + ty * prev_ty, 0.995)
            prev_tx, prev_ty = tx, ty
            if 0.8 + 1e-4 < s < 0.8 + 0.5 * math.pi * 0.20 - 1e-4:
                self.assertAlmostEqual(kappa, 1.0 / 0.20, places=6)

    def test_corner_radius_clamps_to_half_adjacent_edge_and_stays_inside(self):
        # Edges are 0.50 m, request radius 0.45 m (> 0.25 m half-edge)
        wps = [
            Waypoint(0.0, 0.0, 0.0),
            Waypoint(-0.50, 0.0, 0.0),
            Waypoint(-0.50, 0.50, 0.0),
            Waypoint(0.0, 0.50, 0.0),
        ]
        c = PathConstraints(default_corner_radius_m=0.45)
        traj = TimeOptimalTrajectory(wps, c)
        infos = traj.path.corner_infos
        self.assertTrue(all(info.clamped for info in infos))
        for info in infos:
            self.assertLessEqual(info.effective_radius_m, 0.25 + 1e-9)
            self.assertLessEqual(info.trim_distance_m, 0.25 + 1e-9)
        b = traj.bounds()
        self.assertGreaterEqual(b['min_x_m'], -0.50 - 1e-9)
        self.assertLessEqual(b['max_x_m'], 0.0 + 1e-9)
        self.assertGreaterEqual(b['min_y_m'], 0.0 - 1e-9)
        self.assertLessEqual(b['max_y_m'], 0.50 + 1e-9)

    def test_hairpin_180_reversal_stops_safely_at_vertex(self):
        wps = [
            Waypoint(0.0, 0.0, 0.0),
            Waypoint(-1.0, 0.0, 0.0),
            Waypoint(0.0, 0.0, 0.0),
        ]
        traj = TimeOptimalTrajectory(wps, PathConstraints(default_corner_radius_m=0.15))
        self.assertAlmostEqual(traj.path.total_length_m, 2.0, places=6)
        # Find minimum speed near midpoint s=1.0
        mid_speeds = [
            traj.sample(traj.duration_s * k / 200.0).speed_mps
            for k in range(80, 121)
        ]
        self.assertLess(min(mid_speeds), 0.05)

    def test_kinematic_constraints_satisfied_at_all_times(self):
        wps = [
            Waypoint(0.0, 0.0, 0.0),
            Waypoint(-1.2, 0.0, 0.0),
            Waypoint(-1.2, 0.6, 60.0),
            Waypoint(-0.6, 0.6, 120.0),
            Waypoint(-0.6, 0.0, 0.0),
            Waypoint(0.0, 0.0, 0.0),
        ]
        c = PathConstraints(
            v_max_mps=0.55,
            a_acc_mps2=0.70,
            a_dec_mps2=0.50,
            a_lat_max_mps2=0.65,
            omega_max_rad_s=1.40,
            default_corner_radius_m=0.15,
        )
        traj = TimeOptimalTrajectory(wps, c, ds_m=0.005)
        self.assertEqual(traj.sample(0.0).speed_mps, 0.0)
        self.assertEqual(traj.sample(traj.duration_s).speed_mps, 0.0)

        dt = 0.002
        n = int(math.ceil(traj.duration_s / dt))
        prev = traj.sample(0.0)
        int_x, int_y, int_yaw = prev.x_m, prev.y_m, prev.yaw_deg
        for k in range(1, n + 1):
            t = min(k * dt, traj.duration_s)
            cur = traj.sample(t)
            step_dt = t - prev.t_s
            self.assertGreaterEqual(cur.speed_mps, -1e-9)
            self.assertLessEqual(cur.speed_mps, c.v_max_mps + 1e-6)
            a_lat = cur.speed_mps ** 2 * abs(cur.curvature)
            self.assertLessEqual(a_lat, c.a_lat_max_mps2 + 1e-5)
            self.assertLessEqual(abs(cur.omega_rad_s), c.omega_max_rad_s + 1e-5)
            if step_dt > 1e-9:
                accel = (cur.speed_mps - prev.speed_mps) / step_dt
                self.assertLessEqual(accel, c.a_acc_mps2 + 0.02)
                self.assertGreaterEqual(accel, -c.a_dec_mps2 - 0.02)
                int_x += 0.5 * (prev.vx_mps + cur.vx_mps) * step_dt
                int_y += 0.5 * (prev.vy_mps + cur.vy_mps) * step_dt
                int_yaw += math.degrees(0.5 * (prev.omega_rad_s + cur.omega_rad_s) * step_dt)
            prev = cur

        end = traj.sample(traj.duration_s)
        self.assertAlmostEqual(int_x, end.x_m, places=3)
        self.assertAlmostEqual(int_y, end.y_m, places=3)
        self.assertAlmostEqual(int_yaw, end.yaw_deg, places=2)
        self.assertAlmostEqual(end.x_m, 0.0, places=6)
        self.assertAlmostEqual(end.y_m, 0.0, places=6)
        self.assertAlmostEqual(end.yaw_deg, 0.0, places=6)

    def test_presets_close_and_pass_cpp_rc_targets_bridge(self):
        self.assertTrue(DEFAULT_BRIDGE_SO.exists(), f'missing {DEFAULT_BRIDGE_SO}')
        for name in PRESETS:
            with self.subTest(preset=name):
                plan = build_plan(name)
                traj = plan_from_dict(plan['trajectory'])
                start = traj.sample(0.0)
                end = traj.sample(traj.duration_s)
                self.assertAlmostEqual(math.hypot(end.x_m - start.x_m, end.y_m - start.y_m), 0.0, places=6)
                self.assertAlmostEqual(math.remainder(end.yaw_deg - start.yaw_deg, 360.0), 0.0, places=6)

                res = check_trajectory_rc_bridge(traj, dt=0.01, wheel_cap_rpm=320.0)
                self.assertTrue(res.passed, res.error)
                self.assertEqual(res.rejected_count, 0)
                self.assertLessEqual(res.max_wheel_rpm, 320.0)
                self.assertLessEqual(res.max_steer_rate_deg_s, 480.0 + 1e-3)
                self.assertGreaterEqual(res.bbox['min_x_m'], -1.50 - 1e-9)
                self.assertLessEqual(res.bbox['max_x_m'], 0.0 + 1e-9)
                self.assertGreaterEqual(res.bbox['min_y_m'], 0.0 - 1e-9)
                self.assertLessEqual(res.bbox['max_y_m'], 0.50 + 1e-9)

    def test_cli_list_write_check(self):
        self.assertEqual(cli_main(['list']), 0)
        with tempfile.TemporaryDirectory() as tmp:
            out_path = os.path.join(tmp, 'nonstop_box.json')
            self.assertEqual(cli_main(['write', 'nonstop_box', '--out', out_path]), 0)
            with open(out_path, encoding='utf-8') as f:
                data = json.load(f)
            self.assertEqual([s['kind'] for s in data['steps']], ['rest', 'trajectory', 'rest'])
            self.assertEqual(cli_main(['check', out_path]), 0)


if __name__ == '__main__':
    unittest.main()
