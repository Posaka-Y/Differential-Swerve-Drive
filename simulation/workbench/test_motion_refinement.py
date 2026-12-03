from pathlib import Path
import tempfile
import unittest

from motion_nightly import _write
from motion_refinement import adopt, evidence, status


class ModelEvidenceTest(unittest.TestCase):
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
            self.assertEqual(status(store, first)["model"]["version"], model["version"])
