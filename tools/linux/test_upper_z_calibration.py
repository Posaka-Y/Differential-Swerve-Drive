import unittest

from upper_z_calibration import calibrate


def leg(ascending, origin=0):
    rows = []
    first, last = (4, 8) if ascending else (8, 4)
    sign = -1 if ascending else 1
    points = [(first, 0)] * 10 + [(0, i * 12000) for i in range(1, 100)] + [(last, 1200000)] * 10
    for i, (pin, distance) in enumerate(points):
        raw = (origin + sign * distance) % 65536
        rows.append(dict(raw=raw, total=sign * distance, ms=105 * i, contact=pin))
    return rows


class CalibrationTest(unittest.TestCase):
    def test_independent_boot_origins_and_wraps(self):
        result = calibrate(leg(True, 32000), leg(False, 41000))
        self.assertEqual(result["up_counts"], 1200000)
        self.assertEqual(result["span_difference_counts"], 0)

    def test_lost_sample(self):
        rows = leg(True)
        rows[20]["ms"] += 400
        with self.assertRaises(ValueError):
            calibrate(rows, leg(False))

    def test_interrupted_before_second_contact(self):
        with self.assertRaises(ValueError):
            calibrate(leg(True)[:-10], leg(False))
