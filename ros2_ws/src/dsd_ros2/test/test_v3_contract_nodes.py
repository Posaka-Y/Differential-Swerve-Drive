"""Tests for ROS2_NODE_CONTRACT_V3: frames, camera, bag profiles, 3-layer perception, localization status."""

import math
import unittest

import numpy as np
from builtin_interfaces.msg import Time as RosTime
from sensor_msgs.msg import LaserScan

from dsd_ros2 import bag_profiles, contract_msgs as cm, frames
from dsd_ros2.camera_detector_node import JointHeightHistory, detect_rgb_objects, project_pixel_to_plane_xy
from dsd_ros2.camera_node import build_camera_info, compress_jpeg, stamp_with_exposure_delay
from dsd_ros2.lidar_detector_node import detect_scan_in_base
from dsd_ros2.world_model_node import WorldModelTracker, targets_to_markers
from tools.constants import camera_calibration as cam_cal
from tools.constants.robot_constants import ODOMETRY
from tools.localization.lidar_objects import BALL_SECTION_R, BASKET_D


class V3FramesAndProfilesTest(unittest.TestCase):
    def test_upper_si_roundtrip(self):
        z_m, r_m, th_rad, grip = frames.upper_fw_to_si(250.0, 120.0, -200.0, 2)
        self.assertAlmostEqual(z_m, 0.25)
        self.assertAlmostEqual(r_m, 0.12)
        self.assertAlmostEqual(th_rad, math.radians(-200.0))
        urdf = frames.upper_si_to_urdf_joints(z_m, r_m, th_rad, grip)
        z2, r2, th2, g2 = frames.upper_urdf_joints_to_si(*urdf)
        self.assertAlmostEqual(z2, z_m, places=6)
        self.assertAlmostEqual(r2, r_m, places=6)
        self.assertAlmostEqual(th2, th_rad, places=6)
        self.assertEqual(g2, 2)
        fw = frames.upper_si_to_fw(z2, r2, th2, g2)
        self.assertAlmostEqual(fw[0], 250.0, places=4)
        self.assertAlmostEqual(fw[1], 120.0, places=4)
        self.assertAlmostEqual(fw[2], -200.0, places=4)

    def test_lidar_mount_projection_and_static_tfs(self):
        a0, da = frames.lidar_scan_angles_to_base(-2.0, 0.01)
        self.assertAlmostEqual(a0, 2.0, places=6)
        self.assertAlmostEqual(da, -0.01, places=6)

        bx, by = frames.lidar_points_to_base_xy(np.array([1.0]), np.array([0.5]))
        self.assertAlmostEqual(float(bx[0]), 1.0 + ODOMETRY["lidar_link"]["xyz_m"][0], places=6)
        self.assertAlmostEqual(float(by[0]), -0.5, places=6)

        tfs = frames.static_sensor_transforms(RosTime(sec=1, nanosec=0), include_camera=True)
        pairs = {(t.header.frame_id, t.child_frame_id) for t in tfs}
        self.assertEqual(
            pairs,
            {
                ("base_link", "imu_link"),
                ("base_link", "lidar_link"),
                ("r_link_3", "camera_link"),
                ("camera_link", "camera_optical_frame"),
            },
        )
        # Verify composed r_link_3 -> camera_optical_frame points optical +Z downward in base_link
        from scipy.spatial.transform import Rotation
        from tools.constants import urdf_upper_alignment as align

        by_pair = {(t.header.frame_id, t.child_frame_id): t for t in tfs}
        q_cam = by_pair[("r_link_3", "camera_link")].transform.rotation
        q_opt = by_pair[("camera_link", "camera_optical_frame")].transform.rotation
        r_opt_in_r3 = (
            Rotation.from_quat([q_cam.x, q_cam.y, q_cam.z, q_cam.w]).as_matrix()
            @ Rotation.from_quat([q_opt.x, q_opt.y, q_opt.z, q_opt.w]).as_matrix()
        )
        r3_in_base = align.urdf_fk_r_link_3(align.URDF, -math.pi, align.J503, align.J505)[:3, :3]
        optical_z_in_base = r3_in_base @ r_opt_in_r3[:, 2]
        np.testing.assert_allclose(optical_z_in_base, [0.0, 0.0, -1.0], atol=1e-6)

    def test_bag_profiles_exclude_raw_camera_by_default(self):
        self.assertIsNone(bag_profiles.bag_record_cmd("off"))
        ctrl = bag_profiles.bag_record_cmd("control")
        self.assertNotIn("-a", ctrl)
        self.assertNotIn("/camera/image_raw", ctrl)
        self.assertNotIn("/camera/image_raw/compressed", ctrl)

        vis = bag_profiles.bag_record_cmd("vision")
        self.assertNotIn("-a", vis)
        self.assertNotIn("/camera/image_raw", vis)
        self.assertIn("/camera/image_raw/compressed", vis)
        self.assertIn("/camera/camera_info", vis)

        cal = bag_profiles.bag_record_cmd("calib")
        self.assertIn("/camera/image_raw", cal)
        self.assertIn("/joint_states", cal)


