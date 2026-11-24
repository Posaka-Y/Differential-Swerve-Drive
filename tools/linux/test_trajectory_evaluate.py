import json
import math
from pathlib import Path
import tempfile
import unittest

from trajectory_evaluate import (
    Series, StraightReference, evaluate, motion_metrics, phases, stationary_displacement, wall_anchor, wall_distance,
    wall_projected,
)


class TrajectoryEvaluateTest(unittest.TestCase):
    def test_realign_does_not_replace_stop_measurement(self):
        events = [
            dict(event='auto_origin', t=0, x_m=0, y_m=0, yaw_deg=0),
            dict(event='auto_trial_start', t=1, trial=0, leg_m=1),
            dict(event='auto_phase', t=2, phase='back'),
            dict(event='auto_leg_end', t=3, leg='back'),
            dict(event='auto_phase', t=3, phase='dwell_back'),
            dict(event='origin_realign_before', t=4, trial=0, lateral_lidar_m=0.036),
            dict(event='auto_phase', t=4, phase='origin_realign'),
            dict(event='origin_realign_after', t=9, trial=0, lateral_lidar_m=0.007, moved=True),
            dict(event='straight_end', t=10, reason='done'),
        ]
        trials, _ = phases(events)
        self.assertEqual(trials[0]['legs']['back']['stopped_through_host_s'], 4)
        self.assertEqual(trials[0]['origin_realign']['before']['lateral_lidar_m'], 0.036)
        self.assertEqual(trials[0]['origin_realign']['after']['lateral_lidar_m'], 0.007)

    def test_f405_motion_distinguishes_translation_rotation_and_missing_data(self):
        series = Series([(0, (0, 0, 0)), (0.1, (0, -0.02, 0.2)), (0.2, (0, 0, -1)),
                         (0.3, (-0.03, 0.01, 0.8)), (0.4, None)], 0.11)
        result = motion_metrics(series, 0, 0.4, 0.005, 0.5)
        self.assertEqual(result['sample_counts'], dict(stationary=1, translation=1, rotation=1, combined=1))
        self.assertEqual(result['translating_max_abs_vy_mps'], 0.02)
        self.assertEqual(result['translating_max_abs_yaw_rate_degps'], 0.8)
        self.assertAlmostEqual(result['coverage']['coverage_fraction'], 0.75)

    def test_straight_reference_uses_commanded_axis_and_wraps_heading(self):
        path = StraightReference(1, 1, 90)
        along, lateral, heading = path.project((0.95, 2, -178))
        self.assertAlmostEqual(along, 1000)
        self.assertAlmostEqual(lateral, 50)
        self.assertEqual(heading, 92)
        self.assertEqual(path.endpoint('out', 1.1), 1100)
        self.assertEqual(path.endpoint('back', 1.1), 0)

    def test_slanted_wall_removes_forward_component_and_cannot_measure_along(self):
        normal = -80
        nx, ny = math.cos(math.radians(normal)), math.sin(math.radians(normal))
        walls = Series([(0, (1, normal)), (1, (1 - nx - ny * 0.03, -82))], 2)
        f405 = Series([(0, (0, 0, 0)), (1, (1000, -40, 0))], 2)
        wall = wall_projected(walls, f405, (1, normal))
        along, lateral, heading = wall.at(1)
        self.assertIsNone(along)
        self.assertAlmostEqual(lateral, 30)
        self.assertEqual(heading, 2)
        no_f405 = wall_projected(walls, Series([], 2), (1, normal))
        self.assertEqual(no_f405.at(1), (None, None, 2))

    def test_no_pairing_across_bad_observations_or_missing_intervals(self):
        series = Series([(0, (0, 0, 179)), (1, (0, 0, -179)), (2, None),
                         (3, (0, 0, 0)), (7, (0, 0, 0))], 1)
        self.assertEqual(series.at(0.5)[2], -180)
        self.assertIsNone(series.at(1.5))
        self.assertIsNone(series.at(4))
        self.assertEqual(series.coverage(0, 7)['intervals'],
                         [dict(start_host_s=1, end_host_s=3, reason='invalid'),
                          dict(start_host_s=3, end_host_s=7, reason='missing')])

    def test_direct_right_wall_uses_robust_anchor_and_preserves_unverified_gaps(self):
        walls = Series([
            (0.00, (1.002, -80)), (0.05, (1.4, -80)), (0.10, (1.000, -81)),
            (0.15, (0.998, -80)), (0.20, (1.001, -70)),
            (0.25, (1.020, -82)), (0.30, None), (0.35, (1.021, -81)),
            (0.40, (1.025, -81)), (0.45, (1.400, -81)), (0.5, (1.0, -81)),
            (0.55, (1.020, -110)), (0.65, (1.021, -81)), (0.9, (1.022, -81)),
        ], 0.15)
        anchor = wall_anchor(walls, 0.20)
        self.assertEqual((anchor.sample_count, anchor.inlier_count, anchor.normal_deg), (5, 3, -80))
        self.assertAlmostEqual(anchor.distance_m, 1.0)
        result = wall_distance(walls, anchor, begin=.20, verified_spans=((.4, .4), (.65, .65)))
        self.assertEqual(result.at(.25), (None, 20.000000000000018, 2))
        self.assertIsNone(result.at(.35))
        self.assertIsNone(result.at(.38))
        self.assertAlmostEqual(result.at(.4)[1], 25)
        self.assertIsNone(result.at(.45))
        self.assertIsNone(result.at(.5))
        self.assertIsNone(result.at(.55))
        self.assertIsNone(result.at(.9))
        self.assertEqual(result.coverage(.25, .9)['excluded_samples_by_reason'], {
            'right_wall_fit_missing': 1, 'right_wall_match_unverified': 2,
            'right_wall_distance_discontinuity': 1, 'right_wall_normal_changed': 1,
            'right_wall_gap_unverified': 1,
        })
        self.assertIsNone(wall_anchor(walls, .05))

    def test_stationary_wall_displacement_is_available_without_f405(self):
        rows = [(i / 20, (1.0 + max(0.0, min(.04, (i / 20 - .5) * .1)), -89))
                for i in range(21)]
        walls = Series(rows, .15)
        leg = dict(end_host_s=.9, stopped_through_host_s=1.0, completed=True)
        empty = Series([], .15)
        result = stationary_displacement(.45, leg, empty, empty, walls, ())
        self.assertAlmostEqual(result['lidar']['lateral_mm'], 40)
        self.assertIsNone(result['lidar']['along_mm'])
        self.assertEqual(result['lidar']['end_coverage']['coverage_fraction'], 1)
        rows[-1] = (1., None)
        result = stationary_displacement(.45, leg, empty, empty, Series(rows, .15), ())
        self.assertIsNone(result['lidar']['lateral_mm'])

    def test_next_trial_closes_dwell_and_guard_stop_does_not_complete_leg(self):
        events = [
            dict(event='auto_origin', t=0, x_m=0, y_m=0, yaw_deg=0),
            dict(event='auto_trial_start', t=1, trial=0, leg_m=2),
            dict(event='auto_phase', t=1.1, phase='back'),
            dict(event='auto_leg_end', t=2, leg='back'),
            dict(event='auto_phase', t=2.1, phase='dwell_back'),
            dict(event='auto_trial_start', t=4, trial=1, leg_m=2),
            dict(event='auto_phase', t=4.1, phase='out'),
            dict(event='straight_leg_input', t=4.2, direction=1),
            dict(event='straight_end', t=5, reason='guard'),
        ]
        (first, second), _ = phases(events)
        self.assertEqual(first['legs']['back']['stopped_through_host_s'], 4)
        self.assertEqual(second['legs']['out']['start_host_s'], 4.2)
        self.assertEqual(second['legs']['out']['end_host_s'], 5)
        self.assertFalse(second['legs']['out']['completed'])

    def test_jsonl_entry_point_marks_generation_reset_and_stale_amcl(self):
        with tempfile.TemporaryDirectory() as directory:
            drive = Path(directory) / 'drive.jsonl'
            amcl = Path(directory) / 'amcl.jsonl'
            events = [
                dict(event='auto_plan', t=0, outbound_only=True),
                dict(event='auto_origin', t=1, x_m=0, y_m=0, yaw_deg=0),
                dict(event='auto_trial_start', t=1.01, trial=0, leg_m=1, planned_leg_m=1.2),
                dict(event='auto_phase', t=1.02, phase='out'),
                dict(event='straight_leg_input', t=1.1, direction=1),
                dict(event='auto_leg_end', t=1.4, leg='out'),
                dict(event='straight_end', t=2, reason='done'),
            ]
            for t, x, y, generation in ((0.99, 0, 0, 1), (1.1, 200, 30, 1),
                                        (1.2, 300, -40, 1), (1.3, 700, 300, 2),
                                        (1.4, 1100, 300, 2)):
                value = dict(x_mm=x, y_mm=y, yaw_deg=2, validity=63, vx_mps=0.02, vy_mps=0, yaw_degps=0)
                events.append(dict(odom_rec=dict(id='0x304', received_monotonic_s=t, frame_epoch=generation,
                                                 boot=1, config_revision=1, value=value)))
            drive.write_text('\n'.join(map(json.dumps, events)))
            amcl.write_text('\n'.join(map(json.dumps, [
                dict(host_s=-1, amcl=[2, 1, 0]),
                dict(host_s=1.2, amcl=[2.4, 1.01, 0]),
                dict(host_s=1.4, amcl=[3.01, 1.02, 0]),
            ])))
            trial = evaluate(drive, amcl=amcl)['trials'][0]
            self.assertTrue(trial['completed'])
            self.assertTrue(trial['reference']['amcl_origin_stale'])
            sources = trial['legs']['out']['sources']
            motion = trial['legs']['out']['f405_motion']
            self.assertEqual(motion['sample_counts']['translation'], 2)
            self.assertEqual(motion['coverage']['invalid_sample_count'], 2)
            f405 = sources['f405']
            self.assertEqual(f405['max_abs_lateral_mm'], 40)
            self.assertAlmostEqual(f405['rms_lateral_mm'], math.sqrt(1250))
            self.assertEqual(f405['coverage']['invalid_sample_count'], 2)
            self.assertIsNone(f405['endpoint']['along_error_mm'])
            self.assertIsNone(sources['amcl']['max_abs_lateral_mm'])
            trial = evaluate(drive, amcl=amcl, amcl_origin=(2, 1, 0))['trials'][0]
            amcl_result = trial['legs']['out']['sources']['amcl']
            self.assertAlmostEqual(amcl_result['endpoint']['along_error_mm'], 10)
            self.assertAlmostEqual(amcl_result['p95_abs_lateral_mm'], 20)
            outbound, turnaround = evaluate(drive, amcl=amcl)['straight_evaluation'][0]['stages']
            self.assertEqual((outbound['stage'], turnaround['stage']), ('outbound', 'turnaround'))
            self.assertEqual(outbound['relative_yaw']['max_abs_deg'], 2)
            self.assertIsNone(outbound['forward']['value'])
            self.assertIsNone(outbound['lateral']['max_abs_mm'])
            self.assertEqual(outbound['front_forward']['status'], 'front_profile_not_configured')
            self.assertIsNone(outbound['amcl_comparison']['along_mm'])

    def test_saved_origin_return_uses_original_frame_and_wall(self):
        with tempfile.TemporaryDirectory() as directory:
            drive, original, lidar, original_lidar = (
                Path(directory) / name for name in ('drive', 'original', 'lidar', 'original_lidar'))

            def write(path, rows):
                path.write_text('\n'.join(map(json.dumps, rows)))

            def odom(t, x, y, yaw):
                return dict(odom_rec=dict(id='0x304', received_monotonic_s=t, boot=1,
                                          frame_epoch=1, config_revision=1,
                                          value=dict(x_mm=x, y_mm=y, yaw_deg=yaw, validity=7)))

            write(original, [dict(event='auto_origin', t=1, x_m=1, y_m=0, yaw_deg=0),
                             odom(1, 1000, 0, 0)])
            write(original_lidar, [dict(t=t, walls={'wall0': dict(d_m=1, normal_deg=-85)})
                                   for t in (.8, .9, 1.)])
            write(drive, [
                dict(event='return_reference_ready', t=3),
                dict(event='return_start', t=4, x_m=1, y_m=0),
                dict(event='auto_phase', t=4.01, phase='back', trial=0, leg_m=1),
                dict(event='straight_leg_input', t=4.02, direction=-1),
                dict(event='auto_phase', t=5, phase='return_dwell'),
                dict(event='return_done', t=6),
                dict(event='straight_end', t=6.01, reason='saved-origin return completed'),
                odom(4, 2000, 0, 0), odom(4.02, 2000, 0, 0), odom(5, 1012, 40, 3), odom(6, 1002, 38, 4),
            ])
            write(lidar, [dict(t=t, walls={'wall0': dict(d_m=distance, normal_deg=-86)})
                          for t, distance in [(4.02, 1)] + [(i / 10, 1.03) for i in range(41, 51)] +
                          [(i / 10, 1.02) for i in range(51, 61)]])
            with self.assertRaisesRegex(ValueError, 'requires --return-reference'):
                evaluate(drive)
            report = evaluate(drive, lidar=lidar, return_reference=original, return_reference_lidar=original_lidar)
            self.assertIsNone(report['straight_evaluation'][0]['stages'][0]['lateral']['value'])
            report = evaluate(drive, lidar=lidar, return_reference=original, return_reference_lidar=original_lidar,
                              lidar_right_wall_verified_spans=((4.02, 4.02),))
            returned, settled = report['straight_evaluation'][0]['stages']
            self.assertEqual((returned['stage'], settled['stage']), ('return', 'return_settled'))
            self.assertTrue(report['trials'][0]['completed'])
            self.assertEqual(returned['status'], 'complete')
            self.assertAlmostEqual(returned['lateral']['max_abs_mm'], 30)
            self.assertAlmostEqual(returned['lateral']['rms_mm'], 30 * math.sqrt(10 / 11))
            self.assertEqual(returned['f405_lateral_reference']['value'], 40)
            self.assertAlmostEqual(settled['forward']['error_mm'], 2)
            self.assertAlmostEqual(settled['lateral']['value'], 20)
            self.assertAlmostEqual(settled['wall_yaw']['value'], 1)
            self.assertAlmostEqual(settled['relative_yaw']['value'], 4)
            self.assertNotIn('amcl_comparison', settled)

            write(original, [dict(event='auto_origin', t=1, x_m=1.1, y_m=0, yaw_deg=0),
                             odom(1, 1100, 0, 0)])
            with self.assertRaisesRegex(ValueError, 'does not match the F405 position'):
                evaluate(drive, return_reference=original)

    def test_registered_front_only_reports_supported_along_displacement(self):
        import base64
        import struct

        from lidar_front_profile import FrontProfile, register_profile
        from trajectory_evaluate import front_scans

        def scan(t, along=0, mode='front'):
            ranges = []
            for i in range(121):
                angle = -.6 + .01 * i
                if mode == 'front' or (mode == 'one_band' and angle > 0):
                    depth = (4 - along) / math.cos(angle)
                elif mode == 'side' and angle < 0:
                    depth = -1 / math.sin(angle)
                elif mode == 'conflict':
                    depth = (4 - along - (.2 if angle < 0 else 0)) / math.cos(angle)
                else:
                    depth = -0.001
                ranges.append(min(32767, round(1000 * depth)))
            return dict(t=t, ranges_mm=base64.b64encode(struct.pack('<121h', *ranges)).decode())

        def odom(t, epoch=1):
            return dict(odom_rec=dict(id='0x304', received_monotonic_s=t, boot=1,
                                      frame_epoch=epoch, config_revision=1,
                                      value=dict(x_mm=2500, y_mm=0, yaw_deg=0, validity=7)))

        with tempfile.TemporaryDirectory() as directory:
            drive, lidar, profile = (Path(directory) / name for name in ('drive', 'lidar', 'profile'))
            events = [
                dict(event='auto_plan', t=0, outbound_only=True),
                dict(event='straight_power_requested', t=0.7),
                dict(event='auto_origin', t=1., x_m=0, y_m=0, yaw_deg=0),
                dict(event='auto_trial_start', t=1., trial=0, leg_m=.5),
                dict(event='auto_phase', t=1.1, phase='out'),
                dict(event='auto_leg_end', t=1.7, leg='out'),
                dict(event='straight_end', t=2.2, reason='done'),
            ]
            times = [.3, .4, .5, .6, .7, 1., 1.1, 1.2, 1.3, 1.4, 1.5, 1.7, 1.8, 1.9, 2., 2.1, 2.2]
            drive.write_text('\n'.join(map(json.dumps, [*events, *(odom(t) for t in times)])))
            scans = [dict(event='lidar_start', n_ranges=121, angle_min=-.6, angle_increment=.01,
                          range_min=.03, range_max=20),
                     *(scan(t) for t in times if t < 1),
                     scan(1.1, .1), scan(1.2, .2, 'one_band'), scan(1.3, .2, 'side'),
                     scan(1.4, .3, 'conflict'), scan(1.5, .4),
                     *(scan(t, .49) for t in times if t >= 1.7)]
            lidar.write_text('\n'.join(map(json.dumps, scans)))

            registration = dict(version=1, source='synthetic stationary reference',
                                range_m=[2., 5.], along_bounds_m=[-.1, .6])
            bounds = FrontProfile('test', (2., 5.), (-.1, .6), (), .025, .07, 4)
            registered = register_profile(front_scans(lidar, bounds, None, 0.), (.3, .6), (3.95, 4.05),
                                          ((-.9, -.3), (.3, .9)), (0., 0.), registration)
            profile.write_text(json.dumps(registered))
            report = evaluate(drive, lidar=lidar, lidar_front_profile=profile)
            leg = report['trials'][0]['legs']['out']
            result = leg['sources']['lidar_front']
            self.assertAlmostEqual(result['settled_endpoint']['along_mm'], 490, delta=1)
            self.assertAlmostEqual(report['stationary_displacement']['lidar_front']['along_mm'], 490, delta=1)
            self.assertIsNone(result['endpoint']['lateral_mm'])
            self.assertIsNone(result['endpoint']['heading_deg'])
            self.assertEqual(result['coverage']['invalid_sample_count'], 3)
            self.assertEqual([r['reason'] for r in result['coverage']['intervals']], ['invalid', 'missing'])
            self.assertGreater(leg['differences']['f405_minus_lidar_front']['along_mm']['mean_signed'], 2000)
            self.assertNotIn('lidar_front', evaluate(drive, lidar=lidar)['trials'][0]['legs']['out']['sources'])
            outbound, turnaround = report['straight_evaluation'][0]['stages']
            self.assertAlmostEqual(turnaround['front_forward']['error_mm'], -10, delta=1)
            self.assertAlmostEqual(turnaround['forward']['error_mm'], 2000)
            self.assertEqual(outbound['front_forward']['coverage']['invalid_sample_count'], 3)
            self.assertEqual(outbound['lateral']['status'], 'right_wall_reference_unavailable')

            registered['bands'][0] = [[3, -0.9], [4, -0.8], [5, -0.7], [6, -0.6]]
            with self.assertRaisesRegex(ValueError, 'transverse'):
                FrontProfile.from_json(registered)
