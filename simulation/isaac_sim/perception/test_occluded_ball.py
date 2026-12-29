import unittest

import numpy as np

from .ak_camera import world_slopes
from .occluded_ball import RADIUS_M, locate


def picture(center, height, hide_above=None):
    """Exact ray-traced red ball on a green floor through the calibrated lens."""
    y, x = np.indices((760, 1344), dtype=float)
    s = world_slopes(np.stack((x, y), axis=-1), 2)
    rays = np.dstack((s, np.ones(s.shape[:2])))
    rays /= np.linalg.norm(rays, axis=2, keepdims=True)
    c = np.array([*center, height - RADIUS_M])
    along = rays @ c
    image = np.full((760, 1344, 3), (45, 150, 110), np.uint8)
    image[c @ c - along**2 < RADIUS_M**2] = (230, 30, 30)
    if hide_above is not None:
        image[:hide_above] = (20, 220, 230)
    return image


class OccludedBall(unittest.TestCase):
    def test_full_and_partly_hidden(self):
        for height in (0.25, 0.40, 0.52):
            for center in ((0.0, -0.064), (0.02, -0.075), (-0.03, -0.05)):
                for hidden in (0.0, 0.35, 0.5):
                    row = np.nonzero(np.any(picture(center, height)[..., 0] == 230, axis=1))[0]
                    image = picture(center, height, int(row[0] + hidden * (row[-1] - row[0])))
                    found = locate(image, height)
                    self.assertEqual(len(found), 1, (height, center, hidden))
                    error = np.linalg.norm(found[0][0] * (height - RADIUS_M) - center)
                    self.assertLess(error, 0.001, (height, center, hidden))

    def test_rejects_a_sliver_and_wrong_size(self):
        row = np.nonzero(np.any(picture((0, -0.064), 0.4)[..., 0] == 230, axis=1))[0]
        self.assertEqual(
            locate(picture((0, -0.064), 0.4, int(row[0] + 0.85 * (row[-1] - row[0]))), 0.4), []
        )
        self.assertEqual(locate(picture((0, -0.064), 0.4), 0.65), [])


if __name__ == "__main__":
    unittest.main()
