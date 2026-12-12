#!/usr/bin/env python3
"""Continuous path & time-optimal velocity planner for differential swerve drive.

Generates smooth 2D paths from waypoints using either:
  - G2 curvature-continuous symmetric quintic Bezier corner blends ('g2', default)
  - C1 tangent-continuous line + circular-arc fillet blends ('arc')

Pairs the 2D path with an independent quintic minimum-jerk yaw profile, and
computes a forward-backward time-optimal speed profile subject to chassis limits
(velocity, tangential accel/decel, lateral acceleration, yaw rate) as well as
optional 3-module differential swerve inverse-kinematics limits (wheel_max_rpm,
steer_max_dps).

Also provides:
  - 3 U-frame closed-loop presets: nonstop_box, box_spin, s_lane_change
  - JSON plan export compatible with FloatProfile / canable_rc.py
  - Offline verification against central_firmware's C++ rc_targets bridge
  - CLI subcommands: list, write, check
"""
from __future__ import annotations

import argparse
from bisect import bisect_right
import ctypes as ct
from dataclasses import asdict, dataclass
import json
import math
import os
from pathlib import Path
import sys
from typing import Any

WHEEL_RADIUS_M = 0.0325
V_PER_RPM = 2.0 * math.pi * WHEEL_RADIUS_M / 60.0
CURVE_SLOWDOWN_MIN_SCALE = 0.65
# Must match central_firmware/include/control/swerve_coordinator.h
MODULE_RADIUS_M = 0.250
MODULE_UNIT1_PHASE_DEG = 150.0
MODULE_POSITIONS_M: tuple[tuple[float, float], ...] = tuple(
    (
        MODULE_RADIUS_M * math.cos(math.radians(MODULE_UNIT1_PHASE_DEG + 120.0 * j)),
        MODULE_RADIUS_M * math.sin(math.radians(MODULE_UNIT1_PHASE_DEG + 120.0 * j)),
    )
    for j in range(3)
)
CORNER_BLENDS = ('g2', 'arc')
GROUND_MAX_RADIUS_M = 2.0
GROUND_MAX_YAW_DEG = 180.0
DEFAULT_BRIDGE_SO = (
    Path(__file__).resolve().parents[2]
    / 'central_firmware/build/canable-rc/libcanable_rc_bridge.so'
)

DEFAULT_CONSTRAINTS: dict[str, Any] = dict(
    v_max_mps=0.45,
    a_acc_mps2=0.60,
    a_dec_mps2=0.60,
    a_lat_max_mps2=0.60,
    omega_max_rad_s=1.50,
    default_corner_radius_m=0.15,
    corner_blend='g2',
    wheel_max_rpm=None,
    steer_max_dps=None,
)

PRESET_DESCRIPTIONS = {
    'nonstop_box': 'コの字枠 (0,0,0°) → 後方 1.50 m・左方 0.50 m 四角形 (R=0.15 m) ノンストップ周回 → (0,0,0°) 帰着',
    'box_spin': '上記ロの字を走りながら方位 0° → 90° → 0° 同時旋回して (0,0,0°) 帰着',
    's_lane_change': '後退 1.50 m しつつ左へ 0.40 m S 字レーンチェンジ → (0,0,0°) 帰着',
    'high_speed_oval': '6.5 m × 2.4 m 高速オーバル周回 (R=0.80 m, 600〜900 rpm 帯) → (0,0,0°) 帰着',
    'high_speed_spin_loop': '6.5 m × 2.4 m 高速オーバル並進＋同時旋回 (0°→45°→90°→45°→0°) → (0,0,0°) 帰着',
    'high_speed_s_curve': '7.0 m ストレート＋1.4 m 高速 S 字レーンチェンジ往復 (R=0.80 m) → (0,0,0°) 帰着',
}
HIGH_SPEED_PRESET_CONSTRAINTS: dict[str, Any] = dict(
    v_max_mps=2.04,
    a_acc_mps2=1.50,
    a_dec_mps2=1.50,
    a_lat_max_mps2=1.50,
    omega_max_rad_s=2.00,
    default_corner_radius_m=0.80,
    corner_blend='g2',
    wheel_max_rpm=1050.0,
    steer_max_dps=480.0,
)
PRESETS = tuple(PRESET_DESCRIPTIONS)


def _finite(val: Any, name: str) -> float:
    if isinstance(val, bool) or not isinstance(val, (int, float)) or not math.isfinite(val):
        raise ValueError(f'{name} must be a finite number')
    return float(val)


@dataclass(frozen=True)
class Waypoint:
    x_m: float
    y_m: float
    yaw_deg: float = 0.0
    corner_radius_m: float | None = None

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> 'Waypoint':
        if not isinstance(raw, dict):
            raise ValueError('waypoint must be a dict')
        x_m = _finite(raw.get('x_m'), 'waypoint.x_m')
        y_m = _finite(raw.get('y_m'), 'waypoint.y_m')
        yaw_deg = _finite(raw.get('yaw_deg', 0.0), 'waypoint.yaw_deg')
        radius = raw.get('corner_radius_m')
        if radius is not None:
            radius = _finite(radius, 'waypoint.corner_radius_m')
            if radius < 0.0:
                raise ValueError('waypoint.corner_radius_m must be >= 0')
        return cls(x_m=x_m, y_m=y_m, yaw_deg=yaw_deg, corner_radius_m=radius)

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            'x_m': round(self.x_m, 6),
            'y_m': round(self.y_m, 6),
            'yaw_deg': round(self.yaw_deg, 6),
        }
        if self.corner_radius_m is not None:
            out['corner_radius_m'] = round(self.corner_radius_m, 6)
        return out


