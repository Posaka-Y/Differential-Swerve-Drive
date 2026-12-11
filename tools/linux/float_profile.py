"""Scripted input for a wheels-off-the-ground (floated) manual RC session.

Used by canable_rc.py --central-v2-manual --float-profile default|PLAN.json.
The human still presses Options to energize (nothing here can arm the robot)
and supervises with DualSense Circle and the hardware E-stop. After arming this
module *synthesizes* the operator's R1 and sticks, step by step, so every unit
sees the same repeatable commands; tools/linux/float_bench_report.py evaluates
the log. Every doubt raises FloatStop, which the runner turns into STOP and
power off without restarting:
  * the operator touches R1 or a stick after arming (manual override / abort),
  * the body moves (ODOM): the robot is not floated,
  * a step exceeds the session wheel cap.

Step kinds (plan JSON: {"steps": [...]}):
  {"kind": "drive", "rpm": 20, "seconds": 3, "deg": 0}  wheels at rpm (+ = body forward), steer deg (+ = left)
      optional "ramp_rpm_s": trapezoid inside the step (ramp up, hold, ramp down at that rate)
  {"kind": "steer", "deg": 45, "seconds": 2.5}          steering only, wheel command 0
  {"kind": "spin",  "rpm": 20, "seconds": 3}            in-place rotation posture at rpm
  {"kind": "rest",  "seconds": 1.5}                     R1 held, all inputs neutral
A rest is inserted automatically whenever the step kind changes.

Optional plan key "pose_feedback" (tools/linux/pose_feedback.py): plan-path
feedback from the self-position estimate, mode off / shadow / on
(canable_rc.py --pose-fb overrides the plan's mode).  Default off.
"""
import json
import math
from dataclasses import replace

from path_planner import TimeOptimalTrajectory, plan_from_dict, trajectory_timeout_s
from pose_feedback import PoseFeedback, PoseFeedbackStop
from trajectory_follower import TrajectoryFollower, TrajectoryStop

KINDS = ('drive', 'steer', 'spin', 'rest')
HANDS_OFF = 0.25          # |stick| above this after arming counts as operator input
FLOAT_MOVE_M = 0.03       # body displacement that means "not floated"
FLOAT_YAW_DEG = 3.0
FLOAT_SPEED_MPS = 0.05
AUTO_REST_S = 1.5
SPIN_CAP_RPM = 45.0       # canable_rc.py manual spin cap
# Grounded variant (2026-12-02): same scripted inputs on the floor, so a float
# run and a ground run of one plan differ only by the ground load (Sim fit).
WHEEL_RADIUS_M = 0.0325
GROUND_PLAN_MAX_M = 0.40  # default planned |net forward travel| bound at every step
GROUND_PLAN_HARD_MAX_M = 2.0  # plan "max_travel_m" may raise the bound up to this
GROUND_MOVE_MARGIN_M = 0.10   # measured body displacement stop = bound + margin
GROUND_YAW_HARD_MAX_DEG = 180.0  # plan "max_yaw_deg" may raise the 10 deg yaw stop for spin plans
GROUND_YAW_DEG = 10.0
GROUND_SPEED_MARGIN = 3.0 # x cap wheel surface speed (launch peaks reach ~2x target)
# Lead + loop/actuator lag compensation for high-speed distance braking (250-320 rpm).
BRAKE_STOP_LEAD_M = 0.0015
BRAKE_LAG_COMP_S = 0.03
BRAKE_CREEP_RPM = 12.0


class FloatStop(RuntimeError):
    pass


def default_steps(cap_rpm):
    speeds = [r for r in (10, 20, 30, 40) if r <= cap_rpm]
    steps = [dict(kind='drive', rpm=r, seconds=3) for r in speeds]
    steps += [dict(kind='drive', rpm=-r, seconds=3) for r in speeds]
    steps += [dict(kind='steer', deg=d, seconds=2.5) for d in (45, 0, -45, 0, 90, 0)]
    steps += [dict(kind='drive', rpm=min(20, cap_rpm), deg=d, seconds=3) for d in (30, -30)]
    spin = min(20, cap_rpm, SPIN_CAP_RPM)
    steps += [dict(kind='spin', rpm=spin, seconds=3), dict(kind='spin', rpm=-spin, seconds=3)]
    return steps


