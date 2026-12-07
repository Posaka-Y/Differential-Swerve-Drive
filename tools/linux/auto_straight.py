"""Automatic straight round trips with parameter changes and collision guards.

Used by canable_rc.py --auto-plan (Central V2 straight roundtrip mode). The
human starts excitation with Options and supervises; DualSense Circle (remote)
and the hardware E-stop stop everything. This module only *synthesizes* the
operator's R1 + right stick for each leg and raises GuardStop on any doubt; the
runner turns every exception into STOP + power off and never restarts by itself.

Plan JSON:
{
  "dwell_s": 3.0,                       # stationary time before each leg
  "trials": [
    {"name": "pi-base", "wheel_rpm": 30, "leg_m": 0.8,
     "hold": {"kp": 1.0, "ki": 0.5, "max_ratio": 0.2, "tau_s": 0.25}},
    ...
  ]
}
Each trial: out leg (body +X) of leg_m, stop, back to the session origin, stop.
Leg length is cut to the LiDAR free path minus front_stop_m at the start of the trial.
"""
import hashlib
import json
import math
from bisect import bisect_right
from collections import deque
from dataclasses import dataclass, replace
from pathlib import Path

from straight_lateral_control import lateral_steer_offset_deg
from straight_speed_ramp import distance_rpm, ramp_timeout_allowance
from odom_feedback import STALE_S, XY_VALID

WHEEL_RADIUS_M = 0.0325
MAX_LEG_M = 5.5               # plain straight legs on the 6 m course (cut to LiDAR clearance at start)
WALL_PROFILE_MAX_RPM = 20.0
WALL_COURSE_MAX_RPM = 60.0
WALL_PROFILE_MAX_STEER_DEG = 3.0
WALL_PROFILE_START_TOLERANCE_M = 0.03
COURSE_YAW_INNOVATION_DEG = 3.0
COURSE_OBSERVATION_TAU_S = 0.35
COURSE_WALL_HOLD_S = 0.10
RETURN_REALIGN_RPM = 5.0
RETURN_REALIGN_ALONG_M = 0.025
RETURN_REALIGN_TARGET_M = 0.008
RETURN_REALIGN_TOLERANCE_M = 0.012
RETURN_REALIGN_TIMEOUT_S = 12.0
RETURN_MAX_RPM = 40.0
RETURN_APPROACH_RPM = 10.0
RETURN_BRAKE_M = 0.60
RETURN_APPROACH_M = 0.30


def controller_fingerprint():
    root = Path(__file__).resolve().parents[2]
    files = [
        'tools/linux/auto_straight.py', 'tools/linux/straight_speed_ramp.py',
        'tools/linux/straight_lateral_control.py', 'tools/linux/canable_rc.py',
        'tools/linux/odom_feedback.py', 'tools/linux/central_v2_rc.py',
        'central_firmware/build/canable-rc/libcanable_rc_bridge.so',
    ]
    digest = hashlib.sha256()
    for relative in files:
        digest.update(relative.encode())
        digest.update(hashlib.sha256((root / relative).read_bytes()).digest())
    return digest.hexdigest()


class GuardStop(RuntimeError):
    pass


@dataclass
class Limits:
    front_stop_m: float          # stop when the corridor return ahead of the laser is nearer than this
    max_rpm: float               # runner's --central-v2-wheel-rpm
    lateral_m: float = 0.08
    yaw_deg: float = 5.0
    overrun_m: float = 0.05      # beyond the leg end or behind the origin
    wall_approach_m: float = 0.10
    lidar_stale_s: float = 0.25
    wall_lost_s: float = 0.5
    min_leg_m: float = 0.30
    leg_timeout_margin_s: float = 3.0
    right_wall_rotation_clear_m: float | None = None
    right_wall_restore_m: float = 0.05
    right_wall_align_deg: float = 0.6
    stop_lead_m: float = 0.005   # command zero this far before the target (decel < 2 mm at 40 rpm)
    right_wall_target_normal_deg: float = -90.0
    right_wall_target_distance_m: float | None = None

    def minimum_for_leg(self, planned_m):
        if planned_m == 0.20 and self.max_rpm <= 10:
            return min(self.min_leg_m, 0.20)
        return self.min_leg_m


def validate_wall_profile(profile, leg_m, *, key='right_wall_profile_m', bounds=(0.3, 6.0)):
    """Validate a sampled right-wall observation along the surveyed straight line."""
    if not isinstance(profile, list) or len(profile) < 2:
        raise ValueError(f'{key} requires at least two points')
    previous = -1.0
    for point in profile:
        if not isinstance(point, list) or len(point) != 2 or not all(
                type(v) in (int, float) and math.isfinite(v) for v in point):
            raise ValueError(f'{key} points must be finite [along_m, value] pairs')
        along, value = point
        if not previous < along <= MAX_LEG_M or not bounds[0] <= value <= bounds[1]:
            raise ValueError(f'{key} positions must increase and values must be within {bounds}')
        previous = along
    if profile[0][0] != 0 or previous < leg_m:
        raise ValueError(f'{key} must cover the leg starting at 0 m')


def wall_profile_value(profile, along):
    index = bisect_right(profile, along, key=lambda point: point[0])
    if index == 0 or index == len(profile):
        return profile[0 if index == 0 else -1][1]
    start, end = profile[index - 1], profile[index]
    fraction = (along - start[0]) / (end[0] - start[0])
    return start[1] + fraction * (end[1] - start[1])


def right_wall_distance(lidar):
    distance = lidar.get('wall0_d_m')
    normal = lidar.get('right_wall_normal_deg')
    if (distance is None or not math.isfinite(distance) or distance <= 0 or
            normal is None or not math.isfinite(normal) or
            abs(math.remainder(normal + 90.0, 360.0)) > 15.0):
        raise GuardStop('right wall unavailable for lateral correction')
    return distance


