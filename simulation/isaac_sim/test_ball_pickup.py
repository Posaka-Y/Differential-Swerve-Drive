import subprocess
import tempfile
from pathlib import Path
import unittest

import numpy as np
from pickup_navigation import intersects

from ball_pickup import (TARGET_MATCH_RADIUS_M, PickupStopped, pickup, floor_candidates,
                         target_matches)
from ball_pickup_bench import Bench


class PickupTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        cls.library = Path(folder.name) / 'arm.so'
        source = Path(__file__).resolve().parents[2] / 'firmware/upper_body/arm_path.c'
        subprocess.run(['cc', '-shared', '-fPIC', '-O2', str(source), '-lm', '-o',
                        str(cls.library)], check=True)

    def setUp(self):
        self.io = Bench(self.library, .78, 'red')

    def test_stop_during_approach(self):
        translate = self.io.translate

        def interrupt(delta):
            if 'base approach' in self.io.events:
                self.io.permitted = False
            translate(delta)

        self.io.translate = interrupt
        with self.assertRaisesRegex(PickupStopped, 'permission'):
            pickup(self.io, 'red')
        self.assertEqual(self.io.events[-1], 'end')
        self.assertFalse(self.io.suction)

    def test_lost_after_braking(self):
        stop = self.io.stop_base

        def lose_ball():
            stop()
            self.io.color = 'blue'

        self.io.stop_base = lose_ball
        with self.assertRaisesRegex(PickupStopped, 'lost'):
            pickup(self.io, 'red')
        self.assertFalse(self.io.suction)

    def test_detour_pickup(self):
        wall = ([.57,-.26,0], [.61,-.18,.19])
        io = Bench(self.library, 1.72, 'blue', [wall], scan_length=1.5)
        target = pickup(io,'blue')
        np.testing.assert_allclose(target,io.ball,atol=.002)
        self.assertTrue(any(intersects(np.zeros(2),io.base_xy,lo,hi)
                            for lo,hi in io.drive_rectangles(io.obstacles)))
        self.assertGreater(io.travel, np.linalg.norm(io.base_xy)+.1)
        self.assertTrue(io.suction)

    def test_enclosed_start_stops_before_driving(self):
        io = Bench(self.library,.78,'red',[([-1,-1,0],[1,1,1])])
        with self.assertRaisesRegex(PickupStopped,'initial field clearance'):
            pickup(io,'red')
        self.assertEqual(io.travel,0)
        self.assertFalse(io.suction)

    def test_arm_external_block_and_capacity(self):
        q = np.array([-4.39822972,-.04,.278,.06])
        target = [.37833753,.01832635,.26609181]
        far = [([.8,.8,.1],[.81,.81,.2])]*8
        planner = self.io.planner
        route = planner.plan(q,target,far)
        self.assertEqual(len(route), 4)
        clash = far[:-1]+[([.398,-.007,.328],[.402,-.003,.332])]
        self.assertTrue(planner.clear(route[-1],route[-1],clash))
        self.assertEqual([planner.clear(a,b,clash) for a,b in zip(route,route[1:])],
                         [True,True,False])
        self.assertFalse(planner.plan(q,target,clash))
        self.assertFalse(planner.plan(q,target,far+far[:1]))
        self.assertFalse(planner.plan(q,target,[([0,0,np.nan],[1,1,1])]))

    def test_partially_hidden_same_color_neighbor(self):
        from pickup_braking_trials import BALLS, camera_frame
        from upper_motion import LINKS

        q = [np.deg2rad(-270), .186, .26, 0.]
        link = self.io.body.world(q)[LINKS[-2]].copy()
        link[:3,3] += [0.,-.90,.0338]
        frame, occluded = camera_frame(link,1.)
        candidates = floor_candidates(frame,'red',self.io.ball_radius)
        self.assertTrue(0 < occluded[1] < 1)
        self.assertEqual(len(candidates),2)
        for target in BALLS:
            match, = target_matches(candidates,target)
            np.testing.assert_allclose(match,target,atol=.003)
        # A same-colour ball on its own cannot stand in for the missing target.
        self.assertFalse(target_matches([BALLS[1]],BALLS[0]))

    def test_stale_frame(self):
        frame = self.io.capture()
        self.io.capture = lambda: frame
        with self.assertRaisesRegex(PickupStopped, 'stale'):
            pickup(self.io, 'red')
        self.assertFalse(self.io.suction)

    def test_hold_unknown(self):
        self.io.confirm_held = lambda: False
        with self.assertRaisesRegex(PickupStopped, 'unconfirmed'):
            pickup(self.io, 'red')
        self.assertEqual(self.io.events[-1], 'end')


