from pathlib import Path
import json
import math
import tempfile
import unittest
from dataclasses import dataclass, replace

from odom_feedback import YawFeedback, pose_from_record
from local_pose import LocalReference, load_reference
from auto_straight import AutoReturn, AutoStraight, GroundSteer, GuardStop, Limits, WallCourse, load_plan, WHEEL_RADIUS_M


@dataclass(frozen=True)
class Snap:
    deadman: bool = False
    neutral: bool = True
    options: bool = False
    right_y: float = 0.0
    right_x: float = 0.0
    left_x: float = 0.0
    circle: bool = False


PLAN = dict(dwell_s=2.0, trials=[
    dict(name='a', wheel_rpm=30, leg_m=0.8, hold=dict(kp=1.0, ki=0.5, max_ratio=0.2, tau_s=0.25)),
    dict(name='b', wheel_rpm=40, leg_m=0.8, hold=dict(kp=1.5, ki=0.5, max_ratio=0.2, tau_s=0.25))])


class Sim:
    """Robot on a line along +X at yaw 90deg in the odom frame; wall 1.24 m to the left,
    obstacle `obstacle_m` ahead of the start."""

    def __init__(self, plan=PLAN, obstacle_m=1.6, lateral_drift=0.0, **lim):
        f = tempfile.NamedTemporaryFile('w', suffix='.json', delete=False)
        json.dump(plan, f)
        f.close()
        self.lim = Limits(front_stop_m=0.35, max_rpm=lim.pop('max_rpm', 40), **lim)
        self.plan = load_plan(f.name, self.lim)
        self.events, self.gains = [], []
        self.auto = AutoStraight(self.plan, self.lim, lambda *g: self.gains.append(g),
                                 lambda name, **kw: self.events.append((name, kw)))
        self.s = 0.0
        self.lateral = 0.0
        self.drift = lateral_drift
        self.obstacle = obstacle_m
        self.t = 0.0

    def pose(self):
        # body +X = odom +Y (yaw 90deg): check the frame transform in body_offset
        return pose_from_record(dict(id='0x304', boot=1, frame_epoch=1, config_revision=5,
                                     value=dict(x_mm=100 - self.lateral * 1000, y_mm=200 + self.s * 1000,
                                                yaw_deg=90.0, yaw_degps=0, vx_mps=0, vy_mps=0,
                                                flags=2, validity=0x27)), self.t)

    def lidar(self):
        return dict(t=self.t, forward_clear_m=self.obstacle - self.s, wall0_d_m=1.24 - self.lateral, wall0_normal_deg=88.0)

    def run(self, seconds=120, dt=0.01, snap_fn=lambda t: Snap(), lidar_fn=None):
        moving = False
        r1_ready = False
        for _ in range(int(seconds / dt)):
            self.t += dt
            out = self.auto.update(self.t, snap_fn(self.t), self.pose(), (lidar_fn or (lambda s: s.lidar()))(self),
                                   armed=self.t > 0.5, stationary=not moving)
            if out == 'done':
                return 'done'
            snap, rpm = out
            if not snap.deadman:
                r1_ready = False
            elif snap.neutral:
                r1_ready = True
            if rpm:
                assert r1_ready, "operation controller requires neutral R1 before motion"
            v = rpm / 1.1 * 2 * math.pi * WHEEL_RADIUS_M / 60 if snap.deadman else 0.0
            moving = v > 0
            self.s += -snap.right_y * v * dt
            self.lateral += self.drift * v * dt
        return 'timeout'


