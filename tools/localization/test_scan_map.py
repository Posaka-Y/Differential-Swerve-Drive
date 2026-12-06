"""Offline scan-map tests: a straight corridor (linear mode) and a closed room (free mode)."""

import base64
import contextlib
import csv
import gzip
import io
import json
from pathlib import Path
import tempfile
import unittest

import numpy as np
from scipy.spatial import cKDTree

from tools.localization.core import rotate
from tools.localization.scan_map import (
    Keyframe,
    Odometry,
    ScanModel,
    add_keyframe,
    compose,
    confirm_mount,
    icp,
    load_map,
    main,
    make_tile,
    match_scan,
    neighbor_keys,
    read_metadata,
    read_odometry,
    read_odometry_free,
    rebase_free,
    relative,
    sampled_frames,
    save_map,
    voxel,
)


SCRATCH = Path(__file__).resolve().parents[2] / "tmp" / "scan-map-2d"


class ScanMapTest(unittest.TestCase):
    def setUp(self):
        self.bearing = np.linspace(-3 * np.pi / 4, 3 * np.pi / 4, 1081)
        self.mount = [0.275, 0.0]
        self.stamps = np.linspace(-0.1, 0.1, 21)
        self.initial = np.zeros(3)

    def directory(self):
        SCRATCH.mkdir(parents=True, exist_ok=True)
        directory = tempfile.TemporaryDirectory(dir=SCRATCH)
        self.addCleanup(directory.cleanup)
        return Path(directory.name)

    def corridor_scan(self, x=0.0, y=0.0):
        """Raycast against the front wall and two longitudinal side walls."""
        cosine = np.cos(self.bearing)
        sine = np.sin(self.bearing)
        front = np.divide(2.5 - x - self.mount[0], cosine,
                          out=np.full_like(cosine, np.inf), where=cosine > 0)
        side = np.divide(1.2 - np.sign(sine) * y, np.abs(sine),
                         out=np.full_like(sine, np.inf), where=sine != 0)
        return np.minimum(front, side)

    def odometry(self, speed=0.0):
        return Odometry(self.stamps, np.column_stack((speed * self.stamps, np.zeros((21, 2)))))

    def model(self, deskew="off", **kwargs):
        return ScanModel(self.bearing, np.asarray(self.mount), deskew, **kwargs)

    def cloud(self, ranges, model, odom, stamp=0):
        return model.cloud(ranges, model.coordinates(stamp, ranges, odom))

    def test_forward_deskew_reduces_fast_translation_error(self):
        # Same timing model in the synthetic acquisition and correction tests
        # self-consistency. The physical beam order is evaluated on real logs.
        speed = 2.0
        offsets = (np.arange(len(self.bearing)) / (len(self.bearing) - 1) - 0.5) * 0.01875
        moving = self.corridor_scan(x=speed * offsets)
        fixed_cloud = self.cloud(self.corridor_scan(), self.model(), self.odometry())
        tile = make_tile([Keyframe(self.initial, *fixed_cloud)])
        errors = {}
        for mode in ("off", "forward", "reverse"):
            points, _ = self.cloud(moving, self.model(mode, time_offset_s=-0.012), self.odometry(speed), 0.012)
            pose, _, reason = icp(tile, points, self.initial)
            self.assertEqual(reason, "ok")
            errors[mode] = np.linalg.norm(pose[:2])
        self.assertGreater(errors["off"], 0.001)
        self.assertLess(errors["forward"], 0.15 * errors["off"])
        self.assertGreater(errors["reverse"], errors["off"])

    def test_stationary_deskew_modes_are_identical(self):
        ranges = self.corridor_scan()
        fixed = self.cloud(ranges, self.model(), self.odometry())
        for mode in ("forward", "reverse"):
            with self.subTest(mode=mode):
                actual = self.cloud(ranges, self.model(mode), self.odometry())
                for expected, observed in zip(fixed, actual):
                    np.testing.assert_array_equal(expected, observed)

    def test_mount_checks_four_fields_and_header(self):
        mount = dict(id="mount-a", translation_xy_m=self.mount, leveled_yaw_deg=0,
                     ranges_frame="level_laser", translation_source="survey")
        header = dict(event="lidar_start", ranges_frame="level_laser", mount_yaw_deg=0)
        self.assertEqual(confirm_mount({"run": mount}, "run", header, mount), mount)
        self.assertEqual(confirm_mount({"run": mount}, "run", header,
                                       dict(mount, translation_source="CAD")), mount)
        for field, value in (
            ("id", "mount-b"), ("translation_xy_m", [0.276, 0.0]),
            ("leveled_yaw_deg", 1), ("ranges_frame", "raw"),
            ("translation_xy_m", [float("inf"), 0]), ("id", " "),
        ):
            with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                confirm_mount({"run": dict(mount, **{field: value})}, "run", header, mount)
        for field, value in (("ranges_frame", "raw"), ("mount_yaw_deg", 1), ("event", "scan")):
            with self.subTest(field=field), self.assertRaises(ValueError):
                confirm_mount({"run": mount}, "run", dict(header, **{field: value}), mount)

    def test_pose_log_missing_monotonic_time_is_rejected(self):
        path = self.directory() / "roundtrip.jsonl"
        path.write_text(json.dumps({"event": "auto_origin", "t": 1}) + "\n" +
                        json.dumps({"t": 1, "odom_rec": {"id": "0x304", "host_s": 1}}) + "\n")
        with self.assertRaisesRegex(ValueError, "received_monotonic_s"):
            read_odometry(path)

    def test_gzip_pose_log_selects_generation_unwraps_and_preserves_gaps(self):
        path = self.directory() / "roundtrip.jsonl.gz"

        def record(stamp, generation, sequence, x, yaw, validity=7):
            return dict(odom_rec=dict(id="0x304", received_monotonic_s=stamp, boot=1,
                                      frame_epoch=generation, config_revision=2, sequence=sequence,
                                      value=dict(x_mm=x, y_mm=0, yaw_deg=yaw, validity=validity)))

        rows = [
            dict(event="auto_origin", t=1.0),
            record(0.978, 3, 1, 0, 179),
            record(1.018, 3, 2, -40, -179),
            record(1.025, 3, 2, 500, 0),
            record(1.001, 4, 1, 500, 0, validity=3),
            record(1.040, 4, 2, 999, 0),
            record(1.150, 3, 3, -100, -178),
        ]
        with gzip.open(path, "wt") as stream:
            stream.writelines(json.dumps(row) + "\n" for row in rows)
        events, odom = read_odometry(path)
        np.testing.assert_allclose(odom.stamps, [0.978, 1.018, 1.150])
        np.testing.assert_allclose(odom.at(events["auto_origin"]), np.zeros(3), atol=1e-12)
        self.assertAlmostEqual(odom.at(1.010)[0], 0.010, places=6)
        self.assertAlmostEqual(odom.at(1.010)[2], np.deg2rad(0.5))
        self.assertIsNone(odom.at(0.977))
        self.assertIsNone(odom.at(1.080))
        self.assertIsNone(odom.at(1.151))

    def test_rejects_outside_map_and_missing_beam_pose(self):
        ranges = self.corridor_scan()

        def unused_tile(index):
            self.fail(f"should reject before constructing tile {index}")

        odom = Odometry(self.stamps, np.tile([2.08, 0, 0], (21, 1)))
        centers = np.array([0.0, 2.0])
        outside = match_scan(0, ranges, self.model(), odom, self.initial, centers, unused_tile)
        self.assertEqual((outside["status"], outside["reject_reason"]), ("out_of_map", "out_of_map"))
        gap = match_scan(0.098, ranges, self.model("forward"), odom, self.initial, centers, unused_tile)
        self.assertEqual((gap["status"], gap["reject_reason"]), ("odom_gap", "odom_gap"))

    def test_sampling_uses_fixed_intervals_on_an_irregular_stream(self):
        frames = [(stamp, None) for stamp in (0.01, 0.12, 0.20, 0.26, 0.40, 0.55)]
        self.assertEqual(list(sampled_frames(frames, 0, 0.5, 0)), frames[:-1])
        self.assertEqual(list(sampled_frames(frames, 0, 0.5, 0.125)), frames[0:1] + frames[2:5])

    def test_save_load_keeps_local_point_slices(self):
        prefix = self.directory() / "map"
        clouds = [voxel(*self.cloud(self.corridor_scan(x=x), self.model(), self.odometry()))
                  for x in (0.0, 0.3)]
        keys = [Keyframe(np.array([x, 0, 0]), *cloud) for x, cloud in zip((0.0, 0.3), clouds)]
        metadata = dict(schema_version=1, num_keyframes=2, x_min_m=0.0, x_max_m=0.3,
                        mount=dict(id="a", translation_xy_m=self.mount, leveled_yaw_deg=0,
                                   ranges_frame="level_laser", translation_source="test"))
        save_map(prefix, keys, metadata)
        loaded_metadata = read_metadata(prefix)
        self.assertEqual(loaded_metadata, metadata)
        for expected, actual in zip(keys, load_map(prefix, loaded_metadata)):
            np.testing.assert_array_equal(expected.pose, actual.pose)
            np.testing.assert_array_equal(expected.points, actual.points)
            np.testing.assert_array_equal(expected.normals, actual.normals)

    def test_keyframe_icp_reduces_drift_and_falls_back(self):
        fixed_cloud = self.cloud(self.corridor_scan(), self.model(), self.odometry())
        keys = [Keyframe(self.initial, *voxel(*fixed_cloud))]
        truth = np.array([0.25, -0.025, 0.0])
        moving = self.cloud(self.corridor_scan(x=truth[0], y=truth[1]), self.model(), self.odometry())
        biased = truth + [0.028, 0.017, 0.01]
        stats = dict(accepted=0, fallback=0)
        add_keyframe(keys, moving, biased, True, stats)
        self.assertEqual(stats, dict(accepted=1, fallback=0))
        self.assertLess(np.linalg.norm(keys[-1].pose - truth), 0.2 * np.linalg.norm(biased - truth))
        far = np.array([0.25, 1.0, 0.0])
        add_keyframe(keys, moving, far, True, stats)
        self.assertEqual(stats, dict(accepted=1, fallback=1))
        np.testing.assert_array_equal(keys[-1].pose, far)
        add_keyframe(keys, moving, biased, False, stats)
        self.assertEqual(stats, dict(accepted=1, fallback=1))
        np.testing.assert_array_equal(keys[-1].pose, biased)


