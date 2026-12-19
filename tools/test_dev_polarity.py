"""Drive a Session over host-bin messages, with deterministic 20 ms samples."""
import math
import tempfile
from pathlib import Path
import unittest

from tools.dev_drive import Session, CONSTANTS_HASH
from tools.dev_polarity import Calibration, CACHE, cache_key, BASE
from tools.linux.drive_polarity_probe import save_cache
from tools.link import dsd_link as wire


class GroundTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)/CACHE.name
        self.events = []
        self.now = 4000
        self.t = 0
        self.cal = Calibration(True, path=self.path, boot_id="test", emit=self.events.append)
        self.s = Session(.2, self.cal)
        self.send(wire.HELLO, 1, 123, CONSTANTS_HASH, 1, 9)
        self.send(wire.PEER_DIAG, 0, 1, 2, 3, 4, 11, 12, 13, 14, 15)

    def send(self, kind, *args):
        self.s.receive(self.now, wire.encode(kind, 1, wire.LAYOUT[kind].pack(*args)))

    def step(self, r1=True, *, ack=True, odom=True, pressed=False, lost=False,
             steer=0, omega=0, yaw=0, moved=0, still=True, new=True):
        self.now += 20
        self.t += 20000
        self.send(wire.STATE_FAST, self.t, moved, 0, yaw, 0, 0, omega, 2, 0, 1, 0, 0)
        if odom:
            self.send(wire.IMU_ODOM_RAW, self.t, *([0]*12), 5)
        if new:
            self.send(wire.DRIVE_STATE, self.t, 90, 90, 90, 0 if still else 30, 0, 0,
                      *([0]*6), 63, 63, 63, *([0]*10))
        sample = None if lost else (False, r1, pressed, (0, steer, 0))
        packets = list(wire.Decoder().feed(self.s.poll(self.now, sample)))
        for p in packets:
            if p.type == wire.POLARITY_SET and ack:
                self.send(wire.POLARITY_ACK, *wire.LAYOUT[p.type].unpack(p.payload))
        return wire.LAYOUT[wire.TELEOP_INPUT].unpack(packets[0].payload)

    def start(self):
        for _ in range(4):
            self.step(False)
        self.assertEqual(self.cal.phase, "WAIT")
        for _ in range(13):
            packet = self.step()
        self.assertEqual(self.cal.phase, "RUN")
        self.assertGreater(packet[-1], 0)

    def aborted(self, packet):
        self.assertEqual(self.cal.phase, "ABORT")
        self.assertTrue(packet[2] & wire.CIRCLE)
        self.assertEqual(packet[3:], (0,0,0))
        self.assertFalse(self.path.exists())

    def test_release(self):
        self.start()
        self.aborted(self.step(False))
        self.aborted(self.step())

    def test_circle(self):
        self.start()
        self.aborted(self.step(pressed=True))

    def test_stick(self):
        self.start()
        self.aborted(self.step(steer=.2))

    def test_disconnected(self):
        self.start()
        self.aborted(self.step(lost=True))

    def test_no_odom(self):
        self.start()
        for _ in range(6):
            packet = self.step(odom=False)
        self.aborted(packet)

    def test_no_drive(self):
        self.start()
        for _ in range(6):
            packet = self.step(new=False)
        self.aborted(packet)

    def test_no_ack(self):
        for _ in range(80):
            packet = self.step(False, ack=False)
            self.assertEqual(packet[-1], 0)
        self.aborted(packet)

    def test_bounds(self):
        self.start()
        self.aborted(self.step(moved=.101))

    def test_angle(self):
        self.start()
        self.aborted(self.step(yaw=math.radians(-46)))

    def test_stall(self):
        self.start()
        for _ in range(450):
            packet = self.step()
            if self.cal.phase == "ABORT":
                break
        self.aborted(packet)
        self.assertEqual(len(self.cal.probe.trial_results),4)

    def test_no_sign_change_while_moving(self):
        self.start()
        for _ in range(170):
            packet = self.step(still=False)
            if self.cal.phase == "ABORT":
                break
        self.aborted(packet)
        self.assertEqual(self.cal.ack_mask, 0)

    def test_cache_identity(self):
        key = cache_key(self.s,"test")
        self.assertNotEqual(key, cache_key(self.s,"next-boot"))
        save_cache(str(self.path), key, BASE, [2,3])
        self.step(False)
        self.assertEqual(self.cal.request[-1], 6)
        self.step(False)
        self.assertEqual(self.cal.phase,"MANUAL")
        self.cal.reset()
        self.send(wire.PEER_DIAG, self.t, 10, 2, 3, 4, 11, 12, 13, 14, 15)
        self.step(False)
        self.assertEqual(self.cal.request[-1], 0)
        self.assertIsNotNone(self.cal.probe)

    def test_force(self):
        save_cache(str(self.path), cache_key(self.s,"test"), BASE, [3])
        self.cal.force = True
        self.start()
        self.assertFalse(self.path.exists())

    def test_manual_without_cache(self):
        self.cal.ground = False
        self.step(False, odom=False)
        self.assertEqual(self.cal.phase,"MANUAL")
        self.assertIsNone(self.cal.probe)

    def test_low_cap(self):
        self.s.speed=.02
        self.aborted(self.step(False))