def validate(steps, cap_rpm, max_travel_deg=45.0, *, grounded=False):
    if not isinstance(steps, list) or not steps:
        raise ValueError('float profile needs a non-empty step list')
    out = []
    for i, s in enumerate(steps):
        kind = s.get('kind') if isinstance(s, dict) else None
        seconds = s.get('seconds') if isinstance(s, dict) else None
        min_seconds = 0.2 if grounded and kind == 'rest' else 0.5
        if kind not in KINDS or not isinstance(seconds, (int, float)) or not min_seconds <= seconds <= 20:
            raise ValueError(f'step {i}: kind in {KINDS} and seconds in [{min_seconds}, 20] required')
        rpm = float(s.get('rpm', 0.0))
        deg = float(s.get('deg', 0.0))
        if not (math.isfinite(rpm) and math.isfinite(deg)):
            raise ValueError(f'step {i}: rpm/deg must be finite')
        if kind in ('drive', 'spin') and not 0 < abs(rpm) <= (cap_rpm if kind == 'drive' else min(cap_rpm, SPIN_CAP_RPM)):
            raise ValueError(f'step {i}: |rpm| must be in (0, session cap]')
        if kind in ('steer', 'rest') and not abs(deg) <= 90 or kind == 'drive' and not abs(deg) <= max_travel_deg:
            raise ValueError(f'step {i}: steer within ±90 deg, travel angle within ±{max_travel_deg:g} deg')
        step = dict(kind=kind, rpm=rpm, deg=deg, seconds=float(seconds))
        for key, lower, upper in (('settle_deg', 0.2, 5.0), ('settle_s', 0.02, 1.0)):
            if key in s:
                value = s[key]
                if kind != 'steer' or type(value) not in (int, float) or not lower <= value <= upper:
                    raise ValueError(f'step {i}: {key} in [{lower}, {upper}] on steer')
                step[key] = float(value)
        if 'settle_deg' in step:
            step.setdefault('settle_s', 0.1)
        if 'ramp_rpm_s' in s:
            ramp = s['ramp_rpm_s']
            if kind != 'drive' or not isinstance(ramp, (int, float)) or not 1 <= ramp <= 2000 \
                    or 2 * abs(rpm) / ramp > seconds:
                raise ValueError(f'step {i}: ramp_rpm_s in [1, 2000] on a drive step long enough to ramp up and down')
            step['ramp_rpm_s'] = float(ramp)
        if 'target_distance_m' in s:
            td = s['target_distance_m']
            if kind != 'drive' or not isinstance(td, (int, float)) or not 0 < td <= GROUND_PLAN_HARD_MAX_M:
                raise ValueError(f'step {i}: target_distance_m in (0, {GROUND_PLAN_HARD_MAX_M}] on drive')
            step['target_distance_m'] = float(td)
        if 'target_deg' in s:
            ta = s['target_deg']
            if kind != 'spin' or not isinstance(ta, (int, float)) or not 0 < ta <= 360:
                raise ValueError(f'step {i}: target_deg in (0, 360] on spin')
            step['target_deg'] = float(ta)
        out.append(step)
    with_rest = []
    for s in out:
        # A steer step that pre-aims a drive step at the same angle flows straight into it.
        pre_aimed = with_rest and with_rest[-1]['kind'] == 'steer' and s['kind'] == 'drive' \
            and with_rest[-1]['deg'] == s['deg']
        if pre_aimed:
            pass
        elif with_rest and with_rest[-1]['kind'] != s['kind'] and 'rest' not in (s['kind'], with_rest[-1]['kind']):
            with_rest.append(dict(kind='rest', rpm=0.0, deg=0.0, seconds=AUTO_REST_S))
        elif with_rest and s['kind'] == 'drive' and with_rest[-1]['kind'] == 'drive':
            with_rest.append(dict(kind='rest', rpm=0.0, deg=0.0, seconds=AUTO_REST_S))
        with_rest.append(s)
    return with_rest


def step_rpm(s, elapsed):
    """Commanded rpm of a drive step at elapsed seconds (trapezoid when ramped)."""
    ramp = s.get('ramp_rpm_s')
    if not ramp:
        return s['rpm']
    mag = min(abs(s['rpm']), ramp * elapsed, ramp * max(s['seconds'] - elapsed, 0.0))
    return math.copysign(mag, s['rpm'])