# 4 m x 3 m room: a notch in the top wall and a column on the bottom wall
# constrain every direction (counterclockwise polygon, meters).
ROOM = np.array([
    (-1.5, -1.5), (1.6, -1.5), (1.6, -1.3), (1.8, -1.3), (1.8, -1.5), (2.5, -1.5),
    (2.5, 1.5), (0.7, 1.5), (0.7, 1.7), (0.4, 1.7), (0.4, 1.5), (-1.5, 1.5),
])
# Straight wall stretches away from corners, the notch, the column and its shadow.
WALL_SAMPLES = {
    "bottom": [(x, -1.5) for x in np.arange(-1.35, 1.5, 0.1)] + [(x, -1.5) for x in np.arange(2.05, 2.4, 0.1)],
    "top": [(x, 1.5) for x in np.arange(-1.35, 0.3, 0.1)] + [(x, 1.5) for x in np.arange(0.85, 2.4, 0.1)],
    "left": [(-1.5, y) for y in np.arange(-1.35, 1.4, 0.1)],
    "right": [(2.5, y) for y in np.arange(-1.35, 1.4, 0.1)],
}
MOUNT = [0.275, 0.0]
BEARING = np.linspace(-3 * np.pi / 4, 3 * np.pi / 4, 1081)
HOST_T0 = 1000.0
# Arbitrary F405 frame: the tools must rebase poses onto the run origin.
F405_FRAME = np.array([0.5, -0.2, np.deg2rad(30)])


