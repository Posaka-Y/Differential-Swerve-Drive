"""Scripted input for floated and grounded Central V2 manual RC sessions.

Used by drive_rc.py --central-v2-manual --float-profile default|PLAN.json.
The human still presses Options to energize (nothing here can arm the robot)
and supervises with DualSense Circle and the hardware E-stop. After arming this
module *synthesizes* the operator's R1 and sticks, step by step, so every unit
sees the same repeatable commands; tools/linux/float_bench_report.py evaluates
the log. Every doubt raises FloatStop, which the runner turns into STOP and
power off without restarting:
  * the operator touches R1 or a stick after arming (manual override / abort),
  * F405 odometry exceeds the displacement, yaw or speed limit for the selected mode,
  * a step exceeds the session wheel cap.

Step kinds (plan JSON: {"steps": [...]}):
  {"kind": "drive", "rpm": 20, "seconds": 3, "deg": 0}  wheels at rpm (+ = body forward), steer deg (+ = left)
      optional "ramp_rpm_s": trapezoid inside the step (ramp up, hold, ramp down at that rate)
  {"kind": "steer", "deg": 45, "seconds": 2.5}          steering only, wheel command 0
  {"kind": "spin",  "rpm": 20, "seconds": 3}            in-place rotation posture at rpm
  {"kind": "rest",  "seconds": 1.5}                     R1 held, all inputs neutral
Consecutive drive steps and changes between motion kinds receive a rest,
except when a steer step already aims the wheels for the next drive.
"""
import json
import math
from dataclasses import replace

KINDS = ('drive', 'steer', 'spin', 'rest')
HANDS_OFF = 0.25          # |stick| above this after arming counts as operator input
FLOAT_MOVE_M = 0.03       # body displacement that means "not floated"
FLOAT_YAW_DEG = 3.0
FLOAT_SPEED_MPS = 0.05
AUTO_REST_S = 1.5
SPIN_CAP_RPM = 45.0       # drive_rc.py manual spin cap
# Grounded variant (2026-12-02): same scripted inputs on the floor, so a float
# run and a ground run of one plan differ only by the ground load (Sim fit).
WHEEL_RADIUS_M = 0.0325
GROUND_PLAN_MAX_M = 0.40  # default planned |net forward travel| bound at every step
GROUND_PLAN_HARD_MAX_M = 2.0  # plan "max_travel_m" may raise the bound up to this
GROUND_MOVE_MARGIN_M = 0.10   # measured body displacement stop = bound + margin
GROUND_YAW_HARD_MAX_DEG = 180.0  # plan "max_yaw_deg" may raise the 10 deg yaw stop for spin plans
GROUND_YAW_DEG = 10.0
GROUND_SPEED_MARGIN = 3.0 # x cap wheel surface speed (launch peaks reach ~2x target)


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


def validate(steps, cap_rpm, max_travel_deg=45.0):
    if not isinstance(steps, list) or not steps:
        raise ValueError('float profile needs a non-empty step list')
    out = []
    for i, s in enumerate(steps):
        kind = s.get('kind') if isinstance(s, dict) else None
        seconds = s.get('seconds') if isinstance(s, dict) else None
        if kind not in KINDS or not isinstance(seconds, (int, float)) or not 0.5 <= seconds <= 20:
            raise ValueError(f'step {i}: kind in {KINDS} and seconds in [0.5, 20] required')
        rpm = float(s.get('rpm', 0.0))
        deg = float(s.get('deg', 0.0))
        if not (math.isfinite(rpm) and math.isfinite(deg)):
            raise ValueError(f'step {i}: rpm/deg must be finite')
        if kind in ('drive', 'spin') and not 0 < abs(rpm) <= (cap_rpm if kind == 'drive' else min(cap_rpm, SPIN_CAP_RPM)):
            raise ValueError(f'step {i}: |rpm| must be in (0, session cap]')
        if kind == 'steer' and not abs(deg) <= 90 or kind == 'drive' and not abs(deg) <= max_travel_deg:
            raise ValueError(f'step {i}: steer within ±90 deg, travel angle within ±{max_travel_deg:g} deg')
        step = dict(kind=kind, rpm=rpm, deg=deg, seconds=float(seconds))
        if 'ramp_rpm_s' in s:
            ramp = s['ramp_rpm_s']
            if kind != 'drive' or not isinstance(ramp, (int, float)) or not 1 <= ramp <= 2000 \
                    or 2 * abs(rpm) / ramp > seconds:
                raise ValueError(f'step {i}: ramp_rpm_s in [1, 2000] on a drive step long enough to ramp up and down')
            step['ramp_rpm_s'] = float(ramp)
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