class WallCourse:
    """Fixed course frame and slow LiDAR corrections to the continuous F405 pose."""

    def __init__(self, distance_profile, normal_profile, mount_xy=(0., 0.), *, align_observation_time=False):
        self.mount_xy = mount_xy
        self.distance_profile = distance_profile
        self.normal_profile = normal_profile
        self.origin = None
        self.scan_at = None
        self.missing_scan_at = None
        self.lateral_bias_m = 0.0
        self.yaw_bias_deg = 0.0
        self.wall_receive_skew_s = None
        # Only the opt-in estimator keeps a short history of runner snapshots.
        self.poses = deque() if align_observation_time else None

    def remember(self, pose):
        if self.poses is None:
            return
        if self.poses and self.poses[-1].generation != pose.generation:
            self.poses.clear()
        if not self.poses or pose.received_s > self.poses[-1].received_s:
            self.poses.append(pose)
            while pose.received_s - self.poses[0].received_s > 2 * STALE_S:
                self.poses.popleft()

    def pose_at_scan(self, pose, stamp):
        if self.poses is None:
            return pose
        after = None
        for sample in reversed(self.poses):
            if sample.received_s > stamp:
                after = sample
                continue
            age = stamp - sample.received_s
            if age > STALE_S:
                break
            if age == 0 or after is None or after.received_s - sample.received_s > STALE_S:
                return sample
            fraction = age / (after.received_s - sample.received_s)
            return replace(sample, received_s=stamp,
                           x_mm=sample.x_mm + fraction * (after.x_mm - sample.x_mm),
                           y_mm=sample.y_mm + fraction * (after.y_mm - sample.y_mm),
                           yaw_deg=sample.yaw_deg + fraction * math.remainder(after.yaw_deg - sample.yaw_deg, 360.0))
        raise GuardStop('no fresh F405 pose at right wall receive time')

    def observe(self, along, lidar):
        distance = right_wall_distance(lidar or {})
        normal = wall_profile_value(self.normal_profile, along)
        observed = math.radians(lidar['right_wall_normal_deg'])
        nx, ny = math.cos(math.radians(normal)), math.sin(math.radians(normal))
        # Remove the distance change from rotation of the laser about the chassis center.
        x, y = self.mount_xy
        lever = x * (math.cos(observed) - nx) + y * (math.sin(observed) - ny)
        lateral = (distance - wall_profile_value(self.distance_profile, along) + lever) / -ny
        return lateral, math.remainder(normal - lidar['right_wall_normal_deg'], 360.0)

    def start_error(self, lidar, yaw_tolerance_deg):
        lateral, yaw = self.observe(0.0, lidar)
        if abs(lateral) > WALL_PROFILE_START_TOLERANCE_M or abs(yaw) > yaw_tolerance_deg:
            raise GuardStop(f'start differs from surveyed course: lateral {lateral:.3f} m, yaw {yaw:.2f} deg')
        return lateral, yaw

    def start(self, pose, lidar, yaw_tolerance_deg):
        lateral, yaw = self.start_error(lidar, yaw_tolerance_deg)
        self.origin = (pose.x_mm / 1000, pose.y_mm / 1000, pose.yaw_deg - yaw)
        self.lateral_bias_m = lateral
        self.scan_at = lidar['t']
        self.missing_scan_at = None
        return lateral, yaw

    def offset(self, pose):
        along, lateral, yaw = body_offset(self.origin, pose)
        return along, lateral + self.lateral_bias_m, math.remainder(yaw + self.yaw_bias_deg, 360.0)

    def heading_feedback(self, pose):
        """Use fused yaw with the fixed course heading and the F405 gyro rate."""
        return replace(pose, yaw_deg=pose.yaw_deg + self.yaw_bias_deg), self.origin[2]

    def update(self, pose, lidar, limits, *, tick=None):
        stamp = lidar['t']
        now = stamp if tick is None else tick
        hold_s = min(COURSE_WALL_HOLD_S, limits.lidar_stale_s, limits.wall_lost_s)
        if self.missing_scan_at is not None and now - self.scan_at >= hold_s:
            raise GuardStop('right wall did not recover within the course hold time')
        if stamp <= self.scan_at or (self.missing_scan_at is not None and stamp <= self.missing_scan_at):
            return
        if (self.poses is not None and lidar.get('wall0_d_m', False) is None
                and lidar.get('right_wall_normal_deg', False) is None):
            if self.missing_scan_at is not None:
                raise GuardStop('right wall unavailable in two consecutive course scans')
            if now - self.scan_at >= hold_s:
                raise GuardStop('right wall observation too old to hold')
            self.missing_scan_at = stamp
            return
        matched_pose = self.pose_at_scan(pose, stamp)
        along, lateral, yaw = self.offset(matched_pose)
        measured_lateral, measured_yaw = self.observe(along, lidar)
        yaw_delta = math.remainder(measured_yaw - yaw, 360.0)
        if abs(yaw_delta) > COURSE_YAW_INNOVATION_DEG:
            raise GuardStop(f'right wall heading disagrees with course estimate by {yaw_delta:.2f} deg')
        if abs(measured_lateral) > limits.lateral_m:
            raise GuardStop(f'LiDAR lateral deviation {measured_lateral:.3f} m')
        dt = min(stamp - self.scan_at, limits.lidar_stale_s)
        weight = -math.expm1(-dt / COURSE_OBSERVATION_TAU_S)
        self.lateral_bias_m += weight * (measured_lateral - lateral)
        self.yaw_bias_deg += weight * yaw_delta
        self.scan_at = stamp
        self.missing_scan_at = None
        self.wall_receive_skew_s = matched_pose.received_s - self.scan_at
        return measured_lateral - lateral, yaw_delta, self.wall_receive_skew_s


