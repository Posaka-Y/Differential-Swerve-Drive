import unittest

from tools.fullrate.odom_phase import audit


def state(t, y):
    return (t, 0., y, 0., 0., 1., 0., 3, 0, 1, 0, 1)


def wheel(t):
    return (t, 1., 0., 0., 0., 0., 0., 0., 0., 0., 0., 0., 0., 13)


class OdomPhaseTest(unittest.TestCase):
    def test_phase_crossing_and_held_sample(self):
        raw = [wheel(t) for t in (0, 10000, 20000, 30000)]
        states = [state(9990, 0.), state(20010, .02), state(29999, .02), state(40000, .03)]
        result = audit(states, raw)
        self.assertEqual(result['samples_per_interval'], {0: 1, 1: 1, 2: 1})
        self.assertEqual(result['events'][0]['age_us'], [9990, 10])
        self.assertEqual(result['events'][0]['raw_us'], [10000, 20000])
        self.assertAlmostEqual(result['max_replay_error_mm'], 0.)

    def test_reject_repeated_time(self):
        with self.assertRaises(ValueError):
            audit([state(10, 0.), state(20, 0.)], [wheel(0), wheel(0)])
