"""Plan-path feedback from the self-position estimate, switchable off / shadow / on.

Used by float_profile.FloatProfile (scripted grounded plans).  Today the pose is
the F405 estimate (x/y/yaw on Central V2 USB); anything with x_mm, y_mm, yaw_deg
and validity can be passed instead (e.g. a LiDAR-corrected pose later).

Without it every step is relative to where the previous step happened to end:
distance targets restart from the step origin, a spin counts its own yaw, and
canable_rc re-captures the heading-hold target after each angled segment.  The
errors therefore add up across a plan.  With feedback the plan is laid out once
in the frame of the departure pose and each step aims at its planned waypoint:

  heading  the heading-hold target stays the planned absolute yaw for the whole session
  cross    travel angle += -(kp * e + ki * integral(e ds)) - body yaw error, e = cross-track error.
           The integral is per travelled distance (speed independent) and carries over to
           the next leg: it learns the constant crab angle (measured +0.48 deg on 2026-12-06),
           which a P term alone leaves as a steady offset of crab/kp.
  along    a distance step ends at the planned waypoint, not at step-origin + distance,
           and with a tighter tolerance (along_tol_m) than the plain profile's 5 mm
  spin     a target_deg spin ends at the planned absolute yaw

Modes:
  off     nothing is computed; commands are bit-identical to the plain profile
  shadow  everything is computed and logged, nothing is applied (dry evaluation on real runs)
  on      applied; each component can be disabled in the plan

Plan JSON (optional; CLI --pose-fb overrides "mode"):
  "pose_feedback": {"mode": "on", "heading": true, "cross": true, "along": true, "spin": true,
                    "cross_kp_deg_per_m": 120, "cross_ki_deg_per_m2": 100, "max_steer_deg": 5,
                    "max_along_m": 0.05, "along_tol_m": 0.0015, "max_cross_m": 0.08, "max_spin_deg": 5}
"""
import math

MODES = ('off', 'shadow', 'on')
COMPONENTS = ('heading', 'cross', 'along', 'spin')
XY_VALID = 0x03
DEFAULTS = dict(mode='off', heading=True, cross=True, along=True, spin=True,
                cross_kp_deg_per_m=120.0, cross_ki_deg_per_m2=100.0, max_steer_deg=5.0, max_along_m=0.05,
                along_tol_m=0.0015, max_cross_m=0.08, max_spin_deg=5.0)
LIMITS = dict(cross_kp_deg_per_m=(0.0, 250.0), cross_ki_deg_per_m2=(0.0, 1000.0), max_steer_deg=(0.0, 10.0),
              max_along_m=(0.0, 0.10), along_tol_m=(0.0005, 0.010), max_cross_m=(0.01, 0.20),
              max_spin_deg=(0.0, 10.0))
# Cap lateral crossover frequency omega_c = v * (pi/180) * kp at high speeds
# (>= 210 rpm) to avoid steering oscillation from CAN/actuator phase lag.
CROSS_MAX_OMEGA_RAD_S = 1.5
WHEEL_V_PER_RPM = 2.0 * math.pi * 0.0325 / 60.0


class PoseFeedbackStop(RuntimeError):
    pass


def parse_config(raw, mode_override=None):
    raw = dict(raw or {})
    unknown = set(raw) - set(DEFAULTS)
    if unknown:
        raise ValueError(f'pose_feedback: unknown keys {sorted(unknown)}')
    cfg = dict(DEFAULTS, **raw)
    if mode_override not in (None, 'plan'):
        cfg['mode'] = mode_override
    if cfg['mode'] not in MODES:
        raise ValueError(f'pose_feedback.mode must be one of {MODES}')
    for key in COMPONENTS:
        if not isinstance(cfg[key], bool):
            raise ValueError(f'pose_feedback.{key} must be true/false')
    for key, (lo, hi) in LIMITS.items():
        value = cfg[key]
        if not isinstance(value, (int, float)) or not math.isfinite(value) or not lo <= value <= hi:
            raise ValueError(f'pose_feedback.{key} must be in [{lo}, {hi}]')
        cfg[key] = float(value)
    return cfg


