import math
import unittest
from collections import deque
from types import SimpleNamespace

from canable_rc import GROUNDED_PROFILE_MAX_RPM, log_hold_target
from float_profile import FloatProfile, FloatStop, validate, WHEEL_RADIUS_M, SPIN_CAP_RPM
from pose_feedback import PoseFeedback, parse_config
from test_float_profile import snap

CAP = 60.0
V_PER_RPM = 2 * math.pi * WHEEL_RADIUS_M / 60


def lateral_plan():
    # The 2026-12-07 U-frame lateral run: back 1.5 m, left 0.3 m, right 0.3 m, forward 1.5 m.
    return [dict(kind='rest', seconds=1), dict(kind='drive', rpm=-50, target_distance_m=1.5, ramp_rpm_s=80, seconds=15),
            dict(kind='rest', seconds=1), dict(kind='steer', deg=90, seconds=1),
            dict(kind='drive', rpm=30, deg=90, target_distance_m=0.3, ramp_rpm_s=60, seconds=8),
            dict(kind='rest', seconds=1),
            dict(kind='drive', rpm=-30, deg=90, target_distance_m=0.3, ramp_rpm_s=60, seconds=8),
            dict(kind='rest', seconds=1), dict(kind='steer', deg=0, seconds=1),
            dict(kind='drive', rpm=50, target_distance_m=1.5, ramp_rpm_s=80, seconds=15), dict(kind='rest', seconds=1)]


class SteerSettleTest(unittest.TestCase):
    def test_wrapped_feedback_must_stay_in_tolerance(self):
        steps = validate([dict(kind='steer', deg=90, seconds=2.5, settle_deg=1.5)], CAP)
        profile = FloatProfile(steps, CAP)
        pose = Body().pose()
        in_range = (-270.0, 89.0, 91.5)
        for tick, angles in ((0.0, in_range), (0.08, (90, 90, 88)),
                             (0.12, in_range), (0.19, None), (0.21, in_range),
                             (0.30, in_range)):
            self.assertNotEqual(profile.apply(tick, snap(), True, True, pose, angles), 'done')
        self.assertEqual(profile.apply(0.32, snap(), True, True, pose, in_range), 'done')

    def test_timeout_with_no_feedback_or_no_settle_option(self):
        for options, angles in ((dict(settle_deg=1.5, settle_s=0.2), None), ({}, (90, 90, 90))):
            with self.subTest(options=options):
                profile = FloatProfile(validate([dict(kind='steer', deg=90, seconds=2.5, **options)], CAP), CAP)
                pose = Body().pose()
                for tick in (0.0, 0.5, 2.49):
                    self.assertNotEqual(profile.apply(tick, snap(), True, True, pose, angles), 'done')
                self.assertEqual(profile.apply(2.5, snap(), True, True, pose, angles), 'done')


class Body:
    """Point-mass body: travel angle bias (crab), yaw drift on angled travel, simple heading hold."""

    def __init__(self, bias_deg=0.5, angled_yaw_rate=0.05, origin=(100.0, -50.0, 1600.0)):
        self.x, self.y, self.yaw = origin
        self.bias, self.angled_yaw_rate = bias_deg, angled_yaw_rate
        self.captured = None

    def pose(self):
        return SimpleNamespace(x_mm=self.x, y_mm=self.y, yaw_deg=self.yaw, vx_mps=0.0, vy_mps=0.0, validity=0x3F)

    def step(self, out, profile, dt):
        rpm, deg = -out.right_y * CAP, -out.left_x * 90.0
        spin = out.right_x * min(CAP, SPIN_CAP_RPM)
        if spin:
            self.yaw += math.degrees(-(spin * V_PER_RPM) / 0.25) * dt
            return
        if rpm:
            v = rpm * V_PER_RPM * 1000
            heading = math.radians(self.yaw + deg + self.bias)
            self.x += v * math.cos(heading) * dt
            self.y += v * math.sin(heading) * dt
            angled = profile.nominal_travel_deg() != 0.0
            if angled:
                self.captured = None                    # canable_rc releases the hold
                self.yaw += self.angled_yaw_rate * dt
            else:
                target = profile.heading_target_deg()
                if target is None:
                    self.captured = self.yaw if self.captured is None else self.captured
                    target = self.captured
                self.yaw += (target - self.yaw) * min(1.0, 2.0 * dt)


