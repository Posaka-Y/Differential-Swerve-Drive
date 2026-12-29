"""Offline regression checks for the shipped CAD and the recorder-only overlays."""

import gzip
import json
import math
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from app import make_handler
from replay import Timeline
from sources import SourceManager
from telemetry import HealthStore

from tools.health_monitor.flight import Flight, arm_points, joints, model


class CadTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "GLB contract requires Node")
    def test_bundled_model_uses_urdf_and_flight_axes(self):
        poses = []
        for theta in (0, -math.pi / 2, -math.pi, -4.15, -6.25):
            for z, r, grip in ((0, 0.1, 1), (-0.15, 0.3, 2), (0.2, -0.065, 1)):
                poses.append(
                    {
                        "upper": {
                            "theta_rad": theta,
                            "z_m": z,
                            "r_m": r,
                            "gripper_state": grip,
                        },
                        "expected": arm_points(theta, z, r, grip),
                    }
                )
        data = {"model": model(), "poses": poses, "names": list(joints())}
        subprocess.run(
            ["node", "test_cad.mjs"],
            cwd=HERE,
            input=json.dumps(data),
            text=True,
            check=True,
            timeout=30,
        )

    def test_partial_is_replay_only_and_frames_must_agree(self):
        f = Flight()
        sample = {
            "map_pose": {"frame_id": "map", "x_m": 1, "y_m": 2, "yaw_rad": 0.1},
            "localization": {"mode": 1, "constrained_x": False, "frame_id": "map"},
        }
        f.observe(sample, {}, 0)
        self.assertIsNone(f.view(0, {})["map_display"])
        self.assertFalse(f.trail)
        f.observe(sample, {}, 0.1, replaying=True)
        replay = f.view(0.1, {}, replaying=True)
        self.assertEqual(replay["map_display"], "partial")
        self.assertFalse(replay["localization"]["full"])
        self.assertFalse(replay["localization"]["planner_fresh"])
        self.assertEqual(replay["partial_trail"], [0])
        sample["localization"].update(mode=2, constrained_x=True)
        f.observe(sample, {}, 0.2, replaying=True)
        replay = f.view(0.2, {}, replaying=True)
        self.assertEqual(replay["map_display"], "full")
        self.assertEqual(replay["trail"], [[1, 2], [1, 2]])
        self.assertEqual(replay["partial_trail"], [0])
        self.assertIsNone(f.view(0.5, {}, replaying=True)["map_display"])
        for frame, mode in (("odom", 2), ("odom", 1), ("map", 0), ("map", 3)):
            sample["map_pose"]["frame_id"] = frame
            sample["localization"]["mode"] = mode
            f.observe(sample, {}, 0.6, replaying=True)
            self.assertIsNone(f.view(0.6, {}, replaying=True)["map_display"])

    def test_encoder_rotation_is_bounded_by_valid_samples(self):
        f = Flight()
        f.raw([0, 0, 0], 10000, 0)
        f.raw([1, 0, -1], 39000, 0.029)
        before = f.view(0.029, {})["roller_spin"]
        self.assertAlmostEqual(before[0], 1)
        self.assertAlmostEqual(before[1], 0)
        self.assertAlmostEqual(before[2], math.tau - 1)
        for t in (39000, 38000, 345000):
            f.raw([1, 1, 1], t, 0.4)
        self.assertEqual(before, f.view(0.4, {})["roller_spin"])

    def test_arm_reference_distinguishes_missing_and_stale_tracks(self):
        with tempfile.TemporaryDirectory() as tmp:
            record = Path(tmp) / "test.jsonl"
            rows = [{"t": 0, "spin": [0, 0, 0]}, {"t": 2, "spin": [1, 1, 1]}]
            record.write_text("\n".join(map(json.dumps, rows)))
            self.assertFalse(Timeline(record).has_upper)
            rows[0]["upper"] = {
                "theta_rad": -3,
                "z_m": 0.2,
                "r_m": 0.1,
                "gripper_state": 2,
            }
            record.write_text("\n".join(map(json.dumps, rows)))
            t = Timeline(record)
            self.assertTrue(t.has_upper)
            store = HealthStore()
            t.seek(store, 0)
            self.assertTrue(store.snapshot()["flight"]["arm"])
            t.seek(store, 2)
            self.assertIsNone(store.snapshot()["flight"]["arm"])
            t.seek(store, 0)
            self.assertTrue(store.snapshot()["flight"]["arm"])

    def test_static_cache_and_shared_recording_root(self):
        store = HealthStore()
        manager = SourceManager(store)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            shared = root / "shared"
            shared.mkdir()
            local = root / ".local"
            local.symlink_to(shared, target_is_directory=True)
            (shared / "searchABLE.jsonl").write_text('{"t":0,"spin":[0,0,0]}\n')
            outside = root / "outside.jsonl"
            outside.write_text("{}")
            (shared / "escape.jsonl").symlink_to(outside)
            (shared / "loop.jsonl").symlink_to(shared / "loop.jsonl")
            with (
                patch("app.REPO_ROOT", root),
                patch("sources.REPO_ROOT", root),
                ThreadingHTTPServer(
                    ("127.0.0.1", 0), make_handler(store, manager)
                ) as srv,
            ):
                thread = threading.Thread(target=srv.serve_forever, args=(0.01,))
                thread.start()
                url = f"http://127.0.0.1:{srv.server_port}"
                try:
                    with urlopen(
                        Request(
                            url + "/static/robot.glb",
                            headers={"Accept-Encoding": "gzip"},
                        )
                    ) as r:
                        self.assertEqual(r.version, 11)  # ETag revalidation in Chromium
                        self.assertEqual(
                            r.getheader("Content-Type"), "model/gltf-binary"
                        )
                        self.assertEqual(r.getheader("Content-Encoding"), "gzip")
                        compressed = r.read()
                        self.assertEqual(
                            gzip.decompress(compressed),
                            (HERE / "static/robot.glb").read_bytes(),
                        )
                        etag = r.getheader("ETag")
                    with self.assertRaises(HTTPError) as err:
                        urlopen(
                            Request(
                                url + "/static/robot.glb",
                                headers={
                                    "If-None-Match": etag,
                                    "Accept-Encoding": "gzip",
                                },
                            )
                        )
                    self.assertEqual(err.exception.code, 304)
                    for route in (
                        "/static/swerve-trace.svg",
                        "/opponent.html",
                        "/cad.mjs",
                        "/recorder.css",
                        "/static/three-loader.min.mjs",
                    ):
                        with urlopen(url + route) as r:
                            self.assertEqual(r.read(), (HERE / route[1:]).read_bytes())
                    for route in ("/static/../app.py", "/.local/searchABLE.jsonl"):
                        with self.assertRaises(HTTPError) as err:
                            urlopen(url + route)
                        self.assertEqual(err.exception.code, 404)
                    with urlopen(url + "/api/sources?q=searchable") as r:
                        self.assertEqual(
                            [x["label"] for x in json.load(r)["logs"]],
                            [".local/searchABLE.jsonl"],
                        )
                    with urlopen(url + "/api/sources") as r:
                        self.assertEqual(len(json.load(r)["logs"]), 1)

                    def play(path):
                        body = json.dumps(
                            {"mode": "log", "path": str(path), "replay": True}
                        ).encode()
                        with urlopen(url + "/api/source", body) as r:
                            return json.load(r)

                    self.assertEqual(play(local / "searchABLE.jsonl"), {"ok": True})
                    for path in (local / "escape.jsonl", local / "loop.jsonl", outside):
                        with self.assertRaises(HTTPError) as err:
                            play(path)
                        self.assertEqual(err.exception.code, 400)
                finally:
                    manager.stop()
                    srv.shutdown()
                    thread.join()
