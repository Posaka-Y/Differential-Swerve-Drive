"""Closed-loop 2D trajectory follower (world FF + P/adaptive correction -> body twist).

Supports three switchable modes matching PoseFeedback:
  - off:    returns pure feedforward twist in the reference frame (no pose needed)
  - shadow: returns pure feedforward twist while computing & logging FB terms and bounds
  - on:     applies bounded world-frame corrections rotated into current body frame

High-speed (300-1200 rpm) enhancements (backward-compatible via config):
  - lead_time_s:          feedforward lookahead compensating transport delay T_d
  - kv_accel_ff_s:        acceleration feedforward (tau_ff * a_ref) compensating lag tau_v
  - pose_delay_s:         sensor delay offset when evaluating position tracking error
  - speed_gain_schedule:  LQR / damping-ratio speed-adaptive position gain scheduling
  - kd_end_s / end_speed_tol_mps: terminal damping & speed-gated convergence settle
"""
from __future__ import annotations

import math
from typing import Any

from path_planner import CURVE_SLOWDOWN_MIN_SCALE, TimeOptimalTrajectory

MODES = ('off', 'shadow', 'on')
XY_VALID = 0x03
CURVE_MIN_CURVATURE_PER_M = 0.25
CURVE_PROJECTION_WINDOW_M = 0.25
CURVE_SLOWDOWN_START_M = 0.025
CURVE_SLOWDOWN_FULL_M = 0.090
CURVE_SCALE_BRAKE_PER_S = 0.80
CURVE_SCALE_RECOVER_PER_S = 0.45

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
    'lead_time_s': 0.0,
    'kv_accel_ff_s': 0.0,
    'pose_delay_s': 0.0,
    'speed_gain_schedule': False,
    'damping_ratio': 0.707,
    'speed_schedule_ref_mps': 1.5,
    'min_kp_xy': 0.5,
    'accel_fd_dt_s': 0.005,
    'kd_end_s': 0.0,
    'end_speed_tol_mps': None,
    'curve_slowdown': False,
}

LIMITS: dict[str, tuple[float, float]] = {
    'kp_xy': (0.0, 10.0),
    'kp_yaw': (0.0, 10.0),
    'max_vel_corr_mps': (0.0, 2.0),
    'max_omega_corr_rad_s': (0.0, 4.0),
    'max_pos_err_m': (0.01, 1.0),
    'max_yaw_err_deg': (1.0, 90.0),
    'end_pos_tol_m': (0.001, 0.20),
    'end_yaw_tol_deg': (0.1, 15.0),
    'settle_timeout_s': (0.0, 5.0),
    'end_settle_s': (0.0, 1.0),
    'lead_time_s': (0.0, 0.50),
    'kv_accel_ff_s': (0.0, 0.50),
    'pose_delay_s': (0.0, 0.50),
    'damping_ratio': (0.2, 5.0),
    'speed_schedule_ref_mps': (0.1, 10.0),
    'min_kp_xy': (0.0, 10.0),
    'accel_fd_dt_s': (0.001, 0.05),
    'kd_end_s': (0.0, 1.0),
}


class TrajectoryStop(RuntimeError):
    """Raised when pose validity is lost or trajectory tracking deviates past safety bounds."""


def _clamp(value: float, bound: float) -> float:
    return max(-bound, min(bound, value))


def _is_num(val: Any) -> bool:
    return not isinstance(val, bool) and isinstance(val, (int, float)) and math.isfinite(val)