@dataclass(frozen=True)
class PathConstraints:
    v_max_mps: float = DEFAULT_CONSTRAINTS['v_max_mps']
    a_acc_mps2: float = DEFAULT_CONSTRAINTS['a_acc_mps2']
    a_dec_mps2: float = DEFAULT_CONSTRAINTS['a_dec_mps2']
    a_lat_max_mps2: float = DEFAULT_CONSTRAINTS['a_lat_max_mps2']
    omega_max_rad_s: float = DEFAULT_CONSTRAINTS['omega_max_rad_s']
    default_corner_radius_m: float = DEFAULT_CONSTRAINTS['default_corner_radius_m']
    corner_blend: str = DEFAULT_CONSTRAINTS['corner_blend']
    wheel_max_rpm: float | None = DEFAULT_CONSTRAINTS['wheel_max_rpm']
    steer_max_dps: float | None = DEFAULT_CONSTRAINTS['steer_max_dps']

    def __post_init__(self) -> None:
        for field_name in ('v_max_mps', 'a_acc_mps2', 'a_dec_mps2', 'a_lat_max_mps2', 'omega_max_rad_s'):
            val = _finite(getattr(self, field_name), field_name)
            if val <= 0.0:
                raise ValueError(f'{field_name} must be > 0')
        r = _finite(self.default_corner_radius_m, 'default_corner_radius_m')
        if r < 0.0:
            raise ValueError('default_corner_radius_m must be >= 0')
        if self.corner_blend not in CORNER_BLENDS:
            raise ValueError(f'corner_blend must be one of {CORNER_BLENDS}')
        for opt_name in ('wheel_max_rpm', 'steer_max_dps'):
            opt_val = getattr(self, opt_name)
            if opt_val is not None:
                fval = _finite(opt_val, opt_name)
                if fval <= 0.0:
                    raise ValueError(f'{opt_name} must be > 0 when set')
                object.__setattr__(self, opt_name, fval)

    @classmethod
    def from_dict(cls, raw: dict[str, Any] | None) -> 'PathConstraints':
        if raw is None:
            return cls()
        if not isinstance(raw, dict):
            raise ValueError('constraints must be a dict')
        unknown = set(raw) - set(DEFAULT_CONSTRAINTS)
        if unknown:
            raise ValueError(f'constraints: unknown keys {sorted(unknown)}')
        merged = dict(DEFAULT_CONSTRAINTS, **raw)
        wheel_max = merged['wheel_max_rpm']
        steer_max = merged['steer_max_dps']
        return cls(
            v_max_mps=_finite(merged['v_max_mps'], 'v_max_mps'),
            a_acc_mps2=_finite(merged['a_acc_mps2'], 'a_acc_mps2'),
            a_dec_mps2=_finite(merged['a_dec_mps2'], 'a_dec_mps2'),
            a_lat_max_mps2=_finite(merged['a_lat_max_mps2'], 'a_lat_max_mps2'),
            omega_max_rad_s=_finite(merged['omega_max_rad_s'], 'omega_max_rad_s'),
            default_corner_radius_m=_finite(merged['default_corner_radius_m'], 'default_corner_radius_m'),
            corner_blend=merged['corner_blend'],
            wheel_max_rpm=None if wheel_max is None else _finite(wheel_max, 'wheel_max_rpm'),
            steer_max_dps=None if steer_max is None else _finite(steer_max, 'steer_max_dps'),
        )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class LineSegment:
    s0: float
    s1: float
    x0: float
    y0: float
    tx: float
    ty: float

    @property
    def length(self) -> float:
        return self.s1 - self.s0

    def eval(self, s: float) -> tuple[float, float, float, float, float]:
        ds = min(max(0.0, s - self.s0), self.length)
        return self.x0 + ds * self.tx, self.y0 + ds * self.ty, self.tx, self.ty, 0.0


@dataclass(frozen=True)
class ArcSegment:
    s0: float
    s1: float
    cx: float
    cy: float
    radius: float
    phi0: float
    dphi: float  # signed turn angle (+ CCW, - CW)

    @property
    def length(self) -> float:
        return self.s1 - self.s0

    @property
    def curvature(self) -> float:
        return math.copysign(1.0 / self.radius, self.dphi)

    def eval(self, s: float) -> tuple[float, float, float, float, float]:
        ds = min(max(0.0, s - self.s0), self.length)
        sign = 1.0 if self.dphi > 0.0 else -1.0
        phi = self.phi0 + sign * (ds / self.radius)
        c, sn = math.cos(phi), math.sin(phi)
        x = self.cx + self.radius * c
        y = self.cy + self.radius * sn
        tx = -sign * sn
        ty = sign * c
        return x, y, tx, ty, sign / self.radius


_GL5_NODES = (
    -0.9061798459386640,
    -0.5384693101056831,
    0.0,
    0.5384693101056831,
    0.9061798459386640,
)
_GL5_WEIGHTS = (
    0.2369268850561891,
    0.4786286704993665,
    0.5688888888888889,
    0.4786286704993665,
    0.2369268850561891,
)
_BEZIER_GRID_N = 64


def _quintic_control_points(
    vx: float,
    vy: float,
    ux0: float,
    uy0: float,
    ux1: float,
    uy1: float,
    d: float,
) -> tuple[tuple[float, float], ...]:
    """Build symmetric G2 quintic Bezier control points P0..P5 on the two edges."""
    d_third = d / 3.0
    d_two_thirds = 2.0 * d_third
    return (
        (vx - d * ux0, vy - d * uy0),
        (vx - d_two_thirds * ux0, vy - d_two_thirds * uy0),
        (vx - d_third * ux0, vy - d_third * uy0),
        (vx + d_third * ux1, vy + d_third * uy1),
        (vx + d_two_thirds * ux1, vy + d_two_thirds * uy1),
        (vx + d * ux1, vy + d * uy1),
    )


def _quintic_diff_tables(
    pts: tuple[tuple[float, float], ...],
) -> tuple[tuple[tuple[float, float], ...], tuple[tuple[float, float], ...]]:
    d1 = tuple((5.0 * (pts[i + 1][0] - pts[i][0]), 5.0 * (pts[i + 1][1] - pts[i][1])) for i in range(5))
    d2 = tuple(
        (
            20.0 * (pts[i + 2][0] - 2.0 * pts[i + 1][0] + pts[i][0]),
            20.0 * (pts[i + 2][1] - 2.0 * pts[i + 1][1] + pts[i][1]),
        )
        for i in range(4)
    )
    return d1, d2


def _quintic_first_deriv(d1: tuple[tuple[float, float], ...], u: float) -> tuple[float, float]:
    t = 1.0 - u
    t2, u2 = t * t, u * u
    b0 = t2 * t2
    b1 = 4.0 * t2 * t * u
    b2 = 6.0 * t2 * u2
    b3 = 4.0 * t * u2 * u
    b4 = u2 * u2
    dx = b0 * d1[0][0] + b1 * d1[1][0] + b2 * d1[2][0] + b3 * d1[3][0] + b4 * d1[4][0]
    dy = b0 * d1[0][1] + b1 * d1[1][1] + b2 * d1[2][1] + b3 * d1[3][1] + b4 * d1[4][1]
    return dx, dy


def _quintic_second_deriv(d2: tuple[tuple[float, float], ...], u: float) -> tuple[float, float]:
    t = 1.0 - u
    b0 = t * t * t
    b1 = 3.0 * t * t * u
    b2 = 3.0 * t * u * u
    b3 = u * u * u
    ddx = b0 * d2[0][0] + b1 * d2[1][0] + b2 * d2[2][0] + b3 * d2[3][0]
    ddy = b0 * d2[0][1] + b1 * d2[1][1] + b2 * d2[2][1] + b3 * d2[3][1]
    return ddx, ddy


def _quintic_curvature(
    d1: tuple[tuple[float, float], ...],
    d2: tuple[tuple[float, float], ...],
    u: float,
) -> float:
    dx, dy = _quintic_first_deriv(d1, u)
    ddx, ddy = _quintic_second_deriv(d2, u)
    sp = math.hypot(dx, dy)
    if sp <= 1e-12:
        return 0.0
    return (dx * ddy - dy * ddx) / (sp * sp * sp)