class AutoStraightTest(unittest.TestCase):
    def test_offset_laser_turn_about_vehicle_center(self):
        trial = dict(PLAN['trials'][0], wheel_rpm=20, lateral_kp_deg_per_m=50, right_wall_profile_m=[[0, 1.4], [.8, 1.4]],
                     right_wall_normal_profile_deg=[[0, -90], [.8, -90]])
        sim = Sim(dict(PLAN, trials=[trial], lidar_mount_xy_m=[.275, 0.]))
        for yaw in (-4., 4.):
            distance = 1.4 + .275 * math.sin(math.radians(yaw))
            lateral, measured_yaw = sim.auto.course.observe(
                0., dict(right_wall_normal_deg=-90. - yaw, wall0_d_m=distance))
            self.assertAlmostEqual(lateral, 0.)
            self.assertAlmostEqual(measured_yaw, yaw)

    def test_fusion_holds_one_missing_scan_then_requires_a_fresh_wall(self):
        sim = Sim()
        course = WallCourse([[0, 1.45], [0.8, 1.45]], [[0, -90], [0.8, -90]],
                            align_observation_time=True)
        starting = replace(sim.pose(), received_s=1.0)
        wall = dict(t=1.0, wall0_d_m=1.45, right_wall_normal_deg=-90)
        missing = dict(t=1.025, wall0_d_m=None, right_wall_normal_deg=None)
        course.start(starting, wall, .6)
        course.remember(starting)
        sim.s = .01
        next_pose = replace(sim.pose(), received_s=1.024)
        course.remember(next_pose)
        self.assertIsNone(course.update(next_pose, missing, sim.lim, tick=1.026))
        self.assertAlmostEqual(course.offset(next_pose)[0], .01)
        self.assertEqual(course.scan_at, 1.0)
        self.assertIsNone(course.update(next_pose, missing, sim.lim, tick=1.04))
        self.assertIsNotNone(course.update(next_pose, dict(wall, t=1.05), sim.lim, tick=1.05))
        self.assertIsNone(course.missing_scan_at)

        course.update(next_pose, dict(missing, t=1.075), sim.lim, tick=1.075)
        with self.assertRaisesRegex(GuardStop, 'two consecutive'):
            course.update(next_pose, dict(missing, t=1.09), sim.lim, tick=1.09)
        with self.assertRaisesRegex(GuardStop, 'did not recover'):
            course.update(next_pose, dict(missing, t=1.075), sim.lim, tick=1.16)

    def test_fusion_waits_at_turn_for_wall_and_preserves_obstacle_guard(self):
        trial = dict(PLAN['trials'][0], wheel_rpm=10, lateral_kp_deg_per_m=100,
                     right_wall_profile_m=[[0, 1.45], [0.8, 1.45]],
                     right_wall_normal_profile_deg=[[0, -90], [0.8, -90]])
        sim = Sim(dict(dwell_s=2, trials=[trial], course_fusion_time_aligned=True))
        auto = sim.auto
        wall = dict(t=1.0, wall0_d_m=1.45, right_wall_normal_deg=-90, forward_clear_m=1.5)
        sim.t = 1.0
        auto.course.start(sim.pose(), wall, .6)
        auto.origin = auto.course.origin
        auto.leg_m = .8
        auto.phase, auto.since = 'dwell_out', -2.0
        sim.t = 1.025
        missing = dict(wall, t=sim.t, wall0_d_m=None, right_wall_normal_deg=None)
        snap, rpm = auto.update(sim.t, Snap(), sim.pose(), missing, True, True)
        self.assertEqual((auto.phase, snap.deadman, rpm), ('dwell_out', False, 0.0))
        self.assertEqual(sim.events[-1][0], 'auto_course_wall_hold')
        sim.t = 1.05
        auto.update(sim.t, Snap(), sim.pose(), dict(wall, t=sim.t), True, True)
        self.assertEqual(auto.phase, 'back')
        self.assertIn('auto_course_wall_recovered', [name for name, _ in sim.events])
        auto.phase = 'out'
        sim.t = 1.075
        with self.assertRaisesRegex(GuardStop, 'obstacle ahead'):
            auto.update(sim.t, Snap(), sim.pose(), dict(missing, t=sim.t, forward_clear_m=.15), True, False)

    def test_course_fusion_pairs_scan_with_same_generation_pose(self):
        course = WallCourse([[0, 1.45], [0.8, 1.45]], [[0, -90], [0.8, -90]],
                            align_observation_time=True)
        sim = Sim()
        before = replace(sim.pose(), received_s=1.0, yaw_deg=179.0)
        after = replace(before, received_s=1.04, yaw_deg=-179.0, x_mm=before.x_mm + 40)
        course.remember(before)
        self.assertEqual(course.pose_at_scan(before, 1.02), before)
        course.remember(after)
        matched = course.pose_at_scan(after, 1.02)
        self.assertEqual(matched.received_s, 1.02)
        self.assertAlmostEqual(matched.x_mm, before.x_mm + 20)
        self.assertAlmostEqual(matched.yaw_deg, 180)
        with self.assertRaisesRegex(GuardStop, 'no fresh F405'):
            course.pose_at_scan(after, 1.11)
        restarted = replace(after, received_s=1.05, generation=(2, 1, 5))
        course.remember(restarted)
        with self.assertRaisesRegex(GuardStop, 'no fresh F405'):
            course.pose_at_scan(restarted, 1.04)

    def test_course_fusion_is_opt_in_through_plan(self):
        with self.assertRaisesRegex(ValueError, 'requires surveyed'):
            Sim(dict(PLAN, course_fusion_time_aligned=True))
        trial = dict(PLAN['trials'][0], wheel_rpm=10, lateral_kp_deg_per_m=100,
                     right_wall_profile_m=[[0, 1.45], [0.8, 1.45]],
                     right_wall_normal_profile_deg=[[0, -90], [0.8, -90]])
        plan = dict(dwell_s=2, trials=[trial])
        self.assertIsNone(Sim(plan).auto.course.poses)
        sim = Sim(dict(plan, course_fusion_time_aligned=True))
        self.assertEqual(sim.run(lidar_fn=lambda s: dict(s.lidar(), t=s.t - 0.005,
                                                        right_wall_normal_deg=-90, wall0_d_m=1.45)), 'done')

    def test_time_aligned_wall_update_reaches_steering_and_heading_hold(self):
        trial = dict(PLAN['trials'][0], wheel_rpm=10, lateral_kp_deg_per_m=100,
                     right_wall_profile_m=[[0, 1.45], [0.8, 1.45]],
                     right_wall_normal_profile_deg=[[0, -90], [0.8, -90]])
        sim = Sim(dict(dwell_s=2, trials=[trial], course_fusion_time_aligned=True))
        course = sim.auto.course
        pose = replace(sim.pose(), received_s=1.0, yaw_rate_degps=0.3)
        wall = dict(t=1.0, right_wall_normal_deg=-90, wall0_d_m=1.45)
        course.start(pose, wall, 0.6)
        before = replace(pose, received_s=1.02)
        current = replace(pose, received_s=1.04)
        course.remember(before)
        course.remember(current)
        course.update(current, dict(wall, t=1.03, wall0_d_m=1.49, right_wall_normal_deg=-91), sim.lim)

        hold_pose, target = course.heading_feedback(current)
        self.assertEqual(target, pose.yaw_deg)
        self.assertGreater(hold_pose.yaw_deg, pose.yaw_deg)
        self.assertEqual(hold_pose.yaw_rate_degps, pose.yaw_rate_degps)
        self.assertLess(sim.auto.lateral_steer_deg(current, 1), 0)
        self.assertGreater(sim.auto.lateral_steer_deg(current, -1), 0)
        self.assertAlmostEqual(course.wall_receive_skew_s, 0)
        feedback = YawFeedback(-1, low_speed_hold=True)
        self.addCleanup(feedback.close)
        for travel in (15, -15):
            feedback.hold_release()
            feedback.hold(1.04, .01, travel, hold_pose, target_deg=target)
            self.assertEqual(feedback.hold_last['target_deg'], target)
            self.assertAlmostEqual(feedback.hold_last['error_deg'], target - hold_pose.yaw_deg, places=3)

    def test_roundtrip_uses_separate_return_speed_after_stationary_turn(self):
        trial = dict(PLAN['trials'][0], wheel_rpm=100, leg_m=1.8, return_wheel_rpm=40)
        sim = Sim(dict(dwell_s=2, trials=[trial]), obstacle_m=3, max_rpm=100)
        demands = {}
        update = sim.auto.update

        def observe(*args, **kwargs):
            result = update(*args, **kwargs)
            if result != 'done' and result[1]:
                demands.setdefault(sim.auto.phase, []).append(result[1])
            return result

        sim.auto.update = observe
        self.assertEqual(sim.run(), 'done')
        self.assertEqual(set(demands['out']), {100})
        self.assertEqual((max(demands['back']), min(demands['back'])), (40, 10))
        self.assertIn(('auto_phase', 'dwell_out'), [(name, data.get('phase')) for name, data in sim.events])
        self.assertLess(abs(sim.s), .008)

    def test_roundtrip_rejects_a_return_speed_above_forty_rpm(self):
        trial = dict(PLAN['trials'][0], wheel_rpm=100, return_wheel_rpm=41)
        with self.assertRaisesRegex(ValueError, 'return_wheel_rpm'):
            Sim(dict(dwell_s=2, trials=[trial]), max_rpm=100)

    def test_60_rpm_roundtrip_realigns_in_both_directions_before_next_trial(self):
        trial = dict(PLAN['trials'][0], wheel_rpm=60, lateral_kp_deg_per_m=100,
                     right_wall_profile_m=[[0, 1.45], [0.8, 1.45]],
                     right_wall_normal_profile_deg=[[0, -90], [0.8, -90]])
        plan = dict(dwell_s=2, trials=[trial], repeat=2, return_realign=True)
        for lateral, direction in ((0.032, 'right'), (-0.032, 'left')):
            with self.subTest(direction=direction):
                sim = Sim(plan, max_rpm=60)
                auto = sim.auto
                auto.prepare_forward = True
                pose = sim.pose()
                wall = dict(t=0.0, wall0_d_m=1.45, right_wall_normal_deg=-90,
                            left_clear_m=1.0, right_clear_m=1.0)
                auto.course.start(pose, wall, .6)
                auto.origin = auto.course.origin
                auto.leg_m = .8
                auto.phase, auto.since = 'dwell_back', 0.0

                def update(t, error, stationary=True):
                    wall.update(t=t, wall0_d_m=1.45 + error)
                    return auto.update(t, Snap(), pose, wall, True, stationary, steer_deg=[0, 0, 0])

                self.assertEqual(update(2.0, lateral)[1], 0)
                self.assertEqual(auto.wall_motion, direction)
                self.assertEqual(update(2.1, lateral)[1], 0)
                self.assertEqual(update(2.2, lateral)[1], 5)
                self.assertEqual(update(2.3, lateral / 6, False)[1], 0)
                self.assertEqual(update(2.4, lateral / 6)[1], 0)
                self.assertEqual(update(3.0, lateral / 6)[1], 0)
                self.assertEqual((auto.k, auto.phase), (1, 'forward_setup'))
                before, after = [fields for name, fields in sim.events if name.startswith('origin_realign_')]
                self.assertAlmostEqual(before['lateral_lidar_m'], lateral)
                self.assertTrue(after['moved'])
                self.assertAlmostEqual(after['lateral_lidar_m'], lateral / 6)

    def test_return_realign_requires_survey_and_checks_clearance(self):
        trial = dict(PLAN['trials'][0])
        with self.assertRaisesRegex(ValueError, 'requires surveyed'):
            Sim(dict(dwell_s=2, trials=[trial], return_realign=True))
        trial.update(wheel_rpm=10, lateral_kp_deg_per_m=100,
                     right_wall_profile_m=[[0, 1.45], [0.8, 1.45]],
                     right_wall_normal_profile_deg=[[0, -90], [0.8, -90]])
        sim = Sim(dict(dwell_s=2, trials=[trial], return_realign=True))
        pose = sim.pose()
        wall = dict(t=0.0, wall0_d_m=1.45, right_wall_normal_deg=-90, right_clear_m=0.2)
        auto = sim.auto
        auto.course.start(pose, wall, .6)
        auto.origin, auto.leg_m = auto.course.origin, .8
        auto.phase, auto.since = 'dwell_back', 0.0
        wall.update(t=2.0, wall0_d_m=1.48)
        auto.update(2.0, Snap(), pose, wall, True, True)
        wall['t'] = 2.1
        with self.assertRaisesRegex(GuardStop, 'right origin alignment clearance'):
            auto.update(2.1, Snap(), pose, wall, True, True)

    def test_surveyed_course_keeps_one_heading_and_corrects_both_axes(self):
        trial = dict(PLAN['trials'][0], wheel_rpm=10, lateral_kp_deg_per_m=100,
                     right_wall_profile_m=[[0, 1.45], [0.8, 1.37]],
                     right_wall_normal_profile_deg=[[0, -92], [0.8, -90]])
        sim = Sim(dict(dwell_s=2, trials=[trial], repeat=2))
        course = sim.auto.course
        start_wall = dict(t=1.0, right_wall_normal_deg=-92.4, wall0_d_m=1.45)
        course.start(sim.pose(), start_wall, 0.6)
        sim.auto.origin = course.origin
        reference_yaw = course.origin[2]
        self.assertAlmostEqual(reference_yaw, 89.6)
        sim.s = 0.4
        along = course.offset(sim.pose())[0]
        wall = dict(t=1.025, right_wall_normal_deg=-92 + 2 * along / 0.8 - 1.0,
                    wall0_d_m=1.45 - 0.1 * along + 0.040)
        for i in range(1, 61):
            wall['t'] = 1.0 + i * 0.025
            course.update(sim.pose(), wall, sim.lim)
        self.assertAlmostEqual(course.offset(sim.pose())[1], 0.040, delta=0.001)
        self.assertAlmostEqual(course.offset(sim.pose())[2], 1.0, delta=0.02)
        self.assertEqual(sim.auto.lateral_steer_deg(sim.pose(), 1, wall), -3)
        sim.auto.k = 1
        self.assertAlmostEqual(sim.auto.lateral_steer_deg(sim.pose(), -1, wall), 3, delta=0.1)
        self.assertEqual(course.origin[2], reference_yaw)
        with self.assertRaisesRegex(GuardStop, 'disagrees with course estimate'):
            course.update(sim.pose(), dict(wall, t=2.525, right_wall_normal_deg=-100), sim.lim)
        with self.assertRaisesRegex(GuardStop, 'start differs from surveyed course'):
            course.start_error(dict(start_wall, right_wall_normal_deg=-94), 0.6)

    def test_wall_profile_uses_position_and_reverses_steering(self):
        trial = dict(PLAN['trials'][0], wheel_rpm=10, lateral_kp_deg_per_m=100,
                     right_wall_profile_m=[[0, 1.45], [0.8, 1.37]])
        sim = Sim(dict(dwell_s=2, trials=[trial]))
        sim.auto.origin = (0.1, 0.2, 90.0)
        sim.s = 0.4
        sim.lateral = 0.04  # The independent ODOM offset differs from the wall estimate.
        wall = dict(right_wall_normal_deg=-89.0, wall0_d_m=1.41)
        self.assertAlmostEqual(sim.auto.lateral_steer_deg(sim.pose(), 1, wall), 0)
        wall['wall0_d_m'] = 1.39
        self.assertAlmostEqual(sim.auto.lateral_steer_deg(sim.pose(), 1, wall), 2)
        self.assertAlmostEqual(sim.auto.lateral_steer_deg(sim.pose(), -1, wall), -2)
        wall['wall0_d_m'] = 1.35
        self.assertEqual(sim.auto.lateral_steer_deg(sim.pose(), 1, wall), 3)
        with self.assertRaisesRegex(GuardStop, 'right wall unavailable'):
            sim.auto.lateral_steer_deg(sim.pose(), 1, {})
        with self.assertRaisesRegex(GuardStop, 'right wall unavailable'):
            sim.auto.lateral_steer_deg(sim.pose(), 1, dict(wall, right_wall_normal_deg=89.0))

    def test_wall_profile_rejects_wrong_start(self):
        trial = dict(PLAN['trials'][0], wheel_rpm=10, lateral_kp_deg_per_m=100,
                     right_wall_profile_m=[[0, 1.45], [0.8, 1.37]])
        sim = Sim(dict(dwell_s=2, trials=[trial]))
        with self.assertRaisesRegex(GuardStop, 'differs from surveyed profile'):
            sim.run(lidar_fn=lambda s: dict(s.lidar(), wall0_d_m=1.40, right_wall_normal_deg=-90))

    def test_wall_profile_requires_low_speed_and_full_coverage(self):
        trial = dict(PLAN['trials'][0], lateral_kp_deg_per_m=100,
                     right_wall_profile_m=[[0, 1.45], [0.8, 1.37]])
        with self.assertRaisesRegex(ValueError, 'at most 20 rpm'):
            Sim(dict(dwell_s=2, trials=[trial]))
        trial.update(wheel_rpm=10, right_wall_profile_m=[[0, 1.45], [0.5, 1.40]])
        with self.assertRaisesRegex(ValueError, 'must cover the leg'):
            Sim(dict(dwell_s=2, trials=[trial]))

    def test_lateral_steering_corrects_left_error_in_both_directions(self):
        sim = Sim()
        sim.auto.origin = (0.1, 0.2, 90.0)
        sim.lateral = 0.02
        self.assertEqual(sim.auto.lateral_steer_deg(sim.pose(), 1), 0.0)
        sim.auto.trial['lateral_kp_deg_per_m'] = 150
        self.assertAlmostEqual(sim.auto.lateral_steer_deg(sim.pose(), 1), -3.0)
        self.assertAlmostEqual(sim.auto.lateral_steer_deg(sim.pose(), -1), 3.0)
        sim.lateral = 0.075
        self.assertEqual(sim.auto.lateral_steer_deg(sim.pose(), 1), -6.0)

    def test_position_right_stops_after_one_leg(self):
        sim = Sim(plan=dict(dwell_s=2, trials=[PLAN['trials'][0]]))
        sim.auto = AutoStraight(sim.plan, sim.lim, lambda *g: sim.gains.append(g),
                                lambda name, **kw: sim.events.append((name, kw)), position_right=True)
        sim.auto.trial['leg_m'] = 0.15
        sim.lim.min_leg_m = 0.15
        sim.lim.max_rpm = 10
        sim.auto.trial['wheel_rpm'] = 10
        for _ in range(1400):
            sim.t += 0.01
            guard = dict(sim.lidar(), right_clear_m=0.6)
            out = sim.auto.update(sim.t, Snap(), sim.pose(), guard, armed=True, stationary=True)
            if out == 'done':
                break
            snap, rpm = out
            sim.lateral += snap.right_y * rpm / 1.1 * 2 * math.pi * WHEEL_RADIUS_M / 60 * 0.01
        else:
            self.fail('positioning did not finish')
        self.assertAlmostEqual(sim.lateral, -0.145, places=3)
        self.assertEqual([e['leg'] for name, e in sim.events if name == 'auto_leg_end'], ['out'])

    def test_ground_steering_visits_only_stationary_steps(self):
        sim = Sim(dict(PLAN, trials=[dict(PLAN["trials"][0], wheel_rpm=10)]), max_rpm=10)
        plan = dict(mode='ground_steer', configuration='上半身なし', name='ground', amplitude_deg=15)
        with tempfile.NamedTemporaryFile('w') as f:
            json.dump(plan, f)
            f.flush()
            controller = GroundSteer(load_plan(f.name, sim.lim), sim.lim)
        angles = []
        for _ in range(100):
            sim.t += .05
            angle = controller.target_angle
            if not angles or angles[-1] != angle:
                angles.append(angle)
            result = controller.update(sim.t, Snap(), sim.pose(), sim.lidar(), True, True, [angle]*3)
            if result == 'done':
                break
            self.assertEqual(result[1], 0.)
        self.assertEqual(result, 'done')
        self.assertEqual(angles, [0, 15, 0, -15, 0])
        sim.s = .04
        with self.assertRaisesRegex(GuardStop, 'body moved'):
            controller.update(sim.t, Snap(), sim.pose(), sim.lidar(), True, True, [0]*3)

    def test_launch_rate_restarts_each_leg(self):
        for rate in (5., 10.):
            trial = dict(PLAN['trials'][0], wheel_rpm=10, leg_m=.2, launch_rpm_s=rate)
            sim = Sim(dict(PLAN, trials=[trial]), max_rpm=10)
            update = sim.auto.update
            moving = set()

            def observe(*args, **kwargs):
                result = update(*args, **kwargs)
                if result != 'done' and result[1]:
                    moving.add(sim.auto.phase)
                    elapsed = sim.t - sim.auto.leg_started - .15
                    self.assertAlmostEqual(result[1], min(10., elapsed * rate))
                return result
            sim.auto.update = observe
            self.assertEqual(sim.run(), 'done')
            self.assertEqual(moving, {'out', 'back'})

    def test_short_low_speed_round_trip(self):
        trial = dict(PLAN['trials'][0], wheel_rpm=10, leg_m=.20)
        plan = dict(dwell_s=2, trials=[trial])
        sim = Sim(plan, max_rpm=10)
        self.assertEqual(sim.run(), 'done')
        ends = [e for name, e in sim.events if name == 'auto_leg_end']
        self.assertEqual([e['leg'] for e in ends], ['out', 'back'])
        for endpoint, target in zip(ends, (.20, 0.)):
            self.assertAlmostEqual(endpoint['along_m'], target, delta=.006)
        with self.assertRaisesRegex(GuardStop, 'free path too short'):
            Sim(plan, max_rpm=10, obstacle_m=.54).run()
        with self.assertRaisesRegex(ValueError, 'leg_m'):
            Sim(plan, max_rpm=40)

    def test_completes_round_trips_and_applies_gains_per_trial(self):
        sim = Sim()
        self.assertEqual(sim.run(), 'done')
        self.assertEqual(sim.gains, [(1.0, 0.5, 0.2, 0.25), (1.5, 0.5, 0.2, 0.25)])
        ends = [kw for name, kw in sim.events if name == 'auto_leg_end']
        self.assertEqual([e['leg'] for e in ends], ['out', 'back', 'out', 'back'])
        for e in ends:
            target = 0.8 if e['leg'] == 'out' else 0.0
            self.assertAlmostEqual(e['along_m'], target, delta=0.01)
        self.assertAlmostEqual(sim.s, 0.0, delta=0.01)          # back at the origin

    def test_repeat_completes_three_round_trips_in_one_arm(self):
        sim = Sim(plan=dict(dwell_s=2, repeat=3, trials=[PLAN['trials'][0]]))
        self.assertEqual(sim.run(), 'done')
        starts = [fields['trial_name'] for event, fields in sim.events if event == 'auto_trial_start']
        ends = [fields['leg'] for event, fields in sim.events if event == 'auto_leg_end']
        self.assertEqual(starts, ['a-r01', 'a-r02', 'a-r03'])
        self.assertEqual(ends, ['out', 'back'] * 3)

    def test_leg_cut_to_free_path(self):
        sim = Sim(obstacle_m=1.007)                              # today's object ahead of the laser
        self.assertEqual(sim.run(), 'done')
        start = [kw for name, kw in sim.events if name == 'auto_trial_start'][0]
        self.assertAlmostEqual(start['leg_m'], 1.007 - 0.35, delta=1e-6)
        self.assertLess(max(sim.s, 0), 1.007 - 0.35 + 0.01)

    def test_refuses_when_free_path_too_short(self):
        sim = Sim(obstacle_m=0.6)
        with self.assertRaisesRegex(GuardStop, 'free path too short'):
            sim.run()

    def test_obstacle_appearing_ahead_stops(self):
        sim = Sim()
        def lidar(s):
            d = s.lidar()
            if s.s > 0.3:
                d['forward_clear_m'] = 0.3
            return d
        with self.assertRaisesRegex(GuardStop, 'obstacle ahead'):
            sim.run(lidar_fn=lidar)

    def test_forward_edge_confirmation(self):
        for outcome, next_stamp, next_clear, next_inner, error in (
            ('single scan', 1.05, 1.2, 1.2, None),
            ('persistent', 1.05, 0.18, 1.2, 'obstacle confirmed'),
            ('missing new scan', 1.025, 0.18, 1.2, 'overdue'),
            ('no valid clearance', 1.05, None, None, 'no valid clearance'),
        ):
            with self.subTest(outcome=outcome):
                sim = Sim()
                check = sim.auto.check_forward_obstacle
                check(1.0, dict(t=1.0, forward_clear_m=1.2, forward_inner_clear_m=1.2))
                edge = dict(t=1.025, forward_clear_m=0.18, forward_inner_clear_m=1.2)
                check(1.025, edge)
                check(1.04, edge)
                next_scan = dict(t=next_stamp, forward_clear_m=next_clear, forward_inner_clear_m=next_inner)
                if error:
                    with self.assertRaisesRegex(GuardStop, error):
                        check(1.08 if next_stamp == 1.025 else 1.05, next_scan)
                else:
                    check(1.05, next_scan)
                    self.assertIsNone(sim.auto.pending_forward_edge_scan)

    def test_forward_inner_return_stops_on_first_scan(self):
        sim = Sim()
        check = sim.auto.check_forward_obstacle
        check(1.0, dict(t=1.0, forward_clear_m=1.2, forward_inner_clear_m=1.2))
        with self.assertRaisesRegex(GuardStop, 'obstacle ahead'):
            check(1.025, dict(t=1.025, forward_clear_m=0.18, forward_inner_clear_m=0.22))

    def test_lateral_drift_toward_wall_stops(self):
        sim = Sim(lateral_drift=0.15)                            # 15 cm per metre toward the wall
        with self.assertRaisesRegex(GuardStop, 'lateral deviation|approaching the wall'):
            sim.run()
        self.assertLess(sim.lateral, 0.09)

    def test_stale_lidar_and_lost_wall_stop(self):
        sim = Sim()
        with self.assertRaisesRegex(GuardStop, 'stale'):
            sim.run(lidar_fn=lambda s: dict(s.lidar(), t=s.t - 1.0) if s.t > 3 else s.lidar())
        sim = Sim()
        with self.assertRaisesRegex(GuardStop, 'wall lost'):
            sim.run(lidar_fn=lambda s: dict(s.lidar(), wall0_d_m=None) if s.t > 3 else s.lidar())

    def test_operator_touching_the_controller_aborts(self):
        sim = Sim()
        with self.assertRaisesRegex(GuardStop, 'DualSense moved'):
            sim.run(snap_fn=lambda t: Snap(deadman=True) if t > 4 else Snap())

    def test_energizing_options_press_is_ignored_until_released(self):
        sim = Sim()
        self.assertEqual(sim.run(snap_fn=lambda t: Snap(options=t < 0.3)), 'done')
        sim = Sim()
        with self.assertRaisesRegex(GuardStop, 'DualSense moved'):
            sim.run(snap_fn=lambda t: Snap(options=t < 0.3 or 5 < t < 5.1))

    def test_extended_hold_keys_reach_the_runner_and_are_validated(self):
        plan = dict(PLAN, trials=[dict(PLAN['trials'][0], hold=dict(PLAN['trials'][0]['hold'], rate_kr=1.5, ff_learn_per_s=0.5)),
                                  dict(PLAN['trials'][1], hold=dict(PLAN['trials'][1]['hold'], ff_init=0.1))])
        sim = Sim(plan=plan)
        ext = []
        sim.auto.set_hold_ext = lambda *a: ext.append(a)
        self.assertEqual(sim.run(), 'done')
        self.assertEqual(ext, [(1.5, 0.5, None), (0.0, 0.0, 0.1)])
        for bad in (dict(rate_kr=3.0), dict(ff_learn_per_s=-1), dict(ff_init=0.3)):
            f = tempfile.NamedTemporaryFile('w', suffix='.json', delete=False)
            json.dump(dict(PLAN, trials=[dict(PLAN['trials'][0], hold=dict(PLAN['trials'][0]['hold'], **bad))]), f)
            f.close()
            with self.assertRaises(ValueError):
                load_plan(f.name, Limits(front_stop_m=0.35, max_rpm=40))

    def test_plan_validation(self):
        bad = dict(PLAN, trials=[dict(PLAN['trials'][0], wheel_rpm=60)])
        f = tempfile.NamedTemporaryFile('w', suffix='.json', delete=False)
        json.dump(bad, f)
        f.close()
        with self.assertRaises(ValueError):
            load_plan(f.name, Limits(front_stop_m=0.35, max_rpm=40))

    def test_long_plain_legs_but_short_wall_maneuvers(self):
        def plan_with(leg):
            f = tempfile.NamedTemporaryFile('w', suffix='.json', delete=False)
            json.dump(dict(PLAN, trials=[dict(PLAN['trials'][0], leg_m=leg)]), f)
            f.close()
            return f.name
        plain = Limits(front_stop_m=0.6, max_rpm=40)
        self.assertEqual(load_plan(plan_with(5.5), plain)['trials'][0]['leg_m'], 5.5)
        with self.assertRaises(ValueError):
            load_plan(plan_with(5.6), plain)
        with self.assertRaises(ValueError):
            load_plan(plan_with(3.0), Limits(front_stop_m=0.6, max_rpm=10, right_wall_rotation_clear_m=0.5))




