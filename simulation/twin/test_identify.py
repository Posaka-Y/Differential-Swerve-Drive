import json
import tempfile
import unittest
from pathlib import Path

import numpy as np

from . import identify as ident
from .test_replay import fixture


def config():
    return {
        "backend": "sil",
        "population": 6,
        "generations": 7,
        "starts": 3,
        "seed": 7,
        "current_signal": "current_cmd_raw",
        "current_scale_raw": 100,
        "parameters": {
            "inertia_scale": {
                "value": 1,
                "lo": 0.5,
                "hi": 4,
                "scale": "log",
                "unit": "1",
            }
        },
    }


class TestIdentify(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.run = self.root / "run.npz"
        self.run.with_suffix(".json").write_text(
            json.dumps(
                {
                    "position_deg": [60, 300, 180],
                    "front_local_deg": [-60, 60, 0],
                    "wheel_sign": [1, -1, -1],
                }
            )
        )
        np.savez(self.run, **fixture())

    def test_recover(self):
        a = next(ident.sil(self.run, [{"inertia_scale": 1.6}], self.root))
        for current, lag in [(False, True), (True, True), (False, False)]:
            cfg = dict(config(), include_lag=lag)
            np.savez(
                self.run,
                **dict(a, current=a["current_cmd_raw"] if current else a["current"]),
            )
            out = self.root / f"{current}-{lag}"
            result = ident.identify(self.run, cfg, out)
            estimates = [s["values"]["inertia_scale"] for s in result["starts"]]
            print(current, lag, estimates, result["parameters"], flush=True)
            self.assertLess(sum(abs(x / 1.6 - 1) > 0.05 for x in estimates), 2)
            self.assertEqual(result["parameters"]["inertia_scale"]["status"], "fitted")
            self.assertAlmostEqual(
                result["parameters"]["inertia_scale"]["value"], 1.6, delta=0.08
            )
            self.assertEqual(bool(result["current_signal"]), current)

    def test_scale(self):
        names = ["inertia_scale", "torque_scale", "friction_scale", "viscosity_scale"]
        a, b = ident.sil(self.run, [{}, dict.fromkeys(names, 2)], self.root)
        np.testing.assert_array_equal(a["wheel_rad_s"], b["wheel_rad_s"])
        np.savez(self.run, **a)
        cfg = config()
        cfg.update(
            parameters=dict.fromkeys(names, cfg["parameters"]["inertia_scale"]),
            population=4,
            generations=1,
            starts=2,
            profile_generations=1,
        )
        search = ident.Search(self.run, cfg, self.root, ident.sil, np.inf)
        params, _ = search.diagnose([(0, np.full(4, 1 / 3))] * 2)
        for p in params.values():
            self.assertEqual(p["status"], "unidentifiable")
            self.assertTrue(p["evidence"]["symmetry"])
            np.testing.assert_allclose(p["evidence"]["delta_chi2"], 0, atol=1e-8)

    def test_resume_and_holdout(self):
        a = fixture()
        out = self.root / "results"
        calls = []

        def backend(run, candidates, folder):
            calls.append(len(candidates))
            if len(calls) == 2:
                raise TimeoutError
            # Baseline wins outbound, the alternative would win return.
            results = []
            for p in candidates:
                w = a["wheel_rad_s"].copy()
                w[a["phase"] == ("out" if "extra" in p else "back")] += 1
                results.append(dict(a, wheel_rad_s=w))
            return results

        cfg = dict(
            config(),
            population=48,
            starts=2,
            generations=1,
            parameters={},
            models={
                "base": {},
                "other": {"extra": {"value": 0.5, "lo": 0, "hi": 1, "unit": "1"}},
            },
        )
        with self.assertRaises(TimeoutError):
            ident.identify(self.run, cfg, out, seconds=0, backend=backend)
        with self.assertRaises(TimeoutError):
            ident.identify(self.run, cfg, out, backend=backend)
        result = ident.identify(self.run, cfg, out, backend=backend)
        self.assertEqual(result["name"], "base")
        self.assertEqual(calls[:3], [1, 48, 48])
        count = len(calls)
        ident.identify(self.run, cfg, out, backend=backend)
        self.assertEqual(len(calls), count)
        rows = json.loads((out / "comparison.json").read_text())["models"]
        self.assertGreater(
            rows[0]["back"]["wheel_rmse_rpm"], rows[1]["back"]["wheel_rmse_rpm"]
        )
        with self.assertRaises(ValueError):
            ident.identify(self.run, dict(cfg, seed=1), out, backend=backend)

    def test_partial_current_and_truth(self):
        a = fixture()
        t = a["drive_t"]
        i = np.full((len(t), 3, 2), np.nan)
        i[200, 0, 0] = 10
        a.update(current=i, floor_pose=a["odom_pose"])
        path = self.root / "truth.npz"
        np.savez(path, t=t, twist=a["odom_twist"])
        obs = ident.Observations(
            a, dict(config(), truth=str(path), current_signal="current")
        )
        self.assertAlmostEqual(obs.residual(a)[0], 0)
        sim = dict(a, current=np.zeros_like(i))
        self.assertAlmostEqual(obs.residual(sim)[0], 0.01)
        self.assertFalse(ident.Observations(sim, config()).current)
        self.assertIsNone(obs.residual(dict(a, current=i * np.nan)))

    def test_coupled_profile(self):
        a = fixture()

        def backend(run, candidates, folder):
            for p in candidates:
                yield dict(a, wheel_rad_s=a["wheel_rad_s"] + p["a"] + p["b"] - 1)

        cfg = dict(
            config(),
            parameters={
                key: {"value": 0.5, "lo": 0, "hi": 1, "unit": "1"} for key in ["a", "b"]
            },
            profile_generations=1,
        )
        s = ident.Search(self.run, cfg, self.root, backend, np.inf)
        params, _ = s.diagnose([(0, np.full(2, 0.5))] * 2)
        for p in params.values():
            self.assertEqual(p["status"], "unidentifiable")
            self.assertGreater(p["evidence"]["weak"], 0.5)
            np.testing.assert_allclose(p["evidence"]["delta_chi2"], 0, atol=1e-9)
