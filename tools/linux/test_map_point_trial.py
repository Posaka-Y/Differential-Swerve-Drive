import json
import socket
from types import SimpleNamespace
import unittest

from map_point_trial import MapPointTrial


class MapPointTrialTest(unittest.TestCase):
    def test_preflight_drive_and_loss(self):
        goal = (.20, 0.)
        trial = MapPointTrial(0, goal, 12)
        self.addCleanup(trial.close)
        sender = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.addCleanup(sender.close)
        from dataclasses import make_dataclass
        snapshot = make_dataclass("Snapshot", [
            (key, float) for key in ("deadman", "neutral", "left_x", "left_y", "right_x", "right_y",
                                    "dpad_x", "dpad_y", "options")])(
            False, True, 0., 0., 0., 0., 0, 0, False)
        generation = (1, 1, 1)
        pose = SimpleNamespace(generation=generation, received_s=10., x_mm=0., y_mm=0., vx_mps=0., vy_mps=0., yaw_deg=0., yaw_rate_degps=0.)
        report = dict(goal=goal, generation=generation, pose=[0., 0., 0.], twist=[0., 0., 0.],
                      odom_pose=[0., 0., 0.], odom_at=10., match_at=9.98, clear=True)
        sender.sendto(json.dumps(report).encode(), trial.socket.getsockname())
        self.assertIsNotNone(trial.require_start(10.01, pose))
        self.assertFalse(trial.apply(10.01, snapshot, True, False, pose).right_y)
        self.assertLess(trial.apply(10.02, snapshot, True, True, pose).right_y, 0)
        with self.assertRaisesRegex(RuntimeError, 'corridor lost'):
            trial.apply(10.2, snapshot, True, True, pose)
