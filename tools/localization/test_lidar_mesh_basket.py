"""CPU-only tests. The extra ROS consumer test runs when Jazzy is available."""
import json
import math
from pathlib import Path
import tempfile
import unittest

import numpy as np

from tools.localization import lidar_mesh_basket_sim as sim
from tools.localization import lidar_objects as objects


class StaticTest(unittest.TestCase):
    @staticmethod
    def arcs():
        rays = -.5 + .002 * np.arange(501)
        raw = np.full_like(rays, np.inf)
        for bearing, radius in ((-.2, .032), (.2, .121)):
            disc = radius**2 - np.sin(rays-bearing)**2
            keep = disc >= 0.
            raw[keep] = np.cos(rays[keep]-bearing) - np.sqrt(disc[keep])
        return rays, raw

    def test_ros_support_and_radius_aliases(self):
        rays, raw = self.arcs()
        found = objects.detect(rays, [raw], np.full_like(raw, np.nan))
        self.assertEqual([d["kind"] for d in found], ["ball", "basket"])
        for d, radius in zip(found, (.032, .121)):
            self.assertGreater(d.get("n", 0), 8)
            self.assertEqual(d["beams"], d["n"])
            self.assertEqual(d["n"], d["support_count"])
            self.assertEqual(d["r"], d["R"])
            self.assertAlmostEqual(d["r"], radius, places=5)
            self.assertAlmostEqual(d["cx"], math.cos(.2), places=5)

    def test_static_and_deskew_ros_consumer(self):
        try:
            from sensor_msgs.msg import LaserScan
            from dsd_ros2.lidar_detector_node import detect_scan_in_base
        except ModuleNotFoundError as exc:
            if exc.name in ("sensor_msgs", "dsd_ros2", "rclpy"):
                self.skipTest("ROS 2 environment unavailable")
            raise
        scan = LaserScan(angle_min=-.5, angle_increment=.002, time_increment=.00001,
                         range_min=.05, range_max=5.)
        scan.ranges = self.arcs()[1].tolist()
        for velocity in (0., .01):
            batch = detect_scan_in_base(scan, twist=(velocity, 0., 0.))
            self.assertEqual(len(batch.objects), 2)
            ball, basket = sorted(batch.objects, key=lambda o: o.radius_m)
            self.assertAlmostEqual(basket.radius_m, .121, delta=.0001)
            for item in (ball, basket):
                self.assertGreater(item.support_count, 8)
                self.assertGreater(item.confidence, 0.)

    def test_empty_invalid_wall_and_range_gate(self):
        a = np.linspace(-.125, .125, 60)
        wall = 1 / np.cos(a)
        for scan in [wall, wall * .2, np.full_like(a, np.nan)]:
            found = objects.detect(a, [scan], np.full_like(scan, np.nan))
            self.assertFalse([d for d in found if d["kind"] in sim.KINDS])
        self.assertFalse(objects.detect(a, [wall], wall))
        for bad in (-1., math.inf, math.nan):
            with self.assertRaises(ValueError):
                objects.detect(a, [wall], wall, range_bias=bad)

    def test_missing_cache_never_populates_capture_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(FileNotFoundError):
                sim.real_replay(Path(tmp))
            self.assertFalse(list(Path(tmp).iterdir()))


class RaycastTest(unittest.TestCase):
    def test_wire_intersections_front_rear_and_holes(self):
        # An odd count places a rear wire on-axis and a gap on the near side.
        radius = .123
        optics = sim.Optics(wire_pitch=math.tau * radius / 61)
        dx, zero = np.array([1.]), np.zeros(1)
        for phase, expected in ((0., 1. + radius - optics.wire_diameter),
                                (math.pi, 1. - radius), (math.pi/122, math.inf)):
            depth = sim._wire_returns(dx, zero, dx, zero, radius, phase, optics)
            self.assertAlmostEqual(depth[0], expected)

    def test_ball_plane_and_bias(self):
        for h in (.015, .0398):
            model = sim.Optics(height=h, range_noise_m=0., spot_sigma_m=0., spot_sigma_rad=0.)
            raw, bg, _ = sim.raycast({"ball": (1.275, 0.)}, .13, 0., 0., 0.,
                                     np.random.default_rng(9), model)
            self.assertAlmostEqual(raw[540], (1. - math.sqrt(h * (.065-h))) * 1.02, delta=.00051)
            before = raw.copy()
            obj, = objects.detect_moving(raw, sim.START, sim.STEP, sim.DT, 0., 0., 0.,
                                         background=bg, scan_height_m=h, range_bias=.02)
            self.assertAlmostEqual(obj["cx"], 1.275, delta=.001)
            np.testing.assert_array_equal(before, raw)
        with self.assertRaises(ValueError):
            sim.raycast({}, .13, 0., 0., 0., np.random.default_rng(5), sim.Optics(height=.08))

    def test_mixed_pixels_and_motion_without_background(self):
        scene = {"basket": (1.3, .5), "ball": (1.1, -.35)}
        raw, _, hits = sim.raycast(scene, .13, .3, 1.5, 1.2, np.random.default_rng(123))
        for key in ("front", "rear", "mixed", "edge"):
            self.assertGreater(hits[key], 0)
        corrected = sim.estimate(raw, None, 1.5, 1.2, "corrected")
        skewed = sim.estimate(raw, None, 1.5, 1.2, "raw_corrected")
        self.assertCountEqual([d["kind"] for d in corrected], sim.KINDS)
        for obj in corrected:
            kind = obj["kind"]
            peer = next(d for d in skewed if d["kind"] == kind)
            self.assertLess(math.dist((obj["cx"], obj["cy"]), scene[kind]), .010)
            self.assertGreater(math.dist((peer["cx"], peer["cy"]), scene[kind]), .012)

    def test_paired_benchmark_and_prior(self):
        self.assertEqual(sim.benchmark(19, 2), sim.benchmark(19, 2))
        report = sim.benchmark(26, 24)
        json.dumps(report, allow_nan=False)
        self.assertGreater(report["counts"]["holes"], 0)
        for row in report["rows"]:
            if row["mode"] != "corrected":
                continue
            self.assertGreaterEqual(row["basket"]["matches"], 22)
            self.assertLess(row["basket"]["rms_mm"], 12.)
            self.assertLess(row["ball"]["rms_mm"], 2.5)
            self.assertGreaterEqual(row["ball"]["matches"], 23)
        paired = sim.sensitivity(29, 32)
        for result in paired.values():
            self.assertGreaterEqual(result["pairs"], 29)
        self.assertLess(paired["radius_121_vs_147_5"]["p95_mm"], 2.)
        self.assertLess(paired["mix_05_vs_20"]["median_mm"], 8.)


if __name__ == "__main__":
    unittest.main()
