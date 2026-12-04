from dataclasses import make_dataclass
import json
import math
import socket
from types import SimpleNamespace
import unittest

from map_point_trial import MapOriginReturn, MapPointTrial


Snapshot = make_dataclass("Snapshot", [
    (key, float) for key in ("deadman", "neutral", "left_x", "left_y", "right_x", "right_y",
                             "dpad_x", "dpad_y", "options")])
NEUTRAL = Snapshot(False, True, 0., 0., 0., 0., 0, 0, False)


class MapPointTrialTest(unittest.TestCase):
    def test_preflight_drive_and_loss(self):
        goal = (.20, 0.)
        trial = MapPointTrial(0, goal, 12)
        self.addCleanup(trial.close)
        sender = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.addCleanup(sender.close)
        snapshot = NEUTRAL
        generation = (1, 1, 1)
        pose = SimpleNamespace(generation=generation, received_s=10., x_mm=0., y_mm=0., vx_mps=0., vy_mps=0., yaw_deg=0., yaw_rate_degps=0.)
        report = dict(goal=goal, generation=generation, pose=[0., 0., 0.], twist=[0., 0., 0.],
                      odom_pose=[0., 0., 0.], odom_at=10., match_at=9.98, clear=True)
        sender.sendto(json.dumps(report).encode(), trial.socket.getsockname())
        self.assertIsNotNone(trial.require_start(10.01, pose))
        self.assertFalse(trial.apply(10.01, snapshot, True, False, pose).right_y)
        self.assertLess(trial.apply(10.02, snapshot, True, True, pose).right_y, 0)
        with self.assertRaisesRegex(RuntimeError, 'corridor lost'):
            trial.apply(10.3, snapshot, True, True, pose)

    def test_stationary_turn_has_no_travel_and_checks_rotation_clearance(self):
        trial = MapOriginReturn(0, (0., 0.), 12, turn_only_deg=59)
        self.addCleanup(trial.close)
        pose = SimpleNamespace(generation=(1, 1, 1), received_s=10., x_mm=0., y_mm=0.,
                               vx_mps=0., vy_mps=0., yaw_deg=0., yaw_rate_degps=0.)
        trial.map_report = dict(goal=[0., 0.], generation=pose.generation, pose=[.08, .02, 0.],
                                odom_pose=[0., 0., 0.], odom_at=10., match_at=9.98,
                                turn_clear=True, clear=False, map_clearance_m=.38)
        demand = trial.apply(10.01, NEUTRAL, True, True, pose, wheels_stopped=True)
        self.assertNotEqual(demand.right_x, 0.)
        self.assertEqual(demand.right_y, 0.)
        self.assertEqual(trial.mission.goal, (.08, .02))
        self.assertAlmostEqual(trial.mission.finish_yaw, math.radians(59))
        trial.map_report["turn_clear"] = False
        with self.assertRaisesRegex(RuntimeError, "Rotation clearance lost"):
            trial.apply(10.02, NEUTRAL, True, True, pose, wheels_stopped=False)

    def test_return_resume_requires_surveyed_corridor_and_heading(self):
        trial = MapOriginReturn(0, (0., 0.), 12, return_resume=True)
        self.addCleanup(trial.close)
        pose = SimpleNamespace(generation=(1, 1, 1), received_s=10., x_mm=0., y_mm=0.,
                               vx_mps=0., vy_mps=0., yaw_deg=0., yaw_rate_degps=0.)
        report = dict(goal=[0., 0.], generation=pose.generation, pose=[2.3, .02, math.pi],
                      odom_pose=[0., 0., 0.], odom_at=10., match_at=9.98, turn_clear=True,
                      clear=True, map_clearance_m=.58)
        trial.map_report = report
        self.assertIsNotNone(trial.require_start(10.01, pose))
        for update in (dict(pose=[2.3, .2, math.pi]), dict(pose=[2.3, 0., 0.]), dict(clear=False)):
            trial.map_report = report | update
            with self.assertRaisesRegex(ValueError, 'requires a clear corridor'):
                trial.require_start(10.01, pose)

    def test_short_roundtrip_aligns_before_checking_live_outbound_clearance(self):
        trial = MapOriginReturn(0, (0., 0.), 12, via=(1., 0.), short_roundtrip=True)
        self.addCleanup(trial.close)
        pose = SimpleNamespace(generation=(1, 1, 1), received_s=10., x_mm=0., y_mm=0.,
                               vx_mps=0., vy_mps=0., yaw_deg=0., yaw_rate_degps=0.)
        report = dict(goal=[0., 0.], via=[1., 0.], via_map_m=.58, via_clear=False,
                      generation=pose.generation, pose=[.05, 0., math.pi / 2],
                      odom_pose=[0., 0., 0.], odom_at=10., match_at=9.98, turn_clear=True,
                      clear=True, map_clearance_m=.58)
        trial.map_report = report
        self.assertIsNotNone(trial.require_start(10., pose))
        self.assertEqual(trial.apply(10., NEUTRAL, True, True, pose, wheels_stopped=True).right_y, 0.)
        for tick in (11., 11.6):
            pose.received_s = tick
            report.update(pose=[.05, 0., 0.], odom_at=tick, match_at=tick-.02)
            self.assertEqual(trial.apply(tick, NEUTRAL, True, True, pose, wheels_stopped=True).right_y, 0.)
        with self.assertRaisesRegex(RuntimeError, 'route blocked'):
            trial.apply(11.61, NEUTRAL, True, True, pose, wheels_stopped=True)

    def test_roundtrip_rejects_start_error_and_uses_one_outbound_and_return_leg(self):
        trial = MapOriginReturn(0, (0., 0.), 12, via=(3., 0.))
        self.addCleanup(trial.close)
        sender = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.addCleanup(sender.close)

        def report(tick, x, yaw=0.):
            pose = SimpleNamespace(generation=(1, 1, 1), received_s=tick,
                                   x_mm=x*1000, y_mm=0., yaw_deg=math.degrees(yaw),
                                   vx_mps=0., vy_mps=0., yaw_rate_degps=0.)
            msg = dict(goal=[0., 0.], via=[3., 0.], generation=pose.generation,
                       pose=[x, 0., yaw], odom_pose=[x, 0., yaw],
                       odom_at=tick, match_at=tick-.015, turn_clear=True,
                       clear=True, via_clear=True, map_clearance_m=.58)
            sender.sendto(json.dumps(msg).encode(), trial.socket.getsockname())
            return pose

        with self.assertRaisesRegex(ValueError, 'start must be within'):
            trial.require_start(0., report(0., .2))

        def step(tick, x, yaw=0.):
            return trial.apply(tick, NEUTRAL, True, True, report(tick, x, yaw),
                               wheels_stopped=True)

        step(1., .04)
        step(1.6, .04)
        self.assertLess(step(2., .05).right_y, 0.)
        step(80., 2.98)
        step(80.6, 2.98)
        step(100., 2.98, math.pi)
        step(100.6, 2.98, math.pi)
        self.assertFalse(trial.outbound)
        self.assertEqual(trial.mission.goal, (0., 0.))
        step(100.7, 2.98, math.pi)
        step(101.3, 2.98, math.pi)
        self.assertLess(step(102., 2.96, math.pi).right_y, 0.)
        step(150., .02, math.pi)
        step(150.6, .02, math.pi)
        step(175., .02)
        self.assertEqual(step(175.6, .02), "done")