class HoldSweepSummaryTest(unittest.TestCase):
    @staticmethod
    def rows(results):
        """Uncompensated rows always fail and must not affect the boundary."""
        out = []
        for speed, peak in results:
            out.append(dict(speed_command_m_s=speed, compensation=False, peak_error_mm=50.))
            out.append(dict(speed_command_m_s=speed, compensation=True, peak_error_mm=peak))
        return out

    def test_monotonic_boundary(self):
        from pickup_hold_trial import DEFAULT_SPEEDS, summarize
        self.assertEqual(DEFAULT_SPEEDS, (.05, .4))
        rows = self.rows([(.20, 6.1), (.05, 1.2), (.10, 5.0), (.40, 9.0)])
        summary = summarize(rows)
        self.assertEqual(summary['max_passing_speed_mps'], .10)
        self.assertFalse(summary['non_monotonic'])
        self.assertEqual(summary['rows'], rows)

    def test_non_monotonic_and_all_fail(self):
        from pickup_hold_trial import summarize
        summary = summarize(self.rows([(.05, 2.), (.10, 5.01), (.15, 4.), (.20, 7.)]))
        self.assertEqual(summary['max_passing_speed_mps'], .05)
        self.assertTrue(summary['non_monotonic'])
        summary = summarize(self.rows([(.05, 5.5), (.40, 8.)]))
        self.assertIsNone(summary['max_passing_speed_mps'])
        self.assertFalse(summary['non_monotonic'])
        summary = summarize(self.rows([(.05, 1.), (.40, 2.)]))
        self.assertEqual(summary['max_passing_speed_mps'], .40)

    def test_speeds_cli_default_and_override(self):
        from contextlib import redirect_stdout
        import io
        import sys
        from unittest import mock
        import pickup_hold_trial
        seen = []

        def fake_trial(speed, enabled, library):
            seen.append(speed)
            return dict(speed_command_m_s=speed, compensation=enabled, peak_error_mm=1.)

        class App:
            def close(self, exit_code):
                self.code = exit_code

        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder) / 'hold.json'
            for extra, expected in (([], [.05, .4]), (['--speeds', '.1', '.2', '.3'], [.1, .2, .3])):
                seen.clear()
                argv = ['pickup_hold_trial', '--library', 'x.so', '--output', str(output)] + extra
                with mock.patch.object(sys, 'argv', argv), \
                        mock.patch.object(pickup_hold_trial, 'trial', fake_trial), \
                        mock.patch.object(pickup_hold_trial, 'start_app', App), \
                        redirect_stdout(io.StringIO()):
                    pickup_hold_trial.main()
                self.assertEqual(sorted(set(seen)), expected)
                import json
                summary = json.loads(output.read_text())
                self.assertEqual(summary['max_passing_speed_mps'], expected[-1])
                self.assertFalse(summary['non_monotonic'])


class TargetMatchRadiusTest(unittest.TestCase):
    def test_constant_radius(self):
        self.assertEqual(TARGET_MATCH_RADIUS_M, .025)
        target = np.zeros(3)
        self.assertEqual(len(target_matches([np.array([.025, 0., 0.])], target)), 1)
        self.assertFalse(target_matches([np.array([.0251, 0., 0.])], target))
