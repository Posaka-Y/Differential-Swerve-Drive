import math
import unittest

import numpy as np

from tools.localization.core import Localizer, Match, Odom, Pose, rotate
from tools.localization.eval_trench_lines import MOUNT, TRENCH_SEGMENTS, _scan
from tools.localization.timber_lines import TimberLineMatcher, TimberSegment


FRONT = TimberSegment("front", (.4, -.40), (.4, .40), (1., 0.), "front")
SOUTH = TimberSegment("south", (.52, -.45), (1.25, -.45), (0., 1.), "side")
NORTH = TimberSegment("north", (.52, .45), (1.25, .45), (0., -1.), "side")
TRUTH = Pose(1.40, 0., -math.pi / 2)


def _cloud(faces=(), *, bias=0., clutter=False):
    world = [np.linspace(face.start, face.end, 81) for face in faces]
    if clutter:
        angle = np.linspace(-1., 1., 25)
        world.append((.81, .17) + .032 * np.column_stack((np.cos(angle), np.sin(angle))))
        world.append(np.linspace((.69, -.10), (1.0, -.22), 45))
    points = np.concatenate(world)
    laser = TRUTH.compose(MOUNT)
    rays = points - (laser.x, laser.y)
    bearings = np.arctan2(-rays[:, 1], -rays[:, 0])
    points += bias * rays / np.linalg.norm(rays, axis=1)[:, None]
    return rotate(points[np.argsort(bearings)] - (TRUTH.x, TRUTH.y), -TRUTH.yaw)