def _quintic_bezier_unit_max_curvature(abs_dtheta: float) -> float:
    """Return peak |curvature| on [0, 1] for unit trim d=1 and turn angle abs_dtheta."""
    pts = _quintic_control_points(0.0, 0.0, 1.0, 0.0, math.cos(abs_dtheta), math.sin(abs_dtheta), 1.0)
    d1, d2 = _quintic_diff_tables(pts)
    n_scan = 64
    best_i = 0
    best_k = 0.0
    for i in range(n_scan + 1):
        u = 0.5 * i / n_scan
        k = abs(_quintic_curvature(d1, d2, u))
        if k > best_k:
            best_k = k
            best_i = i
    lo = 0.5 * max(0, best_i - 1) / n_scan
    hi = 0.5 * min(n_scan, best_i + 1) / n_scan
    inv_phi = 0.5 * (math.sqrt(5.0) - 1.0)
    x1 = hi - inv_phi * (hi - lo)
    x2 = lo + inv_phi * (hi - lo)
    f1 = abs(_quintic_curvature(d1, d2, x1))
    f2 = abs(_quintic_curvature(d1, d2, x2))
    for _ in range(14):
        if f1 < f2:
            lo = x1
            x1, f1 = x2, f2
            x2 = lo + inv_phi * (hi - lo)
            f2 = abs(_quintic_curvature(d1, d2, x2))
        else:
            hi = x2
            x2, f2 = x1, f1
            x1 = hi - inv_phi * (hi - lo)
            f1 = abs(_quintic_curvature(d1, d2, x1))
    return max(best_k, f1, f2, abs(_quintic_curvature(d1, d2, 0.5)))


class QuinticBezierCornerSegment:
    """Arc-length-parameterized G2 symmetric quintic Bezier corner blend."""

    def __init__(
        self,
        s0: float,
        vx: float,
        vy: float,
        ux0: float,
        uy0: float,
        ux1: float,
        uy1: float,
        trim_distance_m: float,
        dtheta: float,
    ) -> None:
        self.s0 = float(s0)
        self.vx = float(vx)
        self.vy = float(vy)
        self.ux0 = float(ux0)
        self.uy0 = float(uy0)
        self.ux1 = float(ux1)
        self.uy1 = float(uy1)
        self.trim_distance_m = float(trim_distance_m)
        self.dphi = float(dtheta)
        self.control_points = _quintic_control_points(
            self.vx, self.vy, self.ux0, self.uy0, self.ux1, self.uy1, self.trim_distance_m
        )
        self._d1, self._d2 = _quintic_diff_tables(self.control_points)

        s_table = [0.0]
        for k in range(_BEZIER_GRID_N):
            ua = k / _BEZIER_GRID_N
            ub = (k + 1) / _BEZIER_GRID_N
            s_table.append(s_table[-1] + self._integrate_arc_length(ua, ub))
        self._s_table = tuple(s_table)
        self.s1 = self.s0 + self._s_table[-1]
        self.max_abs_curvature = _quintic_bezier_unit_max_curvature(abs(self.dphi)) / self.trim_distance_m
        self.curvature = math.copysign(self.max_abs_curvature, self.dphi)

    @property
    def length(self) -> float:
        return self.s1 - self.s0

    def _integrate_arc_length(self, ua: float, ub: float) -> float:
        if ub <= ua:
            return 0.0
        mid = 0.5 * (ua + ub)
        half = 0.5 * (ub - ua)
        acc = 0.0
        for node, weight in zip(_GL5_NODES, _GL5_WEIGHTS):
            dx, dy = _quintic_first_deriv(self._d1, mid + half * node)
            acc += weight * math.hypot(dx, dy)
        return half * acc

    def _eval_pos(self, u: float) -> tuple[float, float]:
        t = 1.0 - u
        t2, u2 = t * t, u * u
        b = (
            t2 * t2 * t,
            5.0 * t2 * t2 * u,
            10.0 * t2 * t * u2,
            10.0 * t2 * u2 * u,
            5.0 * t * u2 * u2,
            u2 * u2 * u,
        )
        pts = self.control_points
        x = sum(w * p[0] for w, p in zip(b, pts))
        y = sum(w * p[1] for w, p in zip(b, pts))
        return x, y

    def _u_from_ds(self, ds: float) -> float:
        idx = bisect_right(self._s_table, ds) - 1
        idx = max(0, min(_BEZIER_GRID_N - 1, idx))
        u_lo = idx / _BEZIER_GRID_N
        u_hi = (idx + 1) / _BEZIER_GRID_N
        s_lo = self._s_table[idx]
        s_hi = self._s_table[idx + 1]
        span_s = s_hi - s_lo
        if span_s <= 1e-15:
            return u_lo
        u = u_lo + (u_hi - u_lo) * (ds - s_lo) / span_s
        bracket_lo, bracket_hi = u_lo, u_hi
        for _ in range(4):
            s_u = s_lo + self._integrate_arc_length(u_lo, u)
            err = s_u - ds
            if abs(err) <= 1e-12:
                break
            if err < 0.0:
                bracket_lo = u
            else:
                bracket_hi = u
            dx, dy = _quintic_first_deriv(self._d1, u)
            sp = math.hypot(dx, dy)
            u_new = u - err / sp if sp > 1e-12 else 0.5 * (bracket_lo + bracket_hi)
            if bracket_lo < u_new < bracket_hi:
                u = u_new
            else:
                u = 0.5 * (bracket_lo + bracket_hi)
        return u

    def eval(self, s: float) -> tuple[float, float, float, float, float]:
        ds = min(max(0.0, s - self.s0), self.length)
        if ds <= 0.0:
            p0 = self.control_points[0]
            return p0[0], p0[1], self.ux0, self.uy0, 0.0
        if ds >= self.length:
            p5 = self.control_points[5]
            return p5[0], p5[1], self.ux1, self.uy1, 0.0
        u = self._u_from_ds(ds)
        x, y = self._eval_pos(u)
        dx, dy = _quintic_first_deriv(self._d1, u)
        ddx, ddy = _quintic_second_deriv(self._d2, u)
        sp = math.hypot(dx, dy)
        if sp <= 1e-12:
            return x, y, self.ux0, self.uy0, 0.0
        kappa = (dx * ddy - dy * ddx) / (sp * sp * sp)
        return x, y, dx / sp, dy / sp, kappa


@dataclass(frozen=True)
class CornerFilletInfo:
    waypoint_index: int
    requested_radius_m: float
    effective_radius_m: float
    trim_distance_m: float
    turn_angle_rad: float
    clamped: bool


