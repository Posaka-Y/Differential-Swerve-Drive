#!/usr/bin/env python3
"""Continuous path & time-optimal velocity planner for differential swerve drive.

Generates smooth C1 (tangent-continuous) 2D paths from waypoints using
line + circular-arc fillet blends, pairs them with an independent smooth
quintic yaw profile, and computes a forward-backward time-optimal speed
profile subject to velocity, acceleration, deceleration, lateral acceleration,
and angular velocity limits.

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
GROUND_MAX_RADIUS_M = 2.0
GROUND_MAX_YAW_DEG = 180.0
DEFAULT_BRIDGE_SO = (
    Path(__file__).resolve().parents[2]
    / 'central_firmware/build/canable-rc/libcanable_rc_bridge.so'
)

DEFAULT_CONSTRAINTS = dict(
    v_max_mps=0.45,
    a_acc_mps2=0.60,
    a_dec_mps2=0.60,
    a_lat_max_mps2=0.60,
    omega_max_rad_s=1.50,
    default_corner_radius_m=0.15,
)

PRESET_DESCRIPTIONS = {
    'nonstop_box': 'コの字枠 (0,0,0°) → 後方 1.50 m・左方 0.50 m 四角形 (R=0.15 m) ノンストップ周回 → (0,0,0°) 帰着',
    'box_spin': '上記ロの字を走りながら方位 0° → 90° → 0° 同時旋回して (0,0,0°) 帰着',
    's_lane_change': '後退 1.50 m しつつ左へ 0.40 m S 字レーンチェンジ → (0,0,0°) 帰着',
}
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

    def __post_init__(self) -> None:
        for field_name in ('v_max_mps', 'a_acc_mps2', 'a_dec_mps2', 'a_lat_max_mps2', 'omega_max_rad_s'):
            val = _finite(getattr(self, field_name), field_name)
            if val <= 0.0:
                raise ValueError(f'{field_name} must be > 0')
        r = _finite(self.default_corner_radius_m, 'default_corner_radius_m')
        if r < 0.0:
            raise ValueError('default_corner_radius_m must be >= 0')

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
        return cls(
            v_max_mps=_finite(merged['v_max_mps'], 'v_max_mps'),
            a_acc_mps2=_finite(merged['a_acc_mps2'], 'a_acc_mps2'),
            a_dec_mps2=_finite(merged['a_dec_mps2'], 'a_dec_mps2'),
            a_lat_max_mps2=_finite(merged['a_lat_max_mps2'], 'a_lat_max_mps2'),
            omega_max_rad_s=_finite(merged['omega_max_rad_s'], 'omega_max_rad_s'),
            default_corner_radius_m=_finite(merged['default_corner_radius_m'], 'default_corner_radius_m'),
        )

    def to_dict(self) -> dict[str, float]:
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


@dataclass(frozen=True)
class CornerFilletInfo:
    waypoint_index: int
    requested_radius_m: float
    effective_radius_m: float
    trim_distance_m: float
    turn_angle_rad: float
    clamped: bool


class FilletedPath:
    """Line + circular-arc fillet 2D geometric path parameterized by arc length s."""

    def __init__(self, waypoints: list[Waypoint], default_corner_radius_m: float = 0.15) -> None:
        if len(waypoints) < 2:
            raise ValueError('at least 2 waypoints are required')
        self.waypoints = list(waypoints)
        self.default_corner_radius_m = float(default_corner_radius_m)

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

            tan_half = math.tan(0.5 * abs_dt)
            # Limit trim distance to half of the shorter adjacent edge so consecutive
            # fillets never overlap and the arc remains strictly inside both edges.
            # Also cap radius by half of the shorter adjacent edge.
            adj_half = 0.5 * min(edge_len[i - 1], edge_len[i])
            r_clamped = min(req_r, adj_half)
            d_raw = r_clamped * tan_half
            d_clamped = min(d_raw, adj_half)
            r_eff = d_clamped / tan_half
            clamped = (r_eff < req_r - 1e-12)
            trims[i] = d_clamped
            eff_radii[i] = r_eff
            corner_infos.append(CornerFilletInfo(i, req_r, r_eff, d_clamped, dtheta, clamped))

        self.corner_infos = corner_infos
        self.segments: list[LineSegment | ArcSegment] = []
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
                if r_eff > 1e-9 and abs(dtheta) >= 1e-7:
                    d = trims[corner_idx]
                    tin_x = waypoints[corner_idx].x_m - d * ux
                    tin_y = waypoints[corner_idx].y_m - d * uy
                    sign = 1.0 if dtheta > 0.0 else -1.0
                    # Left unit normal of incoming edge: (-uy, ux)
                    nx, ny = -uy, ux
                    cx = tin_x + sign * r_eff * nx
                    cy = tin_y + sign * r_eff * ny
                    phi0 = math.atan2(tin_y - cy, tin_x - cx)
                    arc_len = r_eff * abs(dtheta)
                    arc_s0 = s_cur
                    arc_s1 = s_cur + arc_len
                    self.segments.append(ArcSegment(arc_s0, arc_s1, cx, cy, r_eff, phi0, dtheta))
                    self.waypoint_s[corner_idx] = 0.5 * (arc_s0 + arc_s1)
                    s_cur = arc_s1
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

    def eval(self, s: float) -> tuple[float, float]:
        """Return (yaw_rad, dyaw_ds_rad_per_m) at arc length s."""
        s_clamped = min(max(self.s_knots[0], s), self.s_knots[-1])
        idx = bisect_right(self.s_knots, s_clamped) - 1
        idx = max(0, min(len(self.s_knots) - 2, idx))
        s0, s1 = self.s_knots[idx], self.s_knots[idx + 1]
        ds_seg = s1 - s0
        if ds_seg <= 1e-12:
            return self.yaw_rad[idx + 1], 0.0
        u = (s_clamped - s0) / ds_seg
        u = min(max(0.0, u), 1.0)
        dyaw = self.yaw_rad[idx + 1] - self.yaw_rad[idx]
        sigma = u * u * u * (10.0 + u * (-15.0 + 6.0 * u))
        dsigma_du = 30.0 * u * u * (1.0 - u) * (1.0 - u)
        return self.yaw_rad[idx] + dyaw * sigma, (dyaw / ds_seg) * dsigma_du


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
        self.path = FilletedPath(waypoints, self.constraints.default_corner_radius_m)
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

    def _solve_profile(self) -> tuple[list[float], list[float], list[float]]:
        s_grid, stop_indices = self._build_s_grid()
        c = self.constraints
        n = len(s_grid)
        v_lim = [c.v_max_mps] * n

        # For each point, bound speed by curvature at the point (and immediately adjacent
        # segments) and maximum yaw derivative across the neighboring half-intervals so
        # continuous interpolation between grid points never exceeds a_lat_max or omega_max.
        for k, s in enumerate(s_grid):
            if k in stop_indices:
                v_lim[k] = 0.0
                continue
            lim = c.v_max_mps

            # Curvature check (also inspect tiny neighborhood inside segments).
            kappas = [abs(self.path.eval(s)[4])]
            if k > 0:
                kappas.append(abs(self.path.eval(0.5 * (s_grid[k - 1] + s))[4]))
            if k + 1 < n:
                kappas.append(abs(self.path.eval(0.5 * (s + s_grid[k + 1]))[4]))
            max_kappa = max(kappas)
            if max_kappa > 1e-9:
                lim = min(lim, math.sqrt(c.a_lat_max_mps2 / max_kappa))

            # Angular rate check across adjacent sub-intervals.
            dyaws = [abs(self.yaw_profile.eval(s)[1])]
            if k > 0:
                dyaws.append(abs(self.yaw_profile.eval(0.5 * (s_grid[k - 1] + s))[1]))
            if k + 1 < n:
                dyaws.append(abs(self.yaw_profile.eval(0.5 * (s + s_grid[k + 1]))[1]))
            max_dyaw_ds = max(dyaws)
            if max_dyaw_ds > 1e-9:
                lim = min(lim, c.omega_max_rad_s / max_dyaw_ds)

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
        if t_clamped <= 0.0:
            s = self.s_grid[0]
            speed = 0.0
        elif t_clamped >= self.duration_s:
            s = self.s_grid[-1]
            speed = 0.0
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
            else:
                tau = t_clamped - t0
                accel = (v1 - v0) / dt_seg
                speed = v0 + accel * tau
                s = s0 + v0 * tau + 0.5 * accel * tau * tau

        x_m, y_m, tx, ty, kappa = self.path.eval(s)
        yaw_rad, dyaw_ds = self.yaw_profile.eval(s)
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
    else:  # s_lane_change
        waypoints = [
            {'x_m': 0.0, 'y_m': 0.0, 'yaw_deg': 0.0},
            {'x_m': -0.50, 'y_m': 0.0, 'yaw_deg': 0.0},
            {'x_m': -1.00, 'y_m': 0.40, 'yaw_deg': 0.0},
            {'x_m': -1.50, 'y_m': 0.40, 'yaw_deg': 0.0},
            {'x_m': -1.50, 'y_m': 0.0, 'yaw_deg': 0.0},
            {'x_m': 0.0, 'y_m': 0.0, 'yaw_deg': 0.0},
        ]

    merged_constraints = dict(DEFAULT_CONSTRAINTS)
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
    traj_timeout_s = round(traj.duration_s + settle_timeout_s + 2.0, 2)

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
                max_wheel_rpm = max(max_wheel_rpm, abs(wheel))
                feedback[i] = angle
                feedback[i + 3] = wheel
            max_speed = max(max_speed, sample.speed_mps)
            max_omega = max(max_omega, abs(omega))
    finally:
        lib.rc_destroy(ctx)

    b = trajectory.bounds()
    passed = rejected == 0 and max_wheel_rpm <= wheel_cap_rpm + 1e-6
    if rejected == 0 and max_wheel_rpm > wheel_cap_rpm + 1e-6:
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
    )


def _cmd_list(args: argparse.Namespace) -> int:
    overrides = {}
    if args.v_max is not None:
        overrides['v_max_mps'] = args.v_max
    if args.corner_radius is not None:
        overrides['default_corner_radius_m'] = args.corner_radius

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
    overrides = {}
    if args.v_max is not None:
        overrides['v_max_mps'] = args.v_max
    if args.corner_radius is not None:
        overrides['default_corner_radius_m'] = args.corner_radius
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


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest='command', required=True)

    p_list = sub.add_parser('list', help='List available continuous trajectory presets')
    p_list.add_argument('--v-max', type=float, help='Override v_max_mps')
    p_list.add_argument('--corner-radius', type=float, help='Override default_corner_radius_m')
    p_list.set_defaults(func=_cmd_list)

    p_write = sub.add_parser('write', help='Write a preset plan JSON')
    p_write.add_argument('preset', choices=PRESETS)
    p_write.add_argument('--out', required=True, help='Output JSON path')
    p_write.add_argument('--v-max', type=float, help='Override v_max_mps')
    p_write.add_argument('--corner-radius', type=float, help='Override default_corner_radius_m')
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