def load_plan(path, limits):
    with open(path) as f:
        plan = json.load(f)
    trials = plan.get('trials')
    if plan.get('mode') == 'ground_steer':
        if (set(plan) != {'mode', 'configuration', 'name', 'amplitude_deg'} or
                plan['amplitude_deg'] not in (15, 45) or limits.max_rpm > 10):
            raise ValueError('ground_steer requires a named 15 or 45 degree test and cap <= 10 rpm')
        return dict(plan, trials=[dict(name=plan['name'])])
    mount = plan.get('lidar_mount_xy_m', [0., 0.])
    if not isinstance(mount, list) or len(mount) != 2 or not all(
            type(v) in (int, float) and math.isfinite(v) for v in mount):
        raise ValueError('lidar_mount_xy_m requires finite [forward_m, left_m]')
    if not isinstance(trials, list) or not trials:
        raise ValueError('plan needs a non-empty "trials" list')
    realign = plan.get('return_realign', False)
    timed_fusion = plan.get('course_fusion_time_aligned', False)
    if type(realign) is not bool:
        raise ValueError('return_realign must be true or false')
    if type(timed_fusion) is not bool:
        raise ValueError('course_fusion_time_aligned must be true or false')
    for k, t in enumerate(trials):
        if type(t.get('soft_start_stop', False)) is not bool:
            raise ValueError('soft_start_stop must be true or false')
        rpm, leg = t.get('wheel_rpm'), t.get('leg_m')
        if not isinstance(rpm, (int, float)) or not 5 <= rpm <= limits.max_rpm:
            raise ValueError(f'trial {k}: wheel_rpm must be in [5, {limits.max_rpm}]')
        if 'launch_rpm_s' in t:
            rate = t['launch_rpm_s']
            if type(rate) not in (int, float) or not math.isfinite(rate) or rate <= 0:
                raise ValueError(f'trial {k}: launch_rpm_s must be finite and positive')
        if 'return_wheel_rpm' in t:
            return_rpm = t['return_wheel_rpm']
            return_cap = min(rpm, RETURN_MAX_RPM)
            if type(return_rpm) not in (int, float) or not 5 <= return_rpm <= return_cap:
                raise ValueError(f'trial {k}: return_wheel_rpm must be in [5, {return_cap:g}]')
        # 2026-11-22: the 6 m linear course allows long plain legs; right-wall maneuvers keep 1.5 m.
        max_leg = 1.5 if limits.right_wall_rotation_clear_m is not None else MAX_LEG_M
        minimum = limits.minimum_for_leg(leg)
        if not isinstance(leg, (int, float)) or not minimum <= leg <= max_leg:
            raise ValueError(f'trial {k}: leg_m must be in [{minimum}, {max_leg}]')
        lateral_kp = t.get("lateral_kp_deg_per_m", 0.0)
        if not isinstance(lateral_kp, (int, float)) or not 0 <= lateral_kp <= 250:
            raise ValueError(f"trial {k}: lateral_kp_deg_per_m must be in [0, 250]")
        if 'right_wall_profile_m' in t:
            validate_wall_profile(t['right_wall_profile_m'], leg)
            profile_cap = WALL_COURSE_MAX_RPM if realign and 'right_wall_normal_profile_deg' in t else WALL_PROFILE_MAX_RPM
            if not 0 < lateral_kp or rpm > profile_cap or limits.right_wall_rotation_clear_m is not None:
                raise ValueError(f'right-wall profile requires positive lateral gain, at most {profile_cap:g} rpm, and a straight-only plan')
        if 'right_wall_normal_profile_deg' in t:
            if 'right_wall_profile_m' not in t:
                raise ValueError('right-wall normal profile requires a surveyed distance profile')
            validate_wall_profile(t['right_wall_normal_profile_deg'], leg,
                                  key='right_wall_normal_profile_deg', bounds=(-105.0, -75.0))
        h = t.get('hold') or {}
        for key in ('kp', 'ki', 'max_ratio', 'tau_s'):
            if not isinstance(h.get(key), (int, float)):
                raise ValueError(f'trial {k}: hold.{key} required')
        # Optional (2026-11-20): inner yaw-rate loop and learned feedforward. Absent = off;
        # ff_init absent keeps the ratio learned so far in this session (0 at start).
        for key, hi in (('rate_kr', 2.0), ('ff_learn_per_s', 2.0)):
            v = h.get(key, 0.0)
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not 0 <= v <= hi:
                raise ValueError(f'trial {k}: hold.{key} must be in [0, {hi}]')
        ff = h.get('ff_init')
        if ff is not None and (isinstance(ff, bool) or not isinstance(ff, (int, float)) or abs(ff) > 0.15):
            raise ValueError(f'trial {k}: hold.ff_init must be within +-0.15')
        t.setdefault('name', f'trial{k}')
    course = next((t for t in trials if 'right_wall_normal_profile_deg' in t), None)
    if realign and course is None:
        raise ValueError('return_realign requires surveyed right-wall distance and normal profiles')
    if timed_fusion and course is None:
        raise ValueError('course_fusion_time_aligned requires surveyed right-wall distance and normal profiles')
    if course is not None and any(
            t.get(key) != course[key] for t in trials
            for key in ('right_wall_profile_m', 'right_wall_normal_profile_deg')):
        raise ValueError('all trials in a surveyed-course session must share the same right-wall profiles')
    repeat = plan.pop('repeat', 1)
    if type(repeat) is not int or not 1 <= repeat <= 10:
        raise ValueError('plan repeat must be an integer in [1, 10]')
    if repeat > 1:
        plan['trials'] = [
            dict(trial, name=f"{trial['name']}-r{index:02d}")
            for index in range(1, repeat + 1) for trial in trials
        ]
    dwell = plan.get('dwell_s', 3.0)
    if not 2.0 <= dwell <= 10.0:
        raise ValueError('dwell_s must be in [2, 10]')
    plan['dwell_s'] = dwell
    return plan


def body_offset(origin, pose):
    """(along, lateral, dyaw_deg) of pose relative to the origin pose, in the origin body frame."""
    x0, y0, yaw0 = origin
    dx, dy = pose.x_mm / 1000 - x0, pose.y_mm / 1000 - y0
    c, s = math.cos(math.radians(yaw0)), math.sin(math.radians(yaw0))
    return c * dx + s * dy, -s * dx + c * dy, (pose.yaw_deg - yaw0 + 180) % 360 - 180


@dataclass
class ReturnSpeed:
    cruise_rpm: float
    remaining_m: float

    @property
    def approach_rpm(self):
        return min(self.cruise_rpm, RETURN_APPROACH_RPM)

    def travel_s(self):
        slow_m = min(self.remaining_m, RETURN_BRAKE_M)
        mps_per_rpm = 2 * math.pi * WHEEL_RADIUS_M / (60 * 1.1)
        return ((self.remaining_m - slow_m) / self.cruise_rpm +
                slow_m / self.approach_rpm) / mps_per_rpm

    def demand(self, remaining_m):
        self.remaining_m = min(self.remaining_m, remaining_m)
        fraction = max(0.0, min(1.0, (self.remaining_m - RETURN_APPROACH_M)
                                / (RETURN_BRAKE_M - RETURN_APPROACH_M)))
        return self.approach_rpm + fraction * (self.cruise_rpm - self.approach_rpm)


