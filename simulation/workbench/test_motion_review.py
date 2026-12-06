import gzip
import json
from pathlib import Path
import tempfile
import unittest

from motion_review import inspect_run, review, sample_endpoint_noise


REQUEST = dict(mode="timed", motion="translate", direction="forward", rpm=20.0,
               seconds=2.0, body="台車", drive_tag="73b11c18", site_id="bench-A",
               test_stage="A", drive_origin="jig-12", drive_polarity={"1": -1, "2": 1, "3": 1})
RESULT = dict(outcome="completed", wheel_cap_rpm=20, provenance={"sha256": {"runner.py": "a"}})


def odom(stamp, *, frame="0x304", generation=1, sequence=None, **values):
    return dict(odom_rec=dict(id=frame, received_monotonic_s=stamp, sequence=sequence,
                              boot=8, frame_epoch=generation, config_revision=4, value=values))


def write_jsonl(path, records):
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "wt") as stream:
        for row in records:
            stream.write(json.dumps(row) + "\n")


class MotionReviewTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)
        (self.directory / "plan.json").write_text('{"steps":[{"kind":"drive"}]}')

    def inspect(self, **kwargs):
        generation = kwargs.pop("generation", 1)
        end_time = kwargs.pop("end_time", 4.97)
        x = kwargs.pop("x", 60)
        y = kwargs.pop("y", 250)
        rows = [
            {"event": "float_profile_start", "t": 1},
            odom(1.02, x_mm=80, y_mm=100, yaw_deg=90, validity=7),
            odom(2, frame="0x344", sequence=1, counts=[4, 5, 6]),
            odom(2, frame="0x344", sequence=1, counts=[4, 5, 6]),
            odom(2.1, frame="0x344", counts=[4, 5, "invalid"]),
            odom(2.2, frame="0x314", validity=0, gyro_degps=[1, 2, 3], accel_mps2=[1, 2, 3]),
            odom(2.3, frame="0x314", validity=0x3f, gyro_degps=[1, 2, 3], accel_mps2=[1, 2, 3]),
            odom(end_time, x_mm=x, y_mm=y, yaw_deg=92, validity=7, generation=generation),
            odom(4.99, x_mm=999, y_mm=999, yaw_deg=0, validity=0, generation=generation),
            {"event": "float_profile_done", "t": 5},
        ]
        write_jsonl(self.directory / "manual.jsonl.gz", rows)
        write_jsonl(self.directory / "lidar.jsonl.gz", [
            {"event": "lidar_start", "t": 0.9}, {"t": 1.1, "ranges_mm": "AAA="},
            {"t": 1.2, "ranges_mm": "AQB2AA=="}, {"t": 1.3, "walls": {"wall0": {"d_m": 0.5}}},
            {"t": 1.4, "walls": {"wall0": {}}},
        ])
        return inspect_run(self.directory, RESULT, {**REQUEST, **kwargs})

    def test_timed_sample_and_sensor_counts(self):
        report = self.inspect()
        self.assertAlmostEqual(report["metrics"]["final_x_mm"], 150.0)
        self.assertAlmostEqual(report["metrics"]["final_y_mm"], 20.0)
        self.assertEqual(report["metrics"]["final_yaw_deg"], 2)
        self.assertEqual(report["sensors"], dict(lidar_scans=2, odom_counts=1, imu=1))
        self.assertEqual(report["identity"]["odom_config_revision"], 4)
        self.assertEqual(report["odom_generation"], (8, 1, 4))

    def test_rejects_stale_or_changed_generation(self):
        self.assertFalse(self.inspect(generation=2)["metrics"])
        self.assertFalse(self.inspect(end_time=4.5)["metrics"])

    def test_distance_uses_settled_return_metrics(self):
        metrics = dict(final_x_mm=1, final_y_mm=-2, final_yaw_deg=3)
        request = dict(REQUEST, mode="distance", distance_m=0.35, seconds=None)
        result = dict(RESULT, metrics=metrics, executed_distance_m=0.33)
        report = inspect_run(self.directory, result, request)
        self.assertEqual(report["metrics"], metrics)
        self.assertEqual(report["identity"]["executed_distance_m"], 0.33)

    def test_group_completed_repeats_and_residuals(self):
        inspections = [self.inspect(x=60, y=250), self.inspect(x=50, y=270)]
        other = self.inspect(drive_origin="changed")
        predicted = dict(source="isaac", metrics=dict(final_x_mm=100, final_y_mm=15, final_yaw_deg=1))
        jobs = [
            dict(id="a", result=RESULT, inspection=inspections[0], request=dict(REQUEST, prediction=predicted)),
            dict(id="b", result=RESULT, inspection=inspections[1], request=REQUEST),
            dict(id="c", result=dict(outcome="stopped"), inspection=inspections[1], request=REQUEST),
            dict(id="d", result=RESULT, inspection=other, request=REQUEST),
        ]
        group, changed = review(jobs)["groups"]
        self.assertEqual(group["counts"], dict(completed=2, stopped=1, failed=0, unknown=0))
        self.assertEqual(changed["counts"]["completed"], 1)
        stats = group["metrics"]["final_x_mm"]
        self.assertEqual(stats["n"], 2)
        self.assertAlmostEqual(stats["mean"], 160)
        self.assertAlmostEqual(stats["sample_sd"], 2**0.5 * 10)
        self.assertAlmostEqual(group["residuals"]["isaac"]["final_x_mm"]["mean"], 50)
        noise = sample_endpoint_noise(jobs, group["id"], 5, 8)
        self.assertEqual(noise, sample_endpoint_noise(jobs[::-1], group["id"], 5, 8))
        self.assertEqual(noise["source_n"], 2)
        self.assertTrue(all(abs(v["final_x_mm"] - 2 * v["final_y_mm"]) < 1e-10 for v in noise["samples"]))
        with self.assertRaises(ValueError):
            sample_endpoint_noise(jobs, changed["id"], 5, 8)

    def test_joint_observations_without_odometry_endpoint(self):
        report = self.inspect(end_time=4.4)
        self.assertFalse(report["metrics"])
        jobs = []
        for job_id, load, gap, drift, outcome in (
            ("a", (0.2, 0.3, 0.5), (2, 4, 6), 12, "completed"),
            ("b", (0.4, 0.1, 0.5), (4, 8, 12), 24, "completed"),
            ("c", (0.1, 0.7, 0.2), (8, 16, 24), 36, "stopped"),
        ):
            values = {f"u{unit}_drive_share": value for unit, value in enumerate(load, 1)}
            values.update({f"u{unit}_state_gap_std_ms": value for unit, value in enumerate(gap, 1)})
            values["lateral_drift_mm"] = drift
            jobs.append(dict(id=job_id, result={"outcome": outcome}, inspection=report,
                             trace={"randomization_observations": values}))
        group, = review(jobs)["groups"]
        self.assertEqual(group["noise_sample_n"], 0)
        self.assertEqual(group["observation_sample_n"], dict(drive_share=2, state_gap_std_ms=2,
                                                             lateral_drift_mm=2, joint=2))
        self.assertAlmostEqual(group["observations"]["u1_drive_share"]["mean"], 0.3)
        result = sample_endpoint_noise(jobs, group["id"], seed=2, count=5)
        self.assertEqual(result, sample_endpoint_noise(jobs[::-1], group["id"], seed=2, count=5))
        self.assertEqual(result["samples"], [])
        joint = result["observation_samples"]["joint"]
        self.assertEqual(joint["source_n"], 2)
        for sample in joint["samples"]:
            self.assertAlmostEqual(sum(sample[f"u{unit}_drive_share"] for unit in (1, 2, 3)), 0)
            self.assertAlmostEqual(sample["u2_state_gap_std_ms"], 2 * sample["u1_state_gap_std_ms"])
            self.assertAlmostEqual(sample["lateral_drift_mm"], 6 * sample["u1_state_gap_std_ms"])

    def test_unknown_identity_does_not_pool(self):
        reports = [self.inspect(site_id=None), self.inspect(site_id=None)]
        jobs = [dict(id=str(i), result=RESULT, inspection=report) for i, report in enumerate(reports)]
        self.assertEqual(len(review(jobs)["groups"]), 2)

    def test_invalid_identification_excludes_measurement(self):
        (self.directory / "run_config.json").write_text('{"valid_for_identification":false,"reason":"wheel reversed"}')
        report = self.inspect()
        self.assertIn("wheel reversed", report["issues"])
        jobs = [dict(id="a", result=RESULT, inspection=report)]
        group, = review(jobs)["groups"]
        self.assertEqual(group["counts"]["completed"], 1)
        self.assertEqual(group["metrics"]["final_x_mm"]["n"], 0)


if __name__ == "__main__":
    unittest.main()