class FilletedPath:
    """Line + fillet (G2 quintic Bezier or C1 circular arc) 2D path parameterized by s."""

    def __init__(
        self,
        waypoints: list[Waypoint],
        default_corner_radius_m: float = 0.15,
        *,
        corner_blend: str = 'g2',
    ) -> None:
        if len(waypoints) < 2:
            raise ValueError('at least 2 waypoints are required')
        if corner_blend not in CORNER_BLENDS:
            raise ValueError(f'corner_blend must be one of {CORNER_BLENDS}')
        self.waypoints = list(waypoints)
        self.default_corner_radius_m = float(default_corner_radius_m)
        self.corner_blend = corner_blend

        n = len(waypoints)
        edge_len: list[float] = []
        edge_dir: list[tuple[float, float]] = []
        for i in range(n - 1):
            dx = waypoints[i + 1].x_m - waypoints[i].x_m
            dy = waypoints[i + 1].y_m - waypoints[i].y_m
            length = math.hypot(dx, dy)
            if length < 1e-6:
                raise ValueError(f'zero-length edge between waypoint {i} and {i + 1}')
            edge_len.append(length)
            edge_dir.append((dx / length, dy / length))

        # Compute safe clamped trim distances d[i] at each interior corner i in 1..n-2.
        trims = [0.0] * n
        eff_radii = [0.0] * n
        dthetas = [0.0] * n
        corner_infos: list[CornerFilletInfo] = []

        for i in range(1, n - 1):
            ux0, uy0 = edge_dir[i - 1]
            ux1, uy1 = edge_dir[i]
            cross = ux0 * uy1 - uy0 * ux1
            dot = ux0 * ux1 + uy0 * uy1
            dtheta = math.atan2(cross, dot)
            dthetas[i] = dtheta

            req_r = (
                waypoints[i].corner_radius_m
                if waypoints[i].corner_radius_m is not None
                else self.default_corner_radius_m
            )
            abs_dt = abs(dtheta)
            if abs_dt < 1e-7 or req_r <= 0.0:
                corner_infos.append(CornerFilletInfo(i, req_r, 0.0, 0.0, dtheta, False))
                continue
            if abs_dt >= math.pi - 1e-5:
                # 180-degree reversal collapses to a sharp stop-and-reverse vertex.
                corner_infos.append(CornerFilletInfo(i, req_r, 0.0, 0.0, dtheta, req_r > 0.0))
                continue

            # Limit trim distance to half of the shorter adjacent edge so consecutive
            # fillets never overlap and the curve remains strictly inside both edges.
            adj_half = 0.5 * min(edge_len[i - 1], edge_len[i])
            if self.corner_blend == 'arc':
                tan_half = math.tan(0.5 * abs_dt)
                r_clamped = min(req_r, adj_half)
                d_raw = r_clamped * tan_half
                d_clamped = min(d_raw, adj_half)
                r_eff = d_clamped / tan_half
            else:
                c_unit = _quintic_bezier_unit_max_curvature(abs_dt)
                d_raw = req_r * c_unit
                d_clamped = min(d_raw, adj_half)
                r_eff = d_clamped / c_unit
            clamped = (r_eff < req_r - 1e-12)
            trims[i] = d_clamped
            eff_radii[i] = r_eff
            corner_infos.append(CornerFilletInfo(i, req_r, r_eff, d_clamped, dtheta, clamped))

        self.corner_infos = corner_infos
        self.segments: list[LineSegment | ArcSegment | QuinticBezierCornerSegment] = []
        self.waypoint_s: list[float] = [0.0] * n
        self.stop_s: list[float] = []

        s_cur = 0.0
        for i in range(n - 1):
            ux, uy = edge_dir[i]
            trim_start = trims[i]
            trim_end = trims[i + 1]
            line_len = edge_len[i] - trim_start - trim_end
            if line_len > 1e-9:
                x0 = waypoints[i].x_m + trim_start * ux
                y0 = waypoints[i].y_m + trim_start * uy
                self.segments.append(LineSegment(s_cur, s_cur + line_len, x0, y0, ux, uy))
                s_cur += line_len

            if i < n - 2:
                corner_idx = i + 1
                r_eff = eff_radii[corner_idx]
                dtheta = dthetas[corner_idx]
                d = trims[corner_idx]
                if r_eff > 1e-9 and d > 1e-9 and abs(dtheta) >= 1e-7:
                    if self.corner_blend == 'arc':
                        tin_x = waypoints[corner_idx].x_m - d * ux
                        tin_y = waypoints[corner_idx].y_m - d * uy
                        sign = 1.0 if dtheta > 0.0 else -1.0
                        # Left unit normal of incoming edge: (-uy, ux)
                        nx, ny = -uy, ux
                        cx = tin_x + sign * r_eff * nx
                        cy = tin_y + sign * r_eff * ny
                        phi0 = math.atan2(tin_y - cy, tin_x - cx)
                        arc_len = r_eff * abs(dtheta)
                        seg: ArcSegment | QuinticBezierCornerSegment = ArcSegment(
                            s_cur, s_cur + arc_len, cx, cy, r_eff, phi0, dtheta
                        )
                    else:
                        ux_next, uy_next = edge_dir[corner_idx]
                        seg = QuinticBezierCornerSegment(
                            s_cur,
                            waypoints[corner_idx].x_m,
                            waypoints[corner_idx].y_m,
                            ux,
                            uy,
                            ux_next,
                            uy_next,
                            d,
                            dtheta,
                        )
                    self.segments.append(seg)
                    self.waypoint_s[corner_idx] = 0.5 * (seg.s0 + seg.s1)
                    s_cur = seg.s1
                else:
                    self.waypoint_s[corner_idx] = s_cur
                    if abs(dtheta) > 1e-5:
                        self.stop_s.append(s_cur)

        self.waypoint_s[n - 1] = s_cur
        self.total_length_m = s_cur
        if self.total_length_m <= 1e-9 or not self.segments:
            raise ValueError('filleted path collapsed to zero length')
        self._seg_starts = [seg.s0 for seg in self.segments]

    def eval(self, s: float) -> tuple[float, float, float, float, float]:
        s_clamped = min(max(0.0, s), self.total_length_m)
        idx = bisect_right(self._seg_starts, s_clamped) - 1
        idx = max(0, min(len(self.segments) - 1, idx))
        return self.segments[idx].eval(s_clamped)


class SmoothYawProfile:
    """Quintic minimum-jerk interpolation of continuous yaw (deg) over arc length s."""

    def __init__(self, waypoint_s: list[float], yaw_deg_list: list[float]) -> None:
        if len(waypoint_s) != len(yaw_deg_list) or len(waypoint_s) < 2:
            raise ValueError('waypoint_s and yaw_deg_list must match and have >= 2 elements')
        self.s_knots = list(waypoint_s)
        self.yaw_rad = [math.radians(y) for y in yaw_deg_list]

    def eval_full(self, s: float) -> tuple[float, float, float]:
        """Return (yaw_rad, dyaw_ds_rad_per_m, d2yaw_ds2_rad_per_m2) at arc length s."""
        s_clamped = min(max(self.s_knots[0], s), self.s_knots[-1])
        idx = bisect_right(self.s_knots, s_clamped) - 1
        idx = max(0, min(len(self.s_knots) - 2, idx))
        s0, s1 = self.s_knots[idx], self.s_knots[idx + 1]
        ds_seg = s1 - s0
        if ds_seg <= 1e-12:
            return self.yaw_rad[idx + 1], 0.0, 0.0
        u = min(max(0.0, (s_clamped - s0) / ds_seg), 1.0)
        dyaw = self.yaw_rad[idx + 1] - self.yaw_rad[idx]
        sigma = u * u * u * (10.0 + u * (-15.0 + 6.0 * u))
        dsigma_du = 30.0 * u * u * (1.0 - u) * (1.0 - u)
        d2sigma_du2 = 60.0 * u * (1.0 - u) * (1.0 - 2.0 * u)
        return (
            self.yaw_rad[idx] + dyaw * sigma,
            (dyaw / ds_seg) * dsigma_du,
            (dyaw / (ds_seg * ds_seg)) * d2sigma_du2,
        )

    def eval(self, s: float) -> tuple[float, float]:
        """Return (yaw_rad, dyaw_ds_rad_per_m) at arc length s."""
        yaw_rad, dyaw_ds, _ = self.eval_full(s)
        return yaw_rad, dyaw_ds


