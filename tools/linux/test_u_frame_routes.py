import json
import math
import os
import tempfile
import unittest
from dataclasses import dataclass
from types import SimpleNamespace

from float_profile import (
    GROUND_PLAN_HARD_MAX_M,
    GROUND_YAW_HARD_MAX_DEG,
    MODULE_RADIUS_M,
    SPIN_CAP_RPM,
    WHEEL_RADIUS_M,
    FloatProfile,
    check_ground_plan,
    load_pose_feedback,
    load_profile,
    planned_travel_m,
    validate,
)
from pose_feedback import PoseFeedback
from u_frame_routes import (
    ENDPOINT_REST_S,
    LONG_MID_REST_S,
    ROUTES,
    RPM_PRESETS,
    SHORT_MID_REST_S,
    STEER_SECONDS,
    STEER_SETTLE_DEG,
    STEER_SETTLE_S,
    build_plan,
    default_filename,
    main as cli_main,
    simulate_plan_closure,
    write_plan,
)

V_PER_RPM = 2.0 * math.pi * WHEEL_RADIUS_M / 60.0


@dataclass
class Snap:
    connected: bool = True
    deadman: bool = False
    neutral: bool = True
    left_x: float = 0.0
    left_y: float = 0.0
    right_x: float = 0.0
    right_y: float = 0.0
    dpad_x: int = 0
    dpad_y: int = 0
    options: bool = False


class KinematicBody:
    """evdev-free planar body matching FloatProfile / PoseFeedback kinematics."""

    def __init__(self, cap_rpm, bias_deg=0.0, angled_yaw_rate=0.0, origin=(120.0, -80.0, 35.0)):
        self.cap = float(cap_rpm)
        self.x, self.y, self.yaw = origin
        self.bias = bias_deg
        self.angled_yaw_rate = angled_yaw_rate
        self.captured = None
        self.steer_deg = 0.0
        self.vx = 0.0
        self.vy = 0.0

    def pose(self):
        return SimpleNamespace(
            x_mm=self.x,
            y_mm=self.y,
            yaw_deg=self.yaw,
            vx_mps=self.vx,
            vy_mps=self.vy,
            validity=0x3F,
        )

    def step(self, out, profile, dt):
        rpm = -out.right_y * self.cap
        deg = -out.left_x * 90.0
        spin = out.right_x * min(self.cap, SPIN_CAP_RPM)
        self.steer_deg = deg
        self.vx = 0.0
        self.vy = 0.0
        if spin:
            self.captured = None
            self.yaw += math.degrees(-(spin * V_PER_RPM) / MODULE_RADIUS_M) * dt
            return
        if rpm:
            v = rpm * V_PER_RPM
            heading = math.radians(self.yaw + deg + self.bias)
            self.vx = v * math.cos(heading)
            self.vy = v * math.sin(heading)
            self.x += self.vx * 1000.0 * dt
            self.y += self.vy * 1000.0 * dt
            if profile.nominal_travel_deg() != 0.0:
                self.captured = None
                self.yaw += self.angled_yaw_rate * dt
            else:
                target = profile.heading_target_deg()
                if target is None:
                    self.captured = self.yaw if self.captured is None else self.captured
                    target = self.captured
                self.yaw += (target - self.yaw) * min(1.0, 2.0 * dt)
        else:
            self.captured = None


