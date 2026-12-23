"""Offline regressions for the loaded, paired SIL experiment."""

import unittest

import numpy as np
import upper_contrasts as c
import upper_explore as x


class TestContrasts(unittest.TestCase):
    def test_pairing_and_missing_windows(self):
        ref = dict.fromkeys(c.METRICS, 0.0)
        ref.update(
            dict(zip(x.KEYS, ("slow", "base", *x.BASE), strict=True)),
            windows=12,
            lag=125,
        )
        candidate = ref | {"lag": 105, "ff": 4.0, "windows": 9, "position": 61.0}
        d = c.contrast(candidate, ref, ({"lag": 5.0}, {}))
        self.assertEqual(d["d_lag"], -20)
        self.assertEqual(d["fixed_ratio_lag"], 4)
        self.assertEqual(d["exceeded"], 1)
        self.assertIsNone(d["d_restart"])
        summary = next(c.summarize("slow", x.BASE, [d]))
        self.assertEqual(summary["lower"], 1)
        self.assertEqual(summary["missing"], len(x.CASES) - 1)
        self.assertEqual(summary["new_exceeded"], 1)

    def test_lever(self):
        from unittest.mock import patch

        body = x.Plant.__new__(x.Plant)
        body.x, body.y0 = 0.02, -0.03
        # Rotate the offset about a stationary chassis centre by 90 degrees.
        y = [0.01, 0.05, np.pi / 2, 0.06, 0.04, 2.0]
        with patch.object(x.w.Loaded, "tick", return_value=True):
            self.assertTrue(body.tick(None, None, 0, None, y))
        np.testing.assert_allclose(np.array(y)[[0, 1, 3, 4]], 0, atol=1e-14)

    def test_steer_schedule(self):
        # The drive uses a scheduled gain table rather than reading the config each tick.
        from ctypes import c_double

        def replay(scale):
            b = x.Plant(2, scale, "base", (90, 90, 270))
            try:
                cmd = np.zeros((24, 3, 5))
                cmd[:, :, 0] = (90, 90, 270)
                cmd[3:, :, 2] = 2500
                y = np.empty((120, 3, 17))
                self.assertFalse(b.lib.load_steer_ff(b.plant, c_double(1.1)))
                self.assertEqual(
                    b.lib.load_replay(
                        b.plant, len(cmd), cmd.ctypes.data, y.ctypes.data
                    ),
                    len(cmd),
                )
                return y[:, :, 7:9].mean(axis=2)
            finally:
                b.lib.load_destroy(b.plant)

        a, b, d = map(replay, (0.8, 0.9, 1.0))
        self.assertGreater(np.max(abs(a - b)), 0)
        self.assertGreater(np.max(abs(b - d)), 0)


if __name__ == "__main__":
    unittest.main()
