"""Closed-loop 2D trajectory follower (world FF + P correction -> body twist).

Supports three switchable modes matching PoseFeedback:
  - off:    returns pure feedforward twist in the reference frame (no pose needed)
  - shadow: returns pure feedforward twist while computing & logging FB terms and bounds
  - on:     applies bounded world-frame P corrections rotated into current body frame

After trajectory.duration_s is reached, performs a short convergence hold until
position and yaw errors settle within end tolerances or settle_timeout_s elapses.
"""
from __future__ import annotations

import math
from typing import Any

from path_planner import TimeOptimalTrajectory

MODES = ('off', 'shadow', 'on')
XY_VALID = 0x03

DEFAULTS: dict[str, Any] = {
    'mode': 'on',
    'kp_xy': 2.0,
    'kp_yaw': 2.5,
    'max_vel_corr_mps': 0.20,
    'max_omega_corr_rad_s': 0.60,
    'v_cap_mps': None,
    'omega_cap_rad_s': None,
    'max_pos_err_m': 0.15,
    'max_yaw_err_deg': 15.0,
    'end_pos_tol_m': 0.006,
    'end_yaw_tol_deg': 0.8,
    'settle_timeout_s': 1.0,
    'end_settle_s': 0.05,
}

LIMITS: dict[str, tuple[float, float]] = {
    'kp_xy': (0.0, 10.0),
    'kp_yaw': (0.0, 10.0),
    'max_vel_corr_mps': (0.0, 1.0),
    'max_omega_corr_rad_s': (0.0, 4.0),
    'max_pos_err_m': (0.01, 1.0),
    'max_yaw_err_deg': (1.0, 90.0),
    'end_pos_tol_m': (0.001, 0.20),
    'end_yaw_tol_deg': (0.1, 15.0),
    'settle_timeout_s': (0.0, 5.0),
    'end_settle_s': (0.0, 1.0),
}


class TrajectoryStop(RuntimeError):
    """Raised when pose validity is lost or trajectory tracking deviates past safety bounds."""


def _clamp(value: float, bound: float) -> float:
    return max(-bound, min(bound, value))


def parse_config(
    raw: dict[str, Any] | None,
    trajectory: TimeOptimalTrajectory,
    mode_override: str | None = None,
) -> dict[str, Any]:
    raw_dict = dict(raw or {})
    unknown = set(raw_dict) - set(DEFAULTS)
    if unknown:
        raise ValueError(f'trajectory.follower: unknown keys {sorted(unknown)}')

    cfg = dict(DEFAULTS, **raw_dict)
    if mode_override not in (None, 'plan'):
        cfg['mode'] = mode_override
    if cfg['mode'] not in MODES:
        raise ValueError(f'trajectory.follower.mode must be one of {MODES}')

    for key, (lo, hi) in LIMITS.items():
        val = cfg[key]
        if isinstance(val, bool) or not isinstance(val, (int, float)) or not math.isfinite(val) or not lo <= val <= hi:
            raise ValueError(f'trajectory.follower.{key} must be in [{lo}, {hi}]')
        cfg[key] = float(val)

    if cfg['v_cap_mps'] is None:
        cfg['v_cap_mps'] = max(trajectory.constraints.v_max_mps + cfg['max_vel_corr_mps'], 0.60)
    else:
        val = cfg['v_cap_mps']
        if isinstance(val, bool) or not isinstance(val, (int, float)) or not math.isfinite(val) or not 0.05 <= val <= 3.0:
            raise ValueError('trajectory.follower.v_cap_mps must be in [0.05, 3.0]')
        cfg['v_cap_mps'] = float(val)

    if cfg['omega_cap_rad_s'] is None:
        cfg['omega_cap_rad_s'] = trajectory.constraints.omega_max_rad_s + cfg['max_omega_corr_rad_s']
    else:
        val = cfg['omega_cap_rad_s']
        if isinstance(val, bool) or not isinstance(val, (int, float)) or not math.isfinite(val) or not 0.05 <= val <= 10.0:
            raise ValueError('trajectory.follower.omega_cap_rad_s must be in [0.05, 10.0]')
        cfg['omega_cap_rad_s'] = float(val)

    return cfg