def raycast(pose):
    origin = pose[:2] + rotate(np.asarray(MOUNT), pose[2])
    directions = np.column_stack((np.cos(pose[2] + BEARING), np.sin(pose[2] + BEARING)))
    ranges = np.full(len(BEARING), np.inf)
    for a, b in zip(ROOM, np.roll(ROOM, -1, axis=0)):
        edge, offset = b - a, a - origin
        denominator = directions[:, 0] * edge[1] - directions[:, 1] * edge[0]
        with np.errstate(divide="ignore", invalid="ignore"):
            t = (offset[0] * edge[1] - offset[1] * edge[0]) / denominator
            s = (offset[0] * directions[:, 1] - offset[1] * directions[:, 0]) / denominator
        hit = (np.abs(denominator) > 1e-12) & (t > 0) & (s >= 0) & (s <= 1)
        ranges[hit] = np.minimum(ranges[hit], t[hit])
    return ranges


def trajectory(*segments):
    """Piecewise-linear truth from ("hold", s) / ("move", s, dx_world, dy_world, dyaw_deg) segments."""
    def pose(start, t):
        current, clock = np.asarray(start, dtype=float), 0.0
        for segment in segments:
            duration = segment[1]
            fraction = min(max((t - clock) / duration, 0.0), 1.0)
            if segment[0] == "move":
                delta = np.array([segment[2], segment[3], np.deg2rad(segment[4])])
                if t < clock + duration:
                    return current + fraction * delta
                current = current + delta
            clock += duration
        return current
    return pose, sum(segment[1] for segment in segments)