class AutoStraight:
    def __init__(self, plan, limits, set_hold, event, *, position_right=False, set_hold_ext=None,
                 outbound_only=False, prepare_forward=False, alignment_only=False, start_reference=None):
        self.plan, self.lim, self.set_hold, self.event = plan, limits, set_hold, event
        self.set_hold_ext = set_hold_ext
        self.position_right = position_right
        self.outbound_only = outbound_only
        self.prepare_forward = prepare_forward
        self.alignment_only = alignment_only
        self.start_reference = start_reference
        self.start_lateral_aligned = False
        self.setup_origin = None
        self.setup_aligned_since = None
        self.wall_align_retries = 0
        self.clearance_key = "right_clear_m" if position_right else "forward_clear_m"
        self.k = 0
        self.phase = 'wait_armed'
        self.since = None
        self.origin = None
        first = plan['trials'][0]
        self.course = (WallCourse(first['right_wall_profile_m'], first['right_wall_normal_profile_deg'],
                                  plan.get('lidar_mount_xy_m', (0., 0.)),
                                  align_observation_time=plan.get('course_fusion_time_aligned', False))
                       if 'right_wall_normal_profile_deg' in first else None)
        self.leg_m = None
        self.leg_started = None
        self.return_speed = None
        self.leg_duration_s = None
        self.realign_direction = None
        self.realign_start_lateral_m = None
        self.realign_stationary_at = None
        self.wall_d0 = None
        self.last_clear_forward_scan = None
        self.pending_forward_edge_scan = None
        self.wall_missing_since = None
        self.wall_gap_since = None
        self.rpm = 0.0
        self.options_released = False
        self.wall_maneuver_origin = None
        self.wall_maneuver_started = None
        self.wall_lock_since = None
        self.wall_deadman_since = None
        self.spin_sign = None
        self.spin_motion_at = None

    @property
    def trial(self):
        return self.plan['trials'][self.k]

    def _enter(self, phase, tick, **info):
        self.phase, self.since = phase, tick
        self.event('auto_phase', phase=phase, trial=self.k, trial_name=self.trial['name'] if self.k < len(self.plan['trials']) else None, **info)

    def check_operator(self, snap):
        """The human only supervises: any stick/R1 use, or Options pressed again after the
        energizing press was released, aborts the automatic run."""
        if not snap.options:
            self.options_released = True
        if snap.deadman or not snap.neutral or (snap.options and self.options_released):
            raise GuardStop('DualSense moved during automatic run')

    def check_forward_obstacle(self, tick, lidar):
        """Give a newly occupied strip at the corridor edge one fresh scan to clear."""
        stamp = lidar['t']
        clear = lidar.get('forward_clear_m')
        threshold = self.lim.front_stop_m
        pending = self.pending_forward_edge_scan
        first_clear = self.last_clear_forward_scan
        confirmation_s = 0.050
        occupied = clear is not None and clear < threshold

        if pending is not None:
            if tick - pending >= confirmation_s:
                raise GuardStop('forward edge confirmation scan overdue')
            if stamp <= pending:
                return
            if clear is None or not math.isfinite(clear):
                raise GuardStop('forward edge confirmation has no valid clearance')
            if occupied:
                raise GuardStop(f'forward edge obstacle confirmed at {clear:.3f} m')
            self.event('forward_edge_return_cleared', scan_t=pending, next_scan_t=stamp)
            self.pending_forward_edge_scan = None

        if not occupied:
            # A clear scan must contain a valid in-corridor return.
            self.last_clear_forward_scan = stamp if clear is not None and math.isfinite(clear) else None
            return

        inner = lidar.get('forward_inner_clear_m')
        if ('forward_inner_clear_m' in lidar and (inner is None or inner >= threshold)
                and first_clear is not None and 0 < stamp - first_clear <= confirmation_s
                and tick - stamp < confirmation_s):
            self.pending_forward_edge_scan = stamp
            self.last_clear_forward_scan = None
            return
        raise GuardStop(f'obstacle ahead at {clear:.3f} m')

    def check_lidar(self, tick, lidar, moving_out):
        if lidar is None or tick - lidar['t'] > self.lim.lidar_stale_s:
            raise GuardStop('LiDAR guard data stale')
        d = lidar.get('wall0_d_m')
        if d is None:
            if self.wall_missing_since is None:
                self.wall_missing_since = tick
            elif tick - self.wall_missing_since > self.lim.wall_lost_s:
                raise GuardStop('wall lost')
        else:
            self.wall_missing_since = None
            if self.wall_d0 is None:
                self.wall_d0 = d
            elif self.lim.right_wall_rotation_clear_m is None and d < self.wall_d0 - self.lim.wall_approach_m:
                raise GuardStop(f'approaching the wall: {d:.3f} m (start {self.wall_d0:.3f} m)')
        if self.position_right and self.clearance_key not in lidar:
            raise GuardStop('right LiDAR clearance missing')
        clear = lidar.get(self.clearance_key)
        if moving_out and not self.position_right:
            self.check_forward_obstacle(tick, lidar)
        elif moving_out and clear is not None and clear < self.lim.front_stop_m:
            raise GuardStop(f'obstacle in travel direction at {clear:.3f} m')
        else:
            self.last_clear_forward_scan = None
            self.pending_forward_edge_scan = None

    def lateral_steer_deg(self, pose, direction, lidar=None):
        """Wheel heading offset toward the fixed start line in either travel direction."""
        kp = self.trial.get('lateral_kp_deg_per_m', 0.0)
        if kp == 0.0:
            return 0.0
        if self.course is not None:
            _, lateral, yaw = self.course.offset(pose)
            steer = -yaw - direction * kp * lateral
            return max(-WALL_PROFILE_MAX_STEER_DEG, min(WALL_PROFILE_MAX_STEER_DEG, steer))
        along, lateral, _ = body_offset(self.origin, pose)
        cap = 6.0
        profile = self.trial.get('right_wall_profile_m')
        if profile is not None:
            lateral = right_wall_distance(lidar or {}) - wall_profile_value(profile, along)
            cap = WALL_PROFILE_MAX_STEER_DEG
        return lateral_steer_offset_deg(direction * lateral, kp, cap)

    def check_pose(self, pose):
        along, lateral, dyaw = (self.course.offset(pose) if self.course is not None else
                                body_offset(self.origin, pose))
        if self.position_right:
            along, lateral = -lateral, along
            if along < -0.02 or abs(lateral) > 0.025:
                raise GuardStop("unexpected direction during right positioning")
        if along > (self.leg_m or 0) + self.lim.overrun_m or along < -self.lim.overrun_m:
            raise GuardStop(f'travel out of range: {along:.3f} m')
        if abs(lateral) > self.lim.lateral_m:
            raise GuardStop(f'lateral deviation {lateral:.3f} m')
        if abs(dyaw) > self.lim.yaw_deg:
            raise GuardStop(f'yaw deviation {dyaw:.2f} deg')
        return along

    @property
    def wall_motion(self):
        if self.phase == 'origin_realign':
            return self.realign_direction
        return {'wall_align': 'spin', 'wall_restore': 'left',
                'forward_setup': 'forward_setup', 'forward_setup_post_wall': 'forward_setup'}.get(self.phase)

    def _begin_forward_setup(self, phase, tick):
        self.setup_origin = None
        self.setup_aligned_since = None
        self._enter(phase, tick)

    def _forward_setup(self, tick, neutral, pose, stationary, steer_deg):
        if tick - self.since > 8:
            raise GuardStop('forward steering did not settle')
        if self.setup_origin is None:
            self.setup_origin = (pose.x_mm / 1000, pose.y_mm / 1000, pose.yaw_deg)
        along, lateral, dyaw = body_offset(self.setup_origin, pose)
        if math.hypot(along, lateral) > .04 or abs(dyaw) > 8:
            raise GuardStop('vehicle displaced during zero-wheel steering setup')
        if steer_deg is None or len(steer_deg) != 3 or not all(map(math.isfinite, steer_deg)):
            raise GuardStop('steering feedback unavailable during forward setup')
        if any(abs(math.remainder(angle, 360)) > 5 for angle in steer_deg) or not stationary:
            self.setup_aligned_since = None
        elif self.setup_aligned_since is None:
            self.setup_aligned_since = tick
        elif tick - self.setup_aligned_since >= .15:
            self.event('auto_forward_steering_ready', steer_deg=steer_deg, setup_yaw_change_deg=dyaw)
            if self.lim.right_wall_rotation_clear_m is None:
                self._enter('settle', tick)
            elif self.phase == 'forward_setup':
                self._enter('wall_align', tick)
            else:
                self._enter('settle', tick)
            return neutral, 0.0
        return replace(neutral, deadman=True), 0.0


    def _wall_gap(self, tick):
        """A single missing wall fit (one scan) must not abort: pause for up to wall_lost_s."""
        if self.wall_gap_since is None:
            self.wall_gap_since = tick
        if tick - self.wall_gap_since > self.lim.wall_lost_s:
            raise GuardStop('right reference wall unavailable')

    def _wall_maneuver(self, tick, neutral, pose, lidar, stationary):
        d, normal = lidar.get('wall0_d_m'), lidar.get('right_wall_normal_deg')
        if d is None or normal is None or not (math.isfinite(d) and math.isfinite(normal)):
            self._wall_gap(tick)
            return replace(neutral, deadman=True), 0.0     # wheels at zero until the wall is back
        self.wall_gap_since = None
        error = math.remainder(normal - self.lim.right_wall_target_normal_deg, 360.0)
        if abs(error) > 12:
            raise GuardStop('right wall angle is outside alignment range')
        if self.wall_maneuver_origin is None:
            if not stationary:
                if tick - self.since > 3:
                    raise GuardStop('did not stop before right-wall maneuver')
                return neutral, 0.0
            self.wall_maneuver_origin = (pose.x_mm / 1000, pose.y_mm / 1000, pose.yaw_deg)
            self.wall_maneuver_started = tick
            self.spin_sign = None
            self.spin_motion_at = None
        if self.phase != 'wall_align' and tick - self.wall_maneuver_started > 10:
            raise GuardStop('right-wall maneuver timed out')
        along, lateral, dyaw = body_offset(self.wall_maneuver_origin, pose)
        if abs(d - self.wall_d0) >= 0.09:
            raise GuardStop('right wall distance drift reached 9 cm')
        if self.phase == 'wall_align':
            if math.hypot(along, lateral) > 0.025 or abs(dyaw) > 14:
                raise GuardStop('unexpected displacement during wall alignment')
            if self.spin_motion_at is None and abs(dyaw) >= .25:
                self.spin_motion_at = tick
            if self.spin_motion_at is not None and tick - self.spin_motion_at > 6:
                raise GuardStop('right-wall rotation did not settle after movement')
            if tick - self.wall_maneuver_started > 14:
                raise GuardStop('right-wall rotation timed out')
            if abs(error) <= self.lim.right_wall_align_deg:
                return self._wall_settle(tick, neutral, stationary, 'settle', d, error)
            if self.spin_motion_at is None and tick - self.wall_maneuver_started > 8:
                raise GuardStop('right-wall rotation did not start')
            clear = lidar.get('rotation_clear_m')
            if clear is None or not math.isfinite(clear) or clear < self.lim.right_wall_rotation_clear_m:
                raise GuardStop('rotation clearance unavailable or occupied')
            sign = math.copysign(1.0, error)
            if self.spin_sign is None:
                self.spin_sign = sign
            if self.spin_sign * dyaw < -0.8:
                raise GuardStop('wall alignment is rotating in the wrong direction')
            # Use the configured cap to break static friction, then reduce
            # demand once the body actually starts turning.
            demand = 8.0 if abs(pose.yaw_rate_degps) < .5 else max(5.0, 1.5 * abs(error))
            rpm = min(self.lim.max_rpm, 8.0, demand)
            command = replace(neutral, right_x=-sign, deadman=True, neutral=False)
        else:
            if abs(along) > 0.025 or not -0.02 <= lateral <= 0.09 or abs(dyaw) > 3:
                raise GuardStop('unexpected displacement during wall distance restore')
            if d >= self.wall_d0 - 0.01:
                return self._wall_settle(tick, neutral, stationary, 'dwell_back', d, error)
            clear = lidar.get('left_clear_m')
            if clear is None or not math.isfinite(clear) or clear < self.lim.front_stop_m:
                raise GuardStop('left retreat clearance unavailable or occupied')
            rpm = min(self.lim.max_rpm, 5.0)
            command = replace(neutral, right_y=-1.0, deadman=True, neutral=False)
        self.wall_lock_since = None
        if self.wall_deadman_since is None:
            self.wall_deadman_since = tick
        if tick - self.wall_deadman_since < 0.15:
            return replace(neutral, deadman=True), 0.0
        return command, rpm

    def _wall_settle(self, tick, neutral, stationary, next_phase, distance, error):
        self.wall_deadman_since = None
        if not stationary:
            self.wall_lock_since = None
        elif self.wall_lock_since is None:
            self.wall_lock_since = tick
        elif tick - self.wall_lock_since >= 0.4:
            self.wall_maneuver_origin = None
            self.wall_lock_since = None
            if self.phase == 'wall_align' and self.prepare_forward:
                self.event('right_wall_spin_settled', distance_m=distance, error_deg=error)
                self._begin_forward_setup('forward_setup_post_wall', tick)
            else:
                self.event('right_wall_settled', maneuver=self.phase, distance_m=distance, error_deg=error)
                self._enter(next_phase, tick)
        return neutral, 0.0

    def check_start_reference(self, pose):
        try:
            along = self.start_reference.estimate(pose).x_m
        except ValueError as exc:
            raise GuardStop(str(exc)) from exc
        if pose.validity & XY_VALID != XY_VALID or abs(along) > RETURN_REALIGN_ALONG_M:
            raise GuardStop('outside the saved start along-position tolerance')
        return along

    def _origin_observation(self, pose, lidar):
        if self.start_reference is not None:
            along = self.check_start_reference(pose)
            normal = self.lim.right_wall_target_normal_deg
            lateral = (right_wall_distance(lidar) - self.lim.right_wall_target_distance_m) / -math.sin(math.radians(normal))
            yaw = math.remainder(normal - lidar['right_wall_normal_deg'], 360.0)
            return dict(along_f405_m=along, lateral_lidar_m=lateral, yaw_lidar_deg=yaw)
        along = self.course.offset(pose)[0]
        lateral, yaw = self.course.observe(along, lidar)
        return dict(along_f405_m=along, lateral_lidar_m=lateral, yaw_lidar_deg=yaw)

    def _check_origin_observation(self, result, lateral_limit):
        if (abs(result['along_f405_m']) > RETURN_REALIGN_ALONG_M or
                abs(result['yaw_lidar_deg']) > self.lim.right_wall_align_deg or
                abs(result['lateral_lidar_m']) > lateral_limit):
            raise GuardStop(f'outside origin alignment tolerance: {result}')

    def _finish_roundtrip(self, tick, neutral):
        self.k += 1
        if self.k >= len(self.plan['trials']):
            self.event('auto_done', trials=self.k)
            return 'done'
        if self.plan.get('return_realign') and self.prepare_forward:
            self._begin_forward_setup('forward_setup', tick)
        else:
            self._enter('settle', tick)
        return neutral, 0.0

    def _start_origin_realign(self, tick, neutral, pose, lidar):
        observation = self._origin_observation(pose, lidar)
        self.event('origin_realign_before', trial=self.k, **observation)
        self._check_origin_observation(observation, self.lim.lateral_m)
        lateral = observation['lateral_lidar_m']
        if abs(lateral) <= RETURN_REALIGN_TARGET_M:
            self.event('origin_realign_after', trial=self.k, moved=False, **observation)
            if self.start_reference is not None:
                return self._finish_start_alignment(lidar, observation)
            return self._finish_roundtrip(tick, neutral)
        self.realign_direction = 'right' if lateral > 0 else 'left'
        self.realign_start_lateral_m = lateral
        self._enter('origin_realign', tick)
        return neutral, 0.0

    def _update_origin_realign(self, tick, neutral, pose, lidar, stationary):
        if tick - self.since > RETURN_REALIGN_TIMEOUT_S:
            raise GuardStop('return origin alignment timed out')
        observation = self._origin_observation(pose, lidar)
        if self.phase == 'origin_realign_settle':
            if not stationary:
                self.realign_stationary_at = None
            elif self.realign_stationary_at is None:
                self.realign_stationary_at = tick
            elif tick - self.realign_stationary_at >= 0.5:
                self.event('origin_realign_after', trial=self.k, moved=True, **observation)
                self._check_origin_observation(observation, RETURN_REALIGN_TOLERANCE_M)
                if self.start_reference is not None:
                    self.start_lateral_aligned = True
                    self._begin_forward_setup('forward_setup_post_wall', tick)
                    return neutral, 0.0
                return self._finish_roundtrip(tick, neutral)
            return neutral, 0.0
        self._check_origin_observation(observation, self.lim.lateral_m)
        sign = 1 if self.realign_direction == 'right' else -1
        if sign * (observation['lateral_lidar_m'] - self.realign_start_lateral_m) > RETURN_REALIGN_TOLERANCE_M:
            raise GuardStop('return origin alignment moved in the wrong direction')
        if sign * observation['lateral_lidar_m'] <= RETURN_REALIGN_TARGET_M:
            self.realign_stationary_at = None
            self._enter('origin_realign_settle', tick)
            return neutral, 0.0
        clear = lidar.get(f'{self.realign_direction}_clear_m')
        if clear is None or not math.isfinite(clear) or clear < self.lim.front_stop_m:
            raise GuardStop(f'{self.realign_direction} origin alignment clearance unavailable or occupied')
        if tick - self.since < 0.15:
            return replace(neutral, deadman=True), 0.0
        return self._drive(neutral, -1.0), min(self.lim.max_rpm, RETURN_REALIGN_RPM)

    def _finish_start_alignment(self, lidar, observation):
        self.event('auto_alignment_done', distance_m=lidar['wall0_d_m'],
                   error_deg=-observation['yaw_lidar_deg'], **observation)
        return 'done'

    def update(self, tick, snap, pose, lidar, armed, stationary, steer_deg=None):
        """-> (synthetic snapshot, wheel_rpm) or 'done'. Raises GuardStop."""
        self.check_operator(snap)
        if pose.validity & XY_VALID != XY_VALID:
            raise GuardStop('ODOM position invalid')
        if self.course is not None:
            self.course.remember(pose)
        neutral = replace(snap, deadman=False, right_y=0.0, neutral=True)
        if self.lim.right_wall_rotation_clear_m is not None:
            neutral = replace(neutral, right_x=0.0, left_x=0.0)
        if self.phase == 'wait_armed':
            if armed:
                if self.prepare_forward:
                    self._begin_forward_setup('forward_setup', tick)
                else:
                    self._enter('wall_align' if self.lim.right_wall_rotation_clear_m is not None else 'settle', tick)
            return neutral, 0.0
        moving_out = self.phase == 'out'
        self.check_lidar(tick, lidar, moving_out)
        if self.wall_motion == 'forward_setup':
            return self._forward_setup(tick, neutral, pose, stationary, steer_deg)
        if self.lim.right_wall_rotation_clear_m is not None:
            if self.phase in ('wall_align', 'wall_restore'):
                return self._wall_maneuver(tick, neutral, pose, lidar, stationary)
            d = lidar.get('wall0_d_m')
            if d is None or not math.isfinite(d):
                self._wall_gap(tick)
                return neutral, 0.0
            self.wall_gap_since = None
            if abs(d - self.wall_d0) >= 0.09:
                raise GuardStop('right wall distance drift reached 9 cm')
            if d < self.wall_d0 - self.lim.right_wall_restore_m:
                if self.alignment_only:
                    raise GuardStop('right wall approached during alignment-only setup')
                self.origin = None
                self.event('auto_leg_interrupted', reason='right wall approach', distance_m=d)
                self._enter('wall_restore', tick)
                return neutral, 0.0
        if self.origin is not None:
            if self.course is not None:
                was_missing = self.course.missing_scan_at
                self.course.update(pose, lidar, self.lim, tick=tick)
                if was_missing is None and self.course.missing_scan_at is not None:
                    self.event('auto_course_wall_hold', scan_host_s=self.course.missing_scan_at,
                               last_valid_host_s=self.course.scan_at)
                elif was_missing is not None and self.course.missing_scan_at is None:
                    self.event('auto_course_wall_recovered', scan_host_s=self.course.scan_at,
                               gap_s=self.course.scan_at - was_missing)
            along = self.check_pose(pose)
        # A stationary transition or lateral realignment requires a current wall fit.
        if self.course is not None and self.course.missing_scan_at is not None and self.phase not in ('out', 'back'):
            return neutral, 0.0
        if self.phase in ('origin_realign', 'origin_realign_settle'):
            return self._update_origin_realign(tick, neutral, pose, lidar, stationary)
        if self.phase in ('settle', 'dwell_out', 'dwell_back'):
            if not stationary:
                self.since = tick
                return neutral, 0.0
            if tick - self.since < self.plan['dwell_s']:
                return neutral, 0.0
            if self.phase == 'dwell_out':
                if self.position_right or self.outbound_only:
                    self.event('auto_done', trials=1)
                    return 'done'
                self._start_leg('back', tick)
                return replace(neutral, deadman=True), 0.0
            if self.phase == 'dwell_back':
                if self.plan.get('return_realign'):
                    return self._start_origin_realign(tick, neutral, pose, lidar)
                self.k += 1
                if self.k >= len(self.plan['trials']):
                    self.event('auto_done', trials=self.k)
                    return 'done'
                if self.lim.right_wall_rotation_clear_m is not None:
                    self.origin = None
                    self._enter('wall_align', tick)
                    return neutral, 0.0
            # Confirm the wall heading again after forward steering and the
            # stationary dwell, before defining the measured straight origin.
            if self.phase == 'settle' and self.prepare_forward and self.lim.right_wall_rotation_clear_m is not None:
                normal = lidar.get('right_wall_normal_deg')
                if normal is None or not math.isfinite(normal):
                    raise GuardStop('right reference wall unavailable after forward steering setup')
                error = math.remainder(normal - self.lim.right_wall_target_normal_deg, 360.0)
                if abs(error) > self.lim.right_wall_align_deg:
                    if self.wall_align_retries >= 1:
                        raise GuardStop('right wall alignment shifted after forward steering setup')
                    self.wall_align_retries += 1
                    self._enter('wall_align', tick)
                    return neutral, 0.0
                self.wall_align_retries = 0
                self.event('right_wall_settled', maneuver='wall_align', distance_m=d, error_deg=error)
                if self.alignment_only:
                    if self.start_reference is not None:
                        if not self.start_lateral_aligned:
                            return self._start_origin_realign(tick, neutral, pose, lidar)
                        observation = self._origin_observation(pose, lidar)
                        self._check_origin_observation(observation, RETURN_REALIGN_TOLERANCE_M)
                        return self._finish_start_alignment(lidar, observation)
                    self.event('auto_alignment_done', distance_m=d, error_deg=error)
                    return 'done'
            # settle / next trial: origin, gains, leg length from the free path
            if self.origin is None:
                if self.course is None:
                    self.origin = (pose.x_mm / 1000, pose.y_mm / 1000, pose.yaw_deg)
                else:
                    lateral, yaw = self.course.start(pose, lidar, self.lim.right_wall_align_deg)
                    self.origin = self.course.origin
                    self.event('auto_course_origin', lateral_m=lateral, yaw_error_deg=yaw,
                               reference_yaw_deg=self.origin[2], wall_distance_m=lidar['wall0_d_m'],
                               wall_normal_deg=lidar['right_wall_normal_deg'],
                               fusion_time_aligned=self.course.poses is not None)
                self.event('auto_origin', x_m=self.origin[0], y_m=self.origin[1], yaw_deg=self.origin[2])
            profile = self.trial.get('right_wall_profile_m')
            if self.k > 0 and self.plan.get('return_realign'):
                self._check_origin_observation(self._origin_observation(pose, lidar), RETURN_REALIGN_TOLERANCE_M)
            if profile is not None and self.course is None:
                distance = right_wall_distance(lidar)
                if abs(distance - profile[0][1]) > WALL_PROFILE_START_TOLERANCE_M:
                    raise GuardStop('right-wall distance at start differs from surveyed profile by more than 30 mm')
            h = self.trial['hold']
            self.set_hold(h['kp'], h['ki'], h['max_ratio'], h['tau_s'])
            if self.set_hold_ext is not None:
                self.set_hold_ext(h.get('rate_kr', 0.0), h.get('ff_learn_per_s', 0.0), h.get('ff_init'))
            elif any(k in h for k in ('rate_kr', 'ff_learn_per_s', 'ff_init')):
                raise GuardStop('plan uses rate_kr/ff_* but the runner has no extended heading hold')
            clear = lidar.get(self.clearance_key)
            free = (clear - self.lim.front_stop_m) if clear is not None else float('inf')
            self.leg_m = min(self.trial['leg_m'], free)
            if self.leg_m < self.lim.minimum_for_leg(self.trial['leg_m']):
                raise GuardStop(f'free path too short: {free:.3f} m (forward return {clear} m)')
            self.event('auto_trial_start', trial=self.k, trial_name=self.trial['name'], wheel_rpm=self.trial['wheel_rpm'],
                       leg_m=round(self.leg_m, 4), planned_leg_m=self.trial['leg_m'], forward_clear_m=clear, hold=h,
                       lateral_kp_deg_per_m=self.trial.get('lateral_kp_deg_per_m', 0.0))
            self._start_leg('out', tick)
            return replace(neutral, deadman=True), 0.0
        # The operation controller requires a fresh neutral R1 sample before motion.
        if moving_out or self.phase == 'back':
            if tick - self.leg_started < 0.15:
                return replace(neutral, deadman=True), 0.0
        demand = self.rpm
        if 'launch_rpm_s' in self.trial:
            demand = min(demand, self.trial['launch_rpm_s'] * max(0., tick - self.leg_started - .15))
        if self.phase == 'out':
            self._leg_timeout(tick)
            if along >= self.leg_m - self.lim.stop_lead_m:
                self.event('auto_leg_end', leg='out', along_m=round(along, 4))
                self._enter('dwell_out', tick)
                return neutral, 0.0
            rpm = demand
            if self.trial.get("soft_start_stop"):
                rpm = distance_rpm(rpm, tick - self.leg_started - .15,
                                   self.leg_m - self.lim.stop_lead_m - along)
            return self._drive(neutral, -1.0), rpm
        if self.phase == 'back':
            self._leg_timeout(tick)
            if along <= self.lim.stop_lead_m:
                self.event('auto_leg_end', leg='back', along_m=round(along, 4))
                self._enter('dwell_back', tick)
                return neutral, 0.0
            rpm = demand
            if self.trial.get("soft_start_stop"):
                rpm = distance_rpm(rpm, tick - self.leg_started - .15, along - self.lim.stop_lead_m)
            if self.return_speed:
                rpm = min(rpm, self.return_speed.demand(along))
            return self._drive(neutral, +1.0), rpm
        raise GuardStop(f'unexpected phase {self.phase}')

    def _start_leg(self, leg, tick, return_rpm=None):
        if leg == 'back' and return_rpm is None:
            return_rpm = self.trial.get('return_wheel_rpm')
        self.return_speed = ReturnSpeed(return_rpm, self.leg_m) if return_rpm is not None else None
        self.rpm = float(return_rpm if self.return_speed else self.trial['wheel_rpm'])
        v = self.rpm / 1.1 * 2 * math.pi * WHEEL_RADIUS_M / 60
        self.leg_duration_s = 1.6 * self.return_speed.travel_s() if self.return_speed else self.leg_m / v
        if self.trial.get("soft_start_stop"):
            self.leg_duration_s += ramp_timeout_allowance(self.rpm)
        self.leg_started = tick
        self._enter(leg, tick, wheel_rpm=self.rpm, leg_m=round(self.leg_m, 4))

    def _leg_timeout(self, tick):
        if tick - self.leg_started > self.leg_duration_s + self.lim.leg_timeout_margin_s:
            raise GuardStop(f'leg timeout ({self.phase})')

    @staticmethod
    def _drive(neutral, right_y):
        # Right stick Y: -1 = forward (body +X), +1 = back. R1 held.
        return replace(neutral, deadman=True, right_y=right_y, neutral=False)


