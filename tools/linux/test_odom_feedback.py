import math
import struct
import unittest
import zlib

from odom_feedback import (CENTRAL_RECORD, GYRO_USED, RPM_PER_RAD_S, STALE_S, HeadingHold, OdomFeed,
                           SpinRate, YawSignCheck, central_records)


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
    """Body yaw plant: actual CCW rate = true_sign * model rate + drift (deg/s)."""

    def __init__(self, true_sign=1, drift_degps=0.0):
        self.yaw = 0.0
        self.true_sign = true_sign
        self.drift = drift_degps
        self.feed = OdomFeed('unused')
        self.seq = 0

    def step(self, now, dt, model_rpm):
        rate = self.true_sign * math.degrees(model_rpm / RPM_PER_RAD_S) + self.drift
        self.yaw += rate * dt
        self.seq += 1
        feed_pose(self.feed, self.seq, now, self.yaw, rate)
        return self.feed.latest(now)


def run_hold(robot, sign, seconds, travel=400.0, dt=.01):
    hold = HeadingHold()
    pose = None
    yaw_rpm = 0.0
    for i in range(int(seconds / dt)):
        now = i * dt
        pose = robot.step(now, dt, max(-.2 * travel, min(.2 * travel, yaw_rpm)))  # bridge clamp
        yaw_rpm = hold.update(now, dt, travel, pose, sign)
    return hold, yaw_rpm


class HeadingHoldTest(unittest.TestCase):
    def test_rejects_constant_yaw_drift(self):
        robot = Robot(drift_degps=4.0)        # open loop: 4deg/s wander
        hold, yaw_rpm = run_hold(robot, 1, 6.0)
        self.assertFalse(hold.disabled)
        self.assertLess(abs(robot.yaw), .3)   # PI removes the steady error
        self.assertAlmostEqual(yaw_rpm, -math.radians(4.0) * RPM_PER_RAD_S, delta=2.0)

    def test_negative_model_sign(self):
        robot = Robot(true_sign=-1, drift_degps=-3.0)
        hold, _ = run_hold(robot, -1, 6.0)
        self.assertLess(abs(robot.yaw), .3)

    def test_wrong_sign_disables_instead_of_running_away(self):
        robot = Robot(true_sign=-1, drift_degps=3.0)
        hold = HeadingHold()
        yaw_rpm, dt = 0.0, .01
        for i in range(2000):
            pose = robot.step(i * dt, dt, max(-80, min(80, yaw_rpm)))
            yaw_rpm = hold.update(i * dt, dt, 400, pose, 1)
            if hold.disabled:
                break
        self.assertTrue(hold.disabled)
        self.assertEqual(yaw_rpm, 0.0)
        self.assertLess(abs(robot.yaw), HeadingHold.DIVERGE_DEG + 1)   # gave up at the threshold
        self.assertLess(i * dt, 3.0)

    def test_unknown_sign_or_no_travel_gives_no_correction(self):
        robot = Robot(drift_degps=4.0)
        hold, yaw_rpm = run_hold(robot, None, 2.0)
        self.assertEqual(yaw_rpm, 0.0)
        hold = HeadingHold()
        pose = robot.step(0, .01, 0)
        self.assertEqual(hold.update(0, .01, 10.0, pose, 1), 0.0)

    def test_stale_pose_holds_target_without_correction(self):
        hold = HeadingHold()
        robot = Robot()
        pose = robot.step(0, .01, 0)
        hold.update(0, .01, 400, pose, 1)
        target = hold.target
        self.assertEqual(hold.update(.02, .01, 400, None, 1), 0.0)
        self.assertEqual(hold.target, target)

    def test_target_released_after_stop_and_reacquired(self):
        hold = HeadingHold()
        robot = Robot()
        robot.yaw = 30
        hold.update(0, .01, 400, robot.step(0, .01, 0), 1)
        self.assertAlmostEqual(hold.target[0], 30, delta=.01)
        hold.update(.1, .01, 0, None, 1)
        hold.update(.3, .01, 0, None, 1)       # brief stop keeps the target
        self.assertIsNotNone(hold.target)
        hold.update(.7, .01, 0, None, 1)       # 0.6s idle releases it
        self.assertIsNone(hold.target)
        robot.yaw = 90
        hold.update(.8, .01, 400, robot.step(.8, .01, 0), 1)
        self.assertAlmostEqual(hold.target[0], 90, delta=.01)

    def test_new_odom_boot_recaptures(self):
        hold = HeadingHold()
        f = OdomFeed('unused')
        feed_pose(f, 1, 0, 50, 0)
        hold.update(0, .01, 400, f.latest(0), 1)
        feed_pose(f, 1, .01, 0, 0, boot=8)     # F405 rebooted: pose restarts at 0
        self.assertEqual(hold.update(.01, .01, 400, f.latest(.01), 1), 0.0)
        self.assertEqual(hold.target[1][0], 8)


class SpinRateTest(unittest.TestCase):
    def test_compensates_slip_within_limit(self):
        spin = SpinRate()
        f = OdomFeed('unused')
        ref = 300.0
        out = ref
        for i in range(300):
            actual = .85 * out                  # 15% rotational slip
            feed_pose(f, i + 1, i * .01, 0, math.degrees(actual / RPM_PER_RAD_S))
            out = spin.update(.01, ref, out, f.latest(i * .01), 1)
        self.assertAlmostEqual(.85 * out, ref, delta=3)
        self.assertLessEqual(out, ref * 1.3 + 1e-6)

    def test_correction_is_bounded_and_off_until_moving(self):
        spin = SpinRate()
        f = OdomFeed('unused')
        feed_pose(f, 1, 0, 0, 0)               # robot not rotating at all (stuck)
        self.assertEqual(spin.update(.01, 300, 0, f.latest(0), 1), 300)   # posture not reached
        for i in range(500):
            feed_pose(f, i + 2, i * .01, 0, 0)
            out = spin.update(.01, 300, 300, f.latest(i * .01), 1)
        self.assertAlmostEqual(out, 390, delta=1e-6)
        self.assertEqual(spin.update(.01, 300, 300, None, 1), 300)        # stale -> open loop
        self.assertEqual(spin.update(.01, 300, 300, f.latest(4.99), None), 300)


class YawSignCheckTest(unittest.TestCase):
    def pose(self, rate):
        f = OdomFeed('unused')
        feed_pose(f, 1, 0, 0, rate)
        return f.latest(0)

    def test_confirms_observed_sign(self):
        for true_sign in (1, -1):
            c = YawSignCheck()
            for i in range(40):
                c.update(i * .01, -200, 200, self.pose(true_sign * -60))
            self.assertEqual(c.sign, true_sign)
            self.assertTrue(c.confirmed)

    def test_needs_real_rotation(self):
        c = YawSignCheck()
        for i in range(100):
            c.update(i * .01, 200, 50, self.pose(60))   # wheels not running yet
            c.update(i * .01, 200, 200, self.pose(2))   # no measurable rotation
        self.assertIsNone(c.sign)

    def test_verified_sign_mismatch_disables(self):
        c = YawSignCheck(verified_sign=1)
        for i in range(40):
            c.update(i * .01, 200, 200, self.pose(-60))
        self.assertTrue(c.failed)
        self.assertFalse(c.confirmed)


if __name__ == '__main__':
    unittest.main()
