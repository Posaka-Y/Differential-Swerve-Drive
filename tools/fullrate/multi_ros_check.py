"""生成コピー用。ROSを起動せず、TestTrialのセッションと模擬時計だけを使用。"""

import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import test_roundtrip_ros as fixture
from dsd_ros2 import roundtrip_node as rt
from dsd_ros2 import trial_recorder_node as recorder
from dsd_ros2.repeat_plan import CENTRAL, ODOM

from tools.link import dsd_link as link


class Multi(unittest.TestCase):
    def setUp(self):
        self.t = t = fixture.TestTrial()
        t.setUp()
        t.n.pad = SimpleNamespace(check=lambda *_: True)
        t.n.trial_boots = None
        t.n.arm_time = t.now
        t.n.wire_observer = None
        t.s.tag = CENTRAL
        t.s.peers = (0, 11, 12, 13, 14, *([rt.EXPECTED_DRIVE] * 3), ODOM, 15)

    def tick(self, reading):
        t = self.t
        t.now += 0.02
        t.n.peer_stamp = t.n.cross_at = t.n.recorded_at = t.now
        t.s.last_rx = t.s.drive_at = t.s.imu_at = int((t.now - t.n.started) * 1000)
        t.s.status[0] = int(t.now * 1e6)
        t.s.odometry = [t.s.status[0], t.x, 0.0, 0.0, t.v, 0.0, 0.0]
        with (
            patch.object(
                rt,
                "time",
                SimpleNamespace(monotonic=lambda t=t: t.now, time=lambda t=t: t.now),
            ),
            patch.object(rt, "controls", return_value=reading),
        ):
            rt.RoundTripBridge.tick(t.n)

    def step(self, held=False):
        t = self.t
        t.n.peer_stamp = t.now
        t.step(held)

    def record(self):
        t = self.t
        t.s.state = (0, 1, 0, 0)
        self.step()
        w = t.recorder()
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch("tools.vision.cross_score.score", return_value={}),
            patch("tools.vision.cross_score.windows", return_value={}),
        ):
            w.folder = Path(tmp)
            w.files = [Mock()]
            w.context = w.create_timer = Mock()
            recorder.TrialRecorder.sample(w, t.rows[-1])
            result = json.loads((w.folder / "result.json").read_text())
            self.assertTrue(result["off"])
            return result

    def test_start(self):
        t = self.t
        t.n.pressed = False
        t.s.state = (0, 0, 0, 0)
        for options in [True, True, False, True]:
            self.assertFalse(t.n.pressed)
            self.tick((options, True, False, (0, 0, 0)))
        self.assertTrue(t.n.pressed)
        t.s.state = (2, 0, 1, 0)
        t.s.calibration.phase = "MANUAL"
        t.s.calibration.ack_mask = 1
        self.step()
        self.step()
        self.assertEqual([r["host_r1"] for r in t.rows], [False] * 5 + [True])
        self.assertEqual(t.rows[-1]["vx"], 0)

    def test_recovery(self):
        t = self.t
        t.n.pressed = False
        t.s.state = (0, 0, 0, 0)
        self.tick((False, False, False, (0, 0, 0)))
        t.n.valid = False
        self.tick((True, False, False, (0, 0, 0)))
        t.n.valid = True
        with (
            patch.object(rt, "load_cache", return_value=[1]),
            patch.object(rt, "cache_key", return_value="mock"),
        ):
            self.tick((True, False, False, (0, 0, 0)))
            self.assertFalse(t.n.pressed)
            self.assertIsNone(t.n.error)
            self.tick((False, False, False, (0, 0, 0)))
            self.tick((True, False, False, (0, 0, 0)))
            self.assertTrue(t.n.pressed)

    def test_complete(self):
        t = self.t
        final = False
        maxima = {}
        for i in range(34000):
            c = t.n.cycle
            last = (
                c
                and c.index == rt.COUNT
                and c.phase == "home"
                and c.part.since is not None
                and t.now - c.part.arrival > 1.6
            )
            t.s.status[4] = 10 if i == 40 or last and not final else 0
            final = final or bool(last)
            self.step(20 < i < 50)
            self.assertIsNone(t.n.error)
            r = t.rows[-1]
            if t.n.stopping is not None:
                break
            flags, v = link.LAYOUT[link.TELEOP_INPUT].unpack(t.sent[-1][1])[2:4]
            self.assertEqual(bool(flags & link.R1), r["host_r1"])
            self.assertAlmostEqual(v, r["vx"], places=6)
            if c:
                self.assertEqual(c.profile.TRIAL_RPM, r["trial_rpm_limit"])
                maxima[r["condition"]] = max(
                    maxima.get(r["condition"], 0), abs(v) / c.profile.SPEED
                )
            if i and r["condition_index"] != t.rows[-2]["condition_index"]:
                self.assertEqual(v, 0)
                self.assertEqual(t.rows[-2]["vx"], 0)
        result = self.record()
        self.assertTrue(result["completed"])
        self.assertEqual(set(maxima), {r["condition"] for r in rt.ROWS})
        for value in maxima.values():
            self.assertAlmostEqual(value, 1.0, places=5)
        self.assertEqual(len(result["rounds"]), rt.COUNT)
        self.assertEqual([e["phase"] for e in result["events"]], ["start", "home"])
        self.assertEqual(len({r["epoch"] for r in t.rows}), 1)
        self.assertFalse(t.rows[-1]["host_r1"])
        print(rt.PRESET, rt.COUNT, round(t.now - 100, 2))

    def test_stops(self):
        for reason in (
            "circle",
            "stick",
            "Options",
            "lost",
            "estop",
            "recorder",
            "feedback",
            "tag",
            "boot",
            "stale",
            "polarity",
            "timeout",
            "disconnect",
        ):
            with self.subTest(reason=reason):
                self.setUp()
                t = self.t
                self.step()
                self.step()
                t.s.status[4] = 8
                self.step()
                self.assertTrue(t.rows[-1]["events"])
                if reason == "estop":
                    t.s.state = (5, 6, 0, 0)
                if reason == "tag":
                    t.s.tag = 1
                if reason == "boot":
                    t.s.boot += 1
                if reason == "polarity":
                    t.s.calibration.ack_mask = 2
                if reason == "timeout":
                    t.n.started -= 800
                if reason == "stale":
                    t.n.peer_stamp -= 1
                if reason == "recorder":
                    t.n.recorded_at -= 1
                if reason == "disconnect":
                    with (
                        patch.object(
                            rt,
                            "time",
                            SimpleNamespace(
                                monotonic=lambda t=t: t.now, time=lambda t=t: t.now
                            ),
                        ),
                        patch.object(
                            rt, "controls", side_effect=OSError("disconnected")
                        ),
                    ):
                        rt.RoundTripBridge.tick(t.n)
                elif reason in ("stale", "feedback", "recorder"):
                    t.step(
                        False,
                        reason != "recorder",
                        {"last_rx": 100} if reason == "feedback" else {},
                    )
                else:
                    self.tick(
                        None
                        if reason == "lost"
                        else (
                            reason == "Options",
                            False,
                            reason == "circle",
                            (reason == "stick", 0, 0),
                        )
                    )
                self.assertTrue(t.n.error)
                if reason == "disconnect":
                    self.assertIn("disconnected", t.n.error)
                self.assertEqual(t.sent[-1], (link.MODE_REQ, link.STOP))
                self.assertFalse(t.rows[-1]["host_r1"])
                self.assertFalse(self.record()["completed"])
                self.step()
                self.assertEqual(t.n.phase, "aborted")
                self.assertEqual(t.sent[-1][0], link.MODE_REQ)


if __name__ == "__main__":
    unittest.main()
