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
  {"kind": "steer", "deg": 45, "seconds": 2.5}          steering only, wheel command 0
  {"kind": "spin",  "rpm": 20, "seconds": 3}            in-place rotation posture at rpm
  {"kind": "rest",  "seconds": 1.5}                     R1 held, all inputs neutral
A rest is inserted automatically whenever the step kind changes.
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
SPIN_CAP_RPM = 45.0       # canable_rc.py manual spin cap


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


def validate(steps, cap_rpm):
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
        if kind == 'steer' and not abs(deg) <= 90 or kind == 'drive' and not abs(deg) <= 45:
            raise ValueError(f'step {i}: steer within ±90 deg, travel angle within ±45 deg')
        out.append(dict(kind=kind, rpm=rpm, deg=deg, seconds=float(seconds)))
    with_rest = []
    for s in out:
        if with_rest and with_rest[-1]['kind'] != s['kind'] and 'rest' not in (s['kind'], with_rest[-1]['kind']):
            with_rest.append(dict(kind='rest', rpm=0.0, deg=0.0, seconds=AUTO_REST_S))
        elif with_rest and s['kind'] == 'drive' and with_rest[-1]['kind'] == 'drive':
            with_rest.append(dict(kind='rest', rpm=0.0, deg=0.0, seconds=AUTO_REST_S))
        with_rest.append(s)
    return with_rest


def load_profile(spec, cap_rpm):
    if spec == 'default':
        return validate(default_steps(cap_rpm), cap_rpm)
    with open(spec) as f:
        return validate(json.load(f).get('steps'), cap_rpm)


class FloatProfile:
    def __init__(self, steps, cap_rpm, event=lambda *_a, **_k: None):
        self.steps = steps
        self.cap = float(cap_rpm)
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
            return replace(snap, right_y=-s['rpm'] / self.cap, left_x=-s['deg'] / 90.0)
        if s['kind'] == 'steer':
            return replace(snap, left_x=-s['deg'] / 90.0)
        return replace(snap, right_x=s['rpm'] / min(self.cap, SPIN_CAP_RPM))

    def _announce(self):
        s = self.steps[self.index]
        self.event('float_step', index=self.index, kind=s['kind'], rpm=s['rpm'], deg=s['deg'], seconds=s['seconds'])