@dataclass(frozen=True)
class TrajectorySample:
    t_s: float
    s_m: float
    x_m: float
    y_m: float
    yaw_deg: float
    vx_mps: float
    vy_mps: float
    omega_rad_s: float
    speed_mps: float
    curvature: float
    tx: float
    ty: float
    dyaw_ds_rad_m: float
    ax_mps2: float = 0.0
    ay_mps2: float = 0.0
    alpha_rad_s2: float = 0.0


class TimeOptimalTrajectory:
    """Forward-backward time-optimal velocity profile along a FilletedPath + SmoothYawProfile."""

    def __init__(
        self,
        waypoints: list[Waypoint],
        constraints: PathConstraints | None = None,
        *,
        ds_m: float = 0.005,
    ) -> None:
        if ds_m <= 0.0:
            raise ValueError('ds_m must be > 0')
        self.constraints = constraints or PathConstraints()
        self.ds_m = float(ds_m)
        self.path = FilletedPath(
            waypoints,
            self.constraints.default_corner_radius_m,
            corner_blend=self.constraints.corner_blend,
        )
        self.yaw_profile = SmoothYawProfile(
            self.path.waypoint_s, [wp.yaw_deg for wp in self.path.waypoints]
        )

        self.s_grid, self.v_grid, self.t_grid = self._solve_profile()
        self.duration_s = self.t_grid[-1]

    def _build_s_grid(self) -> tuple[list[float], set[int]]:
        breakpoints = {0.0, self.path.total_length_m}
        for seg in self.path.segments:
            breakpoints.add(seg.s0)
            breakpoints.add(seg.s1)
        for s_wp in self.path.waypoint_s:
            breakpoints.add(s_wp)
        for s_stop in self.path.stop_s:
            breakpoints.add(s_stop)

        sorted_bp = sorted(breakpoints)
        # Merge breakpoints within 1e-9 m
        clean_bp: list[float] = []
        for val in sorted_bp:
            if not clean_bp or val - clean_bp[-1] > 1e-9:
                clean_bp.append(val)

        s_grid: list[float] = [clean_bp[0]]
        for a, b in zip(clean_bp, clean_bp[1:]):
            span = b - a
            steps = max(1, int(math.ceil(span / self.ds_m)))
            for k in range(1, steps + 1):
                s_grid.append(a + span * (k / steps))

        stop_indices: set[int] = {0, len(s_grid) - 1}
        for s_stop in self.path.stop_s:
            idx = min(range(len(s_grid)), key=lambda j: abs(s_grid[j] - s_stop))
            stop_indices.add(idx)
        return s_grid, stop_indices

    def _module_ratios_and_steer_rates(self, s: float) -> tuple[float, float]:
        """Return (max_j ||v_j||/v, max_j |dtheta_j/ds|) over the 3 swerve modules."""
        _, _, tx, ty, kappa = self.path.eval(s)
        yaw_rad, dyaw_ds, d2yaw_ds2 = self.yaw_profile.eval_full(s)
        c_yaw = math.cos(yaw_rad)
        s_yaw = math.sin(yaw_rad)
        ubx = c_yaw * tx + s_yaw * ty
        uby = -s_yaw * tx + c_yaw * ty
        rot_s = kappa - dyaw_ds
        dubx_ds = -rot_s * uby
        duby_ds = rot_s * ubx

        max_ratio = 0.0
        max_dtheta_ds = 0.0
        for mx, my in MODULE_POSITIONS_M:
            vx_u = ubx - dyaw_ds * my
            vy_u = uby + dyaw_ds * mx
            dvx_u = dubx_ds - d2yaw_ds2 * my
            dvy_u = duby_ds + d2yaw_ds2 * mx
            r_sq = vx_u * vx_u + vy_u * vy_u
            r_j = math.sqrt(r_sq)
            if r_j > max_ratio:
                max_ratio = r_j
            cross = vx_u * dvy_u - vy_u * dvx_u
            if r_j >= 1e-4:
                dtheta_ds = abs(cross) / r_sq
            else:
                # Near ICR-on-module singularity: guard denominator to prevent blow-up.
                dv_mag = math.hypot(dvx_u, dvy_u)
                dtheta_ds = max(abs(cross) / 1e-8, dv_mag / 1e-4) if dv_mag > 1e-6 else 0.0
            if dtheta_ds > max_dtheta_ds:
                max_dtheta_ds = dtheta_ds
        return max_ratio, max_dtheta_ds

    def _point_speed_limit(self, s: float) -> float:
        c = self.constraints
        lim = c.v_max_mps

        kappa = abs(self.path.eval(s)[4])
        if kappa > 1e-9:
            lim = min(lim, math.sqrt(c.a_lat_max_mps2 / kappa))

        dyaw_ds = abs(self.yaw_profile.eval_full(s)[1])
        if dyaw_ds > 1e-9:
            lim = min(lim, c.omega_max_rad_s / dyaw_ds)

        if c.wheel_max_rpm is not None or c.steer_max_dps is not None:
            max_ratio, max_dtheta_ds = self._module_ratios_and_steer_rates(s)
            if c.wheel_max_rpm is not None and max_ratio > 1e-9:
                lim = min(lim, (c.wheel_max_rpm * V_PER_RPM) / max_ratio)
            if c.steer_max_dps is not None and max_dtheta_ds > 1e-9:
                lim = min(lim, math.radians(c.steer_max_dps) / max_dtheta_ds)
        return lim

    def _solve_profile(self) -> tuple[list[float], list[float], list[float]]:
        s_grid, stop_indices = self._build_s_grid()
        c = self.constraints
        n = len(s_grid)
        node_lim = [self._point_speed_limit(s) for s in s_grid]
        # Check quarter- and mid-points of each sub-interval so narrow curvature or
        # near-ICR steer-rate peaks between grid nodes cannot exceed constraints.
        sub_lim = [
            min(
                self._point_speed_limit(s_grid[k] + alpha * (s_grid[k + 1] - s_grid[k]))
                for alpha in (0.25, 0.50, 0.75)
            )
            for k in range(n - 1)
        ]

        v_lim = [0.0] * n
        for k in range(n):
            if k in stop_indices:
                v_lim[k] = 0.0
                continue
            lim = node_lim[k]
            if k > 0:
                lim = min(lim, sub_lim[k - 1])
            if k + 1 < n:
                lim = min(lim, sub_lim[k])
            v_lim[k] = lim

        v = list(v_lim)
        v[0] = 0.0
        # Forward pass (acceleration limit)
        for k in range(n - 1):
            ds = s_grid[k + 1] - s_grid[k]
            v_next = math.sqrt(max(0.0, v[k] * v[k] + 2.0 * c.a_acc_mps2 * ds))
            if v_next < v[k + 1]:
                v[k + 1] = v_next

        v[-1] = 0.0
        # Backward pass (deceleration limit)
        for k in range(n - 2, -1, -1):
            ds = s_grid[k + 1] - s_grid[k]
            v_prev = math.sqrt(max(0.0, v[k + 1] * v[k + 1] + 2.0 * c.a_dec_mps2 * ds))
            if v_prev < v[k]:
                v[k] = v_prev

        t_grid = [0.0] * n
        for k in range(n - 1):
            ds = s_grid[k + 1] - s_grid[k]
            v_avg = 0.5 * (v[k] + v[k + 1])
            dt = ds / v_avg if v_avg > 1e-9 else 0.0
            t_grid[k + 1] = t_grid[k] + dt

        return s_grid, v, t_grid

    def sample(self, t: float) -> TrajectorySample:
        t_clamped = min(max(0.0, float(t)), self.duration_s)
        if self.duration_s <= 0.0 or t_clamped >= self.duration_s:
            s = self.s_grid[-1]
            speed = 0.0
            a_t = 0.0
        else:
            idx = bisect_right(self.t_grid, t_clamped) - 1
            idx = max(0, min(len(self.t_grid) - 2, idx))
            t0, t1 = self.t_grid[idx], self.t_grid[idx + 1]
            dt_seg = t1 - t0
            v0, v1 = self.v_grid[idx], self.v_grid[idx + 1]
            s0 = self.s_grid[idx]
            if dt_seg <= 1e-12:
                s = s0
                speed = v0
                a_t = 0.0
            else:
                tau = t_clamped - t0
                a_t = (v1 - v0) / dt_seg
                speed = v0 + a_t * tau
                s = s0 + v0 * tau + 0.5 * a_t * tau * tau

        x_m, y_m, tx, ty, kappa = self.path.eval(s)
        yaw_rad, dyaw_ds, d2yaw_ds2 = self.yaw_profile.eval_full(s)
        # Left unit normal n = (-ty, tx); a = a_t * t + v^2 * kappa * n.
        ax_mps2 = a_t * tx - speed * speed * kappa * ty
        ay_mps2 = a_t * ty + speed * speed * kappa * tx
        alpha_rad_s2 = a_t * dyaw_ds + speed * speed * d2yaw_ds2
        return TrajectorySample(
            t_s=t_clamped,
            s_m=s,
            x_m=x_m,
            y_m=y_m,
            yaw_deg=math.degrees(yaw_rad),
            vx_mps=speed * tx,
            vy_mps=speed * ty,
            omega_rad_s=speed * dyaw_ds,
            speed_mps=speed,
            curvature=kappa,
            tx=tx,
            ty=ty,
            dyaw_ds_rad_m=dyaw_ds,
            ax_mps2=ax_mps2,
            ay_mps2=ay_mps2,
            alpha_rad_s2=alpha_rad_s2,
        )

    def bounds(self) -> dict[str, float]:
        xs = []
        ys = []
        yaws = []
        max_r = 0.0
        max_yaw = 0.0
        for s in self.s_grid:
            x, y, _, _, _ = self.path.eval(s)
            yaw_deg = math.degrees(self.yaw_profile.eval(s)[0])
            xs.append(x)
            ys.append(y)
            yaws.append(yaw_deg)
            max_r = max(max_r, math.hypot(x, y))
            max_yaw = max(max_yaw, abs(math.remainder(yaw_deg, 360.0)), abs(yaw_deg))
        return {
            'min_x_m': min(xs),
            'max_x_m': max(xs),
            'min_y_m': min(ys),
            'max_y_m': max(ys),
            'min_yaw_deg': min(yaws),
            'max_yaw_deg_signed': max(yaws),
            'max_radius_m': max_r,
            'max_abs_yaw_deg': max_yaw,
            'total_length_m': self.path.total_length_m,
            'duration_s': self.duration_s,
            'peak_speed_mps': max(self.v_grid),
        }


