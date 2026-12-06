from pathlib import Path
import tempfile
import unittest

from motion_nightly import _write
from motion_model import resolve
from motion_refinement import adopt, evidence, status
from motion_review import site_id


class ModelEvidenceTest(unittest.TestCase):
    def test_adopted_profile_is_condition_scoped_and_can_be_replaced(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = Path(tmp)
            area = store / "motion-series"
            first, second, third = (area / name for name in ("one", "two", "three"))
            for directory in (first, second, third):
                directory.mkdir(parents=True)
            installation = dict(host="fixture", repo="/robot", drive_tag="81c2288f", test_stage="ground")
            scope = dict(installation, site_id=site_id(installation), control="build")
            conditions = [dict(mode="distance", motion="translate", direction="forward", rpm=rpm, distance_m=3)
                          for rpm in (120, 200, 160)]

            def record(directory, condition, choice, friction, offset, parent=None):
                _write(directory / "nightly.json", dict(
                    phase="done", choice=choice, body="bench", real={"final_y_mm": 12.},
                    model_scope=scope, condition=condition,
                    baseline=dict(outcome="completed", errors={"final_y_mm": 10.},
                                  physics={"usd_sha256": "x"}, model_version=parent),
                    candidate=dict(outcome="completed", errors={"final_y_mm": 5.},
                                   physics={"usd_sha256": "x"}, floor_friction=friction, steer_offset_deg=offset)))

            for directory, condition in zip((first, second), conditions):
                record(directory, condition, "contact_045", .45, None)
            old = adopt(store, first)
            self.assertEqual(resolve(store, conditions[0], "bench", installation), old)
            self.assertEqual(resolve(store, conditions[1], "bench", scope), old)
            self.assertIsNone(resolve(store, conditions[2], "bench", scope))
            self.assertIsNone(resolve(store, conditions[0], "bench", dict(scope, site_id="floor-b")))
            self.assertIsNone(resolve(store, conditions[0], "loaded", scope))
            with self.assertRaisesRegex(ValueError, "基準版"):
                adopt(store, first)

            record(first, conditions[0], "steer_offset_p048", .45, .48, old["version"])
            record(second, conditions[1], "steer_offset_p048", .60, .48, old["version"])
            record(third, conditions[2], "steer_offset_p048", .45, .48)
            new = adopt(store, first)
            self.assertEqual((new["friction"], new["steer_offset_deg"]), (.45, .48))
            self.assertEqual(resolve(store, conditions[0], "bench", scope), new)
            self.assertEqual(resolve(store, conditions[1], "bench", scope), old)
            self.assertEqual(resolve(store, conditions[2], "bench", scope), new)
            self.assertTrue((store / "model-refinement" / old["version"] / "model.json").is_file())

    def test_requires_other_condition_on_same_site_and_model(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = Path(tmp)
            first, other = (store / "motion-series" / name for name in ("one", "two"))
            for directory in (first, other):
                directory.mkdir(parents=True)
            scope = {"site_id": "same-site", "drive_tag": "same-tag", "control": "same-code"}
            entry = dict(phase="done", choice="contact_045", body="bench", real={"final_y_mm": 10},
                         model_scope=scope, condition={"rpm": 100})
            for label, value in (("baseline", 10), ("candidate", 6)):
                entry[label] = dict(outcome="completed", errors={"final_y_mm": value}, physics={"usd_sha256": "x"})
            _write(first / "nightly.json", entry)
            _write(other / "nightly.json", entry)
            self.assertIsNone(evidence(first.parent, first))
            _write(other / "nightly.json", {**entry, "condition": {"rpm": 120}, "model_scope": dict(scope, site_id="different")})
            self.assertIsNone(evidence(first.parent, first))
            _write(other / "nightly.json", {**entry, "condition": {"rpm": 120}})
            model = adopt(store, first)
            self.assertEqual(model["friction"], .45)
            self.assertIsNone(model["steer_offset_deg"])
            self.assertEqual(status(store, first)["model"]["version"], model["version"])

    def test_steer_offset_adoption_and_cancellation_guard(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = Path(tmp)
            first, second = (store / "motion-series" / name for name in ("s1", "s2"))
            for directory in (first, second):
                directory.mkdir(parents=True)
            scope = {"site_id": "same-site", "drive_tag": "same-tag", "control": "same-code"}
            base_entry = dict(phase="done", choice="steer_offset_p096", body="bench",
                              real={"final_y_mm": 0.8, "out_y_mm": 5.7}, model_scope=scope, condition={"rpm": 20})
            # Reject when final_y improves only by cancellation while out_y worsens
            cancelling = {
                **base_entry,
                "baseline": dict(outcome="completed", errors={"final_y_mm": 5.0, "out_y_mm": 2.0}, physics={"usd_sha256": "x"}),
                "candidate": dict(outcome="completed", errors={"final_y_mm": 1.0, "out_y_mm": 3.5}, physics={"usd_sha256": "x"}),
            }
            good_other = {
                **base_entry,
                "condition": {"rpm": 40},
                "baseline": dict(outcome="completed", errors={"final_y_mm": 5.0, "out_y_mm": 5.3}, physics={"usd_sha256": "x"}),
                "candidate": dict(outcome="completed", errors={"final_y_mm": 0.5, "out_y_mm": 0.2}, physics={"usd_sha256": "x"}),
            }
            for choice in ("steer_offset_p096", "contact_045"):
                with self.subTest(choice=choice):
                    _write(first / "nightly.json", {**cancelling, "choice": choice})
                    _write(second / "nightly.json", {**good_other, "choice": choice})
                    with self.assertRaisesRegex(ValueError, "同じ物理候補で、異なる2条件の誤差が減ったことを確認してください。"):
                        adopt(store, first)
                    worsening = dict(good_other["candidate"], errors={"final_y_mm": 5.1, "out_y_mm": .2})
                    _write(first / "nightly.json", {**good_other, "choice": choice, "condition": base_entry["condition"],
                                                   "candidate": worsening})
                    self.assertIsNone(evidence(first.parent, first))
            _write(second / "nightly.json", good_other)

            # Accept when both out_y improves and final_y does not worsen
            good_first = {
                **base_entry,
                "baseline": dict(outcome="completed", errors={"final_y_mm": 0.6, "out_y_mm": 5.3}, physics={"usd_sha256": "x"}),
                "candidate": dict(outcome="completed", errors={"final_y_mm": 0.6, "out_y_mm": 0.1}, physics={"usd_sha256": "x"}),
            }
            _write(first / "nightly.json", good_first)
            model = adopt(store, first)
            self.assertIsNone(model["friction"])
            self.assertEqual(model["steer_offset_deg"], 0.96)
            self.assertEqual(status(store, first)["model"], model)

            # Backward compatibility: one legacy entry without out_y_mm still passes if final_y improves
            legacy_second = {
                **base_entry,
                "condition": {"rpm": 60},
                "real": {"final_y_mm": 10.0},
                "baseline": dict(outcome="completed", errors={"final_y_mm": 8.0}, physics={"usd_sha256": "x"}),
                "candidate": dict(outcome="completed", errors={"final_y_mm": 3.0}, physics={"usd_sha256": "x"}),
            }
            _write(second / "nightly.json", legacy_second)
            self.assertIsNotNone(evidence(first.parent, first))

            legacy_second["baseline"]["errors"]["out_y_mm"] = .1
            _write(second / "nightly.json", legacy_second)
            self.assertIsNotNone(evidence(first.parent, first))
