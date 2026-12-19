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
        keys = ["red", "blue", "green", "yellow"]

        def anonymous(run, candidates, folder):
            return ident.sil(
                run,
                [dict(zip(names, (p[k] for k in keys))) for p in candidates],
                folder,
            )

        ranges = np.array([[0.41, 3.7], [0.52, 3.4], [0.37, 2.9], [0.47, 4.3]])
        cfg = dict(
            config(),
            backend="nohint",
            parameters={
                key: {"lo": lo, "hi": hi, "scale": "log", "value": 1, "unit": "1"}
                for key, (lo, hi) in zip(keys, ranges)
            },
            profile_generations=2,
        )
        result = ident.identify(self.run, cfg, self.root / "end", backend=anonymous)
        self.assertEqual(len(result["starts"]), 3)
        for param in result["parameters"].values():
            self.assertEqual(param["status"], "unidentifiable")
        # Even a perfect optimizer returning identical restarts cannot identify the scale.
        for factor in (0.85, 1.0, 1.5):
            path = self.root / str(factor)
            path.mkdir()
            s = ident.Search(self.run, cfg, path, anonymous, np.inf)
            lo, hi = ranges.T
            x = np.log(factor / lo) / np.log(hi / lo)
            params, _ = s.diagnose([(0, x)] * 3)
            for p in params.values():
                self.assertEqual(p["status"], "unidentifiable")
                self.assertEqual([p["lo"], p["hi"]], p["evidence"]["bounds"])
                self.assertEqual(p["evidence"]["open"], [True, True])
                np.testing.assert_allclose(p["evidence"]["delta_chi2"], 0, atol=1e-8)

    def test_independent_noise(self):
        from unittest.mock import patch

        a = fixture()
        a["wheel_rad_s"] += np.random.default_rng(9).normal(
            0, 0.01, a["wheel_rad_s"].shape
        )
        np.savez(self.run, **a)
        names = ["inertia_scale", "friction_scale", "viscosity_scale"]
        truth = dict(zip(names, [1.6, 1.4, 1.2]))
        simulate = ident.replay.simulate
        with patch.object(
            ident.replay,
            "simulate",
            lambda a, m, l, p, c, s: simulate(a, m, l, p, c, 11),
        ):
            observed = next(ident.sil(self.run, [truth], self.root))
        np.savez(self.run, **observed)
        cfg = config()
        cfg.update(
            parameters=dict.fromkeys(names, cfg["parameters"]["inertia_scale"]),
            population=12,
            generations=32,
        )
        out = self.root / "independent"
        result = ident.identify(self.run, cfg, out)
        saved = json.loads((out / "params.json").read_text())["parameters"]
        for name, target in truth.items():
            p = saved[name]
            self.assertEqual(p["status"], "fitted", result)
            self.assertLess(abs(p["value"] / target - 1), 0.05)
            self.assertTrue(0.5 < p["lo"] < p["value"] < p["hi"] < 4)
            self.assertTrue(p["lo"] <= target <= p["hi"])

    def test_mismatch(self):
        a = next(
            ident.sil(
                self.run, [{"inertia_scale": 1.6, "friction_scale": 1.6}], self.root
            )
        )
        np.savez(self.run, **a)
        r = ident.identify(self.run, config(), self.root / "mismatch")
        p = r["parameters"]["inertia_scale"]
        self.assertTrue(p["status"] == "unidentifiable" or p["lo"] <= 1.6 <= p["hi"], p)

    def test_negative_delta(self):
        a = fixture()

        def backend(run, candidates, folder):
            return [
                dict(a, wheel_rad_s=a["wheel_rad_s"] + p["a"] - 0.6) for p in candidates
            ]

        cfg = dict(
            config(), parameters={"a": {"value": 0.5, "lo": 0, "hi": 1, "unit": "1"}}
        )
        search = ident.Search(self.run, cfg, self.root, backend, np.inf)
        params, _ = search.diagnose([(0, np.array([0.5]))] * 2)
        p = params["a"]
        self.assertLess(p["evidence"]["delta_chi2"][1], 0)
        self.assertTrue(p["evidence"]["better_profile"])
        self.assertEqual(p["status"], "unidentifiable")

    def test_effective_samples(self):
        m = np.ones((100, 3), dtype=bool)
        self.assertAlmostEqual(ident.effective_samples(np.ones(300), m), 1.0)
        self.assertGreater(
            ident.effective_samples(np.random.default_rng(4).normal(size=300), m), 10.0
        )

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


class TestDistribution(unittest.TestCase):
    def test_grouping(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root)
            run = path / "run.npz"
            a = fixture()
            np.savez(run, **a)

            def backend(run, candidates, out):
                for i, p in enumerate(candidates):
                    delay = i % 2 + round(p["inertia_scale"]) - 1
                    yield dict(a, odom_twist=np.roll(a["odom_twist"], delay, axis=0))

            cfg = dict(
                config(), loss="phase", features=["start51_ms"], lanes_per_candidate=2
            )
            s = ident.Search(run, cfg, path, backend, np.inf)
            np.testing.assert_allclose(s.objective([[1 / 3], [2 / 3]]), [0.05, 0.25])
            cfg["parameters"] = {}

            def constant(run, candidates, out):
                return [a] * len(candidates)

            result = ident.identify(run, cfg, path / "fit", backend=constant)
            self.assertEqual(result["loss"], 0)
            summary = json.loads((path / "fit/model-0/score.json").read_text())
            self.assertEqual(summary["back_distribution"], {"start51_ms": 0})