def _clamp(value, limit):
    return max(-limit, min(limit, value))


def _wrap_deg(angle):
    return math.remainder(angle, 360.0)


class PoseFeedback:
    """Planned waypoints in the departure frame and the corrections toward them."""

    def __init__(self, steps, config=None, mode_override=None):
        self.cfg = parse_config(config, mode_override)
        self.mode = self.cfg['mode']
        self.steps = steps
        self.origin = None          # (x_mm, y_mm, yaw_deg) at profile start, F405 frame
        self.plan = None            # planned pose at the current step start: (x_m, y_m, continuous yaw_deg)
        self.segment = None         # current drive segment
        self.spin_correction_deg = 0.0
        self.position_anchored = True
        self.yaw_anchored = True
        self.nominal_deg = 0.0
        self.cross_integral_deg = 0.0   # learned crab correction, kept across legs
        self.prev_xy = None
        self.last = {}

    # -- state -----------------------------------------------------------------
    @property
    def computing(self):
        return self.mode != 'off'

    def applies(self, component):
        return self.mode == 'on' and self.cfg[component]

    def _local(self, pose):
        """Pose in the departure frame: (x_m, y_m, yaw_deg); yaw stays continuous like the F405 yaw."""
        ox, oy, oyaw = self.origin
        dx, dy = (pose.x_mm - ox) / 1000.0, (pose.y_mm - oy) / 1000.0
        c, s = math.cos(math.radians(oyaw)), math.sin(math.radians(oyaw))
        return c * dx + s * dy, -s * dx + c * dy, pose.yaw_deg - oyaw

    def _require(self, pose):
        if pose is None:
            raise PoseFeedbackStop('pose feedback: no pose')
        if getattr(pose, 'validity', XY_VALID) & XY_VALID != XY_VALID:
            raise PoseFeedbackStop('pose feedback: position invalid')

    def start(self, pose):
        if not self.computing:
            return
        self._require(pose)
        self.origin = (pose.x_mm, pose.y_mm, pose.yaw_deg)
        self.plan = (0.0, 0.0, 0.0)

    def heading_target_deg(self):
        """Absolute (F405 frame) heading-hold target, or None to keep canable_rc's own capture."""
        if not self.applies('heading') or self.origin is None:
            return None
        return self.origin[2] + self.plan[2]

    # -- step boundaries ------------------------------------------------------
    def end_step(self, step, pose):
        """Advance the planned pose past a finished step."""
        if not self.computing or self.origin is None:
            return
        x, y, yaw = self.plan
        if step['kind'] == 'drive':
            if self.segment is not None and self.segment['end'] is not None:
                x, y = self.segment['end']
            else:
                self.position_anchored = False
        elif step['kind'] == 'spin':
            if 'target_deg' in step:
                yaw -= math.copysign(step['target_deg'], step['rpm'])     # continuous, like the hold target
            else:
                self.yaw_anchored = False
        self.plan = (x, y, yaw)
        self.segment = None
        self.prev_xy = None

    def begin_step(self, step, pose):
        if not self.computing or self.origin is None:
            return
        self.nominal_deg = step.get('deg', 0.0) if step['kind'] == 'drive' else 0.0
        if pose is not None:
            here = self._local(pose)
            x, y, yaw = self.plan
            # A step without a planned end (time-only drive / spin) re-anchors the plan to the pose.
            if not self.position_anchored:
                x, y = here[0], here[1]
                self.position_anchored = True
            if not self.yaw_anchored:
                yaw = here[2]
                self.yaw_anchored = True
            self.plan = (x, y, yaw)
        x, y, yaw = self.plan
        if step['kind'] == 'drive':
            sign = 1.0 if step['rpm'] > 0 else -1.0
            theta = math.radians(yaw + step['deg'])
            ux, uy = sign * math.cos(theta), sign * math.sin(theta)
            end = None
            if 'target_distance_m' in step:
                end = (x + ux * step['target_distance_m'], y + uy * step['target_distance_m'])
            self.segment = dict(start=(x, y), u=(ux, uy), end=end)
        elif step['kind'] == 'spin' and 'target_deg' in step and pose is not None:
            # Already ahead in the spin direction -> turn that much less (bounded).
            direction = -math.copysign(1.0, step['rpm'])
            error = _wrap_deg(self._local(pose)[2] - yaw)
            self.spin_correction_deg = _clamp(-direction * error, self.cfg['max_spin_deg'])
        else:
            self.spin_correction_deg = 0.0

    # -- per tick -------------------------------------------------------------
    def drive(self, step, pose, step_remaining_m):
        """Corrections for a drive step.

        Returns (travel_deg, remaining_m): what to command if the components are
        applied.  `step_remaining_m` is the plain profile's remaining distance
        (step-origin based) or None for a time-only step.
        """
        travel_deg, remaining = step['deg'], step_remaining_m
        if not self.computing or self.origin is None or self.segment is None:
            return travel_deg, remaining
        self._require(pose)
        px, py, pyaw = self._local(pose)
        seg = self.segment
        ux, uy = seg['u']
        rx, ry = px - seg['start'][0], py - seg['start'][1]
        cross = -uy * rx + ux * ry                      # + = left of the travel direction
        yaw_error = _wrap_deg(pyaw - self.plan[2])
        if abs(cross) > self.cfg['max_cross_m']:
            raise PoseFeedbackStop(f'pose feedback: {cross * 1000:+.0f} mm off the planned line')
        if self.prev_xy is not None and (self.mode == 'shadow' or self.applies('cross')):
            ds = math.hypot(px - self.prev_xy[0], py - self.prev_xy[1])
            self.cross_integral_deg = _clamp(self.cross_integral_deg + self.cfg['cross_ki_deg_per_m2'] * cross * ds,
                                             self.cfg['max_steer_deg'])
        self.prev_xy = (px, py)
        v_step = abs(step.get('rpm', 0.0)) * WHEEL_V_PER_RPM
        kp_eff = self.cfg['cross_kp_deg_per_m']
        if v_step > 0.0:
            kp_eff = min(kp_eff, CROSS_MAX_OMEGA_RAD_S / (v_step * math.pi / 180.0))
        steer = _clamp(-kp_eff * cross - self.cross_integral_deg, self.cfg['max_steer_deg'])
        yaw_comp = _clamp(-yaw_error, self.cfg['max_steer_deg'])
        total_steer = _clamp(steer + yaw_comp, self.cfg['max_steer_deg'])
        fb_remaining = None
        if seg['end'] is not None:
            fb_remaining = ux * (seg['end'][0] - px) + uy * (seg['end'][1] - py)
            if step_remaining_m is not None:
                fb_remaining = step_remaining_m + _clamp(fb_remaining - step_remaining_m, self.cfg['max_along_m'])
        self.last = dict(cross_mm=round(cross * 1000, 2), yaw_error_deg=round(yaw_error, 3),
                         integral_deg=round(self.cross_integral_deg, 3),
                         steer_deg=round(steer, 3), yaw_comp_deg=round(yaw_comp, 3),
                         total_steer_deg=round(total_steer, 3),
                         remaining_mm=None if fb_remaining is None else round(fb_remaining * 1000, 1),
                         step_remaining_mm=None if step_remaining_m is None else round(step_remaining_m * 1000, 1))
        if self.applies('cross'):
            travel_deg = step['deg'] + total_steer
        if self.applies('along') and fb_remaining is not None:
            remaining = fb_remaining
        return travel_deg, remaining

    def done_tolerance_m(self, plain_m):
        return self.cfg['along_tol_m'] if self.applies('along') else plain_m

    def spin_target_deg(self, step):
        """Spin progress needed to finish a target_deg spin."""
        target = step['target_deg']
        self.last = dict(spin_correction_deg=round(self.spin_correction_deg, 3))
        return target + self.spin_correction_deg if self.applies('spin') else target

    def summary(self):
        return dict(mode=self.mode, **{k: self.cfg[k] for k in COMPONENTS},
                    cross_kp_deg_per_m=self.cfg['cross_kp_deg_per_m'], max_steer_deg=self.cfg['max_steer_deg'])
