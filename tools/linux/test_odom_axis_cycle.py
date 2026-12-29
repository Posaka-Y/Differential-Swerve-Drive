"""No hardware access. Exercise the same grounded state machine as the mini PC."""
from dataclasses import dataclass
import json
import math
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import float_profile
from float_profile import FloatProfile, FloatStop
from trajectory_follower import TrajectoryStop
from odom_axis_cycle import (compile_cycle, cycle_profile_class, install, plan, speed_plan, SPEED_ACCEL,
                             CHECKPOINT_MM, DISTANCE_M)


@dataclass
class Neutral:
    neutral: bool = True
    options: bool = False
    deadman: bool = False
    left_x: float = 0.
    left_y: float = 0.
    right_x: float = 0.
    right_y: float = 0.
    dpad_x: int = 0
    dpad_y: int = 0


def pose(x=0., y=0., yaw=0., vx=0., vy=0.):
    return SimpleNamespace(x_mm=x, y_mm=y, yaw_deg=yaw, vx_mps=vx, vy_mps=vy,
                           yaw_rate_degps=0., validity=63)


def simulate(dt=.0135, check_twist=None, cap=85):
    steps, follower = compile_cycle(plan() if cap == 85 else speed_plan(cap), cap, True)
    events = []
    profile = cycle_profile_class(FloatProfile)(
        steps, cap, lambda e, **v: events.append((e, tick, v)),
        grounded=True, trajectory_follower=follower)
    origin = pose(145., -300., -65.)
    sample = origin
    c, s = math.cos(math.radians(origin.yaw_deg)), math.sin(math.radians(origin.yaw_deg))
    for k in range(math.ceil(40/dt)):
        tick = k * dt
        if profile.apply(tick, Neutral(), True, True, sample) == 'done':
            break
        twist = profile.active_twist()
        if steps[profile.index]['kind'] == 'rest':
            expected = (0., 0., 0.) if cap != 85 and profile.index == 2 else None
            if twist != expected:
                raise AssertionError("unexpected command during rest")
        vx, vy, omega = twist or (0., 0., 0.)
        if check_twist:
            check_twist(vx, vy, omega, dt)
        sample = pose(sample.x_mm + dt*1000*(vx*c - vy*s), sample.y_mm + dt*1000*(vy*c + vx*s),
                      sample.yaw_deg + math.degrees(omega)*dt, vx, vy)
    return events, math.hypot(sample.x_mm-origin.x_mm, sample.y_mm-origin.y_mm)