def high_speed_follower_config(
    *,
    td_s: float = 0.075,
    tau_v_s: float = 0.025,
    pose_delay_s: float = 0.0,
    kp_xy: float = 2.5,
    kp_yaw: float = 2.5,
    max_vel_corr_mps: float = 0.45,
    max_omega_corr_rad_s: float = 0.80,
    damping_ratio: float = 0.75,
    speed_schedule_ref_mps: float = 1.5,
    kd_end_s: float = 0.08,
    end_speed_tol_mps: float = 0.08,
    mode: str = 'on',
) -> dict[str, Any]:
    """Build a high-speed TrajectoryFollower config parameterized by identified plant (T_d, tau_v)."""
    lead_cmd = max(0.0, float(td_s) - float(pose_delay_s))
    return {
        'mode': mode,
        'kp_xy': kp_xy,
        'kp_yaw': kp_yaw,
        'max_vel_corr_mps': max_vel_corr_mps,
        'max_omega_corr_rad_s': max_omega_corr_rad_s,
        'lead_time_s': lead_cmd,
        'kv_accel_ff_s': max(0.0, float(tau_v_s)),
        'pose_delay_s': max(0.0, float(pose_delay_s)),
        'speed_gain_schedule': True,
        'damping_ratio': damping_ratio,
        'speed_schedule_ref_mps': speed_schedule_ref_mps,
        'kd_end_s': kd_end_s,
        'end_speed_tol_mps': end_speed_tol_mps,
    }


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

    if not isinstance(cfg['speed_gain_schedule'], bool):
        raise ValueError('trajectory.follower.speed_gain_schedule must be true/false')
    if not isinstance(cfg['curve_slowdown'], bool):
        raise ValueError('trajectory.follower.curve_slowdown must be true/false')

    for key, (lo, hi) in LIMITS.items():
        val = cfg[key]
        if not _is_num(val) or not lo <= val <= hi:
            raise ValueError(f'trajectory.follower.{key} must be in [{lo}, {hi}]')
        cfg[key] = float(val)

    if cfg['end_speed_tol_mps'] is not None:
        val = cfg['end_speed_tol_mps']
        if not _is_num(val) or not 0.005 <= val <= 1.0:
            raise ValueError('trajectory.follower.end_speed_tol_mps must be in [0.005, 1.0]')
        cfg['end_speed_tol_mps'] = float(val)

    if cfg['v_cap_mps'] is None:
        a_peak = max(trajectory.constraints.a_acc_mps2, trajectory.constraints.a_dec_mps2)
        ff_margin = cfg['kv_accel_ff_s'] * a_peak
        cfg['v_cap_mps'] = max(trajectory.constraints.v_max_mps + cfg['max_vel_corr_mps'] + ff_margin, 0.60)
    else:
        val = cfg['v_cap_mps']
        if not _is_num(val) or not 0.05 <= val <= 6.0:
            raise ValueError('trajectory.follower.v_cap_mps must be in [0.05, 6.0]')
        cfg['v_cap_mps'] = float(val)

    if cfg['omega_cap_rad_s'] is None:
        cfg['omega_cap_rad_s'] = trajectory.constraints.omega_max_rad_s + cfg['max_omega_corr_rad_s']
    else:
        val = cfg['omega_cap_rad_s']
        if not _is_num(val) or not 0.05 <= val <= 15.0:
            raise ValueError('trajectory.follower.omega_cap_rad_s must be in [0.05, 15.0]')
        cfg['omega_cap_rad_s'] = float(val)

    return cfg


