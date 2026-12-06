import base64
import json
from pathlib import Path
import tempfile
import unittest

try:
    import numpy as np
except ImportError as exc:
    raise unittest.SkipTest("Route capture requires NumPy") from exc

from prepare_route_capture import calibrated_odometry, deskew, prepare, rotate


class RouteCaptureTest(unittest.TestCase):
    def test_yaw_lead_at_j4_and_legacy_capture(self):
        raw = np.array([[0., 0., 0.], [.02, 0., 0.], [.04, 0., 0.]])
        legacy = [{'value': {'validity': 7}}] * 3
        np.testing.assert_array_equal(calibrated_odometry(raw, legacy, 0., 1.), raw)
        with self.assertRaisesRegex(ValueError, 'yaw rate'):
            calibrated_odometry(raw, legacy, 10., 1.)
        rows = [{'value': {'validity': 63, 'yaw_degps': np.rad2deg(r)}} for r in (1., 2., 2.)]
        corrected = calibrated_odometry(raw, rows, 10., 1.1)
        first = rotate([.022, -.0022], .005)
        np.testing.assert_allclose(corrected[1], [*first, .01])
        np.testing.assert_allclose(corrected[2], [*(first + rotate([.022, 0.], .01)), .01])

    def test_rolling_scan_needs_continuous_odom_for_every_beam(self):
        try:
            from rclpy.serialization import serialize_message
            from sensor_msgs.msg import LaserScan
        except ImportError:
            self.skipTest('ROS serialization unavailable')
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            (folder/'can').mkdir()
            with (folder/'can/decoded.jsonl').open('w') as stream:
                for tick in (0, 1, 2, 8, 9, 10):
                    row = dict(id='0x304', boot=1, frame_epoch=1, config_revision=1,
                               sequence=tick, capture_us=tick*10000, host_s=10+tick*.01,
                               value=dict(validity=7, x_mm=tick*10, y_mm=0, yaw_deg=0))
                    print(json.dumps(row), file=stream)
            with (folder/'scans.jsonl').open('w') as stream:
                # Exact end at gap entry, inside the gap, spanning the gap, exact restart.
                for start, duration in ((0, 20), (40, 5), (10, 75), (80, 10)):
                    msg = LaserScan()
                    msg.header.frame_id = 'laser'
                    msg.header.stamp.nanosec = start*1000000
                    msg.angle_increment = .01
                    msg.time_increment = duration*.001
                    msg.range_min, msg.range_max = .1, (3. if start == 80 else 5.)
                    msg.ranges = [1., 1.]
                    stamp = msg.header.stamp.nanosec
                    arrival = (start+duration+1)*1000000
                    row = dict(host_perf_ns=10**10+arrival,host_after_clock_ns=10**10+arrival,
                               header_ns=stamp,ros_now_ns=arrival,
                               cdr_b64=base64.b64encode(serialize_message(msg)).decode())
                    print(json.dumps(row), file=stream)
            data = prepare(folder, np.zeros(3), np.zeros(3), 1, 0., 0., 4., 0., True)
            np.testing.assert_allclose(data['t'], [.02,.09], atol=1e-8)
            np.testing.assert_allclose(data['scan_range_max_m'], [4., 3.])
            self.assertEqual(data['skipped_odom_gap'], 2)
            self.assertEqual(data['lost_odom_frames'], 5)
            exact = prepare(folder, np.zeros(3), np.zeros(3), 1, 0., 0., 4., 0., True,
                            deskew_endpoints=True)
            np.testing.assert_array_equal(exact['ranges'], data['ranges'])
            self.assertEqual(np.shape(exact['beam_bearings']), (2, 2))

    def test_deskew_moving_inverted_scanner(self):
        angles = np.linspace(np.deg2rad(55),np.deg2rad(-55),441)
        t = np.linspace(0,.0125,len(angles))
        poses = np.column_stack((4.27*t,.2*t,.6*t))
        mount = np.array([.275,.01,.03])
        origins = poses[:,:2]+rotate(mount[:2],poses[:,2])
        world_bearings = poses[:,2]+mount[2]+angles
        ranges = (1.5-origins[:,0])/np.cos(world_bearings)
        corrected = deskew(ranges,angles,poses,mount)
        end_cos = np.cos(angles+poses[-1,2]+mount[2])
        def error(r):
            return np.abs(origins[-1,0]+r*end_cos-1.5)
        self.assertGreater(error(ranges).max(),.035)
        valid = np.isfinite(corrected)
        self.assertGreater(valid.sum(),.90*len(angles))
        self.assertLess(error(corrected)[valid].max(),.005)
        same, distances, bearings = deskew(ranges, angles, poses, mount, return_endpoints=True)
        np.testing.assert_array_equal(corrected, same)
        retained = np.isfinite(distances)
        reconstructed = origins[-1,0]+distances[retained]*np.cos(bearings[retained]+poses[-1,2]+mount[2])
        np.testing.assert_allclose(reconstructed, 1.5, atol=1e-12, rtol=0)

    def test_individual_bearings_survive_a_grid_collision(self):
        angles = np.array([-.1, 0., .1])
        poses = np.zeros((3,3))
        poses[0,2] = .12
        ranges, distances, bearings = deskew(np.array([1., 2., np.inf]), angles, poses, np.zeros(3),
                                  return_endpoints=True)
        np.testing.assert_array_equal(ranges, [np.inf, 1., np.inf])
        np.testing.assert_allclose(distances, [1., 2., np.inf])
        np.testing.assert_allclose(bearings, [.02, 0., .1], atol=1e-12)


if __name__=='__main__':
    unittest.main()
