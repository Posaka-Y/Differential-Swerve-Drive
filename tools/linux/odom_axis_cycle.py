"""One supervised closed odometry trial using the native RC runner.

Opt in only in the trial process, before importing canable_rc. Each subplan
still goes through the unmodified grounded loader and trajectory follower.
There is no controller, serial access, power request or retry loop here.
"""
import argparse
import json
import math
from pathlib import Path
from tempfile import TemporaryDirectory

import path_planner
from odom_cycle_plans import WHEEL_CAP_RPM, straight
from trajectory_follower import TrajectoryStop


LEGS = (("right", 0., -1.), ("left", 0., 1.),
        ("back", -.8, 0.), ("front", .8, 0.))
STRAIGHT_LEGS = (("front", .8, 0.), ("back", -.8, 0.))
STRAIGHT_KIND = "outer_straight_v1"


DISTANCE_M = 3.85
SPEED_LEGS = (("back", -DISTANCE_M, 0.), ("front", DISTANCE_M, 0.))
# Same acceleration on the short field. The 600 rpm cap is not a cruise speed.
SPEED_ACCEL = {300: .95, 450: .95, 600: .95}
SPEED_KIND = "outer_speed_v4"
CHECKPOINT_MM = 30.
CHECKPOINT_DEG = 2.


def speed_plan(cap_rpm):
    """A single high-speed reverse and a slow return, no automatic speed sweep."""
    if cap_rpm not in SPEED_ACCEL:
        raise ValueError("unknown speed stage")
    speed = cap_rpm * path_planner.V_PER_RPM
    legs = []
    for name, x, y in SPEED_LEGS:
        leg = straight(f"outer-speed-{int(cap_rpm)}-{name}", x, y, "transit", staging=True)[0]
        spec = leg["trajectory"]
        if name == "back":
            a = SPEED_ACCEL[cap_rpm]
            spec["constraints"].update(v_max_mps=speed, wheel_max_rpm=float(cap_rpm),
                                       a_acc_mps2=a, a_dec_mps2=a)
            spec["follower"].update(v_cap_mps=speed, lead_time_s=.055, end_pos_tol_m=.020)
            if cap_rpm >= 450:
                # Limit the build-up of error before low-speed corrections stall.
                # Retain the normal position, yaw, speed and settling checks.
                spec["follower"].update(kp_xy=2.5, kp_yaw=3.25, lead_time_s=.035)
        else:
            # The straight return is re-solved once, at rest. Use the same
            # spatial step for the preflight and the measured return.
            spec["ds_m"] = .04
            leg["max_travel_m"] = DISTANCE_M + CHECKPOINT_MM / 1000.
        spec["constraints"]["omega_max_rad_s"] = .15
        spec["follower"]["omega_cap_rad_s"] = .15
        t = path_planner.plan_from_dict(spec)
        leg["steps"][1]["seconds"] = math.ceil(t.duration_s + 4.)
        legs.append(leg)
    return dict(kind=SPEED_KIND, rpm=int(cap_rpm), return_to="f405_start",
                turnaround="zero_twist_hold_steering", legs=legs)


def plan():
    return dict(kind="outer_axis_v1", legs=[
        straight("outer-test-" + name, x, y, "measurement")[0]
        for name, x, y in LEGS
    ])


def straight_plan():
    legs = []
    for name, x, y in STRAIGHT_LEGS:
        leg = straight("outer-straight-" + name, x, y, "measurement")[0]
        spec = leg["trajectory"]
        # Give headroom under 85 rpm cap with upper body installed
        spec["constraints"].update(v_max_mps=0.20, a_acc_mps2=0.25, a_dec_mps2=0.25)
        spec["follower"].update(end_pos_tol_m=0.015)
        t = path_planner.plan_from_dict(spec)
        leg["steps"][1]["seconds"] = math.ceil(t.duration_s + 6.)
        legs.append(leg)
    return dict(kind=STRAIGHT_KIND, legs=legs)