class OutboundOnlyTest(unittest.TestCase):
    def test_outbound_only_completes_at_turn_without_back_command(self):
        sim = Sim()
        sim.auto.outbound_only = True
        self.assertEqual(sim.run(), 'done')
        self.assertNotIn(('auto_leg_end', 'back'), [(name, row.get('leg')) for name, row in sim.events])
        self.assertGreater(sim.s, .7)

class RightWallTest(unittest.TestCase):
    def setUp(self):
        self.sim = Sim(right_wall_rotation_clear_m=0.4)
        self.auto = self.sim.auto


    def test_single_scan_wall_dropout_pauses_instead_of_stopping(self):
        auto = self.auto
        auto._wall_gap(10.0)
        auto._wall_gap(10.4)                       # within wall_lost_s: keep going
        with self.assertRaises(GuardStop):
            auto._wall_gap(10.6)
    def tick(self, t, normal=-90, distance=1.65, left=1.0, radial=1.0, stationary=True):
        guard = dict(t=t, forward_clear_m=1.4, wall0_d_m=distance,
                     right_wall_normal_deg=normal, rotation_clear_m=radial, left_clear_m=left)
        return self.auto.update(t, Snap(), self.sim.pose(), guard, True, stationary)

    def test_clockwise_align_then_straight(self):
        self.tick(0)
        self.assertEqual(self.tick(.01, -92)[1], 0)
        spin, rpm = self.tick(.2, -92)
        self.assertEqual(spin.right_x, 1)
        self.assertEqual(spin.right_y, 0)
        self.assertGreater(rpm, 0)
        self.tick(.3)
        self.tick(.8)
        self.assertEqual(self.auto.phase, 'settle')
        self.tick(3)
        self.assertEqual(self.auto.phase, 'out')
        straight, rpm = self.tick(3.2)
        self.assertEqual(straight.right_x, 0)
        self.assertEqual(straight.right_y, -1)
        self.assertGreater(rpm, 0)

    def test_restore_stops_first_and_discards_interrupted_leg(self):
        self.tick(0)
        self.tick(.01)
        self.tick(.5)
        self.tick(3)
        neutral, rpm = self.tick(3.3, distance=1.59, stationary=False)
        self.assertFalse(neutral.deadman)
        self.assertEqual((self.auto.phase, rpm), ('wall_restore', 0))
        self.assertEqual(self.tick(3.4, distance=1.59, stationary=False)[1], 0)
        self.tick(3.6, distance=1.59)
        left, rpm = self.tick(3.8, distance=1.60)
        self.assertEqual((left.right_y, rpm), (-1, 5))
        self.tick(4, distance=1.645)
        self.tick(4.5, distance=1.645)
        self.assertEqual(self.auto.phase, 'dwell_back')
        self.tick(7)
        self.assertEqual(self.auto.phase, 'wall_align')
        self.assertEqual(self.auto.k, 1)

    def test_restore_refuses_blocked_left_path(self):
        self.tick(0)
        self.tick(.01)
        self.tick(.5)
        self.tick(3)
        self.tick(3.3, distance=1.59)
        with self.assertRaisesRegex(GuardStop, 'left retreat clearance'):
            self.tick(3.4, distance=1.59, left=.2)

    def test_rotation_breakaway_stays_within_cap_and_times_out_if_stalled(self):
        self.auto.lim.max_rpm = 6
        self.tick(0)
        self.tick(.01, -92)
        _, rpm = self.tick(.2, -92)
        self.assertEqual(rpm, 6)
        with self.assertRaisesRegex(GuardStop, 'did not start'):
            self.tick(8.02, -92)

    def test_no_spin_without_clearance_and_hard_stop_before_10cm(self):
        self.tick(0)
        with self.assertRaisesRegex(GuardStop, 'rotation clearance'):
            self.tick(.01, -92, radial=.2)
        self.tick(.02)
        self.tick(.5)
        self.tick(3)
        with self.assertRaisesRegex(GuardStop, 'drift reached 9 cm'):
            self.tick(3.2, distance=1.75)



