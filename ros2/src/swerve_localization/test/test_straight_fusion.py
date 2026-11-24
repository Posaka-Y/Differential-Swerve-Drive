import math
import unittest

from straight_fusion import replay


class ScanGeometry:
    bearings = ()
    range = ()

    def decode(self, value):
        return value


class Front:
    def match(self, ranges, bearings, pose, mount, usable_range):
        return (ranges[0], None, None)


class StraightFusionTest(unittest.TestCase):
    def run_replay(self, odom, observations):
        return list(replay(
            odom, observations, start=0, end=1, gap=.1, generation=(1, 2, 3),
            wall_normal=-math.pi / 2, profile=Front(), mount=(0, 0),
        ))

    def test_right_wall_preserves_unobserved_forward_and_rejects_changed_plane(self):
        rows = self.run_replay(
            [(0, (0, 0, 0)), (.1, (50, 0, 0)), (.2, (100, 0, 0)), (.3, (150, 0, 0))],
            {.05: ((None, 20, 0), None), .2: ((None, 30, 5), None), .3: ((None, 30, 0), None)},
        )
        self.assertEqual(len(rows), 5)
        self.assertEqual(rows[1][2], {'right_wall_normal'})
        self.assertEqual(rows[-2][2], set())
        self.assertEqual(rows[-1][2], set())
        self.assertAlmostEqual(rows[-1][1][0], 150)
        self.assertGreater(rows[-1][1][1], 10)

    def test_front_correction_persists_during_occlusion(self):
        rows = self.run_replay(
            [(0, (0, 0, 0)), (.1, (50, 0, 0)), (.2, (100, 0, 0))],
            {.1: (None, (ScanGeometry(), [30])), .2: (None, (ScanGeometry(), None))},
        )
        self.assertEqual(rows[1][2], {'front_x'})
        self.assertEqual(rows[2][2], set())
        self.assertLess(rows[1][1][0], 40)
        self.assertAlmostEqual(rows[2][1][0] - rows[1][1][0], 50)

    def test_usb_batch_and_invalid_generation_or_gap(self):
        odom = [(0, (0, 0, 0)), (.05, (3, 0, 0)), (.05, (5, 0, 0))]
        self.assertAlmostEqual(self.run_replay(odom, {})[-1][1][0], 5)
        for invalid in ([(.1, None), (.1, (9, 0, 0))], [(.2, (9, 0, 0))]):
            rows = self.run_replay(odom + invalid + [(.25, (10, 0, 0))], {})
            self.assertEqual(len(rows), 3)
            self.assertIsNone(rows[-1][1])
