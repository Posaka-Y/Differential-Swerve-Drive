import unittest

from motion_identification import identify, response


class IdentificationTests(unittest.TestCase):
    def test_holdout_is_not_used_to_fit(self):
        time_target = [(i / 100, 0 if i < 20 or i > 80 else 100, 0) for i in range(100)]
        predicted = [x for x, _ in response(time_target, .05)]
        fit = [(t, cmd, 1.05 * value) for (t, cmd, _), value in zip(time_target, predicted)]
        result = identify([fit, fit], fit)
        self.assertEqual((result["gain"], result["response_ms"]), (1.05, 50))
        self.assertTrue(result["improved"])
        other = [(t, cmd, cmd) for t, cmd, _ in fit]
        result = identify([fit, fit], other)
        self.assertEqual((result["gain"], result["response_ms"]), (1.05, 50))
        self.assertFalse(result["improved"])
