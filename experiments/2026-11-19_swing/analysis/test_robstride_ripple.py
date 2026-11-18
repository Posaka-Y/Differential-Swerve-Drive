"""Synthetic checks: the metric separates time-periodic from angle-periodic ripple."""
import math
import unittest

try:
    import numpy as np
    from robstride_ripple import ripple_metrics
except ImportError:  # numpy/scipy absent (e.g. bare WSL python)
    np = None


def ramp(speed, ripple, seconds=12., fs=50.):
    t = np.arange(0, seconds, 1/fs)
    base = speed*t
    return t, base+ripple(t, base)


@unittest.skipIf(np is None, 'numpy/scipy required')
class RippleTests(unittest.TestCase):
    def test_time_periodic_keeps_hz_across_speeds(self):
        for speed in (.05, .1):
            t, angle = ramp(speed, lambda t, q: .0008*np.sin(2*math.pi*2.7*t))
            m = ripple_metrics(t, angle)
            self.assertAlmostEqual(m['time_peak_hz'], 2.7, delta=.1)

    def test_angle_periodic_keeps_cycles_per_rad_across_speeds(self):
        for speed in (.05, .1):
            t, angle = ramp(speed, lambda t, q: .0003*np.sin(2*math.pi*40*q))
            m = ripple_metrics(t, angle)
            self.assertAlmostEqual(m['angle_peak_cyc_per_rad'], 40, delta=2)
            self.assertAlmostEqual(m['time_peak_hz'], 40*speed, delta=.15)


if __name__ == '__main__':
    unittest.main()