def _return_to_start(follower, origin, pose):
    """Same native planner and slow limits, in the stopped robot's frame."""
    a = math.radians(pose.yaw_deg)
    dx = (origin.x_mm - pose.x_mm) / 1000.
    dy = (origin.y_mm - pose.y_mm) / 1000.
    x = math.cos(a) * dx + math.sin(a) * dy
    y = -math.sin(a) * dx + math.cos(a) * dy
    yaw = math.remainder(origin.yaw_deg - pose.yaw_deg, 360.)
    if (x <= 0. or abs(math.hypot(x, y) - DISTANCE_M) > CHECKPOINT_MM / 1000. + 1e-9
            or abs(yaw) > CHECKPOINT_DEG):
        raise TrajectoryStop("measured return outside checkpoint bounds")
    template = follower.trajectory
    trajectory = path_planner.TimeOptimalTrajectory(
        [path_planner.Waypoint(0., 0., 0.), path_planner.Waypoint(x, y, yaw)],
        constraints=template.constraints, ds_m=template.ds_m)
    if not 0. < trajectory.duration_s <= 21.:
        raise TrajectoryStop("measured return outside time budget")
    follower.trajectory = trajectory
    return dict(home_x_m=x, home_y_m=y, home_yaw_deg=yaw)


class CycleFollower:
    """Advance once per native trajectory start. Never restart an ended leg."""

    def __init__(self, followers, legs, kind):
        self.legs = legs
        self.kind = kind
        self.followers = followers
        self.index = -1
        self.origin = None
        self.done = False
        self.last = {}
        self.target = {}

    def summary(self):
        return dict(mode="on", cycle=self.kind, legs=[
            dict(axis=name, **f.summary()) for (name, _, _), f in zip(self.legs, self.followers)
        ])

    def start(self, pose):
        if self.index + 1 >= len(self.legs) or (self.index >= 0 and not self.done):
            raise TrajectoryStop("unexpected cycle transition")
        if (pose is None or (pose.validity & 7) != 7
                or not all(map(math.isfinite, (pose.x_mm, pose.y_mm, pose.yaw_deg,
                                               pose.vx_mps, pose.vy_mps, pose.yaw_rate_degps)))
                or math.hypot(pose.vx_mps, pose.vy_mps) >= .005
                or abs(pose.yaw_rate_degps) >= 2.):
            raise TrajectoryStop("cycle requires a stationary valid pose")
        if self.origin is None:
            self.origin = pose
        # Check each rest in the original frame before resetting the local
        # follower. A new local origin must not hide drift at an intermediate A.
        x = sum(dx for _, dx, _ in self.legs[:self.index + 1])
        y = sum(dy for _, _, dy in self.legs[:self.index + 1])
        a = math.radians(self.origin.yaw_deg)
        dx = pose.x_mm - self.origin.x_mm - 1000 * (x * math.cos(a) - y * math.sin(a))
        dy = pose.y_mm - self.origin.y_mm - 1000 * (x * math.sin(a) + y * math.cos(a))
        if (math.hypot(dx, dy) > CHECKPOINT_MM
                or abs(math.remainder(pose.yaw_deg - self.origin.yaw_deg, 360.)) > CHECKPOINT_DEG):
            raise TrajectoryStop("cycle checkpoint outside 30 mm / 2 deg")
        self.index += 1
        self.done = False
        self.last = {}
        follower = self.followers[self.index]
        if self.kind == SPEED_KIND and self.index == 1:
            self.target = _return_to_start(follower, self.origin, pose)
        follower.start(pose)

    def update(self, elapsed_s, pose):
        if self.index < 0 or self.done:
            raise TrajectoryStop("inactive axis leg")
        follower = self.followers[self.index]
        twist = follower.update(elapsed_s, pose)
        self.last = dict(follower.last, axis=self.legs[self.index][0], **self.target)
        if follower.done:
            # Native done also covers settling timeout. Only accept the hold.
            since = follower._in_tol_since_s
            if since is None or elapsed_s - since < follower.cfg["end_settle_s"]:
                raise TrajectoryStop("axis leg did not settle")
            self.done = True
        return twist