def preset_spec(name: str, *, constraints: dict[str, Any] | None = None, fb_mode: str = 'on') -> dict[str, Any]:
    if name not in PRESET_DESCRIPTIONS:
        raise ValueError(f'unknown preset {name!r}; expected one of {PRESETS}')

    if name == 'nonstop_box':
        waypoints = [
            {'x_m': 0.0, 'y_m': 0.0, 'yaw_deg': 0.0},
            {'x_m': -1.50, 'y_m': 0.0, 'yaw_deg': 0.0},
            {'x_m': -1.50, 'y_m': 0.50, 'yaw_deg': 0.0},
            {'x_m': -1.00, 'y_m': 0.50, 'yaw_deg': 0.0},
            {'x_m': -1.00, 'y_m': 0.0, 'yaw_deg': 0.0},
            {'x_m': 0.0, 'y_m': 0.0, 'yaw_deg': 0.0},
        ]
    elif name == 'box_spin':
        waypoints = [
            {'x_m': 0.0, 'y_m': 0.0, 'yaw_deg': 0.0},
            {'x_m': -1.50, 'y_m': 0.0, 'yaw_deg': 0.0},
            {'x_m': -1.50, 'y_m': 0.50, 'yaw_deg': 45.0},
            {'x_m': -1.00, 'y_m': 0.50, 'yaw_deg': 90.0},
            {'x_m': -1.00, 'y_m': 0.0, 'yaw_deg': 0.0},
            {'x_m': 0.0, 'y_m': 0.0, 'yaw_deg': 0.0},
        ]
    elif name == 's_lane_change':
        waypoints = [
            {'x_m': 0.0, 'y_m': 0.0, 'yaw_deg': 0.0},
            {'x_m': -0.50, 'y_m': 0.0, 'yaw_deg': 0.0},
            {'x_m': -1.00, 'y_m': 0.40, 'yaw_deg': 0.0},
            {'x_m': -1.50, 'y_m': 0.40, 'yaw_deg': 0.0},
            {'x_m': -1.50, 'y_m': 0.0, 'yaw_deg': 0.0},
            {'x_m': 0.0, 'y_m': 0.0, 'yaw_deg': 0.0},
        ]
    elif name == 'high_speed_oval':
        waypoints = [
            {'x_m': 0.0, 'y_m': 0.0, 'yaw_deg': 0.0},
            {'x_m': -6.50, 'y_m': 0.0, 'yaw_deg': 0.0},
            {'x_m': -6.50, 'y_m': 2.40, 'yaw_deg': 0.0},
            {'x_m': 0.0, 'y_m': 2.40, 'yaw_deg': 0.0},
            {'x_m': 0.0, 'y_m': 0.0, 'yaw_deg': 0.0},
        ]
    elif name == 'high_speed_spin_loop':
        waypoints = [
            {'x_m': 0.0, 'y_m': 0.0, 'yaw_deg': 0.0},
            {'x_m': -6.50, 'y_m': 0.0, 'yaw_deg': 45.0},
            {'x_m': -6.50, 'y_m': 2.40, 'yaw_deg': 90.0},
            {'x_m': 0.0, 'y_m': 2.40, 'yaw_deg': 45.0},
            {'x_m': 0.0, 'y_m': 0.0, 'yaw_deg': 0.0},
        ]
    else:  # high_speed_s_curve
        waypoints = [
            {'x_m': 0.0, 'y_m': 0.0, 'yaw_deg': 0.0},
            {'x_m': -2.50, 'y_m': 0.0, 'yaw_deg': 0.0},
            {'x_m': -4.50, 'y_m': 1.40, 'yaw_deg': 0.0},
            {'x_m': -7.00, 'y_m': 1.40, 'yaw_deg': 0.0},
            {'x_m': -7.00, 'y_m': 0.0, 'yaw_deg': 0.0},
            {'x_m': 0.0, 'y_m': 0.0, 'yaw_deg': 0.0},
        ]

    base_constraints = (
        HIGH_SPEED_PRESET_CONSTRAINTS if name.startswith('high_speed_') else DEFAULT_CONSTRAINTS
    )
    merged_constraints = dict(base_constraints)
    if constraints:
        merged_constraints.update(constraints)

    return {
        'waypoints': waypoints,
        'constraints': merged_constraints,
        'ds_m': 0.005,
        'follower': {
            'mode': fb_mode,
        },
    }