class AutoReturn(AutoStraight):
    """One supervised, bounded reverse move to a saved stationary origin."""

    def __init__(self, plan, limits, reference, event, set_hold=lambda *_: None):
        super().__init__(plan, limits, set_hold, event)
        self.reference = reference
        self.estimate = None
        self.cruise_rpm = float(self.trial['wheel_rpm'])
        if reference.wall_normal_deg is not None:
            self.cruise_rpm = min(self.cruise_rpm, RETURN_APPROACH_RPM)
        self.start_x = None
        self.return_timeout_s = 30.0

    def lateral_steer_deg(self, pose, direction, lidar=None):
        estimate = self.estimate
        correction = math.degrees(math.atan2(estimate.y_m, max(0.15, estimate.x_m)))
        return max(-15, min(15, correction - estimate.yaw_deg))

    def estimate_at_wall(self, pose, lidar):
        if pose.validity & XY_VALID != XY_VALID:
            raise GuardStop('ODOM position invalid')
        normal = None
        if self.reference.wall_normal_deg is not None:
            normal = lidar.get('right_wall_normal_deg')
            if normal is None or not math.isfinite(normal):
                raise GuardStop('right reference wall unavailable during return')
        try:
            estimate = self.reference.estimate(pose, normal)
        except ValueError as exc:
            raise GuardStop(str(exc)) from exc
        # Without a saved wall heading the return is ODOM-only (same F405 generation, e.g. after an
        # aborted long leg on the 6 m course): longer reach, wider lateral band, same heading limit.
        max_x, max_y, max_yaw = (0.40, 0.06, 7) if self.reference.wall_normal_deg is not None else (MAX_LEG_M, 0.30, 10)
        if not -0.025 <= estimate.x_m <= max_x or abs(estimate.y_m) > max_y or abs(estimate.yaw_deg) > max_yaw:
            raise GuardStop('outside the straight return envelope')
        return estimate

    def update(self, tick, snap, pose, lidar, armed, stationary):
        self.check_operator(snap)
        neutral = replace(snap, deadman=False, right_x=0.0, left_x=0.0, right_y=0.0, neutral=True)
        if self.phase == 'wait_armed' and not armed:
            # Validate the saved generation before permitting any return command.
            self.reference.estimate(pose)
            return neutral, 0.0

        self.check_lidar(tick, lidar, False)
        self.estimate = self.estimate_at_wall(pose, lidar)
        x, y, yaw = self.estimate.x_m, self.estimate.y_m, self.estimate.yaw_deg

        if self.phase == 'wait_armed':
            self.start_x = x
            self.settle_started = tick
            self._enter('return_settle', tick)
        if x > self.start_x + 0.025:
            raise GuardStop('moved away from the saved origin during return')
        if self.phase == 'return_settle':
            if not stationary:
                # Arming re-seeds the steering; wait for it to settle instead of aborting at once.
                if tick - self.settle_started > 10:
                    raise GuardStop('return did not become stationary within 10 s')
                self.since = tick
                return neutral, 0.0
            if tick - self.since < self.plan['dwell_s']:
                return neutral, 0.0
            h = self.trial['hold']        # hold the start heading while reversing (stationary here)
            self.set_hold(h['kp'], h['ki'], h['max_ratio'], h['tau_s'])
            self.leg_m = max(0.0, x)
            self.event('return_start', x_m=x, y_m=y, yaw_deg=yaw,
                       cruise_rpm=self.cruise_rpm, approach_rpm=min(self.cruise_rpm, RETURN_APPROACH_RPM))
            self._start_leg('back', tick, return_rpm=self.cruise_rpm)
            self.return_timeout_s = max(30.0, self.leg_duration_s + 10.0)
        if self.phase == 'back':
            if tick - self.since > self.return_timeout_s:
                raise GuardStop('return to saved origin timed out')
            if x <= self.lim.stop_lead_m:
                self._enter('return_dwell', tick)
                return neutral, 0.0
            if tick - self.since < 0.15:
                return replace(neutral, deadman=True), 0.0
            return self._drive(neutral, +1.0), self.return_speed.demand(x)
        if tick - self.leg_started > self.return_timeout_s + 5:
            raise GuardStop('return did not settle before the deadline')
        if not stationary:
            self.since = tick
        elif tick - self.since >= 1.0:
            if math.hypot(x, y) > 0.025:
                raise GuardStop('stopped outside 25 mm of the saved origin')
            self.event('return_done', x_m=x, y_m=y, yaw_deg=yaw,
                       yaw_odom_deg=self.estimate.yaw_odom_deg, yaw_wall_deg=self.estimate.yaw_wall_deg)
            return 'done'
        return neutral, 0.0


