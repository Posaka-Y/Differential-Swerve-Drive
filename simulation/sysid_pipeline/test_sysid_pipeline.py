import contextlib
import io
import json
import tempfile
import unittest
import zipfile
from pathlib import Path

from tools.bagpack.__main__ import main as bag
from tools.bagpack.test_bagpack import synthetic

from .__main__ import main
from .profile_schema import validate


class Pipeline(unittest.TestCase):
    def test_chain(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            contextlib.redirect_stdout(io.StringIO()) as stdout,
        ):
            root = Path(tmp)
            path = root / "test.mcap"
            synthetic(path)
            dataset = root / "dataset"
            out = root / "fit"
            self.assertEqual(bag(["digest", str(path), "--out", tmp]), 0)
            self.assertLessEqual((root / "digest.json").stat().st_size, 6144)
            self.assertLessEqual((root / "digest.md").stat().st_size, 4096)
            self.assertEqual(
                bag(
                    ["window", str(path), "--t0", "0", "--t1", ".1", "--max-rows", "2"]
                ),
                0,
            )
            self.assertIn("wheel_rad_s", stdout.getvalue())
            self.assertEqual(bag(["export-sysid", str(path), "--out", str(dataset)]), 0)
            with zipfile.ZipFile(dataset / "drive_sysid.npz") as z:
                self.assertIn("wheel_rad_s.npy", z.namelist())
            self.assertEqual(main(["fit", str(dataset), "--out", str(out)]), 0)
            self.assertEqual(main(["validate", str(out)]), 0)
            self.assertEqual(main(["export-profile", str(out), "--out", tmp]), 0)
            p = json.loads((root / "sim_model_profile.json").read_text())
            self.assertTrue(p["validated_on_holdout"])
            self.assertLessEqual((out / "sysid_report.md").stat().st_size, 4096)
            for name in ("ID1/motor_a", "ID2/wheel", "ID3/drive"):
                fit = p["drive"][name]
                for k, v in {"J": 0.025, "B": 0.05, "Fc": 0.2}.items():
                    self.assertAlmostEqual(fit[k], v, places=8)
                self.assertLess(fit["velocity"]["rmse"], 1e-8)
            self.assertEqual(len(p["drive_hold"]["ID1/motor_b"]), 7)
            self.assertAlmostEqual(p["odom"]["fits"]["imu_gyro_rad_s"]["bias"], 0.03)
            self.assertAlmostEqual(p["odom"]["fits"]["imu_gyro_rad_s"]["scale"], 1.2)
            self.assertAlmostEqual(p["odom"]["fits"]["j4_m_s"]["scale"], 1.1)
            self.assertEqual(p["odom"]["slip_windows"][0][0], "J4")
            self.assertEqual(
                len(
                    json.loads((root / "trajectory_replay.json").read_text())["routes"][
                        "bag"
                    ]["samples"]
                ),
                600,
            )
            p["drive"]["ID1/wheel"]["velocity"]["r2"] = -1
            self.assertFalse(validate(p))

    def test_unsigned_current_is_not_a_command(self):
        from .drive_fit import fit

        rows = [
            {"id": 1, "source_t": i * 0.01, "motor_current_a": 2, "wheel_rad_s": i}
            for i in range(100)
        ]
        self.assertEqual(fit(rows, 0.7, 1, 1, 0.1), {})
        self.assertFalse(validate({"schema": "dsd-sim-model-profile/1", "drive": {}}))
