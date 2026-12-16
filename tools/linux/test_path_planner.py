import ctypes as ct
import json
import math
import os
import tempfile
import unittest

from path_planner import (
    DEFAULT_BRIDGE_SO,
    MODULE_POSITIONS_M,
    MODULE_RADIUS_M,
    PRESETS,
    V_PER_RPM,
    PathConstraints,
    QuinticBezierCornerSegment,
    TimeOptimalTrajectory,
    Waypoint,
    build_plan,
    check_trajectory_rc_bridge,
    main as cli_main,
    plan_from_dict,
    preset_spec,
)


def _rc_bridge_corner_entry_metrics(traj: TimeOptimalTrajectory, dt: float = 0.01) -> dict[str, float]:
    lib = ct.CDLL(str(DEFAULT_BRIDGE_SO))
    lib.rc_create.argtypes = [ct.c_uint64]
    lib.rc_create.restype = ct.c_void_p
    lib.rc_destroy.argtypes = [ct.c_void_p]
    lib.rc_seed.argtypes = [ct.c_void_p, ct.POINTER(ct.c_float)]
    lib.rc_targets.argtypes = [
        ct.c_void_p,
        ct.c_float,
        ct.c_float,
        ct.c_float,
        ct.POINTER(ct.c_float),
        ct.c_float,
        ct.POINTER(ct.c_float),
    ]
    lib.rc_targets.restype = ct.c_int

    c_seg = traj.path.segments[1]
    ctx = lib.rc_create(1)
    assert ctx
    try:
        lib.rc_seed(ctx, (ct.c_float * 3)(0.0, 0.0, 0.0))
        fb = [0.0] * 6
        out = (ct.c_float * 12)()
        n = int(math.ceil(traj.duration_s / dt)) + 10
        entry_sr = 0.0
        entry_sa = 0.0
        all_sa_sq = 0.0
        cnt = 0
        rejected = 0
        for k in range(n):
            t = k * dt
            s = traj.sample(t)
            c_yaw = math.cos(math.radians(s.yaw_deg))
            s_yaw = math.sin(math.radians(s.yaw_deg))
            vxb = c_yaw * s.vx_mps + s_yaw * s.vy_mps
            vyb = -s_yaw * s.vx_mps + c_yaw * s.vy_mps
            ok = lib.rc_targets(ctx, vxb, vyb, s.omega_rad_s, (ct.c_float * 6)(*fb), dt, out)
            if not ok:
                rejected += 1
                continue
            rows = [list(out)[i * 4 : i * 4 + 4] for i in range(3)]
            in_entry = (c_seg.s0 - 0.02) <= s.s_m <= (c_seg.s0 + 0.12)
            for i, row in enumerate(rows):
                fb[i] = row[0]
                fb[i + 3] = row[3]
                all_sa_sq += row[2] * row[2]
                cnt += 1
                if in_entry:
                    entry_sr = max(entry_sr, abs(row[1]))
                    entry_sa = max(entry_sa, abs(row[2]))
        return {
            'rejected': rejected,
            'entry_steer_rate_dps': entry_sr,
            'entry_steer_accel_dps2': entry_sa,
            'rms_steer_accel_dps2': math.sqrt(all_sa_sq / max(1, cnt)),
        }
    finally:
        lib.rc_destroy(ctx)


