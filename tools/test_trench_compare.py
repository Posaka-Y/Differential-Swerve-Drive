import unittest

import numpy as np

from tools.fullrate.test_bus_errors import row
from tools.trench_compare import (
    compare,
    crossings,
    diagnostics,
    lap_starts,
    metrics,
    route,
    signals,
    wheel_errors,
)


class TrenchCompareTest(unittest.TestCase):
    def test_boundary_order_and_fallback(self):
        self.assertEqual(lap_starts([{"phase": "aborted"}], 30, 1), [(30, 1, 1)])
        event = {"lap": 2, "trajectory_start_us": 70, "cap": 1.2}
        self.assertEqual(
            lap_starts([event, {"lap": 1, "start_us": 40}, event], 30, 1), [(40, 1, 1), (70, 2, 1.2)]
        )

    def test_cut_during_entry(self):
        t = np.arange(0, 2.01, 0.01)
        x = 4.538 + abs(t - 1)
        self.assertEqual(set(crossings(t[:100], x[:100])), {"bay3.in_mps"})
        self.assertTrue(np.allclose(list(crossings(t, x).values()), 1))

    def test_signed_outside_and_missing(self):
        real = {"a_mm": 20, "b_deg": -1, "c_s": 3, "absent_s": 4}
        bands, rows = compare(real, [{"a_mm": i, "b_deg": 0, "c_s": i} for i in (1, 3, 4)])
        self.assertEqual(bands["a_mm"], [1, 3, 4])
        self.assertEqual([r["delta"] for r in rows], [16, -1])
        self.assertEqual(compare(real, []), ({}, []))

    def test_can_split_and_missing(self):
        samples = [row(0, tec=(1, 0)), row(20000), row(40000, tec=(44, 149), rec=(115, 0))]
        samples[-1].update(bus=8, tx_fail=1)
        t = np.arange(3) * 0.02
        d = {"t": t, "central_mps": t, "field": t + 1j, "turn_dps": t, "distance": t}
        result = diagnostics(samples, (t * 1e6)[:, None], d)
        self.assertIsNone(result[1])
        self.assertEqual(len(result[3]["central"]), 2)
        self.assertTrue(result[3]["c620"][0]["passive"])
        self.assertEqual(result[3]["events"][-1]["run_s"], 0.04)

    def test_missing_motor_does_not_mean_zero(self):
        from types import SimpleNamespace

        run = SimpleNamespace(motors=[None] * 3)
        self.assertTrue(np.isnan(wheel_errors(run, [1, 2])).all())

    def test_interrupted_route_excludes_future_and_home(self):
        p = route(2.0)
        t = np.arange(0.1, 1.0, 0.01)
        refs = np.array([-p.sample(x).position for x in t])
        pose = np.column_stack([refs.real, refs.imag, np.zeros_like(t)])
        pose[t > 0.6, 0] += 0.1
        d = signals(p, t, t, pose, refs, np.zeros_like(t))
        result = metrics(d, p, 0.5, [(0.2, 0.7)])
        self.assertLess(result["home-3.position_mm"], 0.001)
        self.assertIn("cut.position_mm", result)
        self.assertNotIn("home.terminal_mm", result)
        self.assertFalse(any(k.startswith("brake") for k in result))

    def test_rotation_and_yaw_wrap(self):
        p = route(2.0)
        t = np.arange(0.1, 0.3, 0.01)
        refs = np.array([-p.sample(x).position for x in t])
        pose = np.column_stack([refs.real + 0.01, refs.imag, np.full(len(t), np.pi * 2)])
        d = signals(p, t, t, pose, refs, np.zeros(len(t)))
        self.assertTrue(np.allclose(d["position_mm"], 10))
        self.assertTrue(np.allclose(d["yaw_deg"], 0))
        self.assertTrue(np.allclose(d["correction_mm"], 0))
        self.assertTrue(np.allclose(np.hypot(d["along_mm"], d["cross_mm"]), 10))


if __name__ == "__main__":
    unittest.main()