def planned_travel_m(steps):
    """Max planar distance from the start a plan commands (commanded rpm, no slip; deg = travel angle)."""
    x = y = peak = 0.0
    for s in steps:
        if s['kind'] == 'drive':
            ramp = s.get('ramp_rpm_s')
            hold = s['seconds'] - (2 * abs(s['rpm']) / ramp if ramp else 0.0)
            ramp_s = (s['seconds'] - hold) / 2
            v = s['rpm'] / 60 * 2 * math.pi * WHEEL_RADIUS_M
            x += v * (hold + ramp_s) * math.cos(math.radians(s['deg']))
            y += v * (hold + ramp_s) * math.sin(math.radians(s['deg']))
            peak = max(peak, math.hypot(x, y))
    return peak


def check_ground_plan(steps, max_travel_m=GROUND_PLAN_MAX_M):
    if not isinstance(max_travel_m, (int, float)) or not 0 < max_travel_m <= GROUND_PLAN_HARD_MAX_M:
        raise ValueError(f'max_travel_m must be in (0, {GROUND_PLAN_HARD_MAX_M}] m')
    travel = planned_travel_m(steps)
    if travel > max_travel_m:
        raise ValueError(f'grounded plan reaches {travel:.2f} m from start (limit {max_travel_m} m)')
    return steps


def load_profile(spec, cap_rpm, grounded=False):
    plan = {}
    if spec == 'default':
        steps = validate(default_steps(cap_rpm), cap_rpm)
    else:
        with open(spec) as f:
            plan = json.load(f)
        steps = validate(plan.get('steps'), cap_rpm, max_travel_deg=90.0 if grounded else 45.0)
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
    def __init__(self, steps, cap_rpm, event=lambda *_a, **_k: None, grounded=False):
        self.steps = steps
        self.cap = float(cap_rpm)
        self.grounded = grounded
        self.event = event
        self.index = None          # None until the steering alignment is done
        self.started = None
        self.origin = None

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

    def apply(self, tick, real, armed, aligned, pose):
        """real: the operator's snapshot. Returns the snapshot to use, or 'done'."""
        if not armed:
            return real                     # Options and the arming wait stay the operator's
        self._check_operator(real)
        self._check_floated(pose)
        if not aligned:
            return self._neutral(real, True)  # neutral R1: StartSteeringAlignment
        if self.index is None:
            self.index, self.started = 0, tick
            self.event('float_profile_start', steps=len(self.steps), cap_rpm=self.cap)
            self._announce()
        while tick - self.started >= self.steps[self.index]['seconds']:
            self.index += 1
            self.started = tick
            if self.index >= len(self.steps):
                self.event('float_profile_done')
                return 'done'
            self._announce()
        s = self.steps[self.index]
        if s['kind'] == 'rest':
            return self._neutral(real, True)
        snap = replace(self._neutral(real, True), neutral=False)
        if s['kind'] == 'drive':
            return replace(snap, right_y=-step_rpm(s, tick - self.started) / self.cap, left_x=-s['deg'] / 90.0)
        if s['kind'] == 'steer':
            return replace(snap, left_x=-s['deg'] / 90.0)
        return replace(snap, right_x=s['rpm'] / min(self.cap, SPIN_CAP_RPM))

    def _announce(self):
        s = self.steps[self.index]
        self.event('float_step', index=self.index, kind=s['kind'], rpm=s['rpm'], deg=s['deg'], seconds=s['seconds'],
                   ramp_rpm_s=s.get('ramp_rpm_s'))
