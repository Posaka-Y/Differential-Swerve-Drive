import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tools.review_log import capture, resolve, unsealed, upper


class ReviewTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.run_dir = self.root / "logs/test_20261222_233056_653492"
        self.run_dir.mkdir(parents=True)

    def test_multiple_days(self):
        self.assertEqual(resolve("233056", [self.root]), self.run_dir)
        (self.root / "logs/test_20261221_233056").mkdir()
        with self.assertRaises(ValueError):
            resolve("233056", [self.root])
        self.assertEqual(resolve("20261222_233056", [self.root]), self.run_dir)

    def test_sealed(self):
        Path(str(self.run_dir)+".SEALED.txt").touch()
        with self.assertRaises(ValueError):
            unsealed(self.run_dir / "bag/test.mcap")

    def test_binding(self):
        folder = self.run_dir / "fullrate"
        folder.mkdir()
        (folder / "fullrate_capture.json").write_text(json.dumps(
            dict(binding=[145, 13], central_tag="eee8800c")))
        self.assertNotIn("eee8800c", capture(self.run_dir, [145, 12]))
        self.assertIn("eee8800c", capture(self.run_dir, [145, 13]))

    def test_upper_version(self):
        (self.root / "run_manifest.json").write_text('{"suite":"r-basic","firmware_tag":"0x00000000"}')
        with patch("tools.upper_sysid_r_diagnosis.diagnose") as fit:
            with self.assertRaises(ValueError):
                upper(self.root, self.root)
            fit.assert_not_called()