class ForwardWallSequenceTest(unittest.TestCase):
    def test_saved_start_realigns_left_then_checks_forward_steering(self):
        trial = dict(PLAN['trials'][0], wheel_rpm=5)
        sim = Sim(dict(dwell_s=2, trials=[trial]), right_wall_rotation_clear_m=.5, max_rpm=10,
                  right_wall_target_normal_deg=-92.6,
                  right_wall_target_distance_m=1.46)
        sim.lim.front_stop_m = .6
        run = sim.auto
        run.prepare_forward = run.alignment_only = True
        pose = sim.pose()
        run.start_reference = LocalReference(pose.x_mm / 1000, pose.y_mm / 1000, pose.yaw_deg,
                                             pose.generation, None)
        run.phase, run.since = 'settle', 0.0

        def tick(t, distance, clear=.7, steer=(0., 0., 0.)):
            wall = dict(t=t, wall0_d_m=distance, right_wall_normal_deg=-92.6,
                        forward_clear_m=2., rotation_clear_m=.65, left_clear_m=clear)
            return run.update(t, Snap(), sim.pose(), wall, True, True, steer_deg=steer)

        self.assertEqual(tick(2., 1.424)[1], 0)
        self.assertEqual(run.wall_motion, 'left')
        with self.assertRaisesRegex(GuardStop, 'left origin alignment clearance'):
            tick(2.1, 1.424, clear=.59)
        self.assertEqual(tick(2.2, 1.424)[1], 5)
        tick(2.4, 1.455)
        tick(2.5, 1.455)
        tick(3.1, 1.455)
        self.assertEqual(run.phase, 'forward_setup_post_wall')
        self.assertEqual(tick(3.2, 1.455, steer=(90., 90., 90.))[1], 0)
        tick(3.3, 1.455)
        tick(3.5, 1.455)
        self.assertEqual(tick(5.6, 1.455), 'done')
        self.assertIn('auto_alignment_done', [name for name, _ in sim.events])

    def test_surveyed_normal_aligns_left_and_rechecks_after_forward_setup(self):
        sim = Sim(right_wall_rotation_clear_m=.65, right_wall_align_deg=.3,
                  right_wall_target_normal_deg=-92.6)
        run = sim.auto
        run.prepare_forward = run.alignment_only = True

        def tick(t, normal):
            guard = dict(t=t, wall0_d_m=1.65, right_wall_normal_deg=normal,
                         forward_clear_m=2., rotation_clear_m=1.5)
            return run.update(t, Snap(), sim.pose(), guard, True, True, steer_deg=(0., 0., 0.))

        for t in (0., .1, .3, .35):
            tick(t, -92.0)
        snap, rpm = tick(.55, -92.0)
        self.assertEqual(snap.right_x, -1.0)
        self.assertGreater(rpm, 0)
        for t in (.6, 1.1, 1.2, 1.4):
            tick(t, -92.55)
        self.assertEqual(tick(3.5, -92.55), 'done')

    def test_steer_spin_steer_recheck_precedes_origin(self):
        sim = Sim(right_wall_rotation_clear_m=.6)
        run = sim.auto
        run.prepare_forward = True
        run.alignment_only = True

        def tick(t, normal=-90, steer=(0., 0., 0.), stationary=True):
            guard = dict(t=t, wall0_d_m=1.65, right_wall_normal_deg=normal,
                         forward_clear_m=2., rotation_clear_m=1.5)
            return run.update(t, Snap(), sim.pose(), guard, True, stationary, steer_deg=steer)

        tick(0)
        self.assertEqual(run.phase, 'forward_setup')
        snap, rpm = tick(.1, steer=(60., 0., 0.))
        self.assertTrue(snap.deadman)
        self.assertEqual(rpm, 0.)
        tick(.2)
        tick(.4)
        self.assertEqual(run.phase, 'wall_align')
        tick(.45, -95)
        self.assertGreater(tick(.65, -95)[1], 0)
        tick(.7)
        tick(1.15)
        self.assertEqual(run.phase, 'forward_setup_post_wall')
        self.assertEqual(tick(1.2, steer=(60., 0., 0.))[1], 0.)
        tick(1.4)
        tick(1.57)
        self.assertEqual(run.phase, 'settle')
        self.assertIsNone(run.origin)
        tick(3.7, -93)
        self.assertEqual(run.phase, 'wall_align')
        tick(3.8)
        tick(4.25)
        tick(4.3)
        tick(4.5)
        self.assertEqual(tick(6.6), 'done')
        self.assertIsNone(run.origin)
        self.assertIn('auto_alignment_done', [name for name, _ in sim.events])