class TrajectoryFollower:
    """Follows a TimeOptimalTrajectory in world coordinates and outputs body twist."""

    def __init__(
        self,
        trajectory: TimeOptimalTrajectory,
        config: dict[str, Any] | None = None,
        mode_override: str | None = None,
    ) -> None:
        self.trajectory = trajectory
        self.cfg = parse_config(config, trajectory, mode_override)
        self.mode: str = self.cfg['mode']
        self.origin: tuple[float, float, float] | None = None
        self.done: bool = False
        self._settle_started_s: float | None = None
        self._in_tol_since_s: float | None = None
        self.last: dict[str, Any] = {}

    @property
    def computing(self) -> bool:
        return self.mode != 'off'

    def start(self, pose: Any = None) -> None:
        self.done = False
        self._settle_started_s = None
        self._in_tol_since_s = None
        self.last = {}
        if pose is not None:
            if self.computing:
                self._require_pose(pose)
            self.origin = (float(pose.x_mm), float(pose.y_mm), float(pose.yaw_deg))
        else:
            if self.computing:
                raise TrajectoryStop('trajectory follower: missing start pose')
            self.origin = None

    def _require_pose(self, pose: Any) -> None:
        if pose is None:
            raise TrajectoryStop('trajectory follower: no pose')
        if getattr(pose, 'validity', XY_VALID) & XY_VALID != XY_VALID:
            raise TrajectoryStop('trajectory follower: position invalid')

    def _local(self, pose: Any) -> tuple[float, float, float]:
        if self.origin is None:
            return float(pose.x_mm) / 1000.0, float(pose.y_mm) / 1000.0, float(pose.yaw_deg)
        ox, oy, oyaw = self.origin
        dx = (float(pose.x_mm) - ox) / 1000.0
        dy = (float(pose.y_mm) - oy) / 1000.0
        rad = math.radians(oyaw)
        c, s = math.cos(rad), math.sin(rad)
        return c * dx + s * dy, -s * dx + c * dy, float(pose.yaw_deg) - oyaw

    def update(self, elapsed_s: float, pose: Any) -> tuple[float, float, float]:
        """Compute body-frame (vx_mps, vy_mps, omega_rad_s) for elapsed_s."""
        ref = self.trajectory.sample(elapsed_s)
        psi_ref = math.radians(ref.yaw_deg)
        c_ff, s_ff = math.cos(psi_ref), math.sin(psi_ref)
        vx_body_ff = c_ff * ref.vx_mps + s_ff * ref.vy_mps
        vy_body_ff = -s_ff * ref.vx_mps + c_ff * ref.vy_mps
        omega_ff = ref.omega_rad_s

        at_end = elapsed_s >= self.trajectory.duration_s

        if self.mode == 'off':
            local_x = local_y = local_yaw = pos_err = yaw_err_deg = 0.0
            if pose is not None and (getattr(pose, 'validity', XY_VALID) & XY_VALID == XY_VALID):
                local_x, local_y, local_yaw = self._local(pose)
                pos_err = math.hypot(ref.x_m - local_x, ref.y_m - local_y)
                yaw_err_deg = math.remainder(ref.yaw_deg - local_yaw, 360.0)
            if at_end:
                self.done = True
                cmd = (0.0, 0.0, 0.0)
            else:
                cmd = (vx_body_ff, vy_body_ff, omega_ff)
            self.last = {
                'mode': self.mode,
                't_s': round(ref.t_s, 4),
                'ref_x_m': round(ref.x_m, 4),
                'ref_y_m': round(ref.y_m, 4),
                'ref_yaw_deg': round(ref.yaw_deg, 3),
                'local_x_m': round(local_x, 4),
                'local_y_m': round(local_y, 4),
                'local_yaw_deg': round(local_yaw, 3),
                'pos_err_mm': round(pos_err * 1000.0, 2),
                'yaw_err_deg': round(yaw_err_deg, 3),
                'vx_cmd': round(cmd[0], 4),
                'vy_cmd': round(cmd[1], 4),
                'omega_cmd': round(cmd[2], 4),
                'settling': False,
                'done': self.done,
            }
            return cmd

        self._require_pose(pose)
        local_x, local_y, local_yaw = self._local(pose)
        ex = ref.x_m - local_x
        ey = ref.y_m - local_y
        pos_err = math.hypot(ex, ey)
        eyaw_rad = math.radians(math.remainder(ref.yaw_deg - local_yaw, 360.0))
        yaw_err_deg = math.degrees(eyaw_rad)

        if pos_err > self.cfg['max_pos_err_m']:
            raise TrajectoryStop(f'trajectory follower: position error {pos_err * 1000:.1f} mm exceeded {self.cfg["max_pos_err_m"] * 1000:.0f} mm')
        if abs(yaw_err_deg) > self.cfg['max_yaw_err_deg']:
            raise TrajectoryStop(f'trajectory follower: yaw error {yaw_err_deg:+.2f} deg exceeded {self.cfg["max_yaw_err_deg"]:.1f} deg')

        dvx = self.cfg['kp_xy'] * ex
        dvy = self.cfg['kp_xy'] * ey
        dv_mag = math.hypot(dvx, dvy)
        max_dv = self.cfg['max_vel_corr_mps']
        if dv_mag > max_dv and dv_mag > 1e-12:
            scale = max_dv / dv_mag
            dvx *= scale
            dvy *= scale
        elif max_dv == 0.0:
            dvx = dvy = 0.0

        domega = _clamp(self.cfg['kp_yaw'] * eyaw_rad, self.cfg['max_omega_corr_rad_s'])

        vx_w = ref.vx_mps + dvx
        vy_w = ref.vy_mps + dvy
        v_mag = math.hypot(vx_w, vy_w)
        v_cap = self.cfg['v_cap_mps']
        if v_mag > v_cap and v_mag > 1e-12:
            scale = v_cap / v_mag
            vx_w *= scale
            vy_w *= scale

        omega_fb = _clamp(ref.omega_rad_s + domega, self.cfg['omega_cap_rad_s'])

        psi_cur = math.radians(local_yaw)
        c_cur, s_cur = math.cos(psi_cur), math.sin(psi_cur)
        vx_body_fb = c_cur * vx_w + s_cur * vy_w
        vy_body_fb = -s_cur * vx_w + c_cur * vy_w

        settling = False
        if at_end:
            settling = True
            if self._settle_started_s is None:
                self._settle_started_s = elapsed_s
            in_tol = pos_err <= self.cfg['end_pos_tol_m'] and abs(yaw_err_deg) <= self.cfg['end_yaw_tol_deg']
            if in_tol:
                if self._in_tol_since_s is None:
                    self._in_tol_since_s = elapsed_s
            else:
                self._in_tol_since_s = None

            settled_hold = (
                self._in_tol_since_s is not None
                and (elapsed_s - self._in_tol_since_s) >= self.cfg['end_settle_s']
            )
            timed_out = (elapsed_s - self._settle_started_s) >= self.cfg['settle_timeout_s']
            if settled_hold or timed_out:
                self.done = True
                cmd = (0.0, 0.0, 0.0)
            elif self.mode == 'on':
                cmd = (vx_body_fb, vy_body_fb, omega_fb)
            else:
                cmd = (0.0, 0.0, 0.0)
        else:
            cmd = (vx_body_fb, vy_body_fb, omega_fb) if self.mode == 'on' else (vx_body_ff, vy_body_ff, omega_ff)

        self.last = {
            'mode': self.mode,
            't_s': round(ref.t_s, 4),
            'ref_x_m': round(ref.x_m, 4),
            'ref_y_m': round(ref.y_m, 4),
            'ref_yaw_deg': round(ref.yaw_deg, 3),
            'local_x_m': round(local_x, 4),
            'local_y_m': round(local_y, 4),
            'local_yaw_deg': round(local_yaw, 3),
            'pos_err_mm': round(pos_err * 1000.0, 2),
            'yaw_err_deg': round(yaw_err_deg, 3),
            'vx_ff': round(vx_body_ff, 4),
            'vy_ff': round(vy_body_ff, 4),
            'omega_ff': round(omega_ff, 4),
            'vx_fb': round(vx_body_fb, 4),
            'vy_fb': round(vy_body_fb, 4),
            'omega_fb': round(omega_fb, 4),
            'vx_cmd': round(cmd[0], 4),
            'vy_cmd': round(cmd[1], 4),
            'omega_cmd': round(cmd[2], 4),
            'settling': settling,
            'done': self.done,
        }
        return cmd

    def summary(self) -> dict[str, Any]:
        return {
            'mode': self.mode,
            'kp_xy': self.cfg['kp_xy'],
            'kp_yaw': self.cfg['kp_yaw'],
            'max_vel_corr_mps': self.cfg['max_vel_corr_mps'],
            'max_omega_corr_rad_s': self.cfg['max_omega_corr_rad_s'],
            'v_cap_mps': self.cfg['v_cap_mps'],
            'max_pos_err_m': self.cfg['max_pos_err_m'],
            'max_yaw_err_deg': self.cfg['max_yaw_err_deg'],
            'duration_s': round(self.trajectory.duration_s, 3),
        }
