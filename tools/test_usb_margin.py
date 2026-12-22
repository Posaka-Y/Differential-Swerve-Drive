import struct
import unittest

from tools.link.dsd_link import encode
from tools.usb_margin import analyze, budget, windows


class MarginTests(unittest.TestCase):
    def test_budget(self):
        result = budget(19515, .30)
        self.assertEqual(result["fifo_Bps"], 81950)
        self.assertEqual(result["target_Bps"], 161379)
        self.assertGreater(result["fifo_growth_B_by_stall_ms"]["600"], 49152)

    def test_gap_and_partial_backlog(self):
        rows = [(i*100_000_000, 0 if i == 2 else 5000, 100*i, 10*i) for i in range(6)]
        self.assertEqual(list(windows(rows, 500)), [(0, 1000, 100)])
        del rows[1:3]
        self.assertEqual(list(windows(rows, 500)), [])

    def test_split_wire(self):
        rows = []
        for i in range(25):
            data = encode(0x96, i, struct.pack("<Q6I", i*100000, 4096, 4096, 2, 0, 0, 0))
            data += encode(0x91, i, bytes(200))
            rows.extend([(i*100000000, data[:20]), (i*100000000, data[20:])])
        result = analyze(rows, .3)
        self.assertEqual(result["other_max_Bps"], 440)
        self.assertEqual(result["backlogged_Bps"][1000]["p50"], 2560)
        with self.assertRaises(ValueError):
            analyze(rows+[(2500000000, rows[0][1]+rows[1][1])], .3)
