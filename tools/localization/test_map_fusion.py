import unittest

import numpy as np

from tools.localization.map_fusion import fuse
from tools.localization.scan_map import Keyframe, make_tile


def wall_views(world):
    result = []
    for i in range(6):
        pose = np.array((.04 * i, -.8, 0.))
        result.append(Keyframe(pose, world - pose[:2], np.tile((0., 1.), (len(world), 1))))
    return result


class MapFusionTest(unittest.TestCase):
    def test_wall_extension_is_aligned_without_inserting_duplicate_surface(self):
        reference_wall = np.column_stack((np.linspace(0, 1, 101), np.zeros(101)))
        old_wall = np.column_stack((np.linspace(0, 1.4, 141), np.full(141, .024)))
        reference = wall_views(reference_wall)
        fused, stats = fuse(reference, wall_views(old_wall), np.zeros(2))
        self.assertGreater(stats["aligned"], 0)
        self.assertIs(fused[0], reference[0])
        points, _, _ = make_tile(fused[len(reference):])
        self.assertTrue((points[:, 0] > 1.).all())
        np.testing.assert_allclose(points[:, 1], 0., atol=1e-9)

    def test_repeated_clear_rays_veto_an_old_surface(self):
        reference_wall = np.column_stack((np.linspace(0, 1.4, 141), np.zeros(141)))
        outdated = np.column_stack((np.linspace(.175, .39, 25), np.full(25, -.35)))
        reference = wall_views(reference_wall)
        fused, stats = fuse(reference, wall_views(np.vstack((reference_wall, outdated))), np.zeros(2))
        self.assertGreater(stats["new_free_conflict"], 0)
        self.assertEqual(len(fused), len(reference))