MODULE_RADIUS_M = 0.250
SPIN_MODE_DWELL_S = 0.15


def planned_travel_m(steps):
    """Max planar distance from the start a plan commands (commanded rpm, no slip; deg = travel angle)."""
    x = y = yaw = peak = 0.0
    for s in steps:
        if s['kind'] == 'spin':
            if 'target_deg' in s:
                yaw += -math.copysign(1.0, s['rpm']) * math.radians(s['target_deg'])
            else:
                omega = -(s['rpm'] / 60 * 2 * math.pi * WHEEL_RADIUS_M) / MODULE_RADIUS_M
                yaw += omega * max(0.0, s['seconds'] - SPIN_MODE_DWELL_S)
        elif s['kind'] == 'drive':
            if 'target_distance_m' in s:
                dist = math.copysign(s['target_distance_m'], s['rpm'])
            else:
                ramp = s.get('ramp_rpm_s')
                hold = s['seconds'] - (2 * abs(s['rpm']) / ramp if ramp else 0.0)
                ramp_s = (s['seconds'] - hold) / 2
                v = s['rpm'] / 60 * 2 * math.pi * WHEEL_RADIUS_M
                dist = v * (hold + ramp_s)
            heading = yaw + math.radians(s['deg'])
            x += dist * math.cos(heading)
            y += dist * math.sin(heading)
            peak = max(peak, math.hypot(x, y))
    return peak


def check_ground_plan(steps, max_travel_m=GROUND_PLAN_MAX_M):
    if not isinstance(max_travel_m, (int, float)) or not 0 < max_travel_m <= GROUND_PLAN_HARD_MAX_M:
        raise ValueError(f'max_travel_m must be in (0, {GROUND_PLAN_HARD_MAX_M}] m')
    travel = planned_travel_m(steps)
    if travel > max_travel_m:
        raise ValueError(f'grounded plan reaches {travel:.2f} m from start (limit {max_travel_m} m)')
    return steps


def validate_trajectory_steps(steps, trajectory, cap_rpm, *, grounded=False, follower=None):
    max_trans_mps = float(cap_rpm) * (2.0 * math.pi * WHEEL_RADIUS_M / 60.0)
    if trajectory.constraints.v_max_mps > max_trans_mps + 1e-6:
        raise ValueError(
            f'trajectory v_max_mps {trajectory.constraints.v_max_mps:.3f} m/s exceeds '
            f'session cap {cap_rpm:g} rpm ({max_trans_mps:.3f} m/s)'
        )
    if steps is None:
        settle_s = 1.0
        return [
            dict(kind='rest', rpm=0.0, deg=0.0, seconds=1.5),
            dict(kind='trajectory', rpm=0.0, deg=0.0,
                 seconds=trajectory_timeout_s(trajectory, follower, settle_s)),
            dict(kind='rest', rpm=0.0, deg=0.0, seconds=1.5),
        ]
    if not isinstance(steps, list) or not steps:
        raise ValueError('trajectory plan steps must be a non-empty list when provided')
    out = []
    traj_count = 0
    for i, s in enumerate(steps):
        if not isinstance(s, dict):
            raise ValueError(f'step {i}: must be a dict')
        kind = s.get('kind')
        seconds = s.get('seconds')
        if kind == 'trajectory':
            if not isinstance(seconds, (int, float)) or not math.isfinite(seconds) \
                    or not trajectory.duration_s <= seconds <= 120.0:
                raise ValueError(
                    f'step {i}: trajectory seconds must be in [{trajectory.duration_s:.2f}, 120]'
                )
            traj_count += 1
            out.append(dict(kind='trajectory', rpm=0.0, deg=0.0, seconds=float(seconds)))
            continue
        if kind not in ('rest', 'steer'):
            raise ValueError(f'step {i}: trajectory plans only allow rest, steer, or trajectory steps')
        out.extend(validate([s], cap_rpm, max_travel_deg=90.0 if grounded else 45.0, grounded=grounded))
    if traj_count != 1:
        raise ValueError('trajectory plan must contain exactly one trajectory step')
    return out


