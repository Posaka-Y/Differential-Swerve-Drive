import cmath
import math
import unittest


from trench_night_plan import LocalPlan
from trench_lidar import LaserFeedback, matcher, scan
from dsd_ros2.trajectory import corrected_transform


class TestTrenchLidar(unittest.TestCase):
    def test_map_and_rolling_beam(self):
        self.assertEqual((~matcher().free).sum(), 11138)
        # At the centre beam the chassis has moved 9.375 mm towards the east wall.
        data = [(0., 6., 3.46, 0.), (.02, 6.02, 3.46, 0.)]
        class NoNoise:
            def normal(self, *args):
                return 0.
        s = scan(data, 0., NoNoise())
        self.assertAlmostEqual(s.end, .01875)
        self.assertAlmostEqual(s.ranges[540], 6.962-6.-.275-.009375)
        with self.assertRaises(ValueError):
            scan(data, .01, NoNoise())

    def test_odometry_offset_and_timestamp(self):
        for lag in (0, 10, 20):
            lane = dict(trench=dict(speed=1.5), seed=2, mirrored=False, pose_lag_ms=lag)
            plan = LocalPlan(lane)
            laser = LaserFeedback(plan, lane)
            status = {}
            for t in range(0, 610, 10):
                laser.sense(t, 1., -2., math.pi/2)
                laser.update(t, (min(.025, max(0,t-lag)*.0001), 0., 0.), status)
                if t < 40:
                    self.assertEqual(plan.frame, (0j, 0.))
            self.assertGreater(status["matches"]["accepted"], 18)
            self.assertAlmostEqual(plan.frame[0].real, .025, delta=.010)

    def test_stale_or_partial_does_not_move_frame(self):
        lane = dict(trench=dict(speed=1.5), seed=1, mirrored=False)
        plan = LocalPlan(lane)
        laser = LaserFeedback(plan, lane)
        status = {}
        laser.update(0, (0., 0., 0.), status)
        laser.next_scan = 1000
        laser.core.last_match = 0.
        laser.core.partial = True
        for tick in range(10, 410, 10):
            if tick > 350:
                laser.core.partial = False
            laser.update(tick, (.01, 0., 0.), status)
        self.assertEqual(status["updates"], 0)

    def test_slew_and_outlier(self):
        pivot = 3+2j
        delta, yaw = corrected_transform((0j, 0.), (.05j, .01), pivot, soft=True)
        self.assertAlmostEqual(abs(delta+cmath.exp(1j*yaw)*pivot-pivot), .002)
        self.assertAlmostEqual(yaw, .002)
        self.assertEqual(corrected_transform((0j, 0.), (.4j, 0.), pivot, soft=True), (0j, 0.))


if __name__ == "__main__":
    unittest.main()
