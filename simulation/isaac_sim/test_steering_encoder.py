import unittest
import numpy as np

from field_lab import SteeringEncoder
from trench_steer_review import isolate, library


class TestEncoder(unittest.TestCase):
    def test_signed_initial_and_independent_lanes(self):
        enc = SteeringEncoder()
        x = np.array([[-368.35, 60., 312.1], [0., 180., 720.]])
        np.testing.assert_equal(enc.sample(x), np.rint(x*4096/360)*360/4096)
        y = x + [[714.727, 0., -718.682], [0., -180., .1]]
        np.testing.assert_allclose(enc.sample(y),
                                   [[-373.623, 60., 313.418], [0., 0., 720.1]], atol=.045)
        np.testing.assert_equal(enc.wraps, [[1,0,1],[0,0,0]])
        with self.assertRaises(ValueError):
            enc.sample(x*np.nan)

    def test_multiple_turns(self):
        enc = SteeringEncoder()
        for k in range(1801):
            expected = np.array([k, -k, k/2.])
            np.testing.assert_allclose(enc.sample((expected+360)%720-360), expected, atol=.045)

    def test_saved_inhibits(self):
        lib = library()
        for module, before, reading, target in [(2,312.10,-406.76,312.28),
                                                 (0,-368.35,350.60,-375.81),
                                                 (2,312.63,-406.67,312.83)]:
            enc = SteeringEncoder()
            enc.sample(np.array([before]))
            corrected = enc.sample(np.array([reading]))[0]
            self.assertFalse(isolate(lib, module, target, reading))
            self.assertTrue(isolate(lib, module, target, corrected))
        # A genuine 121 degree discrepancy must still trip the drive limit.
        enc = SteeringEncoder()
        enc.sample(np.array([0.]))
        self.assertFalse(isolate(lib, 2, 0., enc.sample(np.array([121.]))[0]))


if __name__ == "__main__":
    unittest.main()
