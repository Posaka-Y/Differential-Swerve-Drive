import unittest

import numpy as np

from simulation.isaac_sim.adhesion import update

from . import fit8, lab


class AdhesionTests(unittest.TestCase):
    def test_recovery_rolling_and_scrub(self):
        rpm = np.array([[0, 0], [1, 0], [0, 1], [-1, 0], [0, -1]])
        q = np.zeros(5)
        for _ in range(1000):
            q = update(q, rpm, 0.001)
        self.assertAlmostEqual(q[0], 1 - np.exp(-1))
        np.testing.assert_allclose(q[1:3], q[3:])
        self.assertLess(q[1:3].max(), 0.15)

    def test_dissipation(self):
        rng = np.random.default_rng(8)
        q = np.ones(100)
        for _ in range(500):
            rpm = rng.normal(0, 50, (100, 2))
            q = update(q, rpm, 0.001)
            self.assertTrue(((q >= 0) & (q <= 1)).all())
            omega = rpm[:, 1] * np.pi / 30
            resistance = -q * 1200 / 3 * 0.0002014 * np.sign(omega)
            self.assertTrue((resistance * omega <= 0).all())
        for x in (-1, 1201):
            with self.assertRaises(ValueError):
                lab.lane(fit8.candidate(x), 0)

    def test_loss(self):
        a = dict.fromkeys(fit8.fit6.KEYS, 0.0)
        self.assertEqual(fit8.loss(a, a), 0)
        self.assertEqual(fit8.loss(a, dict(a, start5_ms=np.nan)), np.inf)
        self.assertEqual(fit8.loss(dict(a, start5_ms=np.nan), a), 0)

    def test_fullrate_match_and_gap(self):
        import tempfile
        from pathlib import Path

        from .bag import fullrate

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            ms = np.arange(2500)
            data = np.column_stack(
                (ms, ms, ms, ms, ms, ms, ms, ms, ms, ms * 0 + 1, ms * 0 + 1)
            )
            for i in (1, 2, 3):
                np.savetxt(
                    root / f"motor_{i}.csv",
                    data,
                    fmt="%d",
                    delimiter=",",
                    comments="",
                    header="drive_ms,angle1,angle2,rpm1,rpm2,cmd1,cmd2,feedback1,feedback2,fresh1,fresh2",
                )
            x = np.tile(ms[::20], 3)
            a = {
                "motor_unit": np.repeat([1, 2, 3], 125),
                "motor_ms": x + 1,
                "motor_t": x * 0.001,
                "motor_angle_raw": np.column_stack((x, x)),
                "phase": np.array(["out", "back"]),
                "cmd_t": np.array([0.2, 1.5]),
            }
            fullrate(a, root)
            np.testing.assert_allclose(a["full1_t"], ms * 0.001, atol=1e-10)
            self.assertEqual(a["burst_current"].shape, (2, 3, 905, 2))
            p = root / "motor_1.csv"
            lines = p.read_text().splitlines()
            p.write_text("\n".join(lines[:100] + lines[101:]))
            with self.assertRaisesRegex(ValueError, "non-contiguous"):
                fullrate(a, root)

    def test_speed_threshold(self):
        from unittest.mock import patch

        from .test_replay import fixture

        for ratio in (0.5, 1, 1.5, 2):
            a = fixture()
            a["cmd_twist"] *= ratio
            a["odom_twist"] *= ratio * 0.6
            with patch.object(fit8.fit6, "read", return_value=a):
                for leg in ("out", "back"):
                    self.assertEqual(fit8.features(None, leg)["start51_ms"], 0)

    def test_group_observation_clocks(self):
        import json
        import tempfile
        from pathlib import Path
        from unittest.mock import patch

        def prepare(path, sub, *args):
            (sub / "batch.json").write_text(
                json.dumps({"initial_deg": [0, 0, 0], "duration_s": 20})
            )
            d = np.zeros(900)
            d[[150, 650]] = [1, -1]
            times = np.array([0, 0, int(sub.name)])
            np.savez(sub / "schedule.npz", drive=times, vx=d, direction=d)
            return times

        def launch(root):
            drive = np.load(root / "schedule.npz")["drive"]
            windows = json.loads((root / "batch.json").read_text())["windows"]
            np.savez(
                root / "batch.npz",
                drive=drive,
                measured=drive,
                cmd=np.zeros(900),
                burst=np.zeros(len(windows)),
            )

        def export(local, i, prep):
            np.testing.assert_array_equal(local["drive"], prep)
            return {}

        with (
            tempfile.TemporaryDirectory() as d,
            patch.object(fit8, "ROOT", Path(d)),
            patch.object(lab, "prepare", prepare),
            patch.object(lab, "launch", launch),
            patch.object(lab, "export", export),
        ):
            fit8.together("mixed", ["3", "5"], [0])
