"""Run from simulation/isaac_sim with python -m unittest perception.test_floor_balls."""
import unittest

import cv2
import numpy as np

from .floor_balls import locate


def scene(floor):
    rng = np.random.default_rng(42)
    a = np.full((1520, 2688, 3), floor, np.uint8)
    cv2.line(a, (0, 300), (2687, 300), (235, 235, 235), 80)
    cv2.rectangle(a, (50, 450), (245, 645), (20, 20, 200), -1)
    cv2.circle(a, (1700, 1100), 42, (185, 30, 20), -1)
    for x, color in [(1344, (60, 60, 220)), (1044, (190, 65, 35))]:
        cv2.circle(a, (x, 760), 97, color, -1)
        cv2.circle(a, (x-24, 740), 22, (248, 248, 248), -1)
    noise = rng.normal(0, 5, a.shape[:2]).astype(np.int16)
    return np.clip(a.astype(np.int16)+noise[:, :, None], 0, 255).astype(np.uint8)


class FloorTest(unittest.TestCase):
    def test_light_and_floor(self):
        for floor in [(165,165,165), (48,48,48), (105,160,180), (85,125,80)]:
            a = scene(floor)
            for gains in [(1,1,1), (.35,)*3, (1.4,)*3, (.65,.85,1.1), (1.2,1,.72)]:
                with self.subTest(floor=floor, gains=gains):
                    rows = locate(cv2.transform(a, np.diag(np.float32(gains))))
                    self.assertCountEqual([r['color'] for r in rows], ['red','blue'])
                    for row in rows:
                        self.assertAlmostEqual(row['image_up_mm'], 0, delta=2)
                        self.assertAlmostEqual(row['image_left_mm'],
                                               100 if row['color']=='blue' else 0, delta=2)

    def test_empty_clipped_and_invalid(self):
        a = np.zeros((1520,2688,3), np.uint8)
        cv2.circle(a, (0, 700), 100, (0,0,220), -1)
        self.assertEqual(locate(a), [])
        with self.assertRaises(ValueError):
            locate(a, float('nan'))
        with self.assertRaises(ValueError):
            locate(a[::2])

    def test_pose(self):
        rows = locate(scene((150,150,150)), pose=(100, 50, 90))
        blue = next(r for r in rows if r['color']=='blue')
        self.assertAlmostEqual(blue['dx_mm'], 0, delta=2)
        self.assertAlmostEqual(blue['dy_mm'], 50, delta=2)
