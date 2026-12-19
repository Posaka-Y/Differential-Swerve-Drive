import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from .__main__ import main
from .analysis import analyze, records


class RunlogTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.path = self.root / "2026-12-18_fig8" / "trial"
        self.path.mkdir(parents=True)
        self.rows = [
            {
                "event": "float_profile",
                "t": 8,
                "steps": [{"kind": "trajectory"}, {"kind": "rest"}],
                "spec": "/private",
            },
            {"event": "float_step", "t": 10, "kind": "trajectory", "index": 0},
            {"event": "trajectory_fb", "t": 10.01, "step": 0, "pos_err_mm": 3},
            {
                "t": 10.02,
                "id": "0x423",
                "data": (bytes(28) + bytes([0, 8]) + bytes(18)).hex(),
            },
            {"t": 10.03, "id": "0x2e3", "data": "000000000000c800"},
            {
                "event": "manual_end",
                "t": 11,
                "reason": "trajectory follower: position error 150.3 mm exceeded 150 mm",
            },
        ]
        for i in (1, 2, 4):
            value = {
                "x_mm": i,
                "y_mm": 0,
                "yaw_deg": 0,
                "vx_mps": 0,
                "vy_mps": 0,
                "yaw_degps": 0,
                "flags": 15,
                "validity": 63 if i < 4 else 0,
            }
            self.rows.append(
                {
                    "odom_rec": {
                        "id": "0x304",
                        "boot": 1,
                        "frame_epoch": 1,
                        "config_revision": 6,
                        "sequence": i,
                        "capture_us": 10000 * i,
                        "received_monotonic_s": 10 + i * 0.01,
                        "value": value,
                    }
                }
            )
        self.save()

    def save(self):
        (self.path / "rc.jsonl").write_text(
            "".join(json.dumps(r) + "\n" for r in self.rows)
        )

    def cli(self, *args, status=0):
        out = io.StringIO()
        with redirect_stdout(out), redirect_stderr(out):
            self.assertEqual(main(list(map(str, args))), status)
        return out.getvalue()

    def test_summary(self):
        self.cli("summary", self.path)
        raw = (self.path / "summary.json").read_bytes()
        self.assertLess(len(raw), 8192)
        self.assertNotIn(b"/private", raw)
        r = json.loads(raw)
        self.assertEqual(r["schema"], "dsd-run-summary/1")
        self.assertEqual(r["worst"]["peak_mm"], 150.3)
        self.assertEqual(r["steps"][1]["status"], "not_run")
        self.assertEqual(r["errors"]["timing"]["odom_pose"]["gaps"], 1)
        self.assertIn("aborted", (self.path / "summary.md").read_text())

    def test_metadata(self):
        (self.path / "rc.meta.json").write_text(
            json.dumps(
                {
                    "started_at": "2026-12-18T18:00:00+09:00",
                    "upper_body": True,
                    "nodes": {
                        "odom": {
                            "fw": "dev.1",
                            "config_sha256": "a" * 64,
                            "serial": "private",
                        }
                    },
                }
            )
        )
        r = analyze(self.path)[0]
        self.assertTrue(r["upper_body"])
        self.assertEqual(r["nodes"]["odom"]["fw"], "dev.1")
        self.assertNotIn("private", json.dumps(r))

    def test_events(self):
        events = [json.loads(s) for s in self.cli("events", self.path).splitlines()]
        self.assertEqual(
            [e["reason"] for e in events[:4]],
            ["JOG_BUS", "TEC_initial", "gap", "validity"],
        )
        self.assertEqual(events[0]["node"], "u3")
        self.assertEqual(
            len(self.cli("events", self.path, "--max-rows", 1).splitlines()), 1
        )

    def test_window(self):
        args = [
            "window",
            self.path,
            "odom_pose",
            "--t0",
            "0",
            "--t1",
            ".05",
            "--max-rows",
            "2",
            "--cols",
        ]
        self.assertEqual(
            self.cli(*args, "x_mm").splitlines(), ["t_s,x_mm", "0.01,1", "0.04,4"]
        )
        self.cli(*args, "invalid", status=1)

    def test_index_compare(self):
        b = self.path.parent / "second"
        b.mkdir()
        (b / "rc.jsonl").write_text(json.dumps(self.rows[1]))
        self.assertEqual(len(self.cli("index", self.root).splitlines()), 3)
        self.assertIn("outcome\taborted\tunknown", self.cli("compare", self.path, b))
        self.assertEqual(len(self.cli("compare", b, b).splitlines()), 1)

    def test_static_empty(self):
        f = self.path / "static-test.jsonl"
        f.write_text(
            '{"event":"capture_start","wall":1}\n{"event":"capture_stop","wall":2}'
        )
        self.assertEqual(analyze(f)[0]["outcome"], "no_data")

    def test_mcap(self):
        bag = self.root / "test.mcap"
        bag.touch()
        with self.assertRaisesRegex(ValueError, "MCAP"):
            records(bag)
        self.assertIn("MCAP", self.cli("summary", self.root, status=1))
        self.assertFalse((self.root / "summary.json").exists())

    def test_mcap_scalar(self):
        try:
            from mcap_ros2.writer import Writer

            __import__("numpy")
        except ImportError:
            self.skipTest("optional MCAP dependencies")
        bag = self.root / "bag" / "test.mcap"
        bag.parent.mkdir()
        with Writer(str(bag)) as writer:
            schema = writer.register_msgdef("std_msgs/msg/String", "string data")
            writer.write_message(
                "/trial/sample",
                schema,
                {"data": json.dumps({"phase": "out", "vx": 0.1})},
                log_time=2_000_000_000,
            )
        [(t, channel, values)] = records(bag)
        self.assertEqual((t, channel, values["cmd_twist_0"]), (2.0, "cmd", 0.1))
        self.assertEqual(analyze(self.root)[0]["outcome"], "unknown")

    def test_incomplete(self):
        self.rows[5]["reason"] = "float profile completed"
        self.save()
        self.assertEqual(analyze(self.path)[0]["outcome"], "unknown")
