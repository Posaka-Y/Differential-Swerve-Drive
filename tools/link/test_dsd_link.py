import random
import unittest
from tools.link import dsd_link as link


class TestLink(unittest.TestCase):
    def test_golden(self):
        # Same bytes as host_bin_v3_test.cpp
        golden = bytes.fromhex("06030234121802010c080706050403020140e201010101010443e20101010101035a3c00")
        payload = link.SYNC_RESP.pack(0x0102030405060708, 123456, 123459)
        self.assertEqual(link.encode(link.TIME_SYNC, 0x1234, payload, 1), golden)
        self.assertEqual(link.decode(golden), (2, 0x1234, payload, 1))
        self.assertEqual(link.crc16(b"123456789"), 0x29b1)

    def test_stream(self):
        d = link.Decoder()
        payload = link.trajectory_chunk(42, 7, 9000, [(20000,) + (1.,)*11]*3)
        self.assertEqual(len(payload), 165)
        packet = link.encode(link.TRAJECTORY_CHUNK, 5, payload)
        bad = packet[:-2] + b"\x09\0"
        self.assertFalse(d.feed(b"garbage\0" + bad + b"x"*1000 + b"\0" + packet[:10]))
        self.assertEqual(d.feed(packet[10:]+packet), [(18, 5, payload, 0)]*2)
        self.assertEqual(d.drops, 3)
        self.assertEqual(link.decode(link.encode(1, 1, bytes(range(240)))).payload, bytes(range(240)))
        with self.assertRaises(ValueError):
            link.encode(1, 1, bytes(241))

    def test_sync(self):
        rng = random.Random(42)
        clock = link.TimeSyncEstimator()
        errors = []

        def central(t):
            return round(t*1.00005 + 7123456)

        for k in range(600):  # 1 Hz, independent one-way latencies
            t = k*1000000
            rx = t + rng.randint(2000, 15000)
            end = rx + 80 + rng.randint(2000, 15000)
            clock.update(t*1000, central(rx), central(rx+80), end*1000)
            if k >= 120:
                future = (t+1000000)*1000
                predicted = clock.central_us(future)
                errors.append(abs(predicted-central(t+1000000)))
                self.assertLess(abs(clock.host_ns(predicted)-future), 1000)
        self.assertLess(max(errors), 1000)
        self.assertAlmostEqual(clock.drift, 50e-6, delta=10e-6)