def write_run(folder, start, segments, *, events=(), odom_error=(0.0, 0.0), short_generation=False,
              seed=0):
    """Write lidar.jsonl and roundtrip.jsonl for a simulated run of the room.

    events maps names to run times. odom_error=(scale, yaw_rate) biases the F405 pose.
    """
    folder.mkdir(parents=True)
    pose_at, duration = trajectory(*segments)
    rng = np.random.default_rng(seed)
    start = np.asarray(start, dtype=float)
    rows = [dict(event=name, t=HOST_T0 + t) for name, t in events]
    if short_generation:  # a short, earlier generation that must be ignored
        rows += [dict(odom_rec=dict(id="0x304", received_monotonic_s=HOST_T0 - 1 + 0.01 * i, boot=1,
                                    frame_epoch=1, config_revision=1, sequence=i,
                                    value=dict(x_mm=9000, y_mm=0, yaw_deg=0, validity=7)))
                 for i in range(30)]
    for i, t in enumerate(np.arange(0.0, duration + 1e-9, 0.01)):
        local = relative(start, pose_at(start, t))
        local[:2] *= 1 + odom_error[0]
        local[2] += odom_error[1] * t
        x, y, yaw = compose(F405_FRAME, local)
        rows.append(dict(odom_rec=dict(
            id="0x304", received_monotonic_s=HOST_T0 + t, boot=1, frame_epoch=2, config_revision=1,
            sequence=i, value=dict(x_mm=x * 1000, y_mm=y * 1000,
                                   yaw_deg=float((np.rad2deg(yaw) + 180) % 360 - 180), validity=7))))
    (folder / "roundtrip.jsonl").write_text("".join(json.dumps(row) + "\n" for row in rows))
    header = dict(event="lidar_start", t=HOST_T0, ranges_frame="level_laser", mount_yaw_deg=0.0,
                  n_ranges=len(BEARING), angle_min=float(BEARING[0]),
                  angle_increment=float(BEARING[1] - BEARING[0]))
    lines = [json.dumps(header)]
    for t in np.arange(0.05, duration - 0.04, 0.1):
        ranges = raycast(pose_at(start, t)) + rng.normal(0, 0.0015, len(BEARING))
        packed = np.round(np.where(np.isfinite(ranges), ranges, 0) * 1000).astype("<i2").tobytes()
        lines.append(json.dumps(dict(t=HOST_T0 + t, ranges_mm=base64.b64encode(packed).decode())))
    (folder / "lidar.jsonl").write_text("\n".join(lines) + "\n")
    return lambda t: relative(start, pose_at(start, t))


SPIN_LINE_SPIN = [("hold", 0.5), ("move", 6, 0, 0, 360), ("move", 4, 1.0, 0, 0),
                  ("move", 6, 0, 0, 360), ("hold", 0.5)]


