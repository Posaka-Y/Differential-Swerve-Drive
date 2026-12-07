import math
import struct
import unittest
import zlib

from odom_feedback import CENTRAL_RECORD, GYRO_USED, STALE_S, OdomFeed, YawFeedback, central_records


def pose_frames(seq, yaw_deg, rate_degps, *, boot=7, epoch=1, config=5, validity=0x3F, flags=GYRO_USED | 1 | 4):
    """sensor-v2 ODOM_STATE 0x304 as the F405 sends it: 32B header + payload + CRC, 5B per frame."""
    payload = struct.pack('<iiiiiiII', 0, 0, round(yaw_deg * 1000), 0, 0, round(rate_degps * 1000), flags, validity)
    header = struct.pack('<BBHQIQII', 2, 1, 32, boot, seq, 1000 * seq, epoch, config)
    block = header + payload
    block += struct.pack('<I', zlib.crc32(block))
    block += bytes(-len(block) % 5)
    return [struct.pack('<HB', seq & 0xFFFF, i) + block[i * 5:i * 5 + 5] for i in range(len(block) // 5)]


def feed_pose(feed, seq, now, yaw, rate, **kw):
    for frame in pose_frames(seq, yaw, rate, **kw):
        feed.feed(0x304, frame, now)


class CentralRecordsTest(unittest.TestCase):
    def test_binary_and_status_lines_with_partial_tail(self):
        rec = CENTRAL_RECORD.pack(0, 1234, 0x304, 8, bytes(range(8)))
        buf = bytearray(b'{"port":"J401","monitor":1}\n' + rec + rec[:5])
        out = list(central_records(buf))
        self.assertEqual(out[0]['port'], 'J401')
        self.assertEqual(out[1], (1234, 0x304, bytes(range(8))))
        self.assertEqual(len(buf), 5)          # partial record kept for the next read

    def test_rejects_corrupt_record(self):
        with self.assertRaises(ValueError):
            list(central_records(bytearray(CENTRAL_RECORD.pack(0, 0, 0x900, 8, bytes(8)))))


class LowSpeedHeadingHoldTest(unittest.TestCase):
    def test_fixed_target_survives_stop_and_reverse(self):
        feedback = YawFeedback(-1, low_speed_hold=True)
        feed = OdomFeed('unused')
        try:
            feed_pose(feed, 1, 10.0, 3.0, 0)
            feedback.hold(10.0, .01, 15, feed.latest(10.0), target_deg=1.5)
            self.assertEqual(feedback.hold_last['error_deg'], -1.5)
            feedback.hold(10.1, .01, 0, None, target_deg=1.5)
            feedback.hold(11.1, .01, 0, None, target_deg=1.5)
            feed_pose(feed, 2, 11.2, 2.0, 0)
            feedback.hold(11.2, .01, -15, feed.latest(11.2), target_deg=1.5)
            self.assertEqual(feedback.hold_last['target_deg'], 1.5)
            self.assertEqual(feedback.hold_last['error_deg'], -0.5)
        finally:
            feedback.close()

    def test_corrects_both_travel_directions_with_bounded_yaw(self):
        for travel in (18.0, -18.0):
            feedback = YawFeedback(-1, low_speed_hold=True)
            feed = OdomFeed('unused')
            try:
                feed_pose(feed, 1, 10.0, 0, 0)
                self.assertEqual(feedback.hold(10.0, .01, travel, feed.latest(10.0)), 0)
                feed_pose(feed, 2, 10.1, 8, 0)
                first = feedback.hold(10.1, .01, travel, feed.latest(10.1))
                self.assertGreater(first, 0)
                self.assertLess(first, .2)           # 0.25s LPF: first step ~3.6*0.0385
                for i in range(3, 103):
                    now = 10.1 + (i-2)*.01
                    feed_pose(feed, i, now, 8, 0)
                    applied = feedback.hold(now, .01, travel, feed.latest(now))
                # Saturated at the low-speed cap: 20% of |travel| (18 rpm -> 3.6 rpm).
                self.assertGreater(applied, 3.5)
                self.assertLessEqual(applied, 3.6 + 1e-4)
                self.assertEqual(feedback.hold(now+.01, .01, travel, None), 0)
                self.assertEqual(feedback.hold(now+.02, .01, 0, feed.latest(now+.02)), 0)
            finally:
                feedback.close()


class OdomFeedTest(unittest.TestCase):
    def test_decodes_gyro_pose_and_goes_stale(self):
        f = OdomFeed('unused')
        feed_pose(f, 1, 10.0, 12.5, -3.25)
        p = f.latest(10.01)
        self.assertAlmostEqual(p.yaw_deg, 12.5)
        self.assertAlmostEqual(p.yaw_rate_degps, -3.25)
        self.assertEqual(p.generation, (7, 1, 5))
        self.assertIsNone(f.latest(10.0 + STALE_S + .001))

    def test_invalid_or_wheel_only_pose_is_ignored(self):
        f = OdomFeed('unused')
        feed_pose(f, 1, 1.0, 5, 0, validity=0x3F & ~(1 << 2))
        self.assertIsNone(f.latest(1.0))
        feed_pose(f, 2, 1.01, 5, 0, flags=1)    # GYRO_USED clear (wheel-only config1/2)
        self.assertIsNone(f.latest(1.01))
        feed_pose(f, 3, 1.02, 5, 0)
        self.assertIsNotNone(f.latest(1.02))

    def test_crc_error_does_not_update(self):
        f = OdomFeed('unused')
        frames = pose_frames(1, 5, 0)
        frames[3] = frames[3][:4] + bytes([frames[3][4] ^ 1]) + frames[3][5:]
        for fr in frames:
            f.feed(0x304, fr, 1.0)
        self.assertIsNone(f.latest(1.0))


class Robot:
    """Body yaw plant: actual CCW rate = true_sign * model rate + drift (deg/s), via the real decoder."""

    def __init__(self, rpm_per_rad_s, true_sign=1, drift_degps=0.0):
        self.yaw = 0.0
        self.k = rpm_per_rad_s
        self.true_sign = true_sign
        self.drift = drift_degps
        self.feed = OdomFeed('unused')
        self.seq = 0

    def step(self, now, dt, model_rpm):
        rate = self.true_sign * math.degrees(model_rpm / self.k) + self.drift
        self.yaw += rate * dt
        self.seq += 1
        feed_pose(self.feed, self.seq, now, self.yaw, rate)
        return self.feed.latest(now)


class YawFeedbackWrapperTest(unittest.TestCase):
    """End-to-end through ctypes; the control law itself is tested in central_firmware/tests/yaw_feedback_test.cpp."""

    def setUp(self):
        self.y = YawFeedback()

    def tearDown(self):
        self.y.close()

    def spin_until_confirmed(self, robot, rpm=-200):
        for i in range(50):
            pose = robot.step(i * .01, .01, rpm)
            applied = self.y.spin(.01, rpm, abs(rpm), pose)
            self.y.sign_update(i * .01, applied, abs(rpm), pose)
        return self.y.status()

    def test_loops_off_until_spin_confirms_sign_then_hold_removes_drift(self):
        robot = Robot(self.y.rpm_per_rad_s, true_sign=-1, drift_degps=4.0)
        self.assertEqual(self.y.hold(0, .01, 400, robot.step(0, .01, 0)), 0.0)    # sign unknown
        self.assertEqual(self.spin_until_confirmed(robot)['effective_sign'], -1)
        robot.yaw = 0.0
        out = 0.0
        for i in range(800):
            now = 1 + i * .01
            out = self.y.hold(now, .01, 400, robot.step(now, .01, max(-80, min(80, out))))
        self.assertTrue(self.y.hold_last['active'])
        self.assertLess(abs(robot.yaw - self.y.hold_last['target_deg']), .3)
        self.assertFalse(self.y.status()['hold_disabled'])

    def test_verified_sign_contradicted_latches_off(self):
        self.y.close()
        self.y = YawFeedback(verified_sign=1)
        robot = Robot(self.y.rpm_per_rad_s, true_sign=-1)
        st = self.spin_until_confirmed(robot)
        self.assertTrue(st['sign_failed'])
        self.assertIsNone(st['effective_sign'])
        self.assertEqual(self.y.spin(.01, 300, 300, robot.step(1, .01, 300)), 300)

    def test_stale_pose_is_open_loop(self):
        self.y.close()
        self.y = YawFeedback(verified_sign=1)
        self.assertEqual(self.y.spin(.01, 300, 300, None), 300)
        self.assertEqual(self.y.hold(0, .01, 400, None), 0.0)
        self.assertFalse(self.y.spin_last['active'])


if __name__ == '__main__':
    unittest.main()
