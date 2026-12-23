import unittest
from types import SimpleNamespace

import numpy as np

from tools.fullrate.identify_response import DT, fit, forward, motor_scores, predict, reference_at
from tools.link.dsd_link import trajectory_chunk


class Identification(unittest.TestCase):
    def test_register_command_gain_and_age(self):
        from tools.fullrate.trench_delay import register

        t = np.arange(500)*5000
        cmd = np.exp(1j*(t*1e-6)**2)
        stamps = t[40:-20:2]
        raw = 1.034*np.interp(stamps-127000, t, cmd)
        for age in (0, 5000):
            loss, lag, gain = register(t, cmd, stamps+age, raw)
            self.assertAlmostEqual(loss, 0.)
            self.assertEqual(lag, 127+age//1000)
            self.assertAlmostEqual(gain, 1.034)

    def test_two_poles_fractional_delay(self):
        # Same fractional step and nonzero initial offset as response_test.cpp.
        tau = DT/np.log(2.)
        x = np.array([[10., 0.], [16., 20.], [16., 20.], [16., 20.]])
        y = predict([tau, .0075, .1, tau], x, 0)
        np.testing.assert_allclose(y, [10., 10., 11., 13.])

    def test_fit_separate_runs(self):
        p = [.16, .042, .089, 0.]
        runs = []
        for phase in (0., 1.):
            t = np.arange(1000)*DT
            x = np.zeros((len(t), 1, 8))
            x[:, 0, 3] = 80*np.sin(5*t+phase)
            x[:, 0, 4] = 100*np.cos(11*t+phase)
            x[:, 0, 7] = predict(p, x[:, 0], 3)
            runs.append(x)
        np.testing.assert_allclose(fit(runs, 0, 3, 3), p, atol=1e-5)

    def test_forward_mask(self):
        v = forward(np.array([[60., -60., 60.]]), np.array([[-60., 60., -180.]]), 2)
        np.testing.assert_allclose(v, [np.pi*.065])

    def test_exclude_held_and_nonhead(self):
        a = np.zeros((4, 15))
        a[:, 1] = 42
        a[:, 5:7] = 1
        a[1, 2], a[2, 5], a[3, 6] = 1, 0, 0
        a[1:, 11] = 1000
        run = SimpleNamespace(motors=[a], seq=np.array([42]), wheels=np.zeros((1, 3, 8)))
        score = motor_scores(run, 0, np.zeros(1))
        self.assertEqual(score["fresh_heads"], 1)
        self.assertEqual(score["predicted_rpm"], 0.)

    def test_reference_boundary(self):
        chunks = {7: trajectory_chunk(7, 4, 100, [(20000, x, 1, *([0.]*9)) for x in (1, 2, 3)])}
        self.assertAlmostEqual(reference_at([21100, 7], chunks), 2.001)
        with self.assertRaises(ValueError):
            reference_at([60100, 7], chunks)

    def test_radial_yaw_budget(self):
        from tools.fullrate.trench_yaw import angular, RPM_TO_MPS, DRIVE
        signs = np.array([1, -1, 1])
        rpm = signs*DRIVE["module_radius_m"]/RPM_TO_MPS
        self.assertAlmostEqual(angular(rpm, np.full(3, 90.), signs).sum(), 1.)
        self.assertAlmostEqual(angular(rpm, np.array([-60., 60., -180.]), signs).sum(), 0.)

    def test_reject_turning_packet(self):
        from tools.fullrate.trench_yaw import heading
        fixed = (20000, *([0.]*8), 3., 0., 0.)
        self.assertEqual(heading(trajectory_chunk(1, 1, 0, [fixed]*3)), 3.)
        with self.assertRaises(ValueError):
            heading(trajectory_chunk(1, 1, 0, [fixed, (*fixed[:-2], .01, 0.)]))
