import math
from pathlib import Path
import tempfile
import unittest

import numpy as np
from PIL import Image

from tools.localization.point_goal import MAX_SPEED_MPS, STOP, Observation, PointGoal
from tools.localization.point_goal_map import GoalMap


def sample(now, *, x=0., y=0., yaw=0., vx=0., match=None):
    return Observation((x, y, yaw), (vx, 0., 0.), now, now if match is None else match)


def clear(start, goal):
    return True


class PointGoalTest(unittest.TestCase):
    def test_body_frame_and_braking(self):
        pose = sample(0., yaw=math.pi / 2)
        goal = PointGoal((.3, 0.), pose, 0., clear)
        x, y, omega = goal.update(0., pose)
        self.assertAlmostEqual(x, 0.)
        self.assertAlmostEqual(y, -MAX_SPEED_MPS)
        self.assertEqual(omega, 0.)
        close = sample(.05, x=.26, yaw=math.pi / 2)
        self.assertAlmostEqual(goal.update(.05, close)[1], -.036)

    def test_arrival_requires_fresh_stationary_observations(self):
        goal = PointGoal((.3, 0.), sample(0.), 0., clear)
        self.assertEqual(goal.update(.2, sample(.2, x=.29, vx=.04)), STOP)
        self.assertEqual(goal.state, "running")
        stationary = sample(.3, x=.29)
        self.assertEqual(goal.update(.3, stationary), STOP)
        self.assertEqual(goal.update(.35, stationary), STOP)
        self.assertEqual(goal.state, "running")
        for now in (.38, .46, .54, .61):
            self.assertEqual(goal.update(now, sample(now, x=.29)), STOP)
        self.assertEqual(goal.state, "arrived")

    def test_observation_gap_resets_stationary_dwell(self):
        goal = PointGoal((.3, 0.), sample(0.), 0., clear)
        goal.update(.1, sample(.1, x=.29))
        goal.update(.5, sample(.5, x=.29))
        self.assertEqual(goal.state, "running")

    def test_recovery_cannot_restart_stopped_goal(self):
        for now, report, cancelled, outcome in (
                (.5, sample(.5, match=0.), False, "position_lost"),
                (.5, sample(.2), False, "position_lost"),
                (.5, None, False, "position_lost"),
                (.5, sample(.5), True, "cancelled"),
                (18., sample(18.), False, "timeout")):
            with self.subTest(outcome=outcome, report=report):
                goal = PointGoal((.3, 0.), sample(0.), 0., clear)
                self.assertEqual(goal.update(now, report, cancelled=cancelled), STOP)
                self.assertEqual(goal.update(now + .01, sample(now + .01)), STOP)
                self.assertEqual(goal.state, outcome)

    def test_route_rechecked_after_pose_correction(self):
        goal = PointGoal((.3, 0.), sample(0.), 0., lambda start, end: abs(start[1]) < .05)
        self.assertEqual(goal.update(.1, sample(.1, y=.06)), STOP)
        self.assertEqual(goal.state, "route_blocked")


class GoalMapTest(unittest.TestCase):
    def test_map_axis_order_unknown_gap_and_length_limit(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            pixels = np.full((100, 100), 254, dtype=np.uint8)
            pixels[10:20, 50:55] = 205
            Image.fromarray(pixels).save(folder / "map.pgm")
            metadata = folder / "map.yaml"
            metadata.write_text("image: map.pgm\nresolution: 0.01\norigin: [0, 0, 0]\n"
                                "negate: 0\noccupied_thresh: 0.65\nfree_thresh: 0.196\n")
            grid = GoalMap(metadata)
            self.assertGreater(grid.segment_clearance((.35, .15), (.65, .15)), .1)
            self.assertEqual(grid.segment_clearance((.35, .85), (.65, .85)), 0.)
            self.assertEqual(grid.segment_clearance((.35, .15), (1.01, .15)), 0.)
            self.assertEqual(grid.segment_clearance((-.01, .15), (.3, .15)), 0.)