def plan_from_dict(raw: dict[str, Any]) -> TimeOptimalTrajectory:
    if not isinstance(raw, dict):
        raise ValueError('trajectory section must be a dict')
    wp_raw = raw.get('waypoints')
    if not isinstance(wp_raw, list) or len(wp_raw) < 2:
        raise ValueError('trajectory.waypoints must be a list of at least 2 waypoints')
    waypoints = [Waypoint.from_dict(w) for w in wp_raw]
    constraints = PathConstraints.from_dict(raw.get('constraints'))
    ds_m = _finite(raw.get('ds_m', 0.005), 'trajectory.ds_m')
    if not 0.0005 <= ds_m <= 0.1:
        raise ValueError('trajectory.ds_m must be in [0.0005, 0.1]')
    return TimeOptimalTrajectory(waypoints, constraints, ds_m=ds_m)


def trajectory_timeout_s(
    trajectory: TimeOptimalTrajectory, follower: dict[str, Any] | None, settle_s: float,
) -> float:
    min_scale = 1.0
    if follower and follower.get('curve_slowdown') is True and follower.get('mode', 'on') == 'on':
        min_scale = CURVE_SLOWDOWN_MIN_SCALE
    return round(trajectory.duration_s / min_scale + settle_s + 2.0, 2)


def build_plan(
    preset_or_traj: str | dict[str, Any],
    *,
    constraints: dict[str, Any] | None = None,
    fb_mode: str = 'on',
    pre_rest_s: float = 1.5,
    post_rest_s: float = 1.5,
    settle_timeout_s: float = 1.0,
) -> dict[str, Any]:
    if isinstance(preset_or_traj, str):
        route_name = preset_or_traj
        traj_dict = preset_spec(route_name, constraints=constraints, fb_mode=fb_mode)
    else:
        route_name = preset_or_traj.get('route', 'custom')
        traj_dict = dict(preset_or_traj)

    traj = plan_from_dict(traj_dict)
    b = traj.bounds()
    max_travel_m = min(GROUND_MAX_RADIUS_M, round(b['max_radius_m'] + 0.25, 2))
    yaw_margin = 35.0 if b['max_abs_yaw_deg'] > 0.0 else 15.0
    max_yaw_deg = min(GROUND_MAX_YAW_DEG, round(b['max_abs_yaw_deg'] + yaw_margin, 1))
    traj_timeout_s = trajectory_timeout_s(traj, traj_dict.get('follower'), settle_timeout_s)

    steps: list[dict[str, Any]] = []
    if pre_rest_s > 0.0:
        steps.append({'kind': 'rest', 'seconds': round(float(pre_rest_s), 2)})
    steps.append({'kind': 'trajectory', 'seconds': traj_timeout_s})
    if post_rest_s > 0.0:
        steps.append({'kind': 'rest', 'seconds': round(float(post_rest_s), 2)})

    return {
        'route': route_name,
        'max_travel_m': max_travel_m,
        'max_yaw_deg': max_yaw_deg,
        'trajectory': traj_dict,
        'steps': steps,
    }


@dataclass(frozen=True)
class BridgeCheckResult:
    passed: bool
    rejected_count: int
    steps: int
    duration_s: float
    total_length_m: float
    max_wheel_rpm: float
    max_steer_rate_deg_s: float
    max_steer_accel_deg_s2: float
    max_speed_mps: float
    max_omega_rad_s: float
    max_radius_m: float
    bbox: dict[str, float]
    error: str | None = None
    max_steer_jerk_deg_s3: float = 0.0


def check_trajectory_rc_bridge(
    trajectory: TimeOptimalTrajectory,
    *,
    dt: float = 0.01,
    wheel_cap_rpm: float = 320.0,
    lib_path: str | Path | None = None,
) -> BridgeCheckResult:
    """Run the entire trajectory through C++ libcanable_rc_bridge.so rc_targets."""
    so_path = Path(lib_path) if lib_path is not None else DEFAULT_BRIDGE_SO
    if not so_path.exists():
        raise FileNotFoundError(f'C++ RC bridge shared library not found: {so_path}')
    if not 0.001 <= dt <= 0.03:
        raise ValueError('dt must be in [0.001, 0.03]')

    lib = ct.CDLL(str(so_path))
    lib.rc_create.argtypes = [ct.c_uint64]
    lib.rc_create.restype = ct.c_void_p
    lib.rc_destroy.argtypes = [ct.c_void_p]
    lib.rc_seed.argtypes = [ct.c_void_p, ct.POINTER(ct.c_float)]
    lib.rc_targets.argtypes = [
        ct.c_void_p,
        ct.c_float,
        ct.c_float,
        ct.c_float,
        ct.POINTER(ct.c_float),
        ct.c_float,
        ct.POINTER(ct.c_float),
    ]
    lib.rc_targets.restype = ct.c_int

    ctx = lib.rc_create(1)
    if not ctx:
        raise RuntimeError('rc_create returned NULL')

    rejected = 0
    steps = 0
    max_wheel_rpm = 0.0
    max_steer_rate = 0.0
    max_steer_accel = 0.0
    max_steer_jerk = 0.0
    prev_accel = [0.0, 0.0, 0.0]
    max_speed = 0.0
    max_omega = 0.0
    error_msg: str | None = None

    try:
        seed_arr = (ct.c_float * 3)(0.0, 0.0, 0.0)
        lib.rc_seed(ctx, seed_arr)
        feedback = [0.0] * 6
        out_arr = (ct.c_float * 12)()

        n_steps = int(math.ceil(trajectory.duration_s / dt)) + 20
        for k in range(n_steps):
            t = k * dt
            sample = trajectory.sample(t)
            c_yaw = math.cos(math.radians(sample.yaw_deg))
            s_yaw = math.sin(math.radians(sample.yaw_deg))
            vx_body = c_yaw * sample.vx_mps + s_yaw * sample.vy_mps
            vy_body = -s_yaw * sample.vx_mps + c_yaw * sample.vy_mps
            omega = sample.omega_rad_s

            fb_arr = (ct.c_float * 6)(*feedback)
            ok = lib.rc_targets(ctx, vx_body, vy_body, omega, fb_arr, dt, out_arr)
            steps += 1
            if not ok:
                rejected += 1
                if error_msg is None:
                    error_msg = f'rc_targets rejected at t={t:.3f}s'
                continue

            rows = [list(out_arr)[i * 4 : i * 4 + 4] for i in range(3)]
            for i, row in enumerate(rows):
                angle, rate, accel, wheel = row
                max_steer_rate = max(max_steer_rate, abs(rate))
                max_steer_accel = max(max_steer_accel, abs(accel))
                max_steer_jerk = max(max_steer_jerk, abs(accel - prev_accel[i]) / dt)
                prev_accel[i] = accel
                max_wheel_rpm = max(max_wheel_rpm, abs(wheel))
                feedback[i] = angle
                feedback[i + 3] = wheel
            max_speed = max(max_speed, sample.speed_mps)
            max_omega = max(max_omega, abs(omega))
    finally:
        lib.rc_destroy(ctx)

    b = trajectory.bounds()
    # Allow tiny float32 rounding (1e-5 * cap, at least 1e-3 rpm) in the C++ bridge.
    wheel_tol = max(1e-3, 1e-5 * wheel_cap_rpm)
    passed = rejected == 0 and max_wheel_rpm <= wheel_cap_rpm + wheel_tol
    if rejected == 0 and max_wheel_rpm > wheel_cap_rpm + wheel_tol:
        error_msg = f'max wheel rpm {max_wheel_rpm:.1f} exceeded cap {wheel_cap_rpm:.1f}'

    return BridgeCheckResult(
        passed=passed,
        rejected_count=rejected,
        steps=steps,
        duration_s=trajectory.duration_s,
        total_length_m=trajectory.path.total_length_m,
        max_wheel_rpm=max_wheel_rpm,
        max_steer_rate_deg_s=max_steer_rate,
        max_steer_accel_deg_s2=max_steer_accel,
        max_speed_mps=max_speed,
        max_omega_rad_s=max_omega,
        max_radius_m=b['max_radius_m'],
        bbox={
            'min_x_m': b['min_x_m'],
            'max_x_m': b['max_x_m'],
            'min_y_m': b['min_y_m'],
            'max_y_m': b['max_y_m'],
        },
        error=error_msg,
        max_steer_jerk_deg_s3=max_steer_jerk,
    )


