"""Observation uses the real packet codec and a deterministic clock. No USB."""

import struct
import unittest
from itertools import permutations
from queue import Empty

from tools.upper_dm.client import IDLE_DEADLINE_S, TAG, UpperClient
from tools.upper_dm.link import Fragments, REQUEST, wrap


class IdleBus:
    uid = bytes(range(12))

    def __init__(self):
        self.now = 0.0
        self.delay = {}
        self.sent = []
        self.frames = self
        self.fragments = Fragments()
        self.pending = []
        self.omit = None
        self.order = (0, 1, 2, 3, 4)

    def sleep(self, duration):
        self.now += duration

    def send(self, packet):
        op, nonce, arg, target, magic = REQUEST.unpack(packet)
        assert arg == 0 and target == self.uid + b"RZ01" and magic == b"UPD1"
        self.sent.append(op)
        words = {
            b"PING": (TAG, 40, *struct.unpack("<3I", self.uid)),
            b"STAT": (42, 0, 0, 0, 0),
            b"ZSTA": (0, 0, 0, 0, 0),
            b"RSTA": (0, 0, 0, 0, 0),
        }[op]
        payload = wrap(struct.pack("<4sI4s5I", b"UMN1", nonce, op, *words))
        self.arrival = self.now + self.delay.get(op, 0.002)
        self.pending = [
            bytes([0xE0 + i]) + payload[7 * i : 7 * i + 7]
            for i in self.order if (op, i) != self.omit
        ]

    def get_nowait(self):
        if self.now < self.arrival or not self.pending:
            raise Empty
        return self.pending.pop(0)


class IdleDeadlineTest(unittest.TestCase):
    def setUp(self):
        self.bus = IdleBus()
        self.client = UpperClient(self.bus, self.bus.uid, lambda: self.bus.now, self.bus.sleep)

    def test_whole_exchange_on_time(self):
        self.bus.delay[b"RSTA"] = 0.050
        status = self.client.inspect_idle()
        self.assertTrue(status["uid_ok"])
        self.assertLess(status["latency_ms"], 60)
        self.assertEqual(self.bus.sent, [b"PING", b"STAT", b"ZSTA", b"RSTA"])

    def test_all_callback_orders_and_field_sequence(self):
        self.bus.order = (0, 1, 3, 2, 4)
        status = self.client.inspect_idle()
        self.assertEqual(status["reordered"], 4)
        for order in permutations(range(5)):
            self.bus.order = order
            status = self.client.inspect_idle()
            self.assertEqual(status["limits"], 0)
        self.assertEqual(status["idle_polls"], 121)
        self.assertEqual(status["reordered"], 120 * 4)
        self.assertEqual(len(self.bus.sent), 121 * 4)

    def test_duplicate_or_missing_part_never_substitutes_for_another(self):
        self.bus.order = (0, 1, 3, 3, 2, 4)
        with self.assertRaisesRegex(TimeoutError, "duplicate"):
            self.client.inspect_idle()
        self.bus.order = (0, 1, 3)
        with self.assertRaisesRegex(TimeoutError, "parts"):
            self.client.inspect_idle()

    def test_crc_nonce_and_operation_still_required(self):
        for kind in ("CRC", "nonce", "command"):
            with self.subTest(kind=kind):
                self.bus.order = (0, 3, 1, 4, 2)
                def wrong_reply(request):
                    _, nonce, _, _, _ = REQUEST.unpack(request)
                    op = b"ZSTA" if kind == "command" else b"PING"
                    payload = wrap(struct.pack("<4sI4s5I", b"UMN1", nonce ^ (kind == "nonce"),
                                               op, TAG, 42, *struct.unpack("<3I", self.bus.uid)))
                    if kind == "CRC":
                        payload = payload[:-1] + bytes([payload[-1] ^ 1])
                    self.bus.arrival = self.bus.now
                    self.bus.pending = [bytes([0xE0+i]) + payload[7*i:7*i+7] for i in self.bus.order]

                self.bus.send = wrong_reply
                with self.assertRaisesRegex(TimeoutError, "PING"):
                    self.client.inspect_idle()

    def test_stale_fragments_do_not_cross_an_attempt(self):
        self.bus.order = (2, 3)
        with self.assertRaises(TimeoutError):
            self.client.inspect_idle()
        self.bus.order = (0, 1, 4)
        with self.assertRaises(TimeoutError):
            self.client.inspect_idle()
        self.bus.order = (0, 1, 2, 3, 4)
        self.assertTrue(self.client.inspect_idle()["uid_ok"])

    def test_partial_assembly_also_expires_outside_inspection(self):
        payload = wrap(bytes(32))
        for part in range(5):
            frame = bytes([0xE0 + part]) + payload[7*part:7*part+7]
            self.assertIsNone(self.bus.fragments.feed(frame, 0.0 if part < 4 else 0.101))
        self.assertEqual(self.bus.fragments.reject, "expired")

    def test_no_second_ping_after_missing_fragment(self):
        self.bus.omit = (b"PING", 0)
        with self.assertRaisesRegex(TimeoutError, "PING"):
            self.client.inspect_idle()
        self.assertAlmostEqual(self.bus.now, IDLE_DEADLINE_S)
        self.assertEqual(self.bus.sent, [b"PING"])

    def test_late_rsta_cannot_extend_the_shared_budget(self):
        self.bus.delay = {b"PING": 0.026, b"STAT": 0.014, b"ZSTA": 0.01, b"RSTA": 0.012}
        with self.assertRaisesRegex(TimeoutError, "RSTA"):
            self.client.inspect_idle()
        self.assertAlmostEqual(self.bus.now, IDLE_DEADLINE_S)
        self.assertEqual(self.bus.sent, [b"PING", b"STAT", b"ZSTA", b"RSTA"])

    def test_partial_reply_stops_at_the_failed_query(self):
        self.bus.omit = (b"STAT", 3)
        with self.assertRaisesRegex(TimeoutError, "STAT"):
            self.client.inspect_idle()
        self.assertEqual(self.bus.sent, [b"PING", b"STAT"])
        self.assertAlmostEqual(self.bus.now, IDLE_DEADLINE_S)

    def test_continuous_invalid_traffic_cannot_starve_timeout(self):
        def wrong_frame():
            self.bus.sleep(0.001)
            if self.bus.now > 0.1:
                self.fail("receiver never checked the deadline")
            return bytes(8)

        self.bus.get_nowait = wrong_frame
        with self.assertRaisesRegex(TimeoutError, "PING"):
            self.client.inspect_idle()
        self.assertAlmostEqual(self.bus.now, IDLE_DEADLINE_S)
        self.assertEqual(self.bus.sent, [b"PING"])