def run_kinematic_sim(plan, cap_rpm, mode='on', bias_deg=0.0, angled_yaw_rate=0.0,
                      dt=0.01, use_steer_feedback=True):
    with tempfile.NamedTemporaryFile('w', suffix='.json', delete=False) as f:
        json.dump(plan, f)
        path = f.name
    try:
        steps = load_profile(path, cap_rpm, grounded=True)
        fb = load_pose_feedback(path, steps, mode)
    finally:
        os.unlink(path)

    profile = FloatProfile(steps, cap_rpm, grounded=True)
    profile.pose_fb = fb
    body = KinematicBody(cap_rpm, bias_deg=bias_deg, angled_yaw_rate=angled_yaw_rate)
    origin = (body.x, body.y, body.yaw)
    t = 0.0
    max_t = sum(s['seconds'] for s in steps) + 5.0
    while True:
        steer_fb = None
        if use_steer_feedback and profile.index is not None and profile.index < len(steps):
            cur = steps[profile.index]
            if cur['kind'] == 'steer':
                steer_fb = (cur['deg'], cur['deg'], cur['deg'])
        out = profile.apply(t, Snap(), True, True, body.pose(), steer_deg=steer_fb)
        if out == 'done':
            break
        body.step(out, profile, dt)
        t += dt
        if t > max_t:
            raise AssertionError(f'simulation exceeded budget {max_t:.1f} s')

    c, s = math.cos(math.radians(origin[2])), math.sin(math.radians(origin[2]))
    dx_m = (body.x - origin[0]) / 1000.0
    dy_m = (body.y - origin[1]) / 1000.0
    return {
        'x_m': c * dx_m + s * dy_m,
        'y_m': -s * dx_m + c * dy_m,
        'yaw_deg': body.yaw - origin[2],
        'plan_end': profile.pose_fb.plan,
        'elapsed_s': t,
    }


