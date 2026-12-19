import unittest

import numpy as np

from . import score
from .test_replay import fixture


class PhaseTest(unittest.TestCase):
    def test_phase(self):
        a = fixture()

        def wave(phi):
            w = 3 * np.sqrt(2) * np.sin(2 * np.pi * 4 * a["drive_t"] + phi)
            return dict(a, wheel_rad_s=a["wheel_rad_s"] + w[:, None] / score.RPM)

        x, y = wave(0), wave(np.pi / 2)
        self.assertAlmostEqual(
            score.rms((x["wheel_rad_s"] - y["wheel_rad_s"]) * score.RPM), np.sqrt(18)
        )
        self.assertAlmostEqual(
            score.rms((x["wheel_rad_s"] - a["wheel_rad_s"]) * score.RPM), 3
        )
        self.assertEqual(score.phase_score(x, a)["decision"], "棄却")
        self.assertEqual(score.phase_score(x, y)["decision"], "判定不能")
        self.assertLess(score.phase_score(x, y)["out"]["errors"]["band2_10_rpm"], 0.01)

    def test_energy(self):
        key = "start51_ms"
        r = {key: 100}
        lanes = [{key: 0}, {key: 200}]
        self.assertEqual(score.distribution_loss(r, lanes, [key])[key], 0.5)
        self.assertEqual(score.distribution_loss(r, [r], [key])[key], 0)

    def test_feedback(self):
        a = fixture()
        t = a["drive_t"]
        current = np.zeros((len(t), 3, 2))
        current[:, :, 0] = [200, -400, -600]
        a["current"] = current
        a["burst_t"] = np.broadcast_to(2.9 + np.arange(905) * 0.001, (2, 3, 905))
        a["burst_current"] = np.broadcast_to(current[0, :, None, :], (2, 3, 905, 2))
        a["burst_valid"] = np.ones_like(a["burst_current"], bool)
        b = dict(
            a,
            motor_t=np.repeat(t, 3),
            motor_unit=np.tile([1, 2, 3], len(t)),
            motor_feedback_raw=current.reshape(-1, 2),
            current=current * 0,
        )
        for run in [a, b]:
            x, y, z = score.drive_currents(run, "out", 3, 11, 3.2)
            np.testing.assert_allclose(y, 600)
            self.assertEqual((x, z), (600, 600))
            self.assertEqual(score.drive_currents(run, "back", 3, 11, 3.2)[2], -600)
        b["burst_valid"][:] = False
        self.assertTrue(np.isnan(score.features(b, "out")["breakaway_raw"]))

    def test_pair_and_rank(self):
        import tempfile
        from pathlib import Path

        a = fixture()
        t = a["drive_t"]
        a["current"] = np.zeros((len(t), 3, 2))
        a["burst_t"] = np.array(
            [np.tile(b + np.arange(905) * 0.001, (3, 1)) for b in (2.9, 14.4)]
        )
        a["burst_current"] = np.zeros((2, 3, 905, 2))
        a["burst_valid"] = np.ones_like(a["burst_current"], bool)
        b = dict(a, current=a["current"].copy())
        b["current"][:, 0, 0] = 300
        pair = score.phase_score(a, b)["pair"]["errors"]
        self.assertEqual(pair, {"mean_raw": 0, "half_difference_raw": 150})
        with tempfile.TemporaryDirectory() as root:
            for i, run in enumerate([b, a]):
                p = Path(root) / str(i)
                p.mkdir()
                np.savez(p / "run.npz", **run)
            result = score.rank_directory(a, Path(root))
            self.assertEqual(result["rows"][0]["lane"], "1")
            self.assertEqual(result["rows"][0]["phase"], "合格")
            self.assertAlmostEqual(result["srcc"], 1)