class TimberLineMatcherTest(unittest.TestCase):
    def setUp(self):
        self.matcher = TimberLineMatcher((FRONT, SOUTH, NORTH))

    def test_both_and_initial_pose_offsets(self):
        points = _cloud((FRONT, SOUTH, NORTH))
        for sign in (-1, 0, 1):
            with self.subTest(sign=sign):
                offset = Pose(sign * .050, -sign * .050, sign * math.radians(5))
                prediction = Pose(TRUTH.x + offset.x, offset.y, TRUTH.yaw + offset.yaw)
                result = self.matcher.match(points, prediction, MOUNT)
                self.assertIsInstance(result, Match)
                self.assertEqual(result.mode, "both")
                self.assertEqual(result.reason, "accepted")
                self.assertEqual(result.constrained, (True, True, True))
                self.assertEqual(set(result.segments), {"front", "south", "north"})
                self.assertGreaterEqual(result.inliers, 24)
                self.assertLess(result.rms_m, 1e-9)
                np.testing.assert_allclose(
                    (result.correction.x, result.correction.y, result.correction.yaw),
                    (-offset.x, -offset.y, -offset.yaw), atol=1e-9,
                )

    def test_either_side_occluded(self):
        for side in (SOUTH, NORTH):
            with self.subTest(side=side.id):
                result = self.matcher.match(_cloud((FRONT, side)), TRUTH, MOUNT)
                self.assertEqual(result.mode, "both")
                self.assertEqual(set(result.segments), {"front", side.id})

    def test_front_only_leaves_y_and_yaw_at_exact_zero(self):
        prediction = Pose(1.45, -.05, TRUTH.yaw + math.radians(5.))
        result = self.matcher.match(_cloud((FRONT,)), prediction, MOUNT)
        self.assertEqual(result.mode, "front_only")
        self.assertEqual(result.reason, "accepted_partial")
        self.assertEqual(result.constrained, (True, False, False))
        self.assertEqual(result.segments, ("front",))
        self.assertAlmostEqual(result.correction.x, -.050, delta=.001)
        self.assertEqual(result.correction.y, 0.0)
        self.assertEqual(result.correction.yaw, 0.0)

    def test_side_only_leaves_x_at_exact_zero(self):
        prediction = Pose(1.45, -.05, TRUTH.yaw + math.radians(5.))
        result = self.matcher.match(_cloud((SOUTH, NORTH)), prediction, MOUNT)
        self.assertEqual(result.mode, "side_only")
        self.assertEqual(result.reason, "accepted_partial")
        self.assertEqual(result.constrained, (False, True, True))
        self.assertEqual(result.correction.x, 0.0)
        self.assertAlmostEqual(result.correction.y, .05, places=9)
        self.assertAlmostEqual(result.correction.yaw, -math.radians(5.), places=9)

    def test_no_match_for_short_or_nonoverlapping_returns(self):
        remote = TimberSegment("remote", (.4, .85), (.4, 1.05), (1., 0.), "front")
        for points in ([], _cloud((FRONT,))[:7], _cloud((SOUTH,))[:14], _cloud((remote,))):
            with self.subTest(returns=len(points)):
                result = self.matcher.match(points, TRUTH, MOUNT)
                self.assertEqual(result.mode, "none")
                self.assertEqual(result.constrained, (False, False, False))
                self.assertIsNone(result.correction)

    def test_ambiguous_correspondence_is_rejected(self):
        duplicate = TimberSegment("parallel", (.42, -.40), (.42, .40), (1., 0.), "front")
        matcher = TimberLineMatcher((FRONT, duplicate, SOUTH))
        prediction = Pose(TRUTH.x + .01, TRUTH.y, TRUTH.yaw)
        result = matcher.match(_cloud((FRONT, SOUTH)), prediction, MOUNT)
        self.assertEqual(result.mode, "ambiguous")
        self.assertEqual(result.constrained, (False, False, False))
        self.assertIsNone(result.correction)

    def test_bias_in_both_directions(self):
        for bias in (-.010, .010):
            with self.subTest(bias=bias):
                result = self.matcher.match(_cloud((FRONT, SOUTH, NORTH), bias=bias), TRUTH, MOUNT)
                self.assertEqual(result.mode, "both")
                self.assertLessEqual(abs(result.correction.x), .011)
                self.assertLessEqual(abs(result.correction.y), .011)
                self.assertLess(abs(result.correction.yaw), math.radians(1.))

    def test_ball_and_vehicle_returns(self):
        clutter = _cloud(clutter=True)
        self.assertEqual(self.matcher.match(clutter, TRUTH, MOUNT).mode, "none")
        result = self.matcher.match(_cloud((FRONT, SOUTH, NORTH), clutter=True), TRUTH, MOUNT)
        self.assertEqual(result.mode, "both")
        self.assertLess(math.hypot(result.correction.x, result.correction.y), .005)
        self.assertLess(abs(result.correction.yaw), math.radians(.5))

    def test_separates_two_faces_in_one_contiguous_cluster(self):
        corner_front = TimberSegment("front", (.40, -.45), FRONT.end, FRONT.normal, "front")
        corner_side = TimberSegment("south", (.40, -.45), SOUTH.end, SOUTH.normal, "side")
        matcher = TimberLineMatcher((corner_front, corner_side))
        points = _cloud((corner_front, corner_side))
        self.assertLess(np.linalg.norm(np.diff(points, axis=0), axis=1).max(), .030)
        result = matcher.match(points, TRUTH, MOUNT)
        self.assertEqual(result.mode, "both")
        self.assertEqual(set(result.segments), {"front", "south"})
        self.assertLess(result.rms_m, .002)

    def test_rejects_outside_translation_and_yaw_limits(self):
        points = _cloud((FRONT, SOUTH))
        for prediction in (Pose(1.57, .17, TRUTH.yaw),
                           Pose(TRUTH.x, TRUTH.y, TRUTH.yaw + math.radians(11.))):
            with self.subTest(prediction=prediction):
                self.assertIsNone(self.matcher.match(points, prediction, MOUNT).correction)

    def test_localizer_accepts_scan_with_partial_constraint(self):
        truth = Pose(2.45, 2.481, TRUTH.yaw)
        prediction = Pose(2.50, 2.51, TRUTH.yaw)
        localizer = Localizer(TimberLineMatcher(TRENCH_SEGMENTS), MOUNT)
        localizer.initialize(Odom(0., (1, 1, 1), Pose(0., 0., 0.)), prediction)
        scan = _scan(truth, np.random.default_rng(4), visibility="side_only")
        result = localizer.match_scan(scan, scan.end)
        estimate = localizer.estimate(scan.end)
        self.assertEqual(result.mode, "side_only")
        self.assertEqual(estimate.status, "partially_localized")
        self.assertEqual(estimate.map_T_base.x, prediction.x)
        self.assertLess(abs(estimate.map_T_base.y - truth.y), .02)


if __name__ == "__main__":
    unittest.main()