class LocalReturnTest(unittest.TestCase):
    def test_saved_pose_and_wall_heading(self):
        rows = [
            dict(event='right_wall_settled', maneuver='wall_align', error_deg=0),
            dict(event='auto_origin', x_m=0.1, y_m=0.2, yaw_deg=90),
            dict(odom_rec=dict(id='0x304', boot=1, frame_epoch=1, config_revision=5)),
        ]
        with tempfile.NamedTemporaryFile('w') as log:
            for row in rows:
                log.write(json.dumps(row) + '\n')
            log.flush()
            reference = load_reference(log.name)
        sim = Sim()
        sim.s, sim.lateral = .267, .006
        pose = replace(sim.pose(), yaw_deg=93)
        estimate = reference.estimate(pose, -94)
        self.assertAlmostEqual(estimate.x_m, .267)
        self.assertAlmostEqual(estimate.y_m, .006)
        self.assertAlmostEqual(estimate.yaw_deg, 3.25)
        with self.assertRaisesRegex(ValueError, 'generation'):
            reference.estimate(replace(pose, generation=(2, 1, 5)), -94)
        with self.assertRaisesRegex(ValueError, 'disagree'):
            reference.estimate(pose, -105)

    def test_compressed_reference_resolves_the_original_log_name(self):
        import logio

        rows = [
            dict(event='right_wall_settled', maneuver='wall_align', error_deg=0.5),
            dict(event='auto_origin', x_m=0.1, y_m=0.2, yaw_deg=90),
            dict(odom_rec=dict(id='0x304', boot=1, frame_epoch=1, config_revision=5)),
        ]
        suffixes = ['.gz', '.zst'] if logio.available() else ['.gz']
        for suffix in suffixes:
            with self.subTest(suffix=suffix), tempfile.TemporaryDirectory() as tmp:
                logical = Path(tmp) / 'manual.jsonl'
                compressed = logical.with_suffix('.jsonl' + suffix)
                with logio.open_writer(compressed) as log:
                    for row in rows:
                        log.write(json.dumps(row) + '\n')
                expected = LocalReference(.1, .2, 90, (1, 1, 5), -89.5)
                self.assertEqual(load_reference(compressed), expected)
                self.assertEqual(load_reference(logical), expected)

    def test_short_reverse_settles_at_saved_origin(self):
        sim = Sim()
        sim.s, sim.lateral = .267, .006
        sim.plan['trials'][0]['wheel_rpm'] = 8
        ref = LocalReference(.1, .2, 90, sim.pose().generation, -90)
        events = []
        auto = AutoReturn(sim.plan, sim.lim, ref, lambda name, **kw: events.append(name))

        def tick(t, armed=True):
            return auto.update(t, Snap(), sim.pose(), dict(t=t, wall0_d_m=1.65,
                               right_wall_normal_deg=-90), armed, True)

        self.assertEqual(tick(0, False)[1], 0)
        self.assertEqual(tick(1)[1], 0)
        self.assertEqual(tick(3)[1], 0)
        snap, rpm = tick(3.2)
        self.assertEqual((snap.right_y, rpm), (1.0, 8))
        self.assertGreater(auto.lateral_steer_deg(sim.pose(), -1), 0)
        sim.s, sim.lateral = .003, .004
        self.assertEqual(tick(20)[1], 0)
        self.assertEqual(tick(21.1), 'done')
        self.assertIn('return_done', events)

    def test_odom_only_long_return(self):
        sim = Sim()
        sim.s, sim.lateral = .79, -.115
        sim.plan['trials'][0]['wheel_rpm'] = 10
        ref = LocalReference(.1, .2, 90, sim.pose().generation, None)    # no saved wall heading
        events = []
        holds = []
        auto = AutoReturn(sim.plan, sim.lim, ref, lambda name, **kw: events.append(name),
                          set_hold=lambda *g: holds.append(g))

        def tick(t, armed=True):
            return auto.update(t, Snap(), sim.pose(), dict(t=t, wall0_d_m=1.5), armed, True)

        self.assertEqual(tick(0, False)[1], 0)
        self.assertEqual(tick(1)[1], 0)
        self.assertEqual(tick(4)[1], 0)
        snap, rpm = tick(4.2)
        self.assertEqual((snap.right_y, rpm), (1.0, 10))
        self.assertGreater(auto.return_timeout_s, 30)                    # 0.79 m at 10 rpm
        self.assertEqual(len(holds), 1)                                  # heading hold tuned before reversing
        self.assertLess(auto.lateral_steer_deg(sim.pose(), -1), 0)       # steer back toward y = 0
        sim.s, sim.lateral = .003, -.004
        self.assertEqual(tick(40)[1], 0)
        self.assertEqual(tick(41.1), 'done')
        moving = AutoReturn(sim.plan, sim.lim, ref, lambda *_a, **_k: None)
        sim.s = .5
        moving.update(0, Snap(), sim.pose(), dict(t=0, wall0_d_m=1.5), True, False)   # steering still settling
        self.assertEqual(moving.update(5, Snap(), sim.pose(), dict(t=5, wall0_d_m=1.5), True, False)[1], 0)
        with self.assertRaises(GuardStop):
            moving.update(10.5, Snap(), sim.pose(), dict(t=10.5, wall0_d_m=1.5), True, False)
        far = AutoReturn(sim.plan, sim.lim, ref, lambda *_a, **_k: None)
        sim.s = 5.6
        with self.assertRaises(GuardStop):
            far.update(0, Snap(), sim.pose(), dict(t=0, wall0_d_m=1.5), True, True)

    def test_fast_return_slows_to_ten_rpm_without_reaccelerating_near_origin(self):
        sim = Sim()
        sim.plan['trials'][0]['wheel_rpm'] = 40
        sim.s = 2.4
        ref = LocalReference(.1, .2, 90, sim.pose().generation, None)
        auto = AutoReturn(sim.plan, sim.lim, ref, lambda *_a, **_k: None)

        def update(t, remaining):
            sim.s = remaining
            return auto.update(t, Snap(), sim.pose(), dict(t=t, wall0_d_m=1.5), True, True)

        self.assertEqual(update(1, 2.4)[1], 0)
        self.assertEqual(update(3, 2.4)[1], 0)
        self.assertEqual(update(3.2, 2.4)[1], 40)
        self.assertLess(auto.return_timeout_s, 1.6 * 2.4 / (10 / 1.1 * 2 * math.pi * WHEEL_RADIUS_M / 60) + 10)
        self.assertAlmostEqual(update(15, .45)[1], 25)
        self.assertAlmostEqual(update(15.1, .46)[1], 25)
        self.assertEqual(update(19, .28)[1], 10)
        self.assertEqual(update(25, .003)[1], 0)
        self.assertEqual(update(26.1, .003), 'done')

    def test_wall_referenced_return_keeps_the_short_range_speed(self):
        sim = Sim()
        sim.plan['trials'][0]['wheel_rpm'] = 40
        sim.s = .39
        ref = LocalReference(.1, .2, 90, sim.pose().generation, -90)
        auto = AutoReturn(sim.plan, sim.lim, ref, lambda *_a, **_k: None)
        for t in (1, 3, 3.2):
            result = auto.update(t, Snap(), sim.pose(), dict(t=t, wall0_d_m=1.5,
                                 right_wall_normal_deg=-90), True, True)
        self.assertEqual(result[1], 10)


if __name__ == '__main__':
    unittest.main()
