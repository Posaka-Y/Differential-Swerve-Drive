"""First-beam base_link coordinates for native LaserScan beams (SI units)."""
import math

import numpy as np

from tools.constants.robot_constants import ODOMETRY
from tools.localization.core import rotate

try:
    from tools.localization.lidar_objects import BALL_D, BASKET_D, fit_center_fixed, fit_circle
except ModuleNotFoundError as exc:
    # lidar_objects imports scan_map's SciPy KD-tree even for offline circle fits.
    if exc.name not in ("scipy", "scipy.spatial"):
        raise
    BALL_D, BASKET_D = 0.065, 0.295

    def _fit(x, y, radius, cx, cy, fixed):
        for _ in range(30):
            dx, dy = cx - x, cy - y
            d = np.maximum(np.hypot(dx, dy), 1e-9)
            jac = np.column_stack((dx / d, dy / d))
            if not fixed:
                jac = np.column_stack((jac, -np.ones_like(d)))
            step = np.linalg.lstsq(jac, radius - d, rcond=None)[0]
            cx, cy = cx + step[0], cy + step[1]
            if not fixed:
                radius += step[2]
            if np.linalg.norm(step) < 1e-7:
                break
        rms = np.sqrt(np.mean((np.hypot(x - cx, y - cy) - radius)**2))
        return cx, cy, radius, rms

    def fit_circle(x, y):
        a = np.column_stack((2*x, 2*y, np.ones_like(x)))
        cx, cy, c = np.linalg.lstsq(a, x*x + y*y, rcond=None)[0]
        return _fit(x, y, math.sqrt(max(c + cx*cx + cy*cy, 0)), cx, cy, False)

    def fit_center_fixed(x, y, radius, cx, cy):
        cx, cy, _, rms = _fit(x, y, radius, cx, cy, True)
        return cx, cy, rms


LIDAR = ODOMETRY["lidar_link"]
XYZ = tuple(LIDAR["xyz_m"])


def deskew_scan_to_base(ranges, angle_min, angle_increment, time_increment,
                        vx_mps, vy_mps, omega_rad_s, lidar_xyz=XYZ, lidar_rot=None):
    """Apply the static mount then integrate a constant body twist from beam 0.

    Invalid ranges retain their index and yield NaN coordinates. No detector
    masks are applied, so localization can retain near returns and walls.
    """
    r = np.asarray(ranges, dtype=float)
    i = np.arange(len(r))
    rays = angle_min + i * angle_increment
    valid = np.isfinite(r) & (r > 0) & np.isfinite(rays)
    rot = np.asarray(LIDAR["rotation_to_base"] if lidar_rot is None else lidar_rot)
    directions = np.column_stack((np.cos(rays), np.sin(rays))) @ rot[:2, :2].T
    points = lidar_xyz[:2] + directions * np.where(valid, r, np.nan)[:, None]
    t = i * time_increment
    yaw = t * omega_rad_s
    # Exact SE(2) exponential, including the zero yaw-rate limit.
    travel = t * np.sinc(yaw / (2 * np.pi))
    translation = travel[:, None] * rotate((vx_mps, vy_mps), yaw / 2)
    xy = rotate(points, yaw) + translation
    return xy[:, 0], xy[:, 1], valid


def apply_self_mask(ranges, rays, min_range_m=0.35, blocked_angle_ranges=()):
    """Return a copy with NaNs for self hits and inclusive native radian sectors.

    A lower bound above the upper bound wraps through +/-pi.
    """
    r = np.asarray(ranges, dtype=float)
    rays = np.asarray(rays, dtype=float)
    keep = np.isfinite(r) & (r > min_range_m) & np.isfinite(rays)
    for lo, hi in blocked_angle_ranges:
        keep &= ~((lo <= rays) & (rays <= hi) if lo <= hi else (rays >= lo) | (rays <= hi))
    return np.where(keep, r, np.nan)


def detect_objects_deskewed(ranges, angle_min, angle_increment, time_increment,
                            vx_mps, vy_mps, omega_rad_s, lidar_xyz=XYZ, lidar_rot=None,
                            *, background=None, min_range_m=0.35, blocked_angle_ranges=(),
                            scan_height_m=0.040):
    """Fit foreground arcs in base_link at t=0. Optional background is per-beam range.

    cx, cy, R and rms are metres. Balls use the known section radius. Baskets
    report the free radius R, with center, rms and support_count from a
    separate nominal-rim fit to near-surface returns.
    """
    if not 0 < scan_height_m < BALL_D:
        raise ValueError("scan height must intersect the ball")
    rays = angle_min + np.arange(len(ranges)) * angle_increment
    r = apply_self_mask(ranges, rays, min_range_m, blocked_angle_ranges)
    if background is not None:
        bg = np.asarray(background)
        r[np.isfinite(bg) & (r >= bg - 0.03)] = np.nan
    x, y, valid = deskew_scan_to_base(r, angle_min, angle_increment, time_increment,
                                      vx_mps, vy_mps, omega_rad_s, lidar_xyz, lidar_rot)
    idx = np.flatnonzero(valid)
    # Bridge short holes in the mesh while splitting at depth discontinuities.
    cuts = (np.diff(idx) > 6) | (np.hypot(np.diff(x[idx]), np.diff(y[idx])) > 0.055)
    objects = []
    for group in np.split(idx, np.flatnonzero(cuts) + 1):
        if len(group) < 4:
            continue
        chord = math.hypot(x[group[0]] - x[group[-1]], y[group[0]] - y[group[-1]])
        if not 0.03 <= chord <= 0.33:
            continue
        px, py = x[group], y[group]
        try:
            with np.errstate(divide="raise", invalid="raise"):
                cx, cy, radius, rms = fit_circle(px, py)
        except (FloatingPointError, np.linalg.LinAlgError):
            continue
        if math.hypot(cx - lidar_xyz[0], cy - lidar_xyz[1]) <= np.median(r[group]):
            continue
        if chord <= 0.075 and 0.012 < radius < 0.09:
            radius = math.sqrt(scan_height_m * (BALL_D - scan_height_m))
            cx, cy, rms = fit_center_fixed(px, py, radius, cx, cy)
            if rms > 0.004:
                continue
            kind = "ball"
        elif chord >= 0.10 and 0.09 <= radius <= 0.19 and rms <= 0.012:
            # Partial transmission shifts the middle of the arc away from
            # the sensor. Estimate the near surface using the nominal rim,
            # retaining the unconstrained radius for mesh diagnostics.
            rim = BASKET_D / 2
            cx, cy, _ = fit_center_fixed(px, py, rim, cx, cy)
            surface = np.hypot(px - cx, py - cy) >= rim - 0.004
            if surface.sum() < 6:
                continue
            group = group[surface]
            cx, cy, rms = fit_center_fixed(px[surface], py[surface], rim, cx, cy)
            kind = "basket"
        else:
            continue
        objects.append(dict(kind=kind, cx=float(cx), cy=float(cy), R=float(radius),
                            rms=float(rms), support_count=len(group)))
    return objects
