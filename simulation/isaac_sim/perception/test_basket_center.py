import unittest

import cv2
import numpy as np

from .basket_center import locate_basket
from .floor_balls import rays


def render(right, down, width=6):
    # Sample the rim plane independently of the detector's edge/circle fit.
    y, x = np.mgrid[0:1520:2, 0:2688:2]
    v = rays(np.column_stack((x.ravel(), y.ravel()))+.5)
    p = v[:, :2]/v[:, 2:] * 174.4
    distance = np.linalg.norm(p-[right,down], axis=1).reshape(y.shape)
    gray = np.where((distance <= 147.5) & (distance >= 147.5-width), 205, 80).astype('uint8')
    return cv2.cvtColor(cv2.resize(gray, (2688,1520)), cv2.COLOR_GRAY2BGR)


class RimTest(unittest.TestCase):
    def test_offscreen(self):
        for x, y in [(218,-77), (45,-207), (-215,35)]:
            with self.subTest(x=x,y=y):
                frame = render(x,y)
                for fast in (False, True):
                    row = locate_basket(frame, fast=fast)
                    self.assertIsNotNone(row)
                    self.assertAlmostEqual(row['image_up_mm'], -y, delta=2)
                    self.assertAlmostEqual(row['image_left_mm'], -x, delta=2)

    def test_reject(self):
        self.assertIsNone(locate_basket(render(420,0)))
        self.assertIsNone(locate_basket(render(218,-77, width=30)))
        with self.assertRaises(ValueError):
            locate_basket(render(0,0), height_mm=340)