def load_trajectory_follower(spec, mode_override=None):
    """TrajectoryFollower for a plan JSON containing "trajectory", else None."""
    if spec == 'default':
        return None
    with open(spec) as f:
        plan = json.load(f)
    traj_raw = plan.get('trajectory')
    if traj_raw is None:
        return None
    trajectory = plan_from_dict(traj_raw)
    return TrajectoryFollower(trajectory, config=traj_raw.get('follower'), mode_override=mode_override)


def load_pose_feedback(spec, steps, mode_override=None):
    """PoseFeedback for a plan file ("default" has no plan: config defaults, mode from the override)."""
    config = {}
    if spec != 'default':
        with open(spec) as f:
            config = json.load(f).get('pose_feedback') or {}
    return PoseFeedback(steps, config, mode_override)


def load_profile(spec, cap_rpm, grounded=False):
    plan = {}
    if spec == 'default':
        steps = validate(default_steps(cap_rpm), cap_rpm)
    else:
        with open(spec) as f:
            plan = json.load(f)
        if plan.get('trajectory') is not None:
            trajectory = plan_from_dict(plan['trajectory'])
            steps = validate_trajectory_steps(
                plan.get('steps'), trajectory, cap_rpm,
                grounded=grounded, follower=plan['trajectory'].get('follower'),
            )
            if grounded:
                bounds = trajectory.bounds()
                default_max_travel = min(GROUND_PLAN_HARD_MAX_M,
                                         max(GROUND_PLAN_MAX_M, round(bounds['max_radius_m'] + 0.25, 2)))
                max_travel = plan.get('max_travel_m', default_max_travel)
                if not isinstance(max_travel, (int, float)) or not 0 < max_travel <= GROUND_PLAN_HARD_MAX_M:
                    raise ValueError(f'max_travel_m must be in (0, {GROUND_PLAN_HARD_MAX_M}] m')
                if bounds['max_radius_m'] > max_travel:
                    raise ValueError(
                        f"trajectory reaches {bounds['max_radius_m']:.2f} m from start (limit {max_travel} m)"
                    )
                yaw = plan.get('max_yaw_deg', GROUND_YAW_DEG)
                if not isinstance(yaw, (int, float)) or not 0 < yaw <= GROUND_YAW_HARD_MAX_DEG:
                    raise ValueError(f'max_yaw_deg must be in (0, {GROUND_YAW_HARD_MAX_DEG}]')
                if bounds['max_abs_yaw_deg'] > yaw:
                    raise ValueError(
                        f"trajectory yaw reaches {bounds['max_abs_yaw_deg']:.1f} deg (limit {yaw} deg)"
                    )
                steps[0]['max_travel_m'] = float(max_travel)
                steps[0]['max_yaw_deg'] = float(yaw)
            return steps
        steps = validate(plan.get('steps'), cap_rpm, max_travel_deg=90.0 if grounded else 45.0,
                         grounded=grounded)
    if grounded:
        check_ground_plan(steps, plan.get('max_travel_m', GROUND_PLAN_MAX_M))
        yaw = plan.get('max_yaw_deg', GROUND_YAW_DEG)
        if not isinstance(yaw, (int, float)) or not 0 < yaw <= GROUND_YAW_HARD_MAX_DEG:
            raise ValueError(f'max_yaw_deg must be in (0, {GROUND_YAW_HARD_MAX_DEG}]')
        if steps:
            steps[0]['max_travel_m'] = float(plan.get('max_travel_m', GROUND_PLAN_MAX_M))
            steps[0]['max_yaw_deg'] = float(yaw)
    return steps


