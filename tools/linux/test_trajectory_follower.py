from collections import deque
import ctypes as ct
import json
import math
import os
import tempfile
import unittest
from types import SimpleNamespace

from dualsense_control import ControlSnapshot
from float_profile import FloatProfile, FloatStop, load_profile, load_trajectory_follower
from path_planner import (
    DEFAULT_BRIDGE_SO,
    PRESETS,
    PathConstraints,
    TimeOptimalTrajectory,
    Waypoint,
    build_plan,
    plan_from_dict,
    preset_spec,
)
from trajectory_follower import (
    TrajectoryFollower,
    TrajectoryStop,
    high_speed_follower_config,
    parse_follower_config,
)
import plant_id


def snap(**kw):
    base = dict(
        connected=True,
        device_path='',
        device_name='',
        transport='bt',
        controller_id='',
        sample_sequence=1,
        sample_age_ms=2.0,
        left_x=0.0,
        left_y=0.0,
        right_x=0.0,
        right_y=0.0,
        left_trigger=0.0,
        right_trigger=0.0,
        deadman=False,
        options=False,
        ps=False,
        speed_scale=1.0,
        command_active=False,
        vx_mps=0.0,
        vy_mps=0.0,
        omega_rad_s=0.0,
        circle=False,
        neutral=True,
    )
    base.update(kw)
    return ControlSnapshot(**base)


def make_pose(x_mm=0.0, y_mm=0.0, yaw_deg=0.0, vx_mps=0.0, vy_mps=0.0, validity=0x3F):
    return SimpleNamespace(
        x_mm=x_mm,
        y_mm=y_mm,
        yaw_deg=yaw_deg,
        vx_mps=vx_mps,
        vy_mps=vy_mps,
        validity=validity,
    )


def run_disturbed_kinematic_sim(
    traj: TimeOptimalTrajectory,
    mode: str,
    *,
    dt: float = 0.01,
    init_x_mm: float = 25.0,
    init_y_mm: float = -20.0,
    init_yaw_deg: float = 2.0,
    crab_deg: float = 1.5,
    yaw_drift_degps: float = 0.5,
    tau_s: float = 0.04,
    delay_ticks: int = 2,
    follower_cfg: dict | None = None,
):
    follower = TrajectoryFollower(traj, config=follower_cfg, mode_override=mode)
    # Departure frame is ideal (0, 0, 0) while robot actually starts with an offset.
    follower.start(make_pose(0.0, 0.0, 0.0))

    x_m = init_x_mm / 1000.0
    y_m = init_y_mm / 1000.0
    yaw_deg = init_yaw_deg
    vx_b = 0.0
    vy_b = 0.0
    omega = 0.0

    cmd_buf = deque([(0.0, 0.0, 0.0)] * (delay_ticks + 1), maxlen=delay_ticks + 1)
    pose_buf = deque(
        [make_pose(x_m * 1000.0, y_m * 1000.0, yaw_deg, 0.0, 0.0)] * (delay_ticks + 1),
        maxlen=delay_ticks + 1,
    )

    t = 0.0
    max_pos_err_mm = 0.0
    max_yaw_err_deg = 0.0
    max_steps = int((traj.duration_s + 3.0) / dt)
    for _ in range(max_steps):
        cmd = follower.update(t, pose_buf[0])
        if follower.done:
            break
        cmd_buf.append(cmd)
        eff_vx_b, eff_vy_b, eff_w = cmd_buf[0]

        alpha = dt / (tau_s + dt)
        vx_b += alpha * (eff_vx_b - vx_b)
        vy_b += alpha * (eff_vy_b - vy_b)
        omega += alpha * (eff_w - omega)

        # Rotate body velocity into world frame with crab-angle disturbance.
        heading = math.radians(yaw_deg + crab_deg)
        c, s = math.cos(heading), math.sin(heading)
        vx_w = c * vx_b - s * vy_b
        vy_w = s * vx_b + c * vy_b

        x_m += vx_w * dt
        y_m += vy_w * dt
        moving_drift = yaw_drift_degps if math.hypot(vx_b, vy_b) > 0.02 or abs(omega) > 0.02 else 0.0
        yaw_deg += (math.degrees(omega) + moving_drift) * dt

        ref = traj.sample(min(t, traj.duration_s))
        max_pos_err_mm = max(max_pos_err_mm, math.hypot(ref.x_m - x_m, ref.y_m - y_m) * 1000.0)
        max_yaw_err_deg = max(max_yaw_err_deg, abs(math.remainder(ref.yaw_deg - yaw_deg, 360.0)))

        pose_buf.append(make_pose(x_m * 1000.0, y_m * 1000.0, yaw_deg, vx_w, vy_w))
        t += dt

    return {
        'done': follower.done,
        'elapsed_s': t,
        'final_pos_err_mm': math.hypot(x_m, y_m) * 1000.0,
        'final_yaw_err_deg': abs(math.remainder(yaw_deg, 360.0)),
        'max_pos_err_mm': max_pos_err_mm,
        'max_yaw_err_deg': max_yaw_err_deg,
    }