class AxisTest(unittest.TestCase):
    def test_dedicated_runner_reads_a_single_plan_once(self):
        with tempfile.TemporaryDirectory() as tmp, patch.multiple(
                float_profile, FloatProfile=FloatProfile, load_profile=float_profile.load_profile,
                load_trajectory_follower=float_profile.load_trajectory_follower):
            path = Path(tmp)/"plan.json"
            path.write_text(json.dumps(plan()))
            install()
            with self.assertRaises(ValueError):
                install()
            steps = float_profile.load_profile(path, 85., grounded=True)
            self.assertEqual(steps[0]["max_travel_m"], 1.)
            self.assertEqual(steps[0]["max_yaw_deg"], 10.)
            with self.assertRaises(ValueError):
                float_profile.load_trajectory_follower(path, "off")
            f = float_profile.load_trajectory_follower(path, "plan")
            self.assertEqual(len(f.summary()["legs"]), 4)
            with self.assertRaises(ValueError):
                float_profile.load_trajectory_follower(path, "plan")
            with self.assertRaises(ValueError):
                float_profile.load_profile(path, 85., grounded=True)

    def test_one_complete_cycle(self):
        for dt in (.01, .0135, .02):
            events, miss = simulate(dt)
            self.assertEqual(events[-1][0], "float_profile_done")
            self.assertEqual([v["axis"] for e, _, v in events if e == "trajectory_step_end"],
                             ["right", "left", "back", "front"])
            steps = [(t, v) for e, t, v in events if e == "float_step"]
            self.assertEqual([v["index"] for _, v in steps], list(range(9)))
            for i in (0, 2, 4, 6, 8):
                end = steps[i+1][0] if i != 8 else events[-1][1]
                self.assertGreaterEqual(end - steps[i][0], 3.)
            self.assertLess(miss, 3.)

    def test_speed_profiles(self):
        for rpm in SPEED_ACCEL:
            raw = speed_plan(rpm)
            back = raw["legs"][0]["trajectory"]["follower"]
            self.assertEqual(back["end_pos_tol_m"], .020)
            self.assertEqual(back["lead_time_s"], .055 if rpm == 300 else .035)
            self.assertEqual(back["max_pos_err_m"], .15)
            self.assertEqual(back["omega_cap_rad_s"], .15)
            self.assertEqual(raw["legs"][1]["trajectory"]["constraints"]["v_max_mps"], .20)
            self.assertEqual(raw["legs"][1]["trajectory"]["follower"]["v_cap_mps"], .24)
            if float_profile.GROUND_PLAN_HARD_MAX_M < DISTANCE_M + CHECKPOINT_MM / 1000:
                with self.assertRaises(ValueError):
                    compile_cycle(raw, rpm, True)
                continue
            events, miss = simulate(cap=rpm)
            self.assertEqual([v["axis"] for e, _, v in events if e == "trajectory_step_end"],
                             ["back", "front"])
            self.assertEqual(events[-1][0], "float_profile_done")
            self.assertLessEqual(miss, 6.)  # native terminal position tolerance
            raw["legs"][1]["trajectory"]["constraints"]["v_max_mps"] = .80
            with self.assertRaises(ValueError):
                compile_cycle(raw, rpm, True)

    def test_return_uses_original_frame_and_preserves_limits(self):
        from odom_axis_cycle import _return_to_start
        from trajectory_follower import TrajectoryFollower
        import path_planner
        raw = speed_plan(300)["legs"][1]["trajectory"]
        native = path_planner.plan_from_dict(raw)
        follower = TrajectoryFollower(native, raw["follower"])
        for yaw, turn in ((0., .562), (179.9, .6), (-67., -1.9)):
            origin = pose(120., -430., yaw)
            a = math.radians(yaw)
            for error in (-29., 0., 29.):
                dx, dy = -3850. + error, 5.
                stop = pose(origin.x_mm + dx*math.cos(a) - dy*math.sin(a),
                            origin.y_mm + dx*math.sin(a) + dy*math.cos(a),
                            math.remainder(yaw + turn, 360.))
                target = _return_to_start(follower, origin, stop)
                traj = follower.trajectory
                self.assertIs(traj.constraints, native.constraints)
                self.assertLessEqual(traj.bounds()["peak_speed_mps"], .200001)
                self.assertLessEqual(traj.duration_s + 1., 25.)
                end = traj.sample(traj.duration_s)
                b = math.radians(stop.yaw_deg)
                self.assertAlmostEqual(target["home_x_m"], end.x_m)
                self.assertAlmostEqual(target["home_y_m"], end.y_m)
                self.assertAlmostEqual(target["home_yaw_deg"], end.yaw_deg)
                self.assertAlmostEqual(stop.x_mm + 1000*(math.cos(b)*end.x_m - math.sin(b)*end.y_m),
                                       origin.x_mm)
                self.assertAlmostEqual(stop.y_mm + 1000*(math.sin(b)*end.x_m + math.cos(b)*end.y_m),
                                       origin.y_mm)
                self.assertAlmostEqual(math.remainder(stop.yaw_deg + end.yaw_deg - yaw, 360.), 0.)
        for bad in (pose(-3819.), pose(-3881.), pose(-3850., yaw=2.1), pose(3850.)):
            with self.assertRaises(TrajectoryStop):
                _return_to_start(follower, pose(), bad)

    @unittest.skipIf(float_profile.GROUND_PLAN_HARD_MAX_M < 3.88,
                     "runtime only supports shorter grounded paths")
    def test_failed_speed_checkpoint_cannot_start_return(self):
        _, follower = compile_cycle(speed_plan(300), 300, True)
        follower.start(pose())
        t = follower.followers[0].trajectory.duration_s
        missed = pose(-3829.415, -11.395, .562)
        follower.update(t+.01, missed)
        with self.assertRaises(TrajectoryStop):
            follower.update(t+1.02, missed)
        with self.assertRaises(TrajectoryStop):
            follower.start(missed)

    @unittest.skipIf(float_profile.GROUND_PLAN_HARD_MAX_M < 3.88,
                     "runtime only supports shorter grounded paths")
    def test_only_active_turnaround_holds_steering(self):
        steps, f = compile_cycle(speed_plan(450), 450, True)
        profile = cycle_profile_class(FloatProfile)(steps, 450, grounded=True, trajectory_follower=f)
        profile.apply(0., Neutral(), True, True, pose())
        self.assertIsNone(profile.active_twist())
        profile.apply(3.01, Neutral(), True, True, pose())
        t = 3.02 + f.followers[0].trajectory.duration_s
        for dt in (0., .06, .25, 1.):
            profile.apply(t+dt, Neutral(), True, True, pose(-3850.))
        self.assertEqual(profile.index, 2)
        self.assertEqual(profile.active_twist(), (0., 0., 0.))
        profile.apply(t+1.2, Neutral(), False, True, pose(-3850.))
        self.assertIsNone(profile.active_twist())
        with self.assertRaises(FloatStop):
            profile.apply(t+1.3, Neutral(deadman=True), True, True, pose(-3850.))
        self.assertIsNone(profile.active_twist())
        with self.assertRaisesRegex(FloatStop, "cycle checkpoint"):
            profile.apply(t+3.1, Neutral(), True, True, pose(-3820.9, -11.2, .517))

    def test_plan_is_fixed(self):
        for cap, grounded in ((86, True), (85, False)):
            with self.assertRaises(ValueError):
                compile_cycle(plan(), cap, grounded)
        raw = plan()
        raw['legs'][1]['trajectory']['waypoints'][1]['y_m'] = -1.
        with self.assertRaises(ValueError):
            compile_cycle(raw, 85, True)

    def test_disabled_and_operator_abort(self):
        steps, follower = compile_cycle(plan(), 85, True)
        p = FloatProfile(steps, 85, grounded=True, trajectory_follower=follower)
        p.apply(10., Neutral(), False, True, pose())
        self.assertIsNone(p.index)
        p.apply(11., Neutral(), True, True, pose())
        with self.assertRaises(FloatStop):
            p.apply(14., Neutral(deadman=True), True, True, pose())
        self.assertEqual(follower.index, -1)
        with self.assertRaises(FloatStop):
            p.apply(14., Neutral(), True, True, None)

    def test_checkpoint(self):
        for bad in (pose(y=-940.), pose(y=-1000., yaw=2.5), pose(y=-1000., vx=.02)):
            _, f = compile_cycle(plan(), 85, True)
            f.start(pose())
            f.update(4.5, pose(y=-1000.))
            f.update(4.6, pose(y=-1000.))
            self.assertTrue(f.done)
            with self.assertRaises(TrajectoryStop):
                f.start(bad)

    def test_timeout_cannot_start_return(self):
        _, follower = compile_cycle(plan(), 85, True)
        follower.start(pose())
        follower.update(4.5, pose(y=-980.))
        with self.assertRaises(TrajectoryStop):
            follower.update(5.6, pose(y=-980.))
        with self.assertRaises(TrajectoryStop):
            follower.start(pose(y=-1000.))


if __name__ == "__main__":
    unittest.main()
