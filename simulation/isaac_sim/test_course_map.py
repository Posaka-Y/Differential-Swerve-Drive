import math
import unittest

import numpy as np

from course_map import CourseMap


class CourseMapTest(unittest.TestCase):
    def test_cardinal_ranges_with_rotated_course_and_offset_laser(self):
        occupied = np.zeros((8, 9), dtype=bool)
        occupied[0, :] = occupied[-1, :] = True
        occupied[:, 0] = occupied[:, -1] = True
        course = CourseMap(occupied, ~occupied, (-4., -2.), 1., (0., 0., 90.), (1., 0., -90.))
        np.testing.assert_allclose(
            course.scan((1., 0., 0.), np.radians([0, 90, 180, -90])),
            [4., 3., 3., 3.],
            atol=1e-12,
        )

    def test_unknown_and_map_edge_do_not_make_walls(self):
        occupied = np.zeros((3, 5), dtype=bool)
        occupied[1, 4] = True
        free = ~occupied
        free[1, 2] = False
        course = CourseMap(occupied, free, (0., 0.), 1., (1.5, 1.5, 0.), (0., 0., 0.))
        self.assertTrue(np.isinf(course.scan((0., 0., 0.), np.array([0., math.pi / 2]))).all())

    def test_merged_rectangles_reconstruct_grid(self):
        occupied = np.array([[1, 1, 0, 1], [1, 1, 0, 0], [0, 0, 1, 1]], dtype=bool)
        course = CourseMap(occupied, ~occupied, (0., 0.), 1., (0., 0., 0.), (0., 0., 0.))
        rebuilt = np.zeros_like(occupied, dtype=int)
        for u0, u1, v0, v1 in course.wall_rectangles():
            rebuilt[v0:v1, u0:u1] += 1
        np.testing.assert_array_equal(rebuilt, occupied.astype(int))


if __name__ == "__main__":
    unittest.main()
