import json
import math
import tempfile
import unittest
from pathlib import Path

import numpy as np

from swerve_localization.core import CourseFilter, OdomSample, Wall, load_course, rotation

ROOT = Path(__file__).resolve().parent
COURSE = ROOT.parent / 'config/course.example.json'
VECTOR = json.loads((ROOT / 'vectors/straight.json').read_text())


def observe(wall, pose, laser):
    x, y, heading = pose
    rays = (wall.ends - (np.array([x, y]) + rotation(heading) @ laser[:2])) @ rotation(heading + laser[2])
    n = rotation(-heading - laser[2]) @ wall.normal
    d = n @ rays[0]
    if d < 0:
        n, d = -n, -d
    return rays, math.atan2(n[1], n[0]), d, .003, 80, np.linalg.norm(rays[1] - rays[0])


class CourseTest(unittest.TestCase):
    def run_course(self, walls, scale=1, drift=0):
        speed, limit = VECTOR['velocity_mps'], VECTOR['metres']
        laser = np.array(VECTOR['laser'])
        filt = CourseFilter(walls, laser)
        filt.initialize(OdomSample(0., (0., 0., 0.)), (0., 0., 0.))
        steps = round(2 * limit / speed / .02)
        halfway = None
        for i in range(1, steps + 1):
            stamp = i * .02
            x = limit - abs(limit - stamp * speed)
            filt.predict(OdomSample(stamp, (scale * x, 0., drift * stamp)))
            if i % 5 == 0:
                for wall in walls:
                    self.assertTrue(filt.fuse(stamp, wall, *observe(wall, (x, 0., 0.), laser)))
            if i == steps // 2:
                halfway = filt.pose.copy()
        return halfway, filt

    def test_true_motion_and_determinism(self):
        walls = load_course(COURSE)
        a, result = self.run_course(walls)
        b, _ = self.run_course(walls)
        self.assertTrue(np.array_equal(a, b))
        np.testing.assert_allclose(a, [6, 0, 0], atol=1e-6)
        np.testing.assert_allclose(result.pose, [0, 0, 0], atol=1e-6)

    def test_side_does_not_observe_longitudinal(self):
        walls = load_course(COURSE)[:1]
        drift = math.radians(VECTOR['yaw_drift_deg_min']) / 60
        halfway, result = self.run_course(walls, VECTOR['odom_scale'], drift)
        self.assertGreater(halfway[0] - 6, .04)
        self.assertLess(abs(halfway[1]), .005)
        self.assertLess(abs(halfway[2]), math.radians(.1))
        self.assertEqual(result.status(result.stamp)[:2], ('DEAD_RECKONING', {'y', 'yaw'}))

    def test_front_recovers_distance_both_ways(self):
        halfway, result = self.run_course(load_course(COURSE), VECTOR['odom_scale'])
        self.assertLess(abs(halfway[0] - 6), .005)
        self.assertLess(abs(result.pose[0]), .005)
        self.assertEqual(result.status(result.stamp)[0], 'OK')

    def test_invalid_and_duplicate_wall_and_generation(self):
        wall, *_ = load_course(COURSE)
        filt = CourseFilter((wall,), [0, 0, 0])
        filt.initialize(OdomSample(0., (0., 0., 0.), (1,), 1), (0., 0., 0.))
        correct = observe(wall, (0., 0., 0.), np.zeros(3))
        ends, _, distance, *rest = correct
        self.assertFalse(filt.fuse(0., wall, ends, math.nan, distance, *rest))
        self.assertFalse(filt.fuse(0., wall, ends, correct[1], distance - .4, *rest))
        self.assertFalse(filt.fuse(0., wall, ends + [40, 0], *correct[1:]))
        self.assertTrue(filt.fuse(0., wall, *correct))
        self.assertFalse(filt.fuse(0., wall, *correct))
        filt.predict(OdomSample(.01, (0., 0., 0.), (2,), 2))
        self.assertEqual(filt.status(.01)[0], 'LOST')
        filt.predict(OdomSample(.02, (0., 0., 0.), (2,), 3))
        self.assertEqual(filt.status(.02)[0], 'LOST')
        self.assertEqual(filt.segment, 2)

    def test_single_diagonal_never_claims_both_axes(self):
        wall = Wall('diagonal', np.array([[-1., 2.], [2., -1.]]), frozenset({'x','y','yaw'}))
        filt = CourseFilter((wall,), [0, 0, 0])
        filt.initialize(OdomSample(0., (0., 0., 0.)), (0., 0., 0.))
        self.assertTrue(filt.fuse(0., wall, *observe(wall, (0., 0., 0.), np.zeros(3))))
        self.assertEqual(filt.status(0.)[:2], ('DEAD_RECKONING', {'yaw'}))

    def test_interpolated_motion_and_late_timestamp(self):
        wall, *_ = load_course(COURSE)
        laser = np.array([.2, .03, .04])
        filt = CourseFilter((wall,), laser)
        filt.initialize(OdomSample(0., (0., 0., 0.), (1,), 1), (0., 0., 0.))
        middle = OdomSample(.025, (.04, .02, .03), (1,))
        filt.advance(middle)
        obs = observe(wall, middle.pose, laser)
        self.assertFalse(filt.fuse(.024, wall, *obs))
        self.assertTrue(filt.fuse(.025, wall, *obs))
        filt.predict(OdomSample(.05, (.08, .04, .06), (1,), 2))
        np.testing.assert_allclose(filt.pose, [.08, .04, .06], atol=1e-10)
        self.assertTrue(np.linalg.eigvalsh(filt.cov).min() > 0)

    def test_bad_map(self):
        for ends, axes in [([[0, 0], [0, 0]], ['x']), ([[0, 0], [1, 0]], ['z']),
                           ([[0, 0], [math.inf, 0]], ['y'])]:
            with tempfile.NamedTemporaryFile('w') as f:
                json.dump(dict(schema='course-v1', anchor='surveyed', walls=[
                    dict(id='bad', p0=ends[0], p1=ends[1], observes=axes)]), f)
                f.flush()
                with self.assertRaises(ValueError):
                    load_course(f.name)


if __name__ == '__main__':
    unittest.main()