class GroundSteer(AutoStraight):
    """One stationary, symmetric steering sequence with feedback at every endpoint."""

    def __init__(self, plan, limits):
        super().__init__(plan, limits, None, lambda *_a, **_k: None, prepare_forward=True)
        a = plan['amplitude_deg']
        self.steps = (0, a, 0, -a, 0)
        self.index = 0

    @property
    def target_angle(self):
        return self.steps[self.index]

    @property
    def wall_motion(self):
        return 'forward_setup'  # use the zero-wheel steering path throughout

    def update(self, tick, snap, pose, lidar, armed, stationary, steer_deg=None):
        self.check_operator(snap)
        neutral = replace(snap, deadman=False, right_y=0., neutral=True)
        if not armed:
            return neutral, 0.
        self.check_lidar(tick, lidar, False)
        if pose.validity & XY_VALID != XY_VALID:
            raise GuardStop('invalid ground steering odometry')
        if self.origin is None:
            self.origin = (pose.x_mm / 1000, pose.y_mm / 1000, pose.yaw_deg)
            self._enter('steer_step', tick, target_deg=self.target_angle)
        x, y, yaw = body_offset(self.origin, pose)
        if math.hypot(x, y) > .03 or abs(yaw) > 3:
            raise GuardStop('body moved during ground steering')
        if tick - self.since > 6:
            raise GuardStop('ground steering did not settle')
        if not steer_deg or len(steer_deg) != 3 or not all(map(math.isfinite, steer_deg)):
            raise GuardStop('ground steering feedback unavailable')
        settled = stationary and all(abs(math.remainder(v - self.target_angle, 360)) <= 1 for v in steer_deg)
        if not settled:
            self.setup_aligned_since = None
        elif self.setup_aligned_since is None:
            self.setup_aligned_since = tick
        elif tick - self.setup_aligned_since >= .4:
            self.event('ground_steer_settled', index=self.index, target_deg=self.target_angle, steer_deg=steer_deg)
            if self.index == len(self.steps) - 1:
                return 'done'
            self.index += 1
            self.setup_aligned_since = None
            self._enter('steer_step', tick, target_deg=self.target_angle)
        return replace(neutral, deadman=True), 0.