parse_follower_config = parse_config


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
        self._prev_state: tuple[float, float, float] | None = None
        self._curve_slowdown = self.mode == 'on' and self.cfg['curve_slowdown']
        self._phase_s = 0.0
        self._speed_scale = 1.0
        self.last: dict[str, Any] = {}

    @property
    def computing(self) -> bool:
        return self.mode != 'off'

    def start(self, pose: Any = None) -> None:
        self.done = False
        self._settle_started_s = None
        self._in_tol_since_s = None
        self._prev_state = None
        self._phase_s = 0.0
        self._speed_scale = 1.0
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

    def _sample_accel(self, t_query: float, ref_sample: Any) -> tuple[float, float, float]:
        """Return world (ax_mps2, ay_mps2, alpha_rad_s2) from sample attributes or finite difference."""
        ax_attr = getattr(ref_sample, 'ax_mps2', None)
        ay_attr = getattr(ref_sample, 'ay_mps2', None)
        alpha_attr = getattr(ref_sample, 'alpha_rad_s2', None)
        if _is_num(ax_attr) and _is_num(ay_attr):
            alpha_val = float(alpha_attr) if _is_num(alpha_attr) else 0.0
            return float(ax_attr), float(ay_attr), alpha_val

        dur = self.trajectory.duration_s
        if t_query >= dur or dur <= 1e-9:
            return 0.0, 0.0, 0.0

        h = self.cfg['accel_fd_dt_s']
        ta = max(0.0, t_query - 0.5 * h)
        tb = min(dur, t_query + 0.5 * h)
        if tb <= ta + 1e-9:
            return 0.0, 0.0, 0.0
        sa = self.trajectory.sample(ta)
        sb = self.trajectory.sample(tb)
        inv_dt = 1.0 / (tb - ta)
        return (
            (sb.vx_mps - sa.vx_mps) * inv_dt,
            (sb.vy_mps - sa.vy_mps) * inv_dt,
            (sb.omega_rad_s - sa.omega_rad_s) * inv_dt,
        )

    def _effective_kp_xy(self, speed_mps: float) -> float:
        kp_base = self.cfg['kp_xy']
        if not self.cfg['speed_gain_schedule']:
            return kp_base
        zeta = self.cfg['damping_ratio']
        zeta_scale = (0.70710678 / zeta) ** 2
        kp_zero = min(kp_base * zeta_scale, kp_base * 1.5)
        v_ref = self.cfg['speed_schedule_ref_mps']
        kp_sched = kp_zero / math.sqrt(1.0 + (speed_mps / v_ref) ** 2)
        return max(self.cfg['min_kp_xy'], kp_sched)

    def _outward_error(self, phase_s: float, x: float, y: float) -> float:
        path = self.trajectory.path
        delayed_phase = max(0.0, phase_s - self._speed_scale * self.cfg['pose_delay_s'])
        center = self.trajectory.sample(delayed_phase).s_m
        lo = max(0.0, center - CURVE_PROJECTION_WINDOW_M)
        hi = min(path.total_length_m, center + CURVE_PROJECTION_WINDOW_M)
        s = center
        # Project onto the nearby branch, even at a self-intersection.
        for _ in range(3):
            px, py, tx, ty, _ = path.eval(s)
            s = max(lo, min(hi, s + tx * (x - px) + ty * (y - py)))
        px, py, tx, ty, curvature = path.eval(s)
        if abs(curvature) < CURVE_MIN_CURVATURE_PER_M:
            return 0.0
        return -math.copysign(1.0, curvature) * (tx * (y - py) - ty * (x - px))

    def update(self, elapsed_s: float, pose: Any) -> tuple[float, float, float]:
        """Compute body-frame (vx_mps, vy_mps, omega_rad_s) for elapsed_s."""
        dur = self.trajectory.duration_s
        phase_s = elapsed_s
        speed_scale = 1.0
        scale_rate = outward_error = 0.0
        if self._curve_slowdown:
            self._require_pose(pose)
            local_x, local_y, local_yaw = self._local(pose)
            previous_t = self._prev_state[0] if self._prev_state is not None else 0.0
            dt = max(0.0, elapsed_s - previous_t)
            # Advance the reference on the slowed clock, preserving distance
            # between the robot and its target as the original schedule slips.
            phase_s = min(dur, self._phase_s + dt * self._speed_scale)
            outward_error = self._outward_error(phase_s, local_x, local_y)
            error_fraction = (outward_error - CURVE_SLOWDOWN_START_M) / (
                CURVE_SLOWDOWN_FULL_M - CURVE_SLOWDOWN_START_M
            )
            excess = max(0.0, min(1.0, error_fraction))
            blend = excess * excess * (3.0 - 2.0 * excess)
            target_scale = 1.0 - (1.0 - CURVE_SLOWDOWN_MIN_SCALE) * blend
            delta = max(
                -CURVE_SCALE_BRAKE_PER_S * dt,
                min(CURVE_SCALE_RECOVER_PER_S * dt, target_scale - self._speed_scale),
            )
            speed_scale = self._speed_scale + delta
            scale_rate = delta / dt if dt > 0.0 else 0.0
            self._phase_s = phase_s
            self._speed_scale = speed_scale
        at_end = phase_s >= dur

        t_fb = max(0.0, phase_s - speed_scale * self.cfg['pose_delay_s'])
        ref = self.trajectory.sample(t_fb)

        lead_s = self.cfg['lead_time_s']
        t_ff = min(phase_s + speed_scale * lead_s, dur) if lead_s > 0.0 else phase_s
        ref_ff = self.trajectory.sample(t_ff)

        kv_acc = self.cfg['kv_accel_ff_s']
        if kv_acc > 0.0 and not at_end:
            ax_ff, ay_ff, alpha_ff = self._sample_accel(t_ff, ref_ff)
            ax_ff = speed_scale**2 * ax_ff + scale_rate * ref_ff.vx_mps
            ay_ff = speed_scale**2 * ay_ff + scale_rate * ref_ff.vy_mps
            alpha_ff = speed_scale**2 * alpha_ff + scale_rate * ref_ff.omega_rad_s
        else:
            ax_ff = ay_ff = alpha_ff = 0.0

        vx_ff_w = 0.0 if at_end else speed_scale * ref_ff.vx_mps + kv_acc * ax_ff
        vy_ff_w = 0.0 if at_end else speed_scale * ref_ff.vy_mps + kv_acc * ay_ff
        omega_ff = 0.0 if at_end else speed_scale * ref_ff.omega_rad_s + kv_acc * alpha_ff

        psi_ref = math.radians(ref_ff.yaw_deg)
        c_ff, s_ff = math.cos(psi_ref), math.sin(psi_ref)
        vx_body_ff = c_ff * vx_ff_w + s_ff * vy_ff_w
        vy_body_ff = -s_ff * vx_ff_w + c_ff * vy_ff_w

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

        if not self._curve_slowdown:
            self._require_pose(pose)
            local_x, local_y, local_yaw = self._local(pose)

        vx_est = vy_est = 0.0
        speed_est: float | None = None
        if self._prev_state is not None:
            prev_t, prev_x, prev_y = self._prev_state
            dt_obs = elapsed_s - prev_t
            if 0.001 <= dt_obs <= 0.10:
                dx_obs = local_x - prev_x
                dy_obs = local_y - prev_y
                if math.hypot(dx_obs, dy_obs) < 0.50:
                    vx_est = dx_obs / dt_obs
                    vy_est = dy_obs / dt_obs
                    speed_est = math.hypot(vx_est, vy_est)
        self._prev_state = (elapsed_s, local_x, local_y)

        ex = ref.x_m - local_x
        ey = ref.y_m - local_y
        pos_err = math.hypot(ex, ey)
        eyaw_rad = math.radians(math.remainder(ref.yaw_deg - local_yaw, 360.0))
        yaw_err_deg = math.degrees(eyaw_rad)

        if pos_err > self.cfg['max_pos_err_m']:
            raise TrajectoryStop(
                f'trajectory follower: position error {pos_err * 1000:.1f} mm exceeded {self.cfg["max_pos_err_m"] * 1000:.0f} mm'
            )
        if abs(yaw_err_deg) > self.cfg['max_yaw_err_deg']:
            raise TrajectoryStop(
                f'trajectory follower: yaw error {yaw_err_deg:+.2f} deg exceeded {self.cfg["max_yaw_err_deg"]:.1f} deg'
            )

        kp_eff = self._effective_kp_xy(math.hypot(ref_ff.vx_mps, ref_ff.vy_mps))
        dvx = kp_eff * ex
        dvy = kp_eff * ey
        if speed_scale < 1.0 and not at_end:
            # Preserve normal correction without undoing the speed reduction.
            along_correction = max(0.0, dvx * ref_ff.tx + dvy * ref_ff.ty)
            dvx -= along_correction * (1.0 - speed_scale) * ref_ff.tx
            dvy -= along_correction * (1.0 - speed_scale) * ref_ff.ty
        if at_end and self.cfg['kd_end_s'] > 0.0 and speed_est is not None:
            kd_end = self.cfg['kd_end_s']
            dvx -= kd_end * vx_est
            dvy -= kd_end * vy_est

        dv_mag = math.hypot(dvx, dvy)
        max_dv = self.cfg['max_vel_corr_mps']
        if dv_mag > max_dv and dv_mag > 1e-12:
            scale = max_dv / dv_mag
            dvx *= scale
            dvy *= scale
        elif max_dv == 0.0:
            dvx = dvy = 0.0

        domega = _clamp(self.cfg['kp_yaw'] * eyaw_rad, self.cfg['max_omega_corr_rad_s'])

        vx_w = vx_ff_w + dvx
        vy_w = vy_ff_w + dvy
        v_mag = math.hypot(vx_w, vy_w)
        v_cap = self.cfg['v_cap_mps']
        if v_mag > v_cap and v_mag > 1e-12:
            scale = v_cap / v_mag
            vx_w *= scale
            vy_w *= scale

        omega_fb = _clamp(omega_ff + domega, self.cfg['omega_cap_rad_s'])

        psi_cur = math.radians(local_yaw)
        if not at_end and (lead_s > 0.0 or self.cfg['pose_delay_s'] > 0.0):
            psi_cur += omega_fb * (lead_s + self.cfg['pose_delay_s'])
        c_cur, s_cur = math.cos(psi_cur), math.sin(psi_cur)
        vx_body_fb = c_cur * vx_w + s_cur * vy_w
        vy_body_fb = -s_cur * vx_w + c_cur * vy_w

        settling = False
        if at_end:
            settling = True
            if self._settle_started_s is None:
                self._settle_started_s = elapsed_s
            speed_ok = True
            if self.cfg['end_speed_tol_mps'] is not None and speed_est is not None:
                speed_ok = speed_est <= self.cfg['end_speed_tol_mps']
            in_tol = (
                pos_err <= self.cfg['end_pos_tol_m']
                and abs(yaw_err_deg) <= self.cfg['end_yaw_tol_deg']
                and speed_ok
            )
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
            'kp_xy_eff': round(kp_eff, 3),
            'ax_ff': round(ax_ff, 3),
            'ay_ff': round(ay_ff, 3),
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
        if self._curve_slowdown:
            self.last.update(
                phase_s=round(phase_s, 4),
                curve_speed_scale=round(speed_scale, 4),
                curve_outward_error_mm=round(outward_error * 1000.0, 2),
            )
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
            'lead_time_s': self.cfg['lead_time_s'],
            'kv_accel_ff_s': self.cfg['kv_accel_ff_s'],
            'pose_delay_s': self.cfg['pose_delay_s'],
            'speed_gain_schedule': self.cfg['speed_gain_schedule'],
            'damping_ratio': self.cfg['damping_ratio'],
            'curve_slowdown': self._curve_slowdown,
            'duration_s': round(self.trajectory.duration_s, 3),
        }
