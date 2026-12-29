import contextlib
import io
import json
import tempfile
import unittest
import zipfile
from pathlib import Path

from tools.bagpack.__main__ import main as bag
from tools.bagpack.test_bagpack import synthetic, v3_bag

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

    def test_v3_chain(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "v3.mcap"
            v3_bag(path)
            check_v3(self, path, 8)


def check_v3(case, path, places):
    root = path.parent
    dataset = root / "dataset"
    out = root / "fit"
    with contextlib.redirect_stdout(io.StringIO()):
        case.assertEqual(bag(["digest", str(path), "--out", str(root)]), 0)
        case.assertLessEqual((root / "digest.json").stat().st_size, 6144)
        case.assertLessEqual((root / "digest.md").stat().st_size, 4096)
        case.assertEqual(bag(["export-sysid", str(path), "--out", str(dataset)]), 0)
        case.assertEqual(main(["fit", str(dataset), "--out", str(out)]), 0)
        case.assertEqual(main(["validate", str(out)]), 0)
    p = json.loads((out / "candidate_sim_profile.json").read_text())
    case.assertIs(p["validated_on_holdout"], True)
    # Pure rolling with viscous friction. Motor speed is wheel speed / (32/11).
    for unit in range(1, 4):
        for axis in ("wheel", "drive", "motor_a", "motor_b"):
            fit = p["drive"][f"ID{unit}/{axis}"]
            ratio = 1 if axis == "wheel" else 32 / 11
            case.assertAlmostEqual(fit["J"], 0.025 * ratio, places=places)
            case.assertAlmostEqual(fit["B"], 0.05 * ratio, places=places)
            case.assertAlmostEqual(fit["Fc"], 0, places=places)
    fits = p["odom"]["fits"]
    for key, scale in zip(
        ("j4_m_s", "j5_m_s", "j6_m_s", "imu_gyro_rad_s"), (1.1, 1, 1, 1.2)
    ):
        case.assertAlmostEqual(fits[key]["scale"], scale, places=places)
    case.assertAlmostEqual(fits["imu_gyro_rad_s"]["bias"], 0.03, places=places)
