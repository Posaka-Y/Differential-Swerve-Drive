import unittest

import numpy as np

from wheel_disagreement import correction_events, longitudinal_repairs


class WheelDisagreementTests(unittest.TestCase):
    def test_low_speed_slip_with_both_travel_directions(self):
        for sign in (1, -1):
            # 45 counts/ms at the nominal wheel diameter corresponds to ~1 m/s.
            totals = np.arange(1001)*45*sign
            right = totals.astype(float)
            right[300:801] -= np.arange(501)*.45*sign
            right[801:] -= 225*sign
            samples = np.zeros((1000, 4))
            samples[:, 1] = -np.diff(np.rint(right))
            samples[:, 2] = np.diff(totals)
            log = dict(dt=.001, sensor_ticks=samples, initial_rate_rad_s=0.)
            self.assertFalse(correction_events(log, 50))
            events = correction_events(log, 50, speed_scaled=True)
            self.assertGreater(min(events), 300)
            self.assertLessEqual(min(events), 360)
            samples[:, 1] = -samples[:, 2]
            self.assertFalse(correction_events(log, 50, speed_scaled=True))

    def test_longitudinal_repair_identifies_channel_without_future_samples(self):
        for sign in (1, -1):
            for channel in (1, 2):
                samples = np.zeros((1200, 4))
                samples[:, 1] = -100*sign
                samples[:, 2] = 100*sign
                samples[400:900, channel] *= .99
                def repairs(rows):
                    log = dict(dt=.001, sensor_ticks=rows, initial_rate_rad_s=0.)
                    return longitudinal_repairs(log, 50, correction_events(log, 50, True))
                full = repairs(samples)
                self.assertEqual({wheel for wheel, _ in full.values()}, {channel})
                self.assertEqual(repairs(samples[:700]), {t: v for t, v in full.items() if t <= 700})
                corrected = sum(change for _, change in full.values())
                expected = 500*(-sign if channel == 1 else sign)
                self.assertLessEqual(abs(corrected-expected), 1)

    def test_blended_intervals_are_corrected_once(self):
        from wheel_disagreement import blend_gyro, disagreement_history
        samples = np.zeros((600, 4))
        samples[:, 1:3] = [-100, 100]
        samples[300:500, 1] = -99
        log = dict(dt=.001, sensor_ticks=samples, initial_rate_rad_s=0.)
        events = correction_events(log, 50, speed_scaled=True)
        history = disagreement_history(log, 0., 50)
        for weight in (0., .5, 1.):
            corrections = blend_gyro(log, 50, events, weight)
            expected = weight*history[-1]+(1-weight)*sum(events.values())
            self.assertAlmostEqual(sum(corrections.values()), expected)