def _readers():
    # Plan generation on the analysis PC does not require the RC runtime.
    import float_profile as native
    return native.load_profile, native.load_trajectory_follower


def compile_cycle(raw, cap_rpm, grounded, *, readers=None):
    """Accept only the fixed, individually checked plans, once, in order."""
    if cap_rpm == WHEEL_CAP_RPM and raw.get("kind") == STRAIGHT_KIND:
        expected, geometry = straight_plan(), STRAIGHT_LEGS
    elif cap_rpm == WHEEL_CAP_RPM:
        expected, geometry = plan(), LEGS
    else:
        expected, geometry = speed_plan(cap_rpm), SPEED_LEGS
    if not grounded or raw != expected:
        raise ValueError("expected the fixed grounded cycle for this wheel cap")
    read_steps, read_follower = readers or _readers()
    steps, followers = [], []
    with TemporaryDirectory() as tmp:
        path = Path(tmp) / "leg.json"
        for leg in raw["legs"]:
            path.write_text(json.dumps(leg), encoding="utf-8")
            leg_cap = leg["trajectory"]["constraints"]["wheel_max_rpm"]
            before, move, after = read_steps(path, min(leg_cap, cap_rpm), grounded=True)
            follower = read_follower(path, "plan")
            if (follower.mode != "on" or move["kind"] != "trajectory"
                    or any(r["kind"] != "rest" or r["seconds"] != 3. for r in (before, after))):
                raise ValueError("expected rest / closed-loop trajectory / rest")
            if not steps:
                steps.append(before)
            steps.extend([move, after])
            followers.append(follower)
    # The first native bound encloses every checkpoint in both closed plans.
    return steps, CycleFollower(followers, geometry, expected["kind"])


def cycle_profile_class(base):
    """Select the existing RC zero-twist hold only at the speed turnaround.

    None would switch the RC bridge to parallel steering. That moves the
    steering references back to their waiting angles even with zero wheel rpm.
    The native profile remains responsible for the actual three-second rest,
    operator input, pose bounds and all transitions.
    """
    class CycleProfile(base):
        _hold = False

        def apply(self, tick, real, armed, aligned, pose, steer_deg=None):
            self._hold = False
            result = super().apply(tick, real, armed, aligned, pose, steer_deg)
            f = self.trajectory_follower
            self._hold = bool(
                armed and aligned and self.grounded and self.index == 2
                and isinstance(f, CycleFollower) and f.kind == SPEED_KIND
                and f.index == 0 and f.done and self.steps[self.index]["kind"] == "rest"
            )
            return result

        def active_twist(self):
            return (0., 0., 0.) if self._hold else super().active_twist()

    return CycleProfile


def install():
    """Bind the cycle readers and profile in a dedicated single-use process."""
    import float_profile as native
    readers = _readers()
    if readers[0].__module__ == __name__:
        raise ValueError("cycle readers already installed")
    pending = {}

    def load_profile(spec, cap_rpm, grounded=False):
        if pending:
            raise ValueError("cycle already loaded")
        raw = json.loads(Path(spec).read_text(encoding="utf-8"))
        steps, pending[spec] = compile_cycle(raw, cap_rpm, grounded, readers=readers)
        return steps

    def load_follower(spec, mode_override=None):
        if mode_override not in (None, "plan", "on") or spec not in pending:
            raise ValueError("expected previously validated closed-loop cycle")
        follower = pending[spec]
        pending[spec] = None
        if follower is None:
            raise ValueError("cycle already consumed")
        return follower

    native.load_profile = load_profile
    native.load_trajectory_follower = load_follower
    native.FloatProfile = cycle_profile_class(native.FloatProfile)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--speed-rpm", type=int, choices=SPEED_ACCEL)
    parser.add_argument("--straight", action="store_true")
    args = parser.parse_args()
    if args.speed_rpm:
        out = speed_plan(args.speed_rpm)
    elif args.straight:
        out = straight_plan()
    else:
        out = plan()
    print(json.dumps(out, indent=2))
