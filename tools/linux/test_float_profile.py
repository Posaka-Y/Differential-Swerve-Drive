import math
import unittest
from types import SimpleNamespace

from dualsense_control import ControlSnapshot
from float_profile import FloatProfile, FloatStop, check_ground_plan, default_steps, load_profile, planned_travel_m, validate

CAP = 40.0


def snap(**kw):
    base = dict(connected=True, device_path='', device_name='', transport='bt', controller_id='', sample_sequence=1,
                sample_age_ms=2.0, left_x=0.0, left_y=0.0, right_x=0.0, right_y=0.0, left_trigger=0.0,
                right_trigger=0.0, deadman=False, options=False, ps=False, speed_scale=1.0, command_active=False,
                vx_mps=0.0, vy_mps=0.0, omega_rad_s=0.0, circle=False, neutral=True)
    base.update(kw)
    return ControlSnapshot(**base)


def pose(x=0.0, y=0.0, yaw=0.0, v=0.0):
    return SimpleNamespace(x_mm=x, y_mm=y, yaw_deg=yaw, vx_mps=v, vy_mps=0.0)


class FloatProfileTest(unittest.TestCase):
    def test_short_rest_requires_grounded_profile(self):
        rest = dict(kind='rest', seconds=0.2)
        self.assertEqual(validate([rest], 210, grounded=True)[0]['seconds'], 0.2)
        with self.assertRaises(ValueError):
            validate([rest], 40)
        for step in (dict(rest, seconds=0.19), dict(kind='steer', seconds=0.2)):
            with self.assertRaises(ValueError):
                validate([step], 210, grounded=True)

    def run_until(self, profile, t_end, dt=0.01, aligned_at=0.5):
        outs, t = [], 0.0
        while t < t_end:
            out = profile.apply(t, snap(), True, t >= aligned_at, pose())
            outs.append((t, out))
            if out == 'done':
                break
            t += dt
        return outs

    def test_default_profile_respects_cap_and_inserts_rests(self):
        steps = validate(default_steps(CAP), CAP)
        drives = [s for s in steps if s['kind'] == 'drive']
        self.assertEqual(max(abs(s['rpm']) for s in drives), 40)
        for a, b in zip(steps, steps[1:]):
            if a['kind'] != b['kind'] or a['kind'] == 'drive':
                self.assertIn('rest', (a['kind'], b['kind']))
        self.assertTrue(all(abs(s['rpm']) <= 30 for s in validate(default_steps(30), 30) if s['kind'] == 'drive'))

    def test_rejects_over_cap_and_bad_steps(self):
        for bad in ([dict(kind='drive', rpm=41, seconds=2)], [dict(kind='spin', rpm=50, seconds=2)],
                    [dict(kind='fly', seconds=2)], [dict(kind='rest', seconds=0.1)],
                    [dict(kind='steer', deg=120, seconds=2)], []):
            with self.assertRaises(ValueError):
                validate(bad, CAP)

    def test_passes_operator_input_until_armed(self):
        profile = FloatProfile(validate([dict(kind='drive', rpm=20, seconds=1)], CAP), CAP)
        real = snap(options=True)
        self.assertIs(profile.apply(0.0, real, False, False, pose()), real)

    def test_aligns_with_neutral_r1_then_maps_steps(self):
        steps = validate([dict(kind='drive', rpm=20, seconds=1), dict(kind='steer', deg=45, seconds=1),
                          dict(kind='spin', rpm=-20, seconds=1)], CAP)
        events = []
        profile = FloatProfile(steps, CAP, lambda name, **f: events.append((name, f)))
        first = profile.apply(0.0, snap(), True, False, pose())
        self.assertTrue(first.deadman and first.neutral and first.right_y == 0)
        outs = self.run_until(profile, 20)
        self.assertEqual(outs[-1][1], 'done')
        by_kind = {}
        for _, out in outs[:-1]:
            if out.right_y:
                by_kind['drive'] = out
            elif out.right_x:
                by_kind['spin'] = out
            elif out.left_x:
                by_kind['steer'] = out
        self.assertAlmostEqual(-by_kind['drive'].right_y * CAP, 20)      # runner: wheel = -right_y * cap
        self.assertAlmostEqual(-by_kind['steer'].left_x * 90, 45)        # runner: angle = -left_x * 90
        self.assertAlmostEqual(by_kind['spin'].right_x * CAP, -20)       # runner: spin = right_x * min(cap, 45)
        self.assertTrue(all(o.deadman for _, o in outs[:-1]))
        names = [e[0] for e in events]
        self.assertEqual(names[0], 'float_profile_start')
        self.assertEqual(names[-1], 'float_profile_done')
        self.assertEqual(names.count('float_step'), len(steps))

    def test_operator_input_aborts(self):
        profile = FloatProfile(validate([dict(kind='drive', rpm=20, seconds=5)], CAP), CAP)
        profile.apply(0.0, snap(), True, True, pose())
        with self.assertRaises(FloatStop):
            profile.apply(0.1, snap(deadman=True), True, True, pose())
        with self.assertRaises(FloatStop):
            profile.apply(0.2, snap(right_y=-0.5), True, True, pose())

    def test_body_motion_means_not_floated(self):
        for moved in (pose(x=40.0), pose(yaw=4.0), pose(v=0.1)):
            profile = FloatProfile(validate([dict(kind='drive', rpm=20, seconds=5)], CAP), CAP)
            profile.apply(0.0, snap(), True, True, pose())
            with self.assertRaises(FloatStop):
                profile.apply(0.1, snap(), True, True, moved)
        profile = FloatProfile(validate([dict(kind='drive', rpm=20, seconds=5)], CAP), CAP)
        with self.assertRaises(FloatStop):
            profile.apply(0.0, snap(), True, True, None)

    def test_grounded_allows_travel_within_bounds(self):
        profile = FloatProfile(validate([dict(kind='drive', rpm=20, seconds=5)], CAP), CAP, grounded=True)
        profile.apply(0.0, snap(), True, True, pose())
        profile.apply(0.1, snap(), True, True, pose(x=300.0, yaw=5.0, v=0.3))
        for out in (pose(x=520.0), pose(yaw=11.0), pose(v=0.5)):
            with self.assertRaises(FloatStop):
                profile.apply(0.2, snap(), True, True, out)

    def test_grounded_plan_checks(self):
        ok = load_profile('float_profile_straight_steer.json', 20, grounded=True)
        self.assertTrue(any(s['kind'] == 'drive' for s in ok))
        with self.assertRaises(ValueError):
            check_ground_plan(validate([dict(kind='drive', rpm=20, seconds=6)], CAP))   # 0.41 m
        # Diagonal / sideways travel is allowed on the floor; the planar distance is bounded.
        check_ground_plan(validate([dict(kind='drive', rpm=20, deg=90, seconds=1)], CAP, max_travel_deg=90))
        with self.assertRaises(ValueError):
            validate([dict(kind='drive', rpm=20, deg=90, seconds=1)], CAP)
        check_ground_plan(validate([dict(kind='drive', rpm=20, seconds=4), dict(kind='drive', rpm=-20, seconds=4),
                                    dict(kind='drive', rpm=20, seconds=4)], CAP))

    def test_ramped_drive_is_a_trapezoid(self):
        steps = validate([dict(kind='drive', rpm=40, seconds=2.6, ramp_rpm_s=50)], CAP)
        profile = FloatProfile(steps, CAP, grounded=True)
        profile.apply(0.0, snap(), True, True, pose())
        for t, rpm in ((0.4, 20), (1.3, 40), (2.2, 20)):
            out = profile.apply(t, snap(), True, True, pose())
            self.assertAlmostEqual(-out.right_y * CAP, rpm, places=6)
        self.assertAlmostEqual(planned_travel_m(steps), 40 / 60 * 2 * math.pi * 0.0325 * 1.8, places=6)
        for bad in (dict(kind='drive', rpm=40, seconds=1.0, ramp_rpm_s=50),
                    dict(kind='steer', deg=10, seconds=1.0, ramp_rpm_s=50),
                    dict(kind='drive', rpm=40, seconds=3.0, ramp_rpm_s=0)):
            with self.assertRaises(ValueError):
                validate([bad], CAP)

    def test_plan_can_raise_travel_bound_up_to_hard_max(self):
        import json, os, tempfile
        steps = [dict(kind='drive', rpm=20, seconds=12)]          # ~0.82 m
        for bound, ok in ((1.0, True), (0.5, False), (2.5, False)):
            with tempfile.NamedTemporaryFile('w', suffix='.json', delete=False) as f:
                json.dump(dict(max_travel_m=bound, steps=steps), f)
            try:
                if ok:
                    loaded = load_profile(f.name, CAP, grounded=True)
                    profile = FloatProfile(loaded, CAP, grounded=True)
                    profile.apply(0.0, snap(), True, True, pose())
                    profile.apply(0.1, snap(), True, True, pose(x=1050.0))
                    with self.assertRaises(FloatStop):
                        profile.apply(0.2, snap(), True, True, pose(x=1150.0))
                else:
                    with self.assertRaises(ValueError):
                        load_profile(f.name, CAP, grounded=True)
            finally:
                os.unlink(f.name)

    def test_plan_can_raise_yaw_bound_for_spin(self):
        import json, os, tempfile
        with tempfile.NamedTemporaryFile('w', suffix='.json', delete=False) as f:
            json.dump(dict(max_yaw_deg=120, steps=[dict(kind='spin', rpm=20, seconds=3)]), f)
        try:
            profile = FloatProfile(load_profile(f.name, CAP, grounded=True), CAP, grounded=True)
            profile.apply(0.0, snap(), True, True, pose())
            profile.apply(0.1, snap(), True, True, pose(yaw=90.0))
            with self.assertRaises(FloatStop):
                profile.apply(0.2, snap(), True, True, pose(yaw=125.0))
        finally:
            os.unlink(f.name)
        with tempfile.NamedTemporaryFile('w', suffix='.json', delete=False) as f:
            json.dump(dict(max_yaw_deg=200, steps=[dict(kind='spin', rpm=20, seconds=3)]), f)
        try:
            with self.assertRaises(ValueError):
                load_profile(f.name, CAP, grounded=True)
        finally:
            os.unlink(f.name)

    def test_pre_aimed_diagonal_has_no_rest_and_planar_travel(self):
        steps = validate([dict(kind='steer', deg=45, seconds=1.5), dict(kind='drive', rpm=20, deg=45, seconds=4),
                          dict(kind='drive', rpm=-20, deg=45, seconds=4)], CAP, max_travel_deg=90)
        self.assertEqual([s['kind'] for s in steps], ['steer', 'drive', 'rest', 'drive'])
        leg = 20 / 60 * 2 * math.pi * 0.0325 * 4
        self.assertAlmostEqual(planned_travel_m(steps), leg, places=6)
        side = validate([dict(kind='drive', rpm=20, deg=90, seconds=4), dict(kind='drive', rpm=20, deg=0, seconds=4)],
                        CAP, max_travel_deg=90)
        self.assertAlmostEqual(planned_travel_m(side), math.hypot(leg, leg), places=6)

    def test_high_speed_braking_tapers_to_floor_before_target(self):
        steps = validate([dict(kind='drive', rpm=300, target_distance_m=1.5, ramp_rpm_s=600, seconds=8.0)],
                         320.0, grounded=True)
        steps[0]['max_travel_m'] = 1.6
        profile = FloatProfile(steps, 320.0, grounded=True)
        profile.apply(0.0, snap(), True, True, pose())
        # At 5.5 mm remaining (0.5 mm above BRAKE_STOP_LEAD_M), command tapers to the 6 rpm creep floor.
        out = profile.apply(2.0, snap(), True, True, pose(x=1494.5))
        self.assertAlmostEqual(-out.right_y * 320.0, 6.0, places=4)
        # At 25 mm remaining, lag-compensated braking is strictly slower than uncompensated sqrt(2*a*r).
        out_mid = profile.apply(2.0, snap(), True, True, pose(x=1475.0))
        cmd_mid = -out_mid.right_y * 320.0
        uncomp = math.sqrt(2.0 * 600.0 * 0.025 / (2 * math.pi * 0.0325 / 60.0))
        self.assertLess(cmd_mid, uncomp * 0.7)


if __name__ == '__main__':
    unittest.main()