class FloatProfile:
    def __init__(self, steps, cap_rpm, event=lambda *_a, **_k: None, grounded=False,
                 trajectory_follower=None):
        self.steps = steps
        self.cap = float(cap_rpm)
        self.grounded = grounded
        self.event = event
        self.index = None          # None until the steering alignment is done
        self.started = None
        self.steer_settled_since = None
        self.origin = None
        self.step_origin = None
        self.step_yaw_prev = None
        self.step_yaw_accum = 0.0
        self.pose_fb = None        # PoseFeedback; None or mode 'off' = plain profile
        self.trajectory_follower = trajectory_follower
        self._active_twist = None
        self.trace = lambda **_k: None   # log-only sink for per-tick feedback records
        self.trace_period_s = 0.05
        self._trace_at = -math.inf
        self._fb_cache = None

    def _neutral(self, real, deadman):
        return replace(real, deadman=deadman, neutral=True, left_x=0.0, left_y=0.0,
                       right_x=0.0, right_y=0.0, dpad_x=0, dpad_y=0, options=False)

    def _check_operator(self, real):
        if real.deadman or max(abs(real.left_x), abs(real.left_y), abs(real.right_x), abs(real.right_y)) > HANDS_OFF:
            raise FloatStop('operator input during float profile')

    def _check_floated(self, pose):
        if pose is None:
            raise FloatStop('ODOM unavailable during float profile')
        if self.origin is None:
            self.origin = (pose.x_mm, pose.y_mm, pose.yaw_deg)
            return
        moved = math.hypot(pose.x_mm - self.origin[0], pose.y_mm - self.origin[1]) / 1000
        turned = abs(math.remainder(pose.yaw_deg - self.origin[2], 360))
        speed = math.hypot(pose.vx_mps, pose.vy_mps)
        if self.grounded:
            max_speed = GROUND_SPEED_MARGIN * self.cap / 60 * 2 * math.pi * WHEEL_RADIUS_M
            bound = self.steps[0].get('max_travel_m', GROUND_PLAN_MAX_M) + GROUND_MOVE_MARGIN_M
            yaw_bound = self.steps[0].get('max_yaw_deg', GROUND_YAW_DEG)
            if moved > bound or turned > yaw_bound or speed > max_speed:
                raise FloatStop(f'grounded body left bounds: {moved * 1000:.0f} mm / {turned:.1f} deg / {speed:.2f} m/s')
            return
        if moved > FLOAT_MOVE_M or turned > FLOAT_YAW_DEG or speed > FLOAT_SPEED_MPS:
            raise FloatStop(f'body moved {moved * 1000:.0f} mm / {turned:.1f} deg: robot is not floated')

    def apply(self, tick, real, armed, aligned, pose, steer_deg=None):
        """real: the operator's snapshot. Returns the snapshot to use, or 'done'."""
        try:
            return self._apply(tick, real, armed, aligned, pose, steer_deg)
        except (PoseFeedbackStop, TrajectoryStop) as exc:
            raise FloatStop(str(exc)) from exc

    def active_twist(self):
        """Active (vx_body_mps, vy_body_mps, omega_rad_s) during a trajectory step, else None."""
        return self._active_twist

    @property
    def fb(self):
        return self.pose_fb if self.pose_fb is not None and self.pose_fb.computing else None

    def nominal_travel_deg(self):
        """Planned travel angle of the current step (FB steering corrections excluded)."""
        if self.index is None or self.index >= len(self.steps):
            return 0.0
        s = self.steps[self.index]
        return s['deg'] if s['kind'] == 'drive' else 0.0

    def heading_target_deg(self):
        return self.fb.heading_target_deg() if self.fb else None

    def _apply(self, tick, real, armed, aligned, pose, steer_deg):
        if not armed or not aligned:
            self.steer_settled_since = None
            self._active_twist = None
        if not armed:
            return real                     # Options and the arming wait stay the operator's
        self._check_operator(real)
        self._check_floated(pose)
        if not aligned:
            return self._neutral(real, True)  # neutral R1: StartSteeringAlignment
        if self.index is None:
            self.index, self.started = 0, tick
            self._reset_step_pose(pose)
            if self.fb:
                self.fb.start(pose)
                self.fb.begin_step(self.steps[0], pose)
            if self.steps[0]['kind'] == 'trajectory':
                self._start_trajectory_step(pose)
            self.event('float_profile_start', steps=len(self.steps), cap_rpm=self.cap,
                       pose_fb=self.pose_fb.summary() if self.pose_fb else None,
                       trajectory_fb=self.trajectory_follower.summary() if self.trajectory_follower else None)
            self._announce()
        self._update_step_pose(pose)
        while self._step_done(tick, pose) or self._steer_settled(tick, steer_deg):
            if self.fb:
                self._trace_step_end(pose)
                self.fb.end_step(self.steps[self.index], pose)
            if self.steps[self.index]['kind'] == 'trajectory':
                self._trace_trajectory_end()
                self._active_twist = None
            self.index += 1
            self.started = tick
            self.steer_settled_since = None
            self._reset_step_pose(pose)
            self._fb_cache = None
            if self.index >= len(self.steps):
                self.event('float_profile_done')
                return 'done'
            if self.fb:
                self.fb.begin_step(self.steps[self.index], pose)
            if self.steps[self.index]['kind'] == 'trajectory':
                self._start_trajectory_step(pose)
            self._announce()
        s = self.steps[self.index]
        if s['kind'] == 'trajectory':
            elapsed = tick - self.started
            twist = self.trajectory_follower.update(elapsed, pose)
            if self.trajectory_follower.done:
                self._trace_trajectory_end()
                self._active_twist = None
                self.index += 1
                self.started = tick
                self.steer_settled_since = None
                self._reset_step_pose(pose)
                if self.index >= len(self.steps):
                    self.event('float_profile_done')
                    return 'done'
                self._announce()
                s = self.steps[self.index]
                if s['kind'] == 'rest':
                    if s['deg'] != 0.0:
                        return replace(self._neutral(real, True), neutral=False, left_x=-s['deg'] / 90.0)
                    return self._neutral(real, True)
                return replace(self._neutral(real, True), neutral=False, left_x=-s['deg'] / 90.0)
            self._active_twist = twist
            if tick - self._trace_at >= self.trace_period_s:
                self._trace_at = tick
                self.trace(step=self.index, **self.trajectory_follower.last)
            return replace(self._neutral(real, True), neutral=False, right_y=-0.2)
        self._active_twist = None
        if s['kind'] == 'rest':
            if s['deg'] != 0.0:
                return replace(self._neutral(real, True), neutral=False, left_x=-s['deg'] / 90.0)
            return self._neutral(real, True)
        snap = replace(self._neutral(real, True), neutral=False)
        if s['kind'] == 'drive':
            cmd_rpm = self._drive_rpm(s, tick - self.started, pose)
            travel_deg = self._fb_drive(s, pose, tick)[0] if self.fb else s['deg']
            self._trace_tick(tick, s, cmd_rpm, travel_deg)
            return replace(snap, right_y=-cmd_rpm / self.cap, left_x=-travel_deg / 90.0)
        if s['kind'] == 'steer':
            return replace(snap, left_x=-s['deg'] / 90.0)
        cmd_spin = self._spin_rpm(s)
        return replace(snap, right_x=cmd_spin / min(self.cap, SPIN_CAP_RPM))

    def _reset_step_pose(self, pose):
        self.step_origin = (pose.x_mm, pose.y_mm, pose.yaw_deg) if pose is not None else None
        self.step_yaw_prev = pose.yaw_deg if pose is not None else None
        self.step_yaw_accum = 0.0

    def _update_step_pose(self, pose):
        if pose is None:
            return
        if self.step_origin is None:
            self._reset_step_pose(pose)
            return
        self.step_yaw_accum += math.remainder(pose.yaw_deg - self.step_yaw_prev, 360.0)
        self.step_yaw_prev = pose.yaw_deg

    def _steer_settled(self, tick, steer_deg):
        step = self.steps[self.index]
        if step['kind'] != 'steer' or 'settle_deg' not in step:
            return False
        if steer_deg is None or len(steer_deg) != 3 or not all(
                math.isfinite(angle)
                and abs(math.remainder(angle - step['deg'], 360.0)) <= step['settle_deg']
                for angle in steer_deg):
            self.steer_settled_since = None
            return False
        if self.steer_settled_since is None:
            self.steer_settled_since = tick
        return tick - self.steer_settled_since >= step.get('settle_s', 0.1)

    def _start_trajectory_step(self, pose):
        if self.trajectory_follower is None:
            raise FloatStop('trajectory step requires trajectory_follower')
        self.trajectory_follower.start(pose)
        self._active_twist = None

    def _trace_trajectory_end(self):
        if self.trajectory_follower is not None and self.trajectory_follower.last:
            self.event('trajectory_step_end', index=self.index, **self.trajectory_follower.last)

    def _step_done(self, tick, pose):
        s = self.steps[self.index]
        if s['kind'] == 'trajectory':
            if self.trajectory_follower is not None and self.trajectory_follower.done:
                return True
            if tick - self.started >= s['seconds']:
                raise FloatStop('trajectory step timed out before convergence')
            return False
        if tick - self.started >= s['seconds']:
            return True
        if s['kind'] == 'drive' and 'target_distance_m' in s and self.step_origin is not None and pose is not None:
            if self._remaining_m(s, pose, tick) <= (self.fb.done_tolerance_m(0.005) if self.fb else 0.005):
                return True
        if s['kind'] == 'spin' and 'target_deg' in s:
            progress = -math.copysign(1.0, s['rpm']) * self.step_yaw_accum
            if self._spin_target(s) - progress <= 0.5:
                return True
        return False

    def _step_remaining_m(self, s, pose):
        if 'target_distance_m' not in s or self.step_origin is None or pose is None:
            return None
        dist = math.hypot(pose.x_mm - self.step_origin[0], pose.y_mm - self.step_origin[1]) / 1000.0
        return s['target_distance_m'] - dist

    def _fb_drive(self, s, pose, tick):
        key = (tick, self.index)
        if self._fb_cache is None or self._fb_cache[0] != key:
            self._fb_cache = (key, self.fb.drive(s, pose, self._step_remaining_m(s, pose)))
        return self._fb_cache[1]

    def _remaining_m(self, s, pose, tick=None):
        if self.fb:
            return self._fb_drive(s, pose, tick)[1]
        return self._step_remaining_m(s, pose)

    def _spin_target(self, s):
        return self.fb.spin_target_deg(s) if self.fb else s['target_deg']

    def _trace_tick(self, tick, s, cmd_rpm, travel_deg):
        if not self.fb or tick - self._trace_at < self.trace_period_s:
            return
        self._trace_at = tick
        self.trace(step=self.index, mode=self.fb.mode, cmd_rpm=round(cmd_rpm, 2),
                   travel_deg=round(travel_deg, 3), nominal_deg=s['deg'], **self.fb.last)

    def _trace_step_end(self, pose):
        s = self.steps[self.index]
        if s['kind'] in ('drive', 'spin') and pose is not None and self.fb.origin is not None:
            x, y, yaw = self.fb._local(pose)
            self.event('pose_fb_step_end', index=self.index, kind=s['kind'], mode=self.fb.mode,
                       x_mm=round(x * 1000, 1), y_mm=round(y * 1000, 1), yaw_deg=round(yaw, 3),
                       plan=None if self.fb.segment is None or self.fb.segment['end'] is None else
                       [round(v * 1000, 1) for v in self.fb.segment['end']], **self.fb.last)

    def _drive_rpm(self, s, elapsed, pose):
        if 'target_distance_m' not in s or self.step_origin is None or pose is None:
            return step_rpm(s, elapsed)
        rem = max(0.0, self._remaining_m(s, pose, self._tick_key(elapsed)) - BRAKE_STOP_LEAD_M)
        ramp = s.get('ramp_rpm_s', 80.0)
        v_per_rpm = (2.0 * math.pi * WHEEL_RADIUS_M) / 60.0
        a_tau = ramp * BRAKE_LAG_COMP_S
        brake_rpm = math.sqrt(a_tau * a_tau + max(0.0, 2.0 * ramp * rem / v_per_rpm)) - a_tau
        mag = min(abs(s['rpm']), ramp * elapsed, max(BRAKE_CREEP_RPM, brake_rpm))
        return math.copysign(mag, s['rpm'])

    def _tick_key(self, elapsed):
        return None if self.started is None else self.started + elapsed

    def _spin_rpm(self, s):
        if 'target_deg' not in s:
            return s['rpm']
        progress = -math.copysign(1.0, s['rpm']) * self.step_yaw_accum
        rem = max(0.0, self._spin_target(s) - progress)
        mag = min(abs(s['rpm']), max(10.0, abs(s['rpm']) * rem / 30.0))
        return math.copysign(mag, s['rpm'])

    def _announce(self):
        s = self.steps[self.index]
        self.event('float_step', index=self.index, kind=s['kind'], rpm=s['rpm'], deg=s['deg'], seconds=s['seconds'],
                   ramp_rpm_s=s.get('ramp_rpm_s'))