class PathPlannerTest(unittest.TestCase):
    def test_fillet_geometry_continuity_and_inside_bounds(self):
        wps = [
            Waypoint(0.0, 0.0, 0.0),
            Waypoint(1.0, 0.0, 0.0),
            Waypoint(1.0, 1.0, 0.0),
        ]
        c = PathConstraints(default_corner_radius_m=0.20, corner_blend='arc')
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

                # The original short courses keep their 320 rpm and 1.50 x 0.50 m bounds.
                cap, length, width = {
                    "high_speed_oval": (1050., 6.5, 2.4),
                    "high_speed_spin_loop": (1050., 6.5, 2.4),
                    "high_speed_s_curve": (1050., 7., 1.4),
                }.get(name, (320., 1.50, .50))
                res = check_trajectory_rc_bridge(traj, dt=0.01, wheel_cap_rpm=cap)
                self.assertTrue(res.passed, res.error)
                self.assertEqual(res.rejected_count, 0)
                self.assertLessEqual(res.max_wheel_rpm, cap)
                if name.startswith("high_speed_"):
                    self.assertGreater(res.max_wheel_rpm, 590.)
                self.assertLessEqual(res.max_steer_rate_deg_s, 480.0 + 1e-3)
                self.assertGreaterEqual(res.bbox['min_x_m'], -length - 1e-9)
                self.assertLessEqual(res.bbox['max_x_m'], 0.0 + 1e-9)
                self.assertGreaterEqual(res.bbox['min_y_m'], 0.0 - 1e-9)
                self.assertLessEqual(res.bbox['max_y_m'], width + 1e-9)

    def test_g2_quintic_bezier_curvature_continuity_and_convex_hull(self):
        wps = [
            Waypoint(0.0, 0.0, 0.0),
            Waypoint(1.0, 0.0, 0.0),
            Waypoint(1.0, 1.0, 0.0),
            Waypoint(0.2, 1.4, 0.0),
        ]
        c = PathConstraints(default_corner_radius_m=0.20, corner_blend='g2')
        traj = TimeOptimalTrajectory(wps, c, ds_m=0.002)
        path = traj.path

        bezier_segs = [seg for seg in path.segments if isinstance(seg, QuinticBezierCornerSegment)]
        self.assertEqual(len(bezier_segs), 2)
        for seg in bezier_segs:
            # Zero curvature at both ends of every G2 corner
            _, _, _, _, k_start = seg.eval(seg.s0)
            _, _, _, _, k_end = seg.eval(seg.s1)
            _, _, _, _, k_in = seg.eval(seg.s0 + 1e-6)
            _, _, _, _, k_out = seg.eval(seg.s1 - 1e-6)
            self.assertLess(abs(k_start), 1e-3)
            self.assertLess(abs(k_end), 1e-3)
            self.assertLess(abs(k_in), 1e-3)
            self.assertLess(abs(k_out), 1e-3)

        # Smooth curvature (no step jumps) and strict containment in original polyline bbox
        min_x = min(w.x_m for w in wps)
        max_x = max(w.x_m for w in wps)
        min_y = min(w.y_m for w in wps)
        max_y = max(w.y_m for w in wps)

        n_samples = 2000
        prev_x, prev_y, prev_tx, prev_ty, prev_k = path.eval(0.0)
        ds = path.total_length_m / n_samples
        max_dk = 0.0
        for m in range(1, n_samples + 1):
            s = m * ds
            x, y, tx, ty, k = path.eval(s)
            self.assertAlmostEqual(math.hypot(tx, ty), 1.0, places=9)
            self.assertGreaterEqual(x, min_x - 1e-9)
            self.assertLessEqual(x, max_x + 1e-9)
            self.assertGreaterEqual(y, min_y - 1e-9)
            self.assertLessEqual(y, max_y + 1e-9)
            self.assertGreater(tx * prev_tx + ty * prev_ty, 0.999)
            # Check arc-length derivative consistency
            self.assertAlmostEqual((x - prev_x) / ds, 0.5 * (tx + prev_tx), places=3)
            self.assertAlmostEqual((y - prev_y) / ds, 0.5 * (ty + prev_ty), places=3)
            max_dk = max(max_dk, abs(k - prev_k))
            prev_x, prev_y, prev_tx, prev_ty, prev_k = x, y, tx, ty, k

        # On arc fillet, delta-kappa jumps by 1/R = 5.0; on G2 quintic Bezier it is continuous.
        self.assertLess(max_dk, 0.25)

    def test_sample_reference_accelerations_match_derivatives(self):
        wps = [
            Waypoint(0.0, 0.0, 0.0),
            Waypoint(-1.2, 0.0, 0.0),
            Waypoint(-1.2, 0.6, 60.0),
            Waypoint(-0.6, 0.6, 90.0),
        ]
        c = PathConstraints(
            v_max_mps=0.60,
            a_acc_mps2=0.80,
            a_dec_mps2=0.80,
            a_lat_max_mps2=0.80,
            omega_max_rad_s=2.0,
            corner_blend='g2',
        )
        traj = TimeOptimalTrajectory(wps, c, ds_m=0.005)
        eps = 1e-4
        for frac in (0.15, 0.35, 0.55, 0.75, 0.90):
            t = traj.duration_s * frac
            s0 = traj.sample(t)
            sp = traj.sample(t + eps)
            sm = traj.sample(t - eps)
            fd_ax = (sp.vx_mps - sm.vx_mps) / (2.0 * eps)
            fd_ay = (sp.vy_mps - sm.vy_mps) / (2.0 * eps)
            fd_alpha = (sp.omega_rad_s - sm.omega_rad_s) / (2.0 * eps)
            self.assertAlmostEqual(s0.ax_mps2, fd_ax, delta=0.02)
            self.assertAlmostEqual(s0.ay_mps2, fd_ay, delta=0.02)
            self.assertAlmostEqual(s0.alpha_rad_s2, fd_alpha, delta=0.05)

        end = traj.sample(traj.duration_s)
        self.assertEqual(end.ax_mps2, 0.0)
        self.assertEqual(end.ay_mps2, 0.0)
        self.assertEqual(end.alpha_rad_s2, 0.0)

    def test_g2_reduces_corner_entry_steer_demand_vs_arc_on_rc_bridge(self):
        self.assertTrue(DEFAULT_BRIDGE_SO.exists(), f'missing {DEFAULT_BRIDGE_SO}')
        for name in ('nonstop_box', 'box_spin'):
            with self.subTest(preset=name):
                traj_arc = plan_from_dict(preset_spec(name, constraints={'corner_blend': 'arc'}))
                traj_g2 = plan_from_dict(preset_spec(name, constraints={'corner_blend': 'g2'}))
                m_arc = _rc_bridge_corner_entry_metrics(traj_arc)
                m_g2 = _rc_bridge_corner_entry_metrics(traj_g2)
                self.assertEqual(m_arc['rejected'], 0)
                self.assertEqual(m_g2['rejected'], 0)
                self.assertLess(m_g2['entry_steer_rate_dps'], m_arc['entry_steer_rate_dps'])
                self.assertLess(m_g2['entry_steer_accel_dps2'], m_arc['entry_steer_accel_dps2'] * 0.65)
                self.assertLess(m_g2['rms_steer_accel_dps2'], m_arc['rms_steer_accel_dps2'])

    def test_three_wheel_ik_limits_enforced_at_600_and_1200_rpm(self):
        self.assertTrue(DEFAULT_BRIDGE_SO.exists(), f'missing {DEFAULT_BRIDGE_SO}')

        # First verify naive chassis limit (without 3-wheel IK) breaks 600 rpm / 480 dps on box_spin,
        # while enabling wheel_max_rpm=600 and steer_max_dps=480 prevents any violation.
        naive = plan_from_dict(
            preset_spec(
                'box_spin',
                constraints={
                    'v_max_mps': 600.0 * V_PER_RPM,
                    'a_acc_mps2': 4.0,
                    'a_dec_mps2': 4.0,
                    'a_lat_max_mps2': 6.0,
                    'omega_max_rad_s': 6.0,
                    'corner_blend': 'g2',
                    'wheel_max_rpm': None,
                    'steer_max_dps': None,
                },
            )
        )
        naive_max_rpm = max(
            naive.sample(k * 0.002).speed_mps
            * naive._module_ratios_and_steer_rates(naive.sample(k * 0.002).s_m)[0]
            / V_PER_RPM
            for k in range(int(naive.duration_s / 0.002) + 1)
        )
        self.assertGreater(naive_max_rpm, 650.0)

        for rpm in (600.0, 1200.0):
            a_acc = 2.8 if rpm <= 600.0 else 3.2
            a_lat = 4.0 if rpm <= 600.0 else 6.0
            for name in ('nonstop_box', 'box_spin'):
                with self.subTest(preset=name, wheel_max_rpm=rpm):
                    c = {
                        'v_max_mps': rpm * V_PER_RPM * 1.2,
                        'a_acc_mps2': a_acc,
                        'a_dec_mps2': a_acc,
                        'a_lat_max_mps2': a_lat,
                        'omega_max_rad_s': 6.0,
                        'corner_blend': 'g2',
                        'wheel_max_rpm': rpm,
                        'steer_max_dps': 480.0,
                    }
                    traj = plan_from_dict(preset_spec(name, constraints=c))
                    res = check_trajectory_rc_bridge(traj, dt=0.01, wheel_cap_rpm=rpm)
                    self.assertTrue(res.passed, res.error)
                    self.assertEqual(res.rejected_count, 0)
                    self.assertLessEqual(res.max_wheel_rpm, rpm + 0.02)
                    self.assertLessEqual(res.max_steer_rate_deg_s, 480.0 + 1e-2)

                    # Also check every 2 ms sample directly via 3-wheel IK
                    n_chk = int(math.ceil(traj.duration_s / 0.002)) + 1
                    for k in range(n_chk):
                        s = traj.sample(min(k * 0.002, traj.duration_s))
                        r_max, dth_max = traj._module_ratios_and_steer_rates(s.s_m)
                        self.assertLessEqual(s.speed_mps * r_max / V_PER_RPM, rpm + 0.05)
                        self.assertLessEqual(math.degrees(s.speed_mps * dth_max), 480.0 + 1.0)

        # Dedicated 1200 rpm saturation run on a longer box_spin (3 m x 1 m) where wheels hit 1200 rpm
        wps_long = [
            Waypoint(0.0, 0.0, 0.0),
            Waypoint(-3.0, 0.0, 0.0),
            Waypoint(-3.0, 1.0, 45.0),
            Waypoint(-2.0, 1.0, 90.0),
            Waypoint(-2.0, 0.0, 0.0),
            Waypoint(0.0, 0.0, 0.0),
        ]
        c_1200 = PathConstraints(
            v_max_mps=5.0,
            a_acc_mps2=3.2,
            a_dec_mps2=3.2,
            a_lat_max_mps2=8.0,
            omega_max_rad_s=8.0,
            corner_blend='g2',
            wheel_max_rpm=1200.0,
            steer_max_dps=480.0,
        )
        traj_1200 = TimeOptimalTrajectory(wps_long, c_1200)
        res_1200 = check_trajectory_rc_bridge(traj_1200, dt=0.01, wheel_cap_rpm=1200.0)
        self.assertTrue(res_1200.passed, res_1200.error)
        self.assertEqual(res_1200.rejected_count, 0)
        self.assertGreater(res_1200.max_wheel_rpm, 900.0)
        self.assertLessEqual(res_1200.max_wheel_rpm, 1200.0 + 0.02)

    def test_icr_on_module_singularity_handled_safely(self):
        # Straight path with yaw rotation chosen so |dyaw_ds| * MODULE_RADIUS_M crosses 1.0
        # (module passes right through the instantaneous center of rotation).
        wps = [Waypoint(0.0, 0.0, 0.0), Waypoint(1.0, 0.0, 140.0)]
        c = PathConstraints(
            v_max_mps=1.5,
            a_acc_mps2=2.0,
            a_dec_mps2=2.0,
            omega_max_rad_s=6.0,
            wheel_max_rpm=600.0,
            steer_max_dps=480.0,
        )
        traj = TimeOptimalTrajectory(wps, c, ds_m=0.005)
        self.assertTrue(math.isfinite(traj.duration_s))
        self.assertGreater(len(MODULE_POSITIONS_M), 0)
        for k in range(101):
            s = traj.sample(traj.duration_s * k / 100.0)
            self.assertTrue(math.isfinite(s.vx_mps))
            self.assertTrue(math.isfinite(s.ax_mps2))
            self.assertTrue(math.isfinite(s.alpha_rad_s2))
            r_max, dth_max = traj._module_ratios_and_steer_rates(s.s_m)
            self.assertLessEqual(s.speed_mps * r_max / V_PER_RPM, 600.0 + 0.05)
            self.assertLessEqual(math.degrees(s.speed_mps * dth_max), 480.0 + 1.0)
        res = check_trajectory_rc_bridge(traj, dt=0.01, wheel_cap_rpm=600.0)
        self.assertTrue(res.passed, res.error)
        self.assertEqual(res.rejected_count, 0)

    def test_cli_list_write_check(self):
        self.assertEqual(cli_main(['list']), 0)
        with tempfile.TemporaryDirectory() as tmp:
            out_path = os.path.join(tmp, 'nonstop_box.json')
            self.assertEqual(
                cli_main([
                    'write', 'nonstop_box', '--out', out_path,
                    '--corner-blend', 'g2',
                    '--wheel-max-rpm', '300',
                    '--steer-max-dps', '480',
                ]),
                0,
            )
            with open(out_path, encoding='utf-8') as f:
                data = json.load(f)
            self.assertEqual([s['kind'] for s in data['steps']], ['rest', 'trajectory', 'rest'])
            self.assertEqual(data['trajectory']['constraints']['corner_blend'], 'g2')
            self.assertEqual(data['trajectory']['constraints']['wheel_max_rpm'], 300.0)
            self.assertEqual(data['trajectory']['constraints']['steer_max_dps'], 480.0)
            self.assertEqual(cli_main(['check', out_path, '--wheel-cap-rpm', '300']), 0)


if __name__ == '__main__':
    unittest.main()