class TrajectoryFollowerTest(unittest.TestCase):
    def _straight_traj(self) -> TimeOptimalTrajectory:
        wps = [Waypoint(0.0, 0.0, 0.0), Waypoint(1.0, 0.0, 0.0)]
        return TimeOptimalTrajectory(wps, PathConstraints(v_max_mps=0.40, a_acc_mps2=0.50, a_dec_mps2=0.50))

    def test_off_shadow_on_modes_and_body_frame_rotation(self):
        traj = self._straight_traj()
        t_mid = 0.5 * traj.duration_s
        ref = traj.sample(t_mid)

        # Robot rotated by 10 deg with -30 mm world y offset
        pose_rot = make_pose(x_mm=ref.x_m * 1000.0, y_mm=-30.0, yaw_deg=10.0)

        f_off = TrajectoryFollower(traj, mode_override='off')
        f_shadow = TrajectoryFollower(traj, mode_override='shadow')
        f_on = TrajectoryFollower(
            traj,
            config={'kp_xy': 2.0, 'kp_yaw': 1.5, 'max_vel_corr_mps': 0.15, 'max_omega_corr_rad_s': 0.50, 'v_cap_mps': 0.55},
            mode_override='on',
        )

        cmd_off = f_off.update(t_mid, pose_rot)
        cmd_shadow = f_shadow.update(t_mid, pose_rot)
        cmd_on = f_on.update(t_mid, pose_rot)

        # off and shadow emit exact same pure FF command
        for a, b in zip(cmd_off, cmd_shadow):
            self.assertAlmostEqual(a, b, places=9)
        self.assertAlmostEqual(cmd_off[0], ref.vx_mps, places=6)
        self.assertAlmostEqual(cmd_off[1], 0.0, places=6)
        self.assertAlmostEqual(cmd_off[2], 0.0, places=6)

        # shadow records FB diagnostics without applying them
        self.assertAlmostEqual(f_shadow.last['pos_err_mm'], 30.0, places=2)
        self.assertAlmostEqual(f_shadow.last['yaw_err_deg'], -10.0, places=2)

        # World desired velocity: vx_w = ref.vx_mps, vy_w = 2.0 * 0.03 = 0.06 m/s (positive +y)
        # Body frame at +10 deg: vx_b = cos(10)*vx_w + sin(10)*vy_w, vy_b = -sin(10)*vx_w + cos(10)*vy_w
        rad = math.radians(10.0)
        vx_w = ref.vx_mps
        vy_w = 2.0 * 0.03
        exp_vx_b = math.cos(rad) * vx_w + math.sin(rad) * vy_w
        exp_vy_b = -math.sin(rad) * vx_w + math.cos(rad) * vy_w
        self.assertAlmostEqual(cmd_on[0], exp_vx_b, places=6)
        self.assertAlmostEqual(cmd_on[1], exp_vy_b, places=6)
        self.assertLess(cmd_on[2], 0.0)  # yaw=+10 -> negative omega to return to 0

    def test_shadow_and_on_raise_trajectory_stop_on_deviation_or_invalid_pose(self):
        traj = self._straight_traj()
        for mode in ('shadow', 'on'):
            f = TrajectoryFollower(traj, config={'max_pos_err_m': 0.08, 'max_yaw_err_deg': 8.0}, mode_override=mode)
            with self.assertRaises(TrajectoryStop):
                f.update(0.1, make_pose(x_mm=0.0, y_mm=100.0, yaw_deg=0.0))
            with self.assertRaises(TrajectoryStop):
                f.update(0.1, make_pose(x_mm=0.0, y_mm=0.0, yaw_deg=10.0))
            with self.assertRaises(TrajectoryStop):
                f.update(0.1, make_pose(validity=0))
            with self.assertRaises(TrajectoryStop):
                f.update(0.1, None)

        # off mode does not raise on pose drift or None pose
        f_off = TrajectoryFollower(traj, mode_override='off')
        self.assertEqual(len(f_off.update(0.1, None)), 3)
        self.assertEqual(len(f_off.update(0.1, make_pose(x_mm=500.0, y_mm=500.0, yaw_deg=45.0))), 3)

    def test_terminal_convergence_hold_waits_for_tolerance_or_timeout(self):
        traj = self._straight_traj()
        f = TrajectoryFollower(
            traj,
            config={'end_pos_tol_m': 0.01, 'end_yaw_tol_deg': 1.0, 'settle_timeout_s': 0.5, 'end_settle_s': 0.04},
            mode_override='on',
        )
        end_x_mm = traj.sample(traj.duration_s).x_m * 1000.0
        # At end time, still 40 mm off -> holds settling command and stays done=False
        cmd1 = f.update(traj.duration_s, make_pose(x_mm=end_x_mm - 40.0, y_mm=0.0, yaw_deg=0.0))
        self.assertFalse(f.done)
        self.assertGreater(cmd1[0], 0.0)

        # Moves inside tolerance and holds for end_settle_s -> becomes done=True
        f.update(traj.duration_s + 0.05, make_pose(x_mm=end_x_mm - 3.0, y_mm=0.0, yaw_deg=0.0))
        self.assertFalse(f.done)
        cmd_done = f.update(traj.duration_s + 0.10, make_pose(x_mm=end_x_mm - 2.0, y_mm=0.0, yaw_deg=0.0))
        self.assertTrue(f.done)
        self.assertEqual(cmd_done, (0.0, 0.0, 0.0))

        # Timeout case if it never converges
        f2 = TrajectoryFollower(
            traj,
            config={'end_pos_tol_m': 0.01, 'settle_timeout_s': 0.25, 'end_settle_s': 0.04},
            mode_override='on',
        )
        f2.update(traj.duration_s, make_pose(x_mm=end_x_mm - 40.0))
        self.assertFalse(f2.done)
        f2.update(traj.duration_s + 0.26, make_pose(x_mm=end_x_mm - 40.0))
        self.assertTrue(f2.done)

    def test_disturbed_kinematic_sim_on_beats_off_across_all_presets(self):
        for name in PRESETS:
            with self.subTest(preset=name):
                traj = plan_from_dict(preset_spec(name))
                off_res = run_disturbed_kinematic_sim(traj, 'off')
                on_res = run_disturbed_kinematic_sim(traj, 'on')
                self.assertTrue(off_res['done'])
                self.assertTrue(on_res['done'])
                self.assertLess(on_res['final_pos_err_mm'], 12.0)
                self.assertLess(on_res['final_yaw_err_deg'], 1.0)
                self.assertLess(on_res['max_pos_err_mm'], off_res['max_pos_err_mm'] * 0.6)
                self.assertLess(on_res['final_pos_err_mm'], off_res['final_pos_err_mm'] * 0.25)

    def test_float_profile_and_cpp_rc_bridge_integration_without_monkey_patch(self):
        self.assertTrue(DEFAULT_BRIDGE_SO.exists())
        lib = ct.CDLL(str(DEFAULT_BRIDGE_SO))
        lib.rc_create.argtypes = [ct.c_uint64]
        lib.rc_create.restype = ct.c_void_p
        lib.rc_destroy.argtypes = [ct.c_void_p]
        lib.rc_seed.argtypes = [ct.c_void_p, ct.POINTER(ct.c_float)]
        lib.rc_targets.argtypes = [
            ct.c_void_p, ct.c_float, ct.c_float, ct.c_float,
            ct.POINTER(ct.c_float), ct.c_float, ct.POINTER(ct.c_float),
        ]
        lib.rc_targets.restype = ct.c_int

        for name in PRESETS:
            with self.subTest(preset=name):
                plan = build_plan(name, pre_rest_s=0.3, post_rest_s=0.3)
                with tempfile.NamedTemporaryFile('w', suffix='.json', delete=False) as f:
                    json.dump(plan, f)
                    plan_path = f.name
                try:
                    cap_rpm = 250.0
                    if name.startswith('high_speed_'):
                        # Lab routes exceed both the field session speed and grounded travel bounds.
                        with self.assertRaisesRegex(ValueError, 'exceeds session cap'):
                            load_profile(plan_path, cap_rpm, grounded=True)
                        with self.assertRaisesRegex(ValueError, 'trajectory reaches|max_travel_m'):
                            load_profile(plan_path, plan['trajectory']['constraints']['wheel_max_rpm'], grounded=True)
                        continue
                    steps = load_profile(plan_path, cap_rpm, grounded=True)
                    self.assertEqual([s['kind'] for s in steps], ['rest', 'trajectory', 'rest'])
                    # Mode override works like --pose-fb
                    follower = load_trajectory_follower(plan_path, mode_override='on')
                    self.assertIsNotNone(follower)
                    self.assertEqual(load_trajectory_follower(plan_path, mode_override='shadow').mode, 'shadow')
                    self.assertEqual(load_trajectory_follower(plan_path, mode_override='off').mode, 'off')
                finally:
                    os.unlink(plan_path)

                events = []
                profile = FloatProfile(
                    steps, cap_rpm, event=lambda e, **kw: events.append((e, kw)),
                    grounded=True, trajectory_follower=follower,
                )

                ctx = lib.rc_create(1)
                try:
                    lib.rc_seed(ctx, (ct.c_float * 3)(0.0, 0.0, 0.0))
                    fb = [0.0] * 6
                    out_arr = (ct.c_float * 12)()

                    # Departure pose in world frame (matches FloatProfile capturing departure origin)
                    start_x_m = 0.015
                    start_y_m = -0.012
                    start_yaw_deg = 1.2
                    x_m = start_x_m
                    y_m = start_y_m
                    yaw_deg = start_yaw_deg
                    vx_w = vy_w = 0.0
                    dt = 0.01
                    t = 0.0
                    max_wheel_rpm = 0.0
                    seen_active_twist = False

                    while t < 30.0:
                        pose = make_pose(x_m * 1000.0, y_m * 1000.0, yaw_deg, vx_w, vy_w)
                        out = profile.apply(t, snap(), True, True, pose)
                        if out == 'done':
                            break
                        twist = profile.active_twist()
                        if profile.steps[profile.index]['kind'] == 'trajectory':
                            self.assertIsNotNone(twist)
                            seen_active_twist = True
                            ok = lib.rc_targets(ctx, *twist, (ct.c_float * 6)(*fb), dt, out_arr)
                            self.assertEqual(ok, 1)
                            rows = [list(out_arr)[i * 4 : i * 4 + 4] for i in range(3)]
                            for i, row in enumerate(rows):
                                fb[i] = row[0]
                                fb[i + 3] = row[3]
                                max_wheel_rpm = max(max_wheel_rpm, abs(row[3]))

                            # Integrate commanded body twist with crab & yaw-drift disturbance
                            heading = math.radians(yaw_deg + 1.5)
                            c, s = math.cos(heading), math.sin(heading)
                            vx_w = c * twist[0] - s * twist[1]
                            vy_w = s * twist[0] + c * twist[1]
                            x_m += vx_w * dt
                            y_m += vy_w * dt
                            yaw_deg += (math.degrees(twist[2]) + 0.5) * dt
                        else:
                            self.assertIsNone(twist)
                            vx_w = vy_w = 0.0
                        t += dt

                    self.assertEqual(out, 'done')
                    self.assertTrue(seen_active_twist)
                    self.assertLess(math.hypot(x_m - start_x_m, y_m - start_y_m) * 1000.0, 8.0)
                    self.assertLess(abs(math.remainder(yaw_deg - start_yaw_deg, 360.0)), 0.8)
                    self.assertLessEqual(max_wheel_rpm, cap_rpm)
                    self.assertIn('float_profile_done', [e[0] for e in events])
                finally:
                    lib.rc_destroy(ctx)

    def test_parse_follower_config_and_high_speed_options(self):
        traj = self._straight_traj()
        cfg = parse_follower_config({'v_cap_mps': 4.2, 'lead_time_s': 0.075, 'kv_accel_ff_s': 0.025}, traj)
        self.assertEqual(cfg['v_cap_mps'], 4.2)
        self.assertEqual(cfg['lead_time_s'], 0.075)
        self.assertEqual(cfg['kv_accel_ff_s'], 0.025)
        with self.assertRaises(ValueError):
            parse_follower_config({'speed_gain_schedule': 'yes'}, traj)
        with self.assertRaises(ValueError):
            parse_follower_config({'damping_ratio': 0.05}, traj)
        with self.assertRaises(ValueError):
            parse_follower_config({'v_cap_mps': 7.5}, traj)

    def test_accel_feedforward_from_sample_attributes_and_finite_diff(self):
        # 1) Explicit ax_mps2, ay_mps2 on sample
        class MockTraj:
            duration_s = 2.0
            constraints = PathConstraints(v_max_mps=2.0, a_acc_mps2=2.0, a_dec_mps2=2.0)

            def sample(self, t):
                return SimpleNamespace(
                    t_s=t, s_m=0.0, x_m=0.0, y_m=0.0, yaw_deg=0.0,
                    vx_mps=0.5, vy_mps=0.0, omega_rad_s=0.0,
                    ax_mps2=3.0, ay_mps2=-1.0, alpha_rad_s2=0.4,
                )

        f_attr = TrajectoryFollower(
            MockTraj(), config={'kv_accel_ff_s': 0.05, 'v_cap_mps': 4.0}, mode_override='off'
        )
        cmd_attr = f_attr.update(0.5, None)
        self.assertAlmostEqual(cmd_attr[0], 0.5 + 0.05 * 3.0, places=6)
        self.assertAlmostEqual(cmd_attr[1], 0.0 + 0.05 * (-1.0), places=6)
        self.assertAlmostEqual(cmd_attr[2], 0.05 * 0.4, places=6)

        # 2) Numerical finite-difference fallback on TimeOptimalTrajectory during accel ramp
        wps = [Waypoint(0.0, 0.0, 0.0), Waypoint(2.0, 0.0, 0.0)]
        traj = TimeOptimalTrajectory(wps, PathConstraints(v_max_mps=2.0, a_acc_mps2=2.0, a_dec_mps2=2.0))
        f_no_acc = TrajectoryFollower(traj, config={'kv_accel_ff_s': 0.0}, mode_override='off')
        f_acc = TrajectoryFollower(traj, config={'kv_accel_ff_s': 0.05}, mode_override='off')
        t_acc = 0.25  # inside constant +2.0 m/s^2 acceleration ramp
        c0 = f_no_acc.update(t_acc, None)
        c1 = f_acc.update(t_acc, None)
        # Expected +0.05 * 2.0 = +0.10 m/s boost
        self.assertAlmostEqual(c1[0] - c0[0], 0.10, delta=0.02)

    def test_speed_gain_schedule_and_terminal_damping(self):
        wps = [Waypoint(0.0, 0.0, 0.0), Waypoint(4.0, 0.0, 0.0)]
        traj = TimeOptimalTrajectory(wps, PathConstraints(v_max_mps=3.5, a_acc_mps2=5.0, a_dec_mps2=5.0))
        f_sched = TrajectoryFollower(
            traj,
            config={'kp_xy': 2.5, 'speed_gain_schedule': True, 'damping_ratio': 0.8, 'speed_schedule_ref_mps': 1.5},
            mode_override='on',
        )
        f_sched.start(make_pose(0.0, 0.0, 0.0))
        # At low speed (t=0.02) vs peak cruise speed (t=1.0)
        ref_lo = traj.sample(0.02)
        f_sched.update(0.02, make_pose(ref_lo.x_m * 1000.0, -5.0, 0.0))
        kp_lo = f_sched.last['kp_xy_eff']

        ref_hi = traj.sample(1.0)
        f_sched.update(1.0, make_pose(ref_hi.x_m * 1000.0, -5.0, 0.0))
        kp_hi = f_sched.last['kp_xy_eff']
        self.assertGreater(kp_lo, kp_hi * 1.5)

        # Speed-gated settle: moving fast inside end_pos_tol_m must not immediately report done=True
        f_gate = TrajectoryFollower(
            traj,
            config={'end_pos_tol_m': 0.01, 'end_settle_s': 0.04, 'kd_end_s': 0.1, 'end_speed_tol_mps': 0.05},
            mode_override='on',
        )
        end_x_mm = traj.sample(traj.duration_s).x_m * 1000.0
        f_gate.update(traj.duration_s, make_pose(end_x_mm - 8.0))
        f_gate.update(traj.duration_s + 0.02, make_pose(end_x_mm - 2.0))  # speed = 0.3 m/s > 0.05
        f_gate.update(traj.duration_s + 0.06, make_pose(end_x_mm + 4.0))  # speed = 0.15 m/s > 0.05
        self.assertFalse(f_gate.done)
        # Once stationary inside tolerance for end_settle_s, becomes done=True
        f_gate.update(traj.duration_s + 0.08, make_pose(end_x_mm + 4.0))
        f_gate.update(traj.duration_s + 0.13, make_pose(end_x_mm + 4.0))
        self.assertTrue(f_gate.done)

    def test_high_speed_300_600_1030_rpm_on_identified_plant(self):
        if plant_id.DEFAULT_LOG_ROOT.is_dir():
            paths = [plant_id.DEFAULT_LOG_ROOT / n / 'manual.jsonl' for n in plant_id.DEFAULT_RUN_NAMES]
            fit = plant_id.identify_first_order_delay([plant_id.load_run_trace(p) for p in paths])
            td_s, tau_v_s = fit.td_s, fit.tau_v_s
        else:
            td_s, tau_v_s = 0.075, 0.014

        dt = 0.005
        odom_delay_s = round((td_s * 0.25) / dt) * dt
        cmd_delay_s = max(0.0, td_s - odom_delay_s)
        cmd_ticks = round(cmd_delay_s / dt)
        odom_ticks = round(odom_delay_s / dt)

        def run_plant(traj, cfg):
            follower = TrajectoryFollower(traj, config=cfg, mode_override='on')
            follower.start(make_pose(0.0, 0.0, 0.0))
            x_m, y_m, yaw_deg = 0.012, -0.010, 1.2
            vx_b = vy_b = omega = 0.0
            cmd_buf = deque([(0.0, 0.0, 0.0)] * (cmd_ticks + 1), maxlen=cmd_ticks + 1)
            pose_buf = deque([make_pose(x_m * 1000.0, y_m * 1000.0, yaw_deg)] * (odom_ticks + 1), maxlen=odom_ticks + 1)
            t = 0.0
            max_pos = 0.0
            max_yaw = 0.0
            for _ in range(int((traj.duration_s + 2.5) / dt)):
                try:
                    cmd = follower.update(t, pose_buf[0])
                except TrajectoryStop as exc:
                    return {
                        'done': False,
                        'error': str(exc),
                        'max_pos_err_mm': max_pos,
                        'final_pos_err_mm': None,
                        'max_yaw_err_deg': max_yaw,
                    }
                if follower.done:
                    break
                cmd_buf.append(cmd)
                evx, evy, ew = cmd_buf[0]
                alpha = dt / (tau_v_s + dt)
                vx_b += alpha * (evx - vx_b)
                vy_b += alpha * (evy - vy_b)
                omega += alpha * (ew - omega)

                hd = math.radians(yaw_deg + 1.5)
                c, s = math.cos(hd), math.sin(hd)
                vx_w = c * vx_b - s * vy_b
                vy_w = s * vx_b + c * vy_b
                x_m += vx_w * dt
                y_m += vy_w * dt
                moving_drift = 0.5 if math.hypot(vx_b, vy_b) > 0.02 or abs(omega) > 0.02 else 0.0
                yaw_deg += (math.degrees(omega) + moving_drift) * dt

                ref = traj.sample(min(t, traj.duration_s))
                max_pos = max(max_pos, math.hypot(ref.x_m - x_m, ref.y_m - y_m) * 1000.0)
                max_yaw = max(max_yaw, abs(math.remainder(ref.yaw_deg - yaw_deg, 360.0)))
                pose_buf.append(make_pose(x_m * 1000.0, y_m * 1000.0, yaw_deg, vx_b, vy_b))
                t += dt
            return {
                'done': follower.done,
                'max_pos_err_mm': max_pos,
                'final_pos_err_mm': math.hypot(x_m, y_m) * 1000.0,
                'max_yaw_err_deg': max_yaw,
                'final_yaw_err_deg': abs(math.remainder(yaw_deg, 360.0)),
            }

        cases = [
            ('nonstop_box_300rpm', 'nonstop_box', {'v_max_mps': 1.0, 'a_acc_mps2': 2.0, 'a_dec_mps2': 2.0, 'a_lat_max_mps2': 1.5}),
            ('nonstop_box_600rpm', 'nonstop_box', {'v_max_mps': 2.0, 'a_acc_mps2': 4.0, 'a_dec_mps2': 4.0, 'a_lat_max_mps2': 2.5}),
            ('nonstop_box_1030rpm', 'nonstop_box', {'v_max_mps': 3.5, 'a_acc_mps2': 8.0, 'a_dec_mps2': 8.0, 'a_lat_max_mps2': 4.5}),
            ('nonstop_box_1175rpm', 'nonstop_box', {'v_max_mps': 4.0, 'a_acc_mps2': 10.0, 'a_dec_mps2': 10.0, 'a_lat_max_mps2': 5.0}),
            ('box_spin_1030rpm', 'box_spin', {'v_max_mps': 3.5, 'a_acc_mps2': 8.0, 'a_dec_mps2': 8.0, 'a_lat_max_mps2': 4.5, 'omega_max_rad_s': 4.0}),
        ]

        enh_cfg = high_speed_follower_config(td_s=td_s, tau_v_s=tau_v_s, pose_delay_s=odom_delay_s)
        for label, preset, cons in cases:
            with self.subTest(case=label):
                traj = plan_from_dict(preset_spec(preset, constraints=cons))
                base_strict = run_plant(traj, {'mode': 'on'})
                base_wide = run_plant(traj, {'mode': 'on', 'max_pos_err_m': 0.50})
                enh = run_plant(traj, enh_cfg)

                self.assertTrue(enh['done'], msg=f'{label} enhanced did not finish: {enh}')
                self.assertLess(enh['final_pos_err_mm'], 10.0)
                self.assertLess(enh['final_yaw_err_deg'], 1.0)
                if base_wide['done']:
                    self.assertLess(enh['max_pos_err_mm'], base_wide['max_pos_err_mm'] * 0.5)
                if '1030rpm' in label or '1175rpm' in label:
                    # Baseline hits 150 mm guard on strict config while enhanced clears easily
                    self.assertFalse(base_strict['done'])
                    self.assertLess(enh['max_pos_err_mm'], 45.0)


if __name__ == '__main__':
    unittest.main()