class V3CameraAndPerceptionTest(unittest.TestCase):
    def test_camera_timing_info_and_jpeg(self):
        cfg = cam_cal.load()
        stamp = stamp_with_exposure_delay(1_500_000_000, 20.0)
        self.assertEqual((stamp.sec, stamp.nanosec), (1, 480_000_000))

        info = build_camera_info(cfg, "track", stamp)
        self.assertEqual(info.header.frame_id, "camera_optical_frame")
        self.assertEqual((info.width, info.height), (1344, 760))
        self.assertEqual(info.header.stamp, stamp)

        frame = np.zeros((120, 160, 3), dtype=np.uint8)
        frame[30:90, 50:110, 2] = 220
        jpg = compress_jpeg(frame, quality=80)
        self.assertTrue(jpg.startswith(b"\xff\xd8"))

    def test_lidar_detector_base_link_and_world_model_fusion(self):
        scan = LaserScan(angle_min=-0.5, angle_increment=0.002, range_min=0.05, range_max=5.0)
        scan.header.stamp = RosTime(sec=2, nanosec=0)
        scan.header.frame_id = "lidar_link"
        a = scan.angle_min + np.arange(501) * scan.angle_increment
        r = np.full_like(a, np.inf)
        for angle, radius in [(-0.2, BALL_SECTION_R), (0.2, BASKET_D / 2)]:
            d = radius**2 - np.sin(a - angle) ** 2
            r[d > 0] = np.cos(a[d > 0] - angle) - np.sqrt(d[d > 0])
        scan.ranges = r.tolist()

        det_batch = detect_scan_in_base(scan)
        self.assertEqual(det_batch.frame_id, "base_link")
        self.assertEqual(len(det_batch.objects), 2)
        ball = next(o for o in det_batch.objects if o.kind == cm.KIND_BALL)
        # lidar_link roll=pi flips Y sign and adds lidar X offset (+0.275 m)
        self.assertAlmostEqual(ball.x, math.cos(-0.2) + ODOMETRY["lidar_link"]["xyz_m"][0], places=3)
        self.assertAlmostEqual(ball.y, -math.sin(-0.2), places=3)
        self.assertEqual(ball.color, cm.COLOR_UNKNOWN)
        self.assertEqual(ball.source, cm.SOURCE_LIDAR)

        # Fuse LiDAR detection with camera color detection at moving robot pose in odom
        tracker = WorldModelTracker()
        tracker.add_odom(1_900_000_000, 1.0, 0.0, 0.0)
        tracker.add_odom(2_100_000_000, 1.2, 0.0, 0.0)
        snap1 = tracker.ingest(det_batch)
        self.assertEqual(len(snap1.targets), 2)
        ball_t = next(t for t in snap1.targets if t.kind == cm.KIND_BALL)
        self.assertAlmostEqual(ball_t.x, 1.1 + ball.x, places=3)
        self.assertEqual(ball_t.source_mask, cm.SOURCE_LIDAR)

        # Camera observes the same ball 20 ms later with RED color
        cam_batch = cm.DetectedObjectArrayData(
            stamp_ns=2_020_000_000,
            frame_id="base_link",
            objects=[
                cm.DetectedObjectData(
                    kind=cm.KIND_BALL,
                    color=cm.COLOR_RED,
                    source=cm.SOURCE_CAMERA,
                    x=ball.x - 0.02,  # robot moved +0.02 m in odom
                    y=ball.y,
                    z=0.0325,
                    radius_m=0.0325,
                    confidence=0.95,
                    xy_covariance=(0.008**2, 0.0, 0.0, 0.008**2),
                )
            ],
        )
        snap2 = tracker.ingest(cam_batch)
        fused_ball = next(t for t in snap2.targets if t.kind == cm.KIND_BALL)
        self.assertEqual(fused_ball.track_id, ball_t.track_id)
        self.assertEqual(fused_ball.color, cm.COLOR_RED)
        self.assertEqual(fused_ball.source_mask, cm.SOURCE_LIDAR | cm.SOURCE_CAMERA)
        markers = targets_to_markers(snap2)
        self.assertEqual(len(markers.markers), 3)  # DELETEALL + ball + basket

        # Rolling ball motion estimation
        for k in range(1, 6):
            ts = 2_020_000_000 + k * 50_000_000
            tracker.add_odom(ts, 1.12, 0.0, 0.0)
            snap_move = tracker.ingest(
                cm.DetectedObjectArrayData(
                    stamp_ns=ts,
                    frame_id="odom",
                    objects=[
                        cm.DetectedObjectData(
                            kind=cm.KIND_BALL,
                            color=cm.COLOR_RED,
                            source=cm.SOURCE_CAMERA,
                            x=fused_ball.x + 0.025 * k,
                            y=fused_ball.y,
                            z=0.0325,
                            radius_m=0.0325,
                        )
                    ],
                )
            )
        moving = next(t for t in snap_move.targets if t.kind == cm.KIND_BALL)
        self.assertGreater(moving.vx, 0.2)
        self.assertFalse(moving.stationary)

        # Expiration after TTL
        tracker.prune(5_000_000_000)
        self.assertEqual(len(tracker.tracks), 0)

    def test_camera_detector_z_history_and_red_ball(self):
        hist = JointHeightHistory()
        hist.add(1_000_000_000, 0.10, 0.0, -3.0)
        hist.add(2_000_000_000, 0.30, 0.10, -3.0)
        z, r, th = hist.lookup(1_500_000_000)
        self.assertAlmostEqual(z, 0.20, places=6)
        self.assertAlmostEqual(r, 0.05, places=6)
        self.assertAlmostEqual(th, -3.0, places=6)

        cfg = cam_cal.load()
        xy_low = project_pixel_to_plane_xy(cfg, (800.0, 400.0), 1344, 0.10, 0.0325)
        xy_high = project_pixel_to_plane_xy(cfg, (800.0, 400.0), 1344, 0.35, 0.0325)
        self.assertIsNotNone(xy_low)
        self.assertIsNotNone(xy_high)
        # Higher Z lens projects off-center pixel farther horizontally
        self.assertGreater(math.hypot(*xy_high), math.hypot(*xy_low))

        # Synthetic 1344x760 RGB image with a clean red circle near center
        rgb = np.full((760, 1344, 3), 25, dtype=np.uint8)
        yy, xx = np.ogrid[:760, :1344]
        mask = (xx - 672) ** 2 + (yy - 390) ** 2 <= 36**2
        rgb[mask] = (230, 20, 20)
        batch = detect_rgb_objects(cfg, rgb, 1_500_000_000, z_m=0.35, detect_basket=False)
        self.assertEqual(len(batch.objects), 1)
        self.assertEqual(batch.objects[0].kind, cm.KIND_BALL)
        self.assertEqual(batch.objects[0].color, cm.COLOR_RED)
        self.assertEqual(batch.objects[0].source, cm.SOURCE_CAMERA)


if __name__ == "__main__":
    unittest.main()
