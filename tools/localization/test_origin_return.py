from types import SimpleNamespace
import math
import unittest

from tools.localization.origin_return import OriginReturn


def pose(x, y, yaw, speed=0.):
    return SimpleNamespace(pose=(x, y, yaw), twist=(speed, 0., 0.))


class OriginReturnTest(unittest.TestCase):
    def test_rotation_travel_and_final_alignment(self):
        runner = OriginReturn((3.3, .0, .28), (0., 0.), 0., 0., .04)

        def step(t, observation, stationary=True):
            return runner.update(t, observation, stationary, route_clear=True, turn_clear=True)

        self.assertGreater(step(0., pose(3.3, 0., .28)).fraction, 0)
        self.assertEqual(step(24., pose(3.3, 0., math.pi)).fraction, 0.)
        step(24.6, pose(3.3, 0., math.pi), False)
        self.assertEqual(runner.phase, "face_route")
        step(24.7, pose(3.3, 0., math.pi))
        step(25.3, pose(3.3, 0., math.pi))
        self.assertEqual(runner.phase, "travel")
        self.assertEqual(step(33., pose(3., 0., math.pi)).fraction, 1.)
        step(120., pose(.02, 0., math.pi))
        step(120.6, pose(.02, 0., math.pi))
        self.assertEqual(runner.phase, "face_origin")
        self.assertNotEqual(step(121., pose(.02, 0., math.pi)).fraction, 0.)
        step(145., pose(.02, 0., 0.))
        step(145.6, pose(.02, 0., 0.))
        self.assertEqual(runner.phase, "done")

    def test_guard_loss_stops_the_active_phase(self):
        runner = OriginReturn((3.3, 0., 0), (0., 0.), 0., 0., .04)
        with self.assertRaisesRegex(RuntimeError, "Rotation clearance"):
            runner.update(1., pose(3.3, 0., 0), True, route_clear=True, turn_clear=False)
        runner.advance("travel", 2.)
        with self.assertRaisesRegex(RuntimeError, "route blocked"):
            runner.update(3., pose(3., 0., math.pi), False, route_clear=False, turn_clear=True)

    def test_fast_return_allows_higher_speed_only_in_travel(self):
        runner = OriginReturn((3.9, 0., math.pi), (0., 0.), 0., 0., 30 * math.tau * .0325 / 60)

        def step(t, position):
            return runner.update(t, position, False, route_clear=True, turn_clear=True)

        with self.assertRaisesRegex(RuntimeError, "low-speed envelope"):
            step(1., pose(3.9, 0., math.pi, .11))
        runner.advance("travel", 2.)
        self.assertAlmostEqual(step(2.3, pose(3.9, 0., math.pi)).fraction, .099)
        self.assertEqual(step(5.5, pose(3.8, 0., math.pi, .10)).fraction, 1.)
        self.assertLess(step(5.9, pose(3.76, 0., math.pi, .12)).fraction, .75)
        self.assertGreater(step(6., pose(3.6, 0., math.pi, .144)).fraction, 0.)
        with self.assertRaisesRegex(RuntimeError, "low-speed envelope"):
            step(6.1, pose(3.6, 0., math.pi, .161))

    def test_survey_turn_needs_a_complete_revolution(self):
        runner = OriginReturn((0., 0., 0.), (1., 0.), 0., 0., .065, survey_turn=True)

        def step(t, position):
            return runner.update(t, position, True, route_clear=True, turn_clear=True)

        step(0., pose(0., 0., 0.))
        step(1.1, pose(0., 0., 0.))
        step(16., pose(.98, 0., 0.))
        step(17.1, pose(.98, 0., 0.))
        self.assertEqual(runner.phase, "face_origin")
        self.assertGreater(step(17., pose(.98, 0., 0.)).fraction, 0.)
        self.assertGreater(step(27., pose(.98, 0., math.pi)).fraction, 0.)
        self.assertEqual(step(41., pose(.98, 0., math.tau)).fraction, 0.)
        step(42.1, pose(.98, 0., math.tau))
        self.assertEqual(runner.phase, "done")

    def test_survey_resume_tracks_relative_odometry_during_remaining_turn(self):
        yaw = math.radians(183)
        runner = OriginReturn((2.04, 0., yaw), (2., 0.), 0., 0., .065, survey_turn=True)
        runner.resume_survey_turn((2.04, 0., yaw), (5., 2.), 1.)
        demand = runner.update(2., pose(2.12, 0., yaw), False, route_clear=True,
                               turn_clear=True, odom_position=(5.003, 2.))
        self.assertGreater(demand.fraction, 0)
        self.assertAlmostEqual(runner.full_turn_target, math.tau)
        with self.assertRaisesRegex(RuntimeError, 'F405 bound'):
            runner.update(3., pose(2.12, 0., yaw), False, route_clear=True,
                          turn_clear=True, odom_position=(5.071, 2.))