class FreeScanMapTest(unittest.TestCase):
    def setUp(self):
        SCRATCH.mkdir(parents=True, exist_ok=True)
        directory = tempfile.TemporaryDirectory(dir=SCRATCH)
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.mount = dict(id="room-mount", translation_xy_m=MOUNT, leveled_yaw_deg=0,
                          ranges_frame="level_laser", translation_source="test")
        self.profiles = {}

    def run_cli(self, *argv):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            main([str(value) for value in argv])
        return json.loads(output.getvalue())

    def simulate(self, name, start, segments, mount=None, **kwargs):
        self.profiles[name] = mount or self.mount
        (self.root / "mount.json").write_text(json.dumps(self.profiles))
        return write_run(self.root / name, start, segments, **kwargs)

    def build(self, name, out, *options):
        return self.run_cli("build", "--mode", "free", "--run", self.root / name,
                            "--mount-confirmed", self.root / "mount.json", "--out", self.root / out, *options)

    def world_points(self, out):
        keys = load_map(self.root / out, read_metadata(self.root / out))
        return np.concatenate([rotate(key.points, key.pose[2]) + key.pose[:2] for key in keys])

    def wall_coverage(self, points):
        tree = cKDTree(points)
        return {wall: float(np.mean(tree.query(samples)[0] < 0.02)) for wall, samples in WALL_SAMPLES.items()}

    def test_eventless_log_uses_longest_generation_and_common_time_range(self):
        self.simulate("eventless", [0, 0, 0], [("hold", 1.0)], short_generation=True)
        events, odom = read_odometry_free(self.root / "eventless" / "roundtrip.jsonl")
        self.assertEqual(events, {})
        self.assertEqual(len(odom.stamps), 101)
        frames = [(HOST_T0 + t, None) for t in (0.05, 0.95, 2.0)]
        odom, origin_t, end_t = rebase_free(events, odom, frames)
        np.testing.assert_allclose((origin_t, end_t), (HOST_T0 + 0.05, HOST_T0 + 1.0))
        np.testing.assert_allclose(odom.at(origin_t), np.zeros(3), atol=1e-9)
        with self.assertRaisesRegex(ValueError, "overlap"):
            rebase_free(events, odom, [(HOST_T0 + 5, None)])

    def test_neighbor_tiles_prefer_newest_ties_and_keep_required(self):
        poses = np.array([[0, 0, 0], [0, 0, 1], [0, 0, 2], [0.1, 0, 0], [3, 0, 0]], dtype=float)
        self.assertEqual(neighbor_keys(poses, np.zeros(2), 1.5, 2), (1, 2))
        self.assertEqual(neighbor_keys(poses, np.zeros(2), 1.5, 2, required=4), (2, 4))
        self.assertEqual(neighbor_keys(poses, np.array([10.0, 0]), 1.5, 8), (3, 4))

    def test_free_spin_map_covers_all_walls(self):
        self.simulate("spin", [0, 0, 0], SPIN_LINE_SPIN, odom_error=(0.01, 0.002))
        summary = self.build("spin", "map")
        self.assertEqual((summary["schema_version"], summary["map_mode"]), (2, "free"))
        self.assertGreaterEqual(summary["num_keyframes"], 2 * 18)  # 15 deg steps at 6 deg per scan
        self.assertGreater(summary["refine_stats"]["accepted"], 0.9 * (summary["num_keyframes"] - 1))
        self.assertIsNone(summary["self_closure_mm"])
        coverage = self.wall_coverage(self.world_points("map"))
        for wall, fraction in coverage.items():
            with self.subTest(wall=wall):
                self.assertEqual(fraction, 1.0)

    def test_free_map_matches_backward_and_sideways_starts(self):
        self.simulate("spin", [0, 0, 0], SPIN_LINE_SPIN)
        # Ties at a spin spot pick the newest keyframes, so the default 8 (about
        # 120 deg of heading) leaves gaps for opposite-facing scans; 24 spans a turn.
        self.build("spin", "map", "--tile-max-keyframes", 24)
        cases = {
            "backward": ([1.0, 0, 180], ("move", 4, -0.8, 0, 0)),
            "left": ([0.2, 0, 90], ("move", 3, 0.6, 0, 0)),
            "right": ([0.8, 0, -90], ("move", 3, -0.6, 0, 0)),
        }
        for index, (name, (start, move)) in enumerate(cases.items()):
            with self.subTest(start=name):
                start_rad = np.r_[start[:2], np.deg2rad(start[2])]
                truth = self.simulate(name, start_rad, [("hold", 0.5), move, ("hold", 0.5)],
                                      odom_error=(0.015, 0.003), seed=index + 1)
                guess = f"{start[0] + 0.03},{start[1] - 0.02},{start[2] + 2}"
                summary = self.run_cli("match", "--run", self.root / name, "--mount-confirmed",
                                       self.root / "mount.json", "--map", self.root / "map",
                                       "--initial-pose", guess, "--out", self.root / name)
                self.assertEqual(list(summary["status"]), ["accepted"])
                self.assertIsNone(summary["floor_comparison"]["lidar_dx_mm_dy_mm_dyaw_deg"])
                with (self.root / f"{name}.csv").open() as stream:
                    rows = list(csv.DictReader(stream))
                self.assertGreater(len(rows), 30)
                errors = []
                for row in rows:
                    expected = truth(float(row["t_s"]) + 0.05)
                    errors.append([float(row["x_mm"]) - expected[0] * 1000, float(row["y_mm"]) - expected[1] * 1000,
                                   float(row["yaw_deg"]) - np.rad2deg(expected[2])])
                errors = np.abs(errors)
                self.assertLess(errors[:, :2].max(), 5.0)
                self.assertLess(errors[:, 2].max(), 0.3)

    def test_extra_run_merges_spin_and_rejects_other_mount(self):
        self.simulate("line", [0, 0, 0], [("hold", 1.0), ("move", 4, 1.0, 0, 0), ("hold", 1.0)],
                      events=[("auto_origin", 1.0), ("straight_end", 6.0)])
        self.simulate("turn", [0, 0, 0], [("hold", 0.5), ("move", 6, 0, 0, 360), ("hold", 0.5)])
        line = self.build("line", "line")
        merged = self.build("line", "merged", "--extra-run", self.root / "turn")
        self.assertEqual(merged["mapping_run"], "line")
        self.assertEqual(merged["mapping_runs"], ["line", "turn"])
        skipped = merged["refine_stats"]["duplicate_skipped"]
        self.assertGreaterEqual(skipped, 1)  # the turn's first scan duplicates the line start keyframe
        self.assertGreaterEqual(merged["num_keyframes"] - line["num_keyframes"], 15)
        self.assertLess(self.wall_coverage(self.world_points("line"))["left"], 0.1)
        self.assertEqual(self.wall_coverage(self.world_points("merged"))["left"], 1.0)
        # The explicit initial pose must agree with the turn's true start.
        explicit = self.build("line", "explicit", "--extra-run", self.root / "turn", "--extra-initial", "0.02,0,1")
        self.assertAlmostEqual(explicit["num_keyframes"], merged["num_keyframes"], delta=1)

        self.simulate("other", [0, 0, 0], [("hold", 0.5), ("move", 6, 0, 0, 360)],
                      mount=dict(self.mount, id="other-mount"))
        for options in (["--extra-run", self.root / "other"],
                        ["--extra-run", self.root / "turn", "--extra-initial", "0,0,0", "--extra-initial", "0,0,0"]):
            with self.subTest(options=options), contextlib.redirect_stderr(io.StringIO()), \
                    self.assertRaises(SystemExit) as context:
                self.build("line", "rejected", *options)
            self.assertNotEqual(context.exception.code, 0)
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            self.run_cli("build", "--run", self.root / "line", "--mount-confirmed", self.root / "mount.json",
                         "--out", self.root / "linear", "--extra-run", self.root / "turn")

    def test_free_map_round_trip_and_plot(self):
        clouds = [voxel(*model_cloud(pose)) for pose in ([0, 0, 0], [0, 0, np.pi / 2], [0.4, 0.2, np.pi])]
        keys = [Keyframe(np.array(pose, dtype=float), *cloud)
                for pose, cloud in zip(([0, 0, 0], [0, 0, np.pi / 2], [0.4, 0.2, np.pi]), clouds)]
        metadata = dict(schema_version=2, map_mode="free", num_keyframes=3, x_min_m=0.0, x_max_m=0.4,
                        y_min_m=0.0, y_max_m=0.2, mapping_run="a", mapping_runs=["a"],
                        tile_radius_m=1.5, tile_max_keyframes=8, mount=self.mount)
        prefix = self.root / "map"
        save_map(prefix, keys, metadata)
        loaded = read_metadata(prefix)
        self.assertEqual(loaded, metadata)
        for expected, actual in zip(keys, load_map(prefix, loaded)):
            for field in ("pose", "points", "normals"):
                np.testing.assert_array_equal(getattr(expected, field), getattr(actual, field))
        with self.assertRaisesRegex(ValueError, "extent"):
            load_map(prefix, dict(loaded, y_max_m=0.3))
        prefix.with_suffix(".json").write_text(json.dumps(dict(metadata, map_mode="linear")))
        with self.assertRaisesRegex(ValueError, "map_mode"):
            read_metadata(prefix)
        prefix.with_suffix(".json").write_text(json.dumps(metadata))

        png = self.root / "plot" / "map.png"
        main(["plot", "--map", str(prefix), "--out", str(png)])
        self.assertTrue(png.read_bytes().startswith(b"\x89PNG\r\n\x1a\n"))
        self.assertGreater(png.stat().st_size, 10_000)


def model_cloud(pose):
    model = ScanModel(BEARING, np.asarray(MOUNT))
    ranges = raycast(np.asarray(pose, dtype=float))
    return model.cloud(ranges, model.coordinates(0, ranges, None))


if __name__ == "__main__":
    unittest.main()
