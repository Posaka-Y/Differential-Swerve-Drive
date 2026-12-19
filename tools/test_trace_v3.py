"""Offline sampling, framing and loss checks, including archived v1 packets."""

import struct
import unittest

from tools.trace_v3 import (
    BLOCK,
    CAN,
    CAN_HEADER,
    GROUP,
    SHORT,
    SHORT_HEADER,
    SHORT_WHEEL,
    STATUS,
    TICK,
    BurstLegIndex,
    current_block,
    decode,
    link,
    summarize_bursts,
    unpack_group,
)


class TraceTest(unittest.TestCase):
    def test_group(self):
        block = BLOCK.pack(0xFFFFFFFE, 456, 0xFFFF, *([-123, 234, 345, -456] * 5))
        payload = CAN_HEADER.pack(10000, 0x5B2, 48) + block
        group = bytes([CAN, len(payload)]) + payload + bytes([SHORT, 128]) + bytes(128)
        wire = link.encode(GROUP, 334, group)
        for i in range(len(wire) + 1):
            decoder = link.Decoder()
            packets = decoder.feed(wire[:i]) + decoder.feed(wire[i:])
            self.assertEqual(len(packets), 1)
            a, b = map(decode, unpack_group(packets[0]))
            self.assertEqual(a["unit"], 2)
            self.assertEqual(
                a["samples"][2], dict(ms=0, command1=-123, command2=234, feedback1=345, feedback2=-456)
            )
            self.assertTrue(a["trigger"])
            self.assertEqual(len(b["units"]), 3)
            self.assertTrue(b["compact"])

    def test_invalid_group_never_exposes_control(self):
        for raw in (
            b"",
            bytes([CAN, 12, 0]),
            bytes([CAN, 1, 0, link.MODE_REQ, 1, link.ARM]),
            bytes([GROUP, 1, 0]),
            bytes([CAN, 0]),
        ):
            self.assertFalse(unpack_group(link.decode(link.encode(GROUP, 0, raw))))

    def test_legacy(self):
        for kind, n, key in ((TICK, 200, "tick"), (STATUS, 32, "trace_status")):
            p = link.decode(link.encode(kind, 1, bytes(n)))
            self.assertEqual(decode(unpack_group(p)[0])["kind"], key)

    def test_windows(self):
        rows = []
        for unit in range(1, 4):
            for t0 in (0xFFFFFF00, 8000):
                for n in range(181):
                    flags = 0x7FFF | ((n == 20) << 15)
                    data = BLOCK.pack((t0 + 5 * n) % 2**32, 7, flags, *([0] * 20))
                    rows.append(current_block(n * 10000, unit, data))
        self.assertTrue(all(a["complete"] for a in summarize_bursts(rows).values()))
        rows[20]["samples"][0]["feedback2"] = None
        del rows[21]
        result = summarize_bursts(rows)
        self.assertFalse(result["1"]["complete"])
        self.assertEqual(result["1"]["windows"][0]["first_400ms"]["feedback2"], 394)
        self.assertTrue(result["2"]["complete"])

    def test_invalid_feedback_is_not_zero(self):
        raw = struct.pack("<IHH20h", 100, 123, 0b01, *([0] * 20))
        row = current_block(1234567, 1, raw)["samples"][0]
        self.assertIsNone(row["command1"])
        self.assertIsNone(row["feedback2"])
        self.assertEqual(row["feedback1"], 0)

    def test_only_back_window_after_sequence_wrap(self):
        index = BurstLegIndex()
        for phase, t, seq in (("out", 200000, 63300), ("back", 11400000, 65538)):
            index.sample(dict(phase=phase, odometry=[t], epoch=7))
            payload = SHORT_HEADER.pack(t + 20000, 7, seq, 5000, 1200, 0, 7, 1, 1, 1)
            payload += SHORT_WHEEL.pack(0, 0, 0, 0, 0, seq - 1, 0, 0) * 3
            wire = link.encode(GROUP, 12, bytes([SHORT, len(payload)]) + payload)
            index.usb([["rx", 0, wire[:20].hex()], ["rx", 1, wire[20:].hex()]])
        rows = []
        for n in range(80):
            block = BLOCK.pack(n * 5, 1 + n, 0x7FFF | ((n == 0) << 15), *([0] * 20))
            rows.append(dict(current_block(999999, 1, block), epoch=7, boot=24))
        stats = summarize_bursts(rows[::-1], index)["1"]
        self.assertIsNone(stats["first_400ms_by_leg"]["out"])
        self.assertEqual(stats["first_400ms_by_leg"]["back"]["feedback1"], 400)
        self.assertFalse(stats["complete"])
        self.assertEqual(stats["windows"][0]["leg"], "back")
        rows[0]["epoch"] = 6
        self.assertIsNone(summarize_bursts(rows, index)["1"]["windows"][0]["leg"])

    def test_no_marker_and_duplicates(self):
        row = current_block(0, 1, BLOCK.pack(4, 8, 0xFFFF, *([0] * 20)))
        result = summarize_bursts([row, row])
        w = result["1"]["windows"]
        self.assertEqual(len(w), 1)
        self.assertEqual(w[0]["duplicates"], 5)
        self.assertEqual(w[0]["first_400ms"]["feedback1"], 5)
        self.assertFalse(result["1"]["complete"])
        self.assertIsNone(w[0]["leg"])
        self.assertEqual(result["2"]["first_400ms_by_leg"], {"out": None, "back": None})
