"""Upper J301 verification. No hardware."""

import ctypes as ct
import queue
import struct
import unittest
from unittest.mock import Mock, patch

import upper_can_update as host
from odom_can_update import ROOT, Fragments, wrap
from odom_can_update import load_release as load_odom
from test_drive_can_update import UID
from test_odom_can_update import ClassicPeer, TransportTests
from upper_dm_bus import Direct

REL = ROOT / "firmware/releases/upper-can-dev1"


class Peer(ClassicPeer):
    def send(self, raw):
        if raw[:4] == b"PING" and self.running:
            self.frames.append(
                b"UMN1" + raw[4:8] + b"PING" + struct.pack("<II", self.tag, self.count) + UID
            )
            self.count += 1
        else:
            self.command("ou " + wrap(raw).hex())

    def poll(self):
        if self.frames:
            return self.frames.pop(0)


class UpperTests(TransportTests, unittest.TestCase):
    target = "UPPER"

    def test_actual_marker(self):
        _, image, _ = host.load_release(REL)
        self.assertTrue(self.lib.update_valid_image(image, len(image)))
        _, other, _ = load_odom(ROOT / "firmware/releases/odom-can-dev10")
        self.assertFalse(self.lib.update_valid_image(other, len(other)))
        with self.assertRaises(ValueError):
            host.load_release(ROOT / "firmware/releases/odom-can-dev10")
        with self.assertRaises(ValueError):
            load_odom(REL)

    def test_transfer(self):
        peer = Peer(self.lib)
        _, image, tag = host.load_release(REL)
        peer.tag = tag
        tool = host.Upper(peer, UID, Mock())
        logs = []
        tool.install(5, UID, image, tag, lambda phase, **kwargs: logs.append(phase))
        self.assertEqual(peer.images, [image])
        self.assertEqual(logs, ["identified", "transferred", "flash_verified", "application_hello"])
        self.assertEqual(tool.retries, {"DATA": 1, "DONE": 1})

    def test_guard(self):
        peer = Peer(self.lib)
        tool = host.Upper(peer, UID)
        with self.assertRaises(ValueError):
            tool.send(5, b"BOOT", 1)
        guard = Mock()
        guard.check.side_effect = RuntimeError("not idle")
        tool.guard = guard
        with self.assertRaises(RuntimeError):
            tool.send(5, b"BEGN", 1)
        with self.assertRaises(ValueError):
            tool.query(b"RUN!")
        self.assertEqual(peer.count, 0)

    def test_uid(self):
        peer = Peer(self.lib)
        wrong = bytes(12)
        tool = host.Upper(peer, wrong, Mock())
        with self.assertRaisesRegex(RuntimeError, "UID mismatch"):
            tool.exchange(5, wrong, 10, b"INFO")
        self.assertFalse(peer.images)

    def test_usb_dispatch(self):
        bus = Direct.__new__(Direct)
        bus.fragments = Fragments()
        bus.frames = queue.Queue()

        def deliver(ident, flags, ch, data):
            pkt = struct.pack("<IQBBH8s", ident, 0, ch, flags, 0, data)
            bus.receive(None, ct.create_string_buffer(pkt))

        for ident, flags, ch in [
            (0x6B5, 0x80, 0),
            (0x6D5, 0x82, 0),
            (0x6D5, 0x81, 0),
            (0x6D5, 0x80, 1),
            (0x6D5, 0x70, 0),
            (0x400006D5, 0x80, 0),
        ]:
            deliver(ident, flags, ch, b"")
        self.assertTrue(bus.frames.empty())
        pkt = wrap(bytes(range(32)))
        for i in range(5):
            deliver(0x6D5, 0x80, 0, bytes([0xE0 + i]) + pkt[7 * i : 7 * i + 7])
            self.assertEqual(bus.poll(), pkt[:32] if i == 4 else None)

    @patch("upper_can_update.event")
    @patch("upper_can_update.time.sleep")
    def test_fresh_return(self, *_):
        tool = host.Upper(None, UID)
        arg = 1 | (8 << 16)
        tool.query = Mock(return_value=(1, 3, 2, 100, arg))
        frame = (0x11, 2, 101, bytes.fromhex("0100330801000000"))
        for prev, frames, failed in [
            ([], [], 2),
            ([frame], [frame], 2),
            ([], [frame], 3),
            ([], [frame, frame], 2),
            ([], [(*frame[:2], 90, frame[3])], 2),
        ]:
            tool.status = Mock(side_effect=[(prev, 2, 0, 0), (frames, failed, 0, 0)])
            with self.assertRaises(RuntimeError):
                tool.read_dm(1, 8)
        tool.status = Mock(side_effect=[([], 2, 0, 0), ([frame], 2, 0, 0)])
        self.assertEqual(tool.read_dm(1, 8), (0x11, 1))
        with self.assertRaises(ValueError):
            tool.read_dm(1, 9)

    @patch("upper_can_update.event")
    @patch("upper_can_update.time.sleep")
    @patch("upper_can_update.time.monotonic", side_effect=[0, 0, 0.4, 1.1])
    def test_watch_skips_old_and_decodes_fresh(self, clock, sleep, log):
        tool = host.Upper(None, UID)
        tool.identify = Mock(side_effect=[1000, 1300, 1600])
        stale = (0x11, 2, 42, bytes(8))
        fresh = (0x201, 400, 1200, bytes.fromhex("0101ffff00050000"))
        tool.status = Mock(
            side_effect=[([stale, fresh], 0, 0, 0), ([stale, (0x201, 700, 1500, fresh[3])], 0, 0, 0)]
        )
        tool.query = Mock(side_effect=AssertionError("unexpected extra query"))
        self.assertEqual(tool.watch(1, 42), {0x201})
        log.assert_any_call(
            "progress",
            id="0x201",
            added=300,
            last_ms=1500,
            mean_hz=1000.0,
            c610_candidate=1,
            angle=257,
            rpm=-1,
            current_raw=5,
        )

    @patch("upper_can_update.event")
    def test_watch_rejects_reset_or_overrun(self, log):
        for ms, esr, lost in [(501, 0, 1), (501, 4, 0), (3, 0, 0)]:
            tool = host.Upper(None, UID)
            tool.identify = Mock(side_effect=[500, ms])
            tool.status = Mock(return_value=([], 0, esr, lost))
            with self.assertRaises(RuntimeError):
                tool.watch(1, 42)