def grounded(steps, travel=1.65, yaw=190.0):
    steps = validate(steps, CAP, max_travel_deg=90.0)
    steps[0].update(max_travel_m=travel, max_yaw_deg=yaw)
    return steps


def run(mode, body=None, steps=None, dt=0.01):
    body = body or Body()
    steps = grounded(steps or lateral_plan())
    profile = FloatProfile(steps, CAP, grounded=True)
    profile.pose_fb = PoseFeedback(steps, {}, mode)
    origin = (body.x, body.y, body.yaw)
    commands, t = [], 0.0
    while True:
        out = profile.apply(t, snap(), True, True, body.pose())
        if out == 'done':
            break
        commands.append((round(out.right_y, 9), round(out.left_x, 9), round(out.right_x, 9)))
        body.step(out, profile, dt)
        t += dt
        assert t < 120
    c, s = math.cos(math.radians(origin[2])), math.sin(math.radians(origin[2]))
    dx, dy = body.x - origin[0], body.y - origin[1]
    return dict(x=c * dx + s * dy, y=-s * dx + c * dy, yaw=body.yaw - origin[2], commands=commands)


class PoseFeedbackTest(unittest.TestCase):
    def test_combined_steering_respects_limit_in_both_directions(self):
        step = dict(kind='drive', rpm=30, deg=90)
        origin = Body(origin=(0.0, 0.0, 0.0)).pose()
        for sign in (-1, 1):
            with self.subTest(sign=sign):
                fb = PoseFeedback([step], {'max_steer_deg': 5}, 'on')
                fb.start(origin)
                fb.begin_step(step, origin)
                pose = Body(origin=(50.0 * sign, 0.0, -6.0 * sign)).pose()
                travel, _ = fb.drive(step, pose, None)
                self.assertEqual(travel, 90 + 5 * sign)
                self.assertEqual(fb.last['total_steer_deg'], 5 * sign)
                self.assertEqual(fb.last['steer_deg'], 5 * sign)
                self.assertEqual(fb.last['yaw_comp_deg'], 5 * sign)

    def test_profile_heading_target_without_course(self):
        hold_last = {'applied_yaw_rpm': 0.0}
        log_hold_target(hold_last, 20.0, None, None)
        self.assertEqual(hold_last, {'applied_yaw_rpm': 0.0, 'pose_fb_yaw_deg': 20.0})

    def test_off_and_shadow_do_not_change_commands(self):
        plain = run('off')
        shadow = run('shadow')
        profile = FloatProfile(validate(lateral_plan(), CAP, max_travel_deg=90.0), CAP)   # no pose_fb at all
        self.assertIsNone(profile.heading_target_deg())
        self.assertEqual(plain['commands'], shadow['commands'])

    def test_on_closes_the_route_better_than_off(self):
        off, on = run('off'), run('on')
        off_err, on_err = math.hypot(off['x'], off['y']), math.hypot(on['x'], on['y'])
        self.assertGreater(off_err, 5.0)
        self.assertLess(on_err, off_err / 3)
        self.assertLess(abs(on['yaw']), abs(off['yaw']))

    def test_components_can_be_disabled(self):
        body = Body()
        steps = validate(lateral_plan(), CAP, max_travel_deg=90.0)
        fb = PoseFeedback(steps, dict(mode='on', cross=False, heading=False))
        self.assertFalse(fb.applies('cross'))
        self.assertTrue(fb.applies('along'))
        fb.start(body.pose())
        self.assertIsNone(fb.heading_target_deg())

    def test_heading_target_is_continuous_across_a_half_turn(self):
        steps = grounded([dict(kind='rest', seconds=1), dict(kind='spin', rpm=-30, target_deg=180, seconds=12),
                          dict(kind='rest', seconds=1), dict(kind='drive', rpm=30, target_distance_m=.2, seconds=6)])
        body = Body(bias_deg=0.0, origin=(0.0, 0.0, 170.0))
        profile = FloatProfile(steps, CAP, grounded=True)
        profile.pose_fb = PoseFeedback(steps, dict(mode='on'))
        t = 0.0
        while True:
            out = profile.apply(t, snap(), True, True, body.pose())
            if out == 'done':
                break
            body.step(out, profile, .01)
            t += .01
            if profile.steps[profile.index]['kind'] == 'drive':
                self.assertAlmostEqual(profile.heading_target_deg(), 350.0, places=6)

    def test_large_cross_track_error_stops(self):
        steps = grounded([dict(kind='drive', rpm=30, target_distance_m=.5, seconds=8)])
        profile = FloatProfile(steps, CAP, grounded=True)
        profile.pose_fb = PoseFeedback(steps, dict(mode='on', max_cross_m=.02))
        p = SimpleNamespace(x_mm=0.0, y_mm=0.0, yaw_deg=0.0, vx_mps=0.0, vy_mps=0.0, validity=0x3F)
        profile.apply(0.0, snap(), True, True, p)
        with self.assertRaises(FloatStop):
            profile.apply(.1, snap(), True, True, SimpleNamespace(**{**vars(p), 'y_mm': 30.0}))

    def test_invalid_position_stops_only_when_computing(self):
        steps = validate([dict(kind='drive', rpm=30, target_distance_m=.5, seconds=8)], CAP)
        bad = SimpleNamespace(x_mm=0.0, y_mm=0.0, yaw_deg=0.0, vx_mps=0.0, vy_mps=0.0, validity=0x3C)
        plain = FloatProfile(steps, CAP)
        plain.pose_fb = PoseFeedback(steps, {}, 'off')
        plain.apply(0.0, snap(), True, True, bad)
        shadow = FloatProfile(steps, CAP)
        shadow.pose_fb = PoseFeedback(steps, {}, 'shadow')
        with self.assertRaises(FloatStop):
            shadow.apply(0.0, snap(), True, True, bad)

    def test_config_validation(self):
        self.assertEqual(parse_config(None)['mode'], 'off')
        self.assertEqual(parse_config(dict(mode='on'), 'shadow')['mode'], 'shadow')
        self.assertEqual(parse_config(dict(mode='on'), 'plan')['mode'], 'on')
        for bad in (dict(mode='auto'), dict(cross_kp_deg_per_m=500), dict(heading=1), dict(typo=True)):
            with self.assertRaises(ValueError):
                parse_config(bad)

    def test_rest_can_hold_steer_angle(self):
        steps = validate([dict(kind='rest', deg=90, seconds=0.2, )], CAP, grounded=True)
        profile = FloatProfile(steps, CAP, grounded=True)
        p = SimpleNamespace(x_mm=0.0, y_mm=0.0, yaw_deg=0.0, vx_mps=0.0, vy_mps=0.0, validity=0x3F)
        out = profile.apply(0.0, snap(), True, True, p)
        self.assertAlmostEqual(out.left_x, -1.0, places=6)
        self.assertEqual(out.right_y, 0.0)
        self.assertFalse(out.neutral)
        with self.assertRaises(ValueError):
            validate([dict(kind='rest', deg=95, seconds=0.5)], CAP, grounded=True)

    def test_grounded_cap_supports_320_rpm_and_high_speed_lateral_and_box(self):
        self.assertGreaterEqual(GROUNDED_PROFILE_MAX_RPM, 320)

        def lateral_plan_hs(rpm, ramp):
            return [
                dict(kind='rest', seconds=0.5),
                dict(kind='drive', rpm=-rpm, target_distance_m=1.5, ramp_rpm_s=ramp, seconds=10.0),
                dict(kind='rest', deg=0, seconds=0.3),
                dict(kind='steer', deg=90, seconds=2.5, settle_deg=1.5),
                dict(kind='drive', rpm=min(rpm, 150), deg=90, target_distance_m=0.4, ramp_rpm_s=300, seconds=6.0),
                dict(kind='rest', deg=90, seconds=0.3),
                dict(kind='drive', rpm=-min(rpm, 150), deg=90, target_distance_m=0.4, ramp_rpm_s=300, seconds=6.0),
                dict(kind='rest', deg=90, seconds=0.3),
                dict(kind='steer', deg=0, seconds=2.5, settle_deg=1.5),
                dict(kind='drive', rpm=rpm, target_distance_m=1.5, ramp_rpm_s=ramp, seconds=10.0),
                dict(kind='rest', seconds=0.5),
            ]

        def box_plan_hs(rpm, ramp):
            return [
                dict(kind='rest', seconds=0.5),
                dict(kind='drive', rpm=rpm, target_distance_m=1.2, ramp_rpm_s=ramp, seconds=10.0),
                dict(kind='rest', deg=0, seconds=0.3),
                dict(kind='steer', deg=90, seconds=2.5, settle_deg=1.5),
                dict(kind='drive', rpm=rpm, deg=90, target_distance_m=1.0, ramp_rpm_s=ramp, seconds=10.0),
                dict(kind='rest', deg=90, seconds=0.3),
                dict(kind='steer', deg=0, seconds=2.5, settle_deg=1.5),
                dict(kind='drive', rpm=-rpm, target_distance_m=1.2, ramp_rpm_s=ramp, seconds=10.0),
                dict(kind='rest', deg=0, seconds=0.3),
                dict(kind='steer', deg=90, seconds=2.5, settle_deg=1.5),
                dict(kind='drive', rpm=-rpm, deg=90, target_distance_m=1.0, ramp_rpm_s=ramp, seconds=10.0),
                dict(kind='rest', seconds=0.5),
            ]

        cap = 320.0
        for name, plan_fn in (('lateral', lateral_plan_hs), ('box', box_plan_hs)):
            for rpm, ramp in ((250, 500), (300, 600)):
                with self.subTest(plan=name, rpm=rpm, ramp=ramp):
                    steps = validate(plan_fn(rpm, ramp), cap, max_travel_deg=90.0, grounded=True)
                    steps[0].update(max_travel_m=1.8, max_yaw_deg=10.0)
                    profile = FloatProfile(steps, cap, grounded=True)
                    profile.pose_fb = PoseFeedback(steps, {'mode': 'on'})
                    x = y = yaw = vx = vy = wheel_rpm = steer_deg = 0.0
                    captured = None
                    delay_ticks = 3
                    def mkpose():
                        return SimpleNamespace(x_mm=x, y_mm=y, yaw_deg=yaw, vx_mps=vx, vy_mps=vy, validity=0x3F)
                    pose_buf = deque([mkpose()] * (delay_ticks + 1), maxlen=delay_ticks + 1)
                    cmd_buf = deque([(0.0, 0.0)] * (delay_ticks + 1), maxlen=delay_ticks + 1)
                    t = 0.0
                    dt = 0.01
                    max_cross_mm = 0.0
                    steer_reversals = 0
                    prev_steer = 0.0
                    prev_idx = None
                    while t < 40.0:
                        out = profile.apply(t, snap(), True, True, pose_buf[0], steer_deg=(steer_deg,) * 3)
                        if out == 'done':
                            break
                        if profile.index != prev_idx:
                            prev_steer = 0.0
                            prev_idx = profile.index
                        cmd_buf.append((-out.right_y * cap, -out.left_x * 90.0))
                        eff_rpm, eff_deg = cmd_buf[0]
                        steer_err = abs(math.remainder(eff_deg - steer_deg, 360.0))
                        scale = 1.0 if steer_err <= 5.0 else (
                            0.0 if steer_err >= 30.0 else 0.5 + 0.5 * math.cos(math.pi * (steer_err - 5.0) / 25.0))
                        wheel_rpm += (dt / (0.04 + dt)) * (eff_rpm * scale - wheel_rpm)
                        steer_deg += max(-480.0, min(480.0, math.remainder(eff_deg - steer_deg, 360.0) / 0.04)) * dt
                        v = wheel_rpm * V_PER_RPM
                        heading = math.radians(yaw + steer_deg + 0.5)
                        vx = v * math.cos(heading)
                        vy = v * math.sin(heading)
                        x += vx * 1000.0 * dt
                        y += vy * 1000.0 * dt
                        if abs(wheel_rpm) > 1.0:
                            if profile.nominal_travel_deg() != 0.0:
                                captured = None
                                yaw += 0.5 * dt
                            else:
                                tgt = profile.heading_target_deg()
                                if tgt is None:
                                    captured = yaw if captured is None else captured
                                    tgt = captured
                                yaw += (tgt - yaw) * min(1.0, 2.0 * dt)
                        pose_buf.append(mkpose())
                        if profile.fb and profile.fb.last and profile.fb.last.get('cross_mm') is not None:
                            max_cross_mm = max(max_cross_mm, abs(profile.fb.last['cross_mm']))
                            st = profile.fb.last.get('total_steer_deg', 0.0)
                            if st * prev_steer < 0 and abs(st - prev_steer) > 0.5:
                                steer_reversals += 1
                            prev_steer = st
                        t += dt
                    self.assertEqual(out, 'done')
                    final_err_mm = math.hypot(x, y)
                    self.assertLess(final_err_mm, 15.0)
                    self.assertLess(max_cross_mm, 20.0)
                    self.assertLessEqual(steer_reversals, 1)


if __name__ == '__main__':
    unittest.main()
