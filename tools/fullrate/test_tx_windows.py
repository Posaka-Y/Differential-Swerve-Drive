import struct
import unittest

from tools.current_size import records
from tools.fullrate.trace import Trace
from tools.fullrate.tx_windows import report
from tools.link import dsd_link as link


def tick(us, cmd, loss=None):
    full = loss is not None
    data = bytearray(200 if full else 128)
    struct.pack_into("<QQI", data, 0, us, 7, cmd)
    struct.pack_into("<II" if full else "<HH", data, 20, 5000, 88)
    if full:
        struct.pack_into("<I", data, 32, loss)
    for i in range(3):
        struct.pack_into("<I", data, 80+48*i if full else 52+32*i, cmd+i)
    return (link.TRACE_TICK if full else link.TRACE_SHORT), bytes(data)


class Windows(unittest.TestCase):
    def test_sparse_legacy(self):
        stream = [tick(5000, 0, 2), tick(10000, 1), tick(25000, 4, 3),
                  (link.STATE_FAST, link.LAYOUT[link.STATE_FAST].pack(10000, *([0]*6), 2, 0, 1, 0, 0)),
                  (link.DRIVE_STATE, link.LAYOUT[link.DRIVE_STATE].pack(25000, *([0]*12), 63, 62, 60, *([0]*10)))]
        text = report(stream, [9, 7])
        self.assertIn("0.000 1 1/2/3 - - 5000 88 2/0", text)
        self.assertIn("15.000 4 4/5/6 3f/3e/3c 3", text)
        with self.assertRaises(ValueError):
            report(stream, [9, 6])

    def test_grouped_event(self):
        data = link.LAYOUT[link.TRACE_TX].pack(13000, 42, 3000, 580, 2700, 0x433, 6, 7, 7, 4,
                                              0, 4, 0, 1, 2, 3, 0)
        self.assertEqual(len(data), 60)
        group = link.Packet(link.TRACE_GROUP, 1, bytes([link.TRACE_TX, len(data)]) + data, 0)
        trace = Trace()
        for kind, payload in records(group):
            trace.accept(kind, payload)
        self.assertEqual(trace.tx[0][1:4], (42, 3000, 580))
        text = report([tick(10000, 42), *records(group)], [9, 7])
        self.assertIn("@13000 cmd=42 late-complete 7/7 id=433 elapsed=3000 gap=580 peak=2700", text)

    def test_fifo_masks(self):
        data = link.LAYOUT[link.TRACE_TX].pack(13000, 42, 3000, 450, 2700, 0x232, 1, 2, 4, 7,
                                              2, 1, 0, 0, 0, 0, 4)
        text = report([tick(10000, 42), (link.TRACE_TX, data)], [9, 7])
        self.assertIn("pending=0x6 bto=0x1 bcf=0x0", text)