def _cli_constraint_overrides(args: argparse.Namespace) -> dict[str, Any]:
    overrides: dict[str, Any] = {}
    if args.v_max is not None:
        overrides['v_max_mps'] = args.v_max
    if args.corner_radius is not None:
        overrides['default_corner_radius_m'] = args.corner_radius
    if args.corner_blend is not None:
        overrides['corner_blend'] = args.corner_blend
    if args.wheel_max_rpm is not None:
        overrides['wheel_max_rpm'] = args.wheel_max_rpm
    if args.steer_max_dps is not None:
        overrides['steer_max_dps'] = args.steer_max_dps
    return overrides


def _cmd_list(args: argparse.Namespace) -> int:
    overrides = _cli_constraint_overrides(args)
    for name in PRESETS:
        spec = preset_spec(name, constraints=overrides or None)
        traj = plan_from_dict(spec)
        b = traj.bounds()
        bridge_note = ''
        if DEFAULT_BRIDGE_SO.exists():
            chk = check_trajectory_rc_bridge(traj)
            bridge_note = f'  wheel_max={chk.max_wheel_rpm:5.1f}rpm  reject={chk.rejected_count}'
        print(
            f"{name:15s}  len={b['total_length_m']:.2f}m  dur={b['duration_s']:5.2f}s  "
            f"v_peak={b['peak_speed_mps']:.2f}m/s  max_r={b['max_radius_m']:.3f}m"
            f"{bridge_note}  {PRESET_DESCRIPTIONS[name]}"
        )
    return 0


def _cmd_write(args: argparse.Namespace) -> int:
    overrides = _cli_constraint_overrides(args)
    plan = build_plan(
        args.preset,
        constraints=overrides or None,
        fb_mode=args.fb_mode,
        pre_rest_s=args.pre_rest,
        post_rest_s=args.post_rest,
    )
    out_path = os.path.abspath(args.out)
    parent = os.path.dirname(out_path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    with open(out_path, 'w', encoding='utf-8') as f:
        json.dump(plan, f, indent=2, ensure_ascii=False)
        f.write('\n')
    traj = plan_from_dict(plan['trajectory'])
    b = traj.bounds()
    print(
        f"wrote {args.out}: preset={args.preset} len={b['total_length_m']:.2f}m "
        f"dur={b['duration_s']:.2f}s bound={plan['max_travel_m']:.2f}m "
        f"yaw_bound={plan['max_yaw_deg']:.1f}deg fb={args.fb_mode}"
    )
    return 0


def _cmd_check(args: argparse.Namespace) -> int:
    target = args.target
    if target in PRESET_DESCRIPTIONS:
        traj = plan_from_dict(preset_spec(target))
    else:
        with open(target, encoding='utf-8') as f:
            raw = json.load(f)
        traj_dict = raw['trajectory'] if 'trajectory' in raw else raw
        traj = plan_from_dict(traj_dict)

    res = check_trajectory_rc_bridge(traj, wheel_cap_rpm=args.wheel_cap_rpm)
    print(
        f"target={target} passed={res.passed} rejected={res.rejected_count} steps={res.steps} "
        f"len={res.total_length_m:.3f}m dur={res.duration_s:.2f}s "
        f"max_wheel={res.max_wheel_rpm:.1f}rpm max_steer_rate={res.max_steer_rate_deg_s:.1f}deg/s "
        f"max_r={res.max_radius_m:.3f}m bbox=[{res.bbox['min_x_m']:.3f},{res.bbox['max_x_m']:.3f}]"
        f"x[{res.bbox['min_y_m']:.3f},{res.bbox['max_y_m']:.3f}]"
    )
    if not res.passed and res.error:
        print(f'ERROR: {res.error}', file=sys.stderr)
    return 0 if res.passed else 1


def _add_constraint_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument('--v-max', type=float, help='Override v_max_mps')
    parser.add_argument('--corner-radius', type=float, help='Override default_corner_radius_m')
    parser.add_argument('--corner-blend', choices=CORNER_BLENDS, help='Override corner_blend')
    parser.add_argument('--wheel-max-rpm', type=float, help='Override wheel_max_rpm')
    parser.add_argument('--steer-max-dps', type=float, help='Override steer_max_dps')


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest='command', required=True)

    p_list = sub.add_parser('list', help='List available continuous trajectory presets')
    _add_constraint_args(p_list)
    p_list.set_defaults(func=_cmd_list)

    p_write = sub.add_parser('write', help='Write a preset plan JSON')
    p_write.add_argument('preset', choices=PRESETS)
    p_write.add_argument('--out', required=True, help='Output JSON path')
    _add_constraint_args(p_write)
    p_write.add_argument('--fb-mode', choices=('off', 'shadow', 'on'), default='on')
    p_write.add_argument('--pre-rest', type=float, default=1.5)
    p_write.add_argument('--post-rest', type=float, default=1.5)
    p_write.set_defaults(func=_cmd_write)

    p_check = sub.add_parser('check', help='Verify a preset or plan JSON through C++ rc_targets')
    p_check.add_argument('target', help='Preset name or path to plan JSON')
    p_check.add_argument('--wheel-cap-rpm', type=float, default=320.0)
    p_check.set_defaults(func=_cmd_check)

    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == '__main__':
    sys.exit(main())
