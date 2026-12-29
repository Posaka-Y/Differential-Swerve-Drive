"""Mini PC mock only. Uses the existing no-I/O TestTrial harness, not a ROS launch."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import test_roundtrip_ros as fixture
from dsd_ros2 import roundtrip_node as rt
from dsd_ros2 import trial_recorder_node as recorder
from dsd_ros2.repeat_plan import CENTRAL, ODOM


class ThreeTrips(unittest.TestCase):
    def setUp(self):
        self.t = t = fixture.TestTrial()
        t.setUp()
        t.n.trial_boots = None
        t.s.tag = CENTRAL
        t.s.peers = (0, 11, 12, 13, 14, *([rt.EXPECTED_DRIVE] * 3), ODOM, 15)
        t.n.peer_stamp = t.now
        t.step(False)

    def step(self, held=True):
        self.t.n.peer_stamp = self.t.now
        self.t.step(held)

    def until(self, condition):
        for _ in range(5300):
            self.step()
            if condition():
                return
            self.assertIsNone(self.t.n.error)
        self.fail("test did not reach expected phase")

    def record(self):
        t = self.t
        self.assertFalse(t.rows[-1]["off"])
        t.s.state = (0, 1, 0, 0)
        self.step(False)
        w = t.recorder()
        with tempfile.TemporaryDirectory() as tmp:
            w.folder = Path(tmp)
            w.files = [Mock()]
            w.context = Mock()
            w.create_timer = Mock()
            with (
                patch("tools.vision.cross_score.score", return_value={}),
                patch("tools.vision.cross_score.windows", return_value={}) as window,
            ):
                recorder.TrialRecorder.sample(w, t.rows[-1])
                result = json.loads((w.folder / "result.json").read_text())
                self.assertEqual(window.call_count, 6 if result["completed"] else 0)
                self.assertTrue(result["off"])
                return result

    def test_complete(self):
        t = self.t
        self.until(lambda: t.n.stopping is not None)
        self.assertIsNone(t.n.error)
        record = self.record()
        self.assertTrue(record["completed"])
        self.assertEqual(record["variant"], rt.VARIANT)
        self.assertEqual([r["index"] for r in record["rounds"]], [1, 2, 3])
        prev = record["windows"]["start"]
        for trip in record["rounds"]:
            w = trip["windows"]
            self.assertEqual(w["start"], prev)
            self.assertLess(w["start"][1], w["turn"][0])
            self.assertLess(w["turn"][1], w["home"][0])
            self.assertEqual(set(trip["leg_stops"]), {"out", "back"})
            prev = w["home"]
        self.assertEqual(record["windows"]["home"], prev)
        self.assertEqual(len({r["epoch"] for r in t.rows}), 1)
        print(rt.VARIANT, "mock 3 trips", round(t.now - 100, 2), "s")

    def test_release_during_second_outbound(self):
        t = self.t
        self.until(lambda: t.n.cycle and t.n.cycle.index == 2 and t.v > 0.02)
        self.step(False)
        self.assertIn("R1", t.n.error)
        record = self.record()
        self.assertFalse(record["completed"])
        self.assertEqual(len(record["rounds"]), 1)
        self.assertEqual(record["round_index"], 2)
        self.step()
        self.assertEqual(t.n.phase, "aborted")

    def test_lost_recording_on_third_trip(self):
        t = self.t
        self.until(lambda: t.n.cycle and t.n.cycle.index == 3 and t.v > 0.02)
        for _ in range(34):
            t.n.peer_stamp = t.now
            t.step(True, False)
        self.assertIn("heartbeat", t.n.error)
        self.assertFalse(self.record()["completed"])

    def test_wrong_drive(self):
        t = self.t
        t.s.peers = (*t.s.peers[:6], 0, *t.s.peers[7:])
        self.step()
        self.assertIn("試験版", t.n.error)

    def test_lost_identity(self):
        self.t.n.peer_stamp -= 1
        self.t.step()
        self.assertIn("identity stale", self.t.n.error)

    def test_home_deviation(self):
        t = self.t
        self.until(lambda: t.n.cycle and t.n.cycle.phase == "home")
        t.x = 0.045
        self.until(lambda: t.n.stopping is not None)
        self.assertIn("帰着差", t.n.error)
        self.assertFalse(self.record()["completed"])


if __name__ == "__main__":
    unittest.main()
