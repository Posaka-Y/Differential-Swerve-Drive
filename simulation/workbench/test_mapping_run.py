import base64
import unittest

import numpy as np

from mapping_run import align, build, local_poses


MOUNT = dict(id="test", mount_inverted=True, translation_xy_m=[.275, 0.], leveled_yaw_deg=0.)


def odom_sample(sequence, time, x, yaw):
    return dict(odom_rec=dict(
        id="0x304", sequence=sequence, boot=1, frame_epoch=1, config_revision=1,
        received_monotonic_s=time,
        value=dict(x_mm=x * 1000., y_mm=0., yaw_deg=yaw, validity=7),
    ))


class MappingRunTest(unittest.TestCase):
    def test_duplicate_usb_receipts_use_last_pose(self):
        times, poses = local_poses([
            odom_sample(1, 1., 0., 0.), odom_sample(2, 2., .1, 0.),
            odom_sample(3, 2., .2, 0.),
        ])
        np.testing.assert_allclose(times, [1., 2.])
        np.testing.assert_allclose(poses[:, 0], [0., .2])

    def test_parallel_faces_leave_forward_pose_unobservable(self):
        points = np.column_stack((np.linspace(-1., 2., 170), np.ones(170)))
        normals = np.tile([0., 1.], (len(points), 1))
        _, status, _ = align(points, np.zeros(3), points, normals)
        self.assertEqual(status, "weak_geometry")

    def test_sweep_records_each_view_and_rejects_mismatched_mount(self):
        angles = np.linspace(-1.66, 1.66, 721)
        views = [(0., 0.), (0., 12.), (0., -12.), (0., 0.),
                 (.5, 0.), (.5, 12.), (.5, -12.)]
        lidar = [dict(ranges_frame="level_laser", mount_inverted=True, n_ranges=len(angles),
                      angle_min=angles[0], angle_increment=angles[1]-angles[0])]
        odom = []
        for i, (x, yaw_deg) in enumerate(views):
            odom.extend(odom_sample(i * 100 + j, i + j / 100, x, yaw_deg) for j in range(100))
            yaw = np.deg2rad(yaw_deg)
            ox, oy = x + .275 * np.cos(yaw), .275 * np.sin(yaw)
            dx, dy = np.cos(angles + yaw), np.sin(angles + yaw)
            front = np.where(dx > 0, (3.7 - ox) / np.maximum(dx, 1e-8), np.inf)
            sides = np.where(dy > 0, (1. - oy) / np.maximum(dy, 1e-8),
                             (-1. - oy) / np.minimum(dy, -1e-8))
            mm = np.clip(np.round(np.minimum(front, sides) * 1000.), 0, 32767).astype("<i2")
            encoded = base64.b64encode(mm.tobytes()).decode()
            lidar.extend(dict(t=i + j * .04, ranges_mm=encoded) for j in range(25))

        result = build(iter(lidar), iter(odom), MOUNT)
        self.assertEqual([a["status"] for a in result["anchors"]], ["origin"] + ["accepted"] * 6)
        with self.assertRaisesRegex(ValueError, "一致しません"):
            build(iter(lidar), iter(odom), dict(MOUNT, mount_inverted=False))