class UFrameRoutesTest(unittest.TestCase):
    def test_all_routes_and_presets_closure_and_schema(self):
        for route in ROUTES:
            for rpm in RPM_PRESETS:
                for long_rest in (False, True):
                    with self.subTest(route=route, rpm=rpm, long_rest=long_rest):
                        plan = build_plan(route, rpm, long_rest=long_rest)
                        steps = plan['steps']
                        closure = simulate_plan_closure(steps)

                        self.assertTrue(closure['closed'])
                        self.assertLess(closure['closure_error_m'], 1e-6)
                        self.assertLess(closure['closure_yaw_error_deg'], 1e-6)
                        self.assertLess(abs(closure['yaw_deg']), 1e-6)

                        self.assertGreater(plan['max_travel_m'], closure['max_radius_m'])
                        self.assertLessEqual(plan['max_travel_m'], GROUND_PLAN_HARD_MAX_M)
                        self.assertGreater(plan['max_yaw_deg'], 0.0)
                        self.assertLessEqual(plan['max_yaw_deg'], GROUND_YAW_HARD_MAX_DEG)

                        validated = validate(steps, rpm, max_travel_deg=90.0, grounded=True)
                        self.assertEqual(len(validated), len(steps))
                        check_ground_plan(validated, plan['max_travel_m'])
                        self.assertAlmostEqual(planned_travel_m(validated), closure['max_radius_m'], places=6)

                        # Rest rules: 1.5s at departure and arrival, 0.2s or 3.0s in between.
                        self.assertEqual(steps[0], {'kind': 'rest', 'seconds': ENDPOINT_REST_S})
                        self.assertEqual(steps[-1], {'kind': 'rest', 'seconds': ENDPOINT_REST_S})
                        expected_mid = LONG_MID_REST_S if long_rest else SHORT_MID_REST_S
                        for mid_rest in steps[1:-1]:
                            if mid_rest['kind'] == 'rest':
                                self.assertEqual(mid_rest['seconds'], expected_mid)

                        # Steer parameters and speed limits.
                        for step in steps:
                            if step['kind'] == 'steer':
                                self.assertEqual(step['seconds'], STEER_SECONDS)
                                self.assertEqual(step['settle_deg'], STEER_SETTLE_DEG)
                                self.assertEqual(step['settle_s'], STEER_SETTLE_S)
                            elif step['kind'] == 'drive':
                                if step['deg'] != 0.0:
                                    self.assertAlmostEqual(abs(step['rpm']), 0.6 * rpm, places=6)
                                else:
                                    self.assertEqual(abs(step['rpm']), rpm)
                            elif step['kind'] == 'spin':
                                self.assertLessEqual(abs(step['rpm']), 40.0)
                                self.assertGreaterEqual(abs(step['rpm']), 30.0)

    def test_steer_inserted_whenever_angle_changes(self):
        for route in ROUTES:
            plan = build_plan(route, 100)
            steps = plan['steps']
            prev_deg = 0.0
            for i, step in enumerate(steps):
                if step['kind'] == 'spin':
                    prev_deg = None
                elif step['kind'] == 'drive':
                    if prev_deg != step['deg']:
                        self.assertGreater(i, 0)
                        self.assertEqual(steps[i - 1]['kind'], 'steer')
                        self.assertEqual(steps[i - 1]['deg'], step['deg'])
                    prev_deg = step['deg']

    def test_pose_feedback_kinematic_simulation_all_routes_and_presets(self):
        for route in ROUTES:
            for rpm in RPM_PRESETS:
                with self.subTest(route=route, rpm=rpm):
                    plan = build_plan(route, rpm)
                    res = run_kinematic_sim(plan, rpm, mode='on')
                    px, py, pyaw = res['plan_end']
                    self.assertLess(math.hypot(px, py), 1e-6)
                    self.assertLess(abs(pyaw), 1e-6)
                    self.assertLess(math.hypot(res['x_m'], res['y_m']), 0.01)
                    self.assertLess(abs(res['yaw_deg']), 0.5)

    def test_pose_feedback_improves_closure_under_crab_and_yaw_drift(self):
        for route in ROUTES:
            with self.subTest(route=route):
                plan = build_plan(route, 100)
                off = run_kinematic_sim(plan, 100, mode='off', bias_deg=0.5, angled_yaw_rate=0.05)
                on = run_kinematic_sim(plan, 100, mode='on', bias_deg=0.5, angled_yaw_rate=0.05)
                px, py, pyaw = on['plan_end']
                self.assertLess(math.hypot(px, py), 1e-6)
                self.assertLess(abs(pyaw), 1e-6)
                on_err = math.hypot(on['x_m'], on['y_m'])
                off_err = math.hypot(off['x_m'], off['y_m'])
                self.assertLess(on_err, 0.01)
                if off_err > 0.005:
                    self.assertLess(on_err, off_err)

    def test_steer_timeout_fallback_completes(self):
        plan = build_plan('box', 100)
        res = run_kinematic_sim(plan, 100, mode='on', use_steer_feedback=False)
        self.assertLess(math.hypot(res['x_m'], res['y_m']), 0.01)

    def test_open_loop_plan_fails_closure_and_build_rejects_invalid(self):
        open_steps = [
            {'kind': 'rest', 'seconds': 1.5},
            {'kind': 'drive', 'rpm': -100, 'deg': 0, 'target_distance_m': 1.5, 'ramp_rpm_s': 150, 'seconds': 8.0},
            {'kind': 'rest', 'seconds': 1.5},
        ]
        closure = simulate_plan_closure(open_steps)
        self.assertFalse(closure['closed'])
        self.assertAlmostEqual(closure['closure_error_m'], 1.5, places=6)

        with self.assertRaises(ValueError):
            build_plan('unknown_route', 100)
        with self.assertRaises(ValueError):
            build_plan('box', 120)

    def test_cli_list_write_and_write_all(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_file = os.path.join(tmp, 'single', 'box.json')
            self.assertEqual(cli_main(['list', '--rpm', '100']), 0)
            self.assertEqual(cli_main(['write', 'box', '--rpm', '75', '--long-rest', '--out', out_file]), 0)
            self.assertTrue(os.path.isfile(out_file))
            steps = load_profile(out_file, 75, grounded=True)
            self.assertEqual(steps[2]['seconds'], LONG_MID_REST_S)

            batch_dir = os.path.join(tmp, 'batch')
            self.assertEqual(cli_main(['write-all', '--rpm', '150', '--dir', batch_dir]), 0)
            for route in ROUTES:
                path = os.path.join(batch_dir, default_filename(route, 150))
                self.assertTrue(os.path.isfile(path))
                loaded = load_profile(path, 150, grounded=True)
                self.assertTrue(simulate_plan_closure(loaded)['closed'])

            # Also test write_plan API directly.
            direct_path = os.path.join(tmp, 'direct.json')
            plan, c = write_plan('zigzag', 200, direct_path)
            self.assertEqual(plan['route'], 'zigzag')
            self.assertTrue(c['closed'])


if __name__ == '__main__':
    unittest.main()
