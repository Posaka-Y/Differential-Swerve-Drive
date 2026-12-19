"""Offline host event classification, using synthetic report dictionaries."""

import unittest

from tools.trial_diagnostics.codes import CODES, classify


class Codes(unittest.TestCase):
    def test_rest(self):
        cause = "静止を確認できません"
        first = {"cause": cause, "phase": "start", "t": 77.5, "epoch": 9}
        report = {"first_stop": first, "error": cause, "completed": False, "off": True}
        sample = {
            "t": 77.5,
            "epoch": 9,
            "drive": [0] * 4 + [0, -19.598, 3],
            "odometry": [0] * 4 + [0.006, 0.008, -0.02],
        }
        r = classify(report, sample)
        self.assertEqual(r["primary"]["code"], "E321")
        evidence = r["primary"]["evidence"]
        self.assertEqual(evidence["violating_units"], [2, 3])
        self.assertEqual(evidence["phase"], "start")
        self.assertAlmostEqual(evidence["speed_m_s"], 0.01)
        self.assertFalse(r["secondary"])
        for override in ({"epoch": 10}, {"t": 78}):
            e = classify(report, {**sample, **override})["primary"]["evidence"]
            self.assertTrue(e["sample_mismatch"])
            self.assertNotIn("wheel_rpm", e)
        self.assertNotIn("violating_units", classify(report)["primary"]["evidence"])

    def test_secondary(self):
        result = {
            "completed": False,
            "off": False,
            "error": "未確認: 動力を物理遮断してください",
            "first_stop": {
                "cause": "drive errors (1, 0, 0), IMU quality invalid, recorder heartbeat lost"
            },
        }
        out = classify(
            result,
            bag={"missing": ["/odom"]},
            fullrate={
                "decoder_errors": 1,
                "units": [
                    {"continuous": True},
                    {"continuous": False},
                    {"continuous": True, "not_enqueued": 3},
                ],
            },
        )
        self.assertEqual(out["primary"]["code"], "E301")
        self.assertEqual(
            [r["code"] for r in out["secondary"]],
            ["E201", "E701", "E501", "E703", "E704", "E705"],
        )

    def test_complete(self):
        result = {
            "completed": True,
            "off": True,
            "first_stop": {"cause": "cycle complete"},
        }
        r = classify(
            result,
            bag={"missing": [], "optional_missing": ["/state/current_burst"]},
            fullrate={
                "decoder_errors": 0,
                "units": [{"continuous": True, "no_fresh": [100, 0]}] * 3,
            },
        )
        self.assertEqual(r["primary"]["code"], "OK")
        self.assertEqual(r["secondary"], [])
        self.assertEqual(
            classify({"completed": True, "off": True})["primary"]["code"], "OK"
        )
        self.assertEqual(
            classify(result, bag={"missing": ["/trial/sample"]})["primary"]["code"],
            "E703",
        )
        self.assertEqual(classify(dict(result, off=False))["primary"]["code"], "E501")

    def test_reasons(self):
        for cause, code in [
            ("R1 released", "STOP"),
            ("central stopped (state=4, reason=2)", "E607"),
            ("IMU feedback stale", "E103"),
            ("予定経路との偏差が150 mm超", "E402"),
            ("試験中に起動番号が変化しました", "E601"),
            ("recording stale ['/odom', '/trial/sample']", "E702"),
            ("new message", "UNKNOWN"),
        ]:
            with self.subTest(cause=cause):
                r = classify({"completed": False, "off": True, "error": cause})
                self.assertEqual(r["primary"]["code"], code)
                self.assertEqual(r["primary"]["title"], CODES[code])
                self.assertEqual(r["primary"]["evidence"]["cause"], cause)
                self.assertEqual(r["secondary"], [])

    def test_incomplete(self):
        self.assertEqual(classify(None)["primary"]["code"], "UNKNOWN")
        r = classify(
            {"completed": False, "off": False},
            sample={"first_stop": {"cause": "input lost"}},
        )
        self.assertEqual(r["primary"]["code"], "E106")
        self.assertEqual([i["code"] for i in r["secondary"]], ["E501"])
