"""Low-position LiDAR re-measurement for displaced mesh baskets with occlusion & opponent guards.

Reuses the 12/26 mixed-pixel mesh basket simulator (`tools.localization.lidar_mesh_basket_sim`)
and the registered foreground/isolation estimator (`simulation.match_strategy.offset_scan`).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from dataclasses import replace

import numpy as np

from simulation.match_strategy.displaced import minus, plus, turn
from simulation.match_strategy.geometry import LANES
from simulation.match_strategy.offset_scan import (
    MOUNT,
    NATIVE,
    VISIBLE,
    foreground_center,
    isolated_center,
    register,
    timber,
)
from tools.localization import lidar_mesh_basket_sim as sim

from .config import OpponentObstacle, TrialConfig

# CAD yaw offset from robot base heading to lowered LiDAR forward (+X) direction.
CAD_YAW_RAD = -math.pi / 2.0


@dataclass
class ScanReport:
    """Result of the 3-sweep stationary low-position LiDAR re-measurement."""

    accepted: bool
    abort_reason: str | None
    estimated_xy: tuple[float, float] | None
    true_xy: tuple[float, float]
    error_mm: float | None
    registered_pose: tuple[float, float, float] | None
    registered_scale: float | None
    opponent_detected: bool
    scan_points_xy: list[list[float]] = field(default_factory=list)
    corridor_foreign_count: int = 0


def _ray_circle_first_hit(
    orig: np.ndarray,
    dx: np.ndarray,
    dy: np.ndarray,
    center: tuple[float, float],
    radius: float,
) -> np.ndarray:
    """Distance along each ray to first intersection with a 2D circle (inf if miss)."""
    fx = orig[0] - center[0]
    fy = orig[1] - center[1]
    b = 2.0 * (fx * dx + fy * dy)
    c = fx * fx + fy * fy - radius * radius
    disc = b * b - 4.0 * c
    hit = np.full(len(dx), np.inf, dtype=float)
    valid = disc >= 0.0
    if not np.any(valid):
        return hit
    sq = np.sqrt(np.maximum(0.0, disc[valid]))
    t1 = (-b[valid] - sq) * 0.5
    t2 = (-b[valid] + sq) * 0.5
    t = np.where(t1 > 0.0, t1, np.where(t2 > 0.0, t2, np.inf))
    hit[valid] = t
    return hit


def _detect_corridor_opponent(
    scans: list[np.ndarray],
    pose: tuple[float, float, float],
    scale: float,
    g: dict,
    basket_xy: tuple[float, float],
) -> tuple[bool, int]:
    """Detect any large foreign object (e.g. opponent robot) in the trench corridor behind/around the basket."""
    middle = np.median(scans, axis=0)
    wall, _ = timber(pose)
    x, y, h = pose
    ranges = middle * scale
    ang = h - NATIVE
    xx = x + MOUNT * math.cos(h) + ranges * np.cos(ang)
    yy = y + MOUNT * math.sin(h) + ranges * np.sin(ang)

    # Search corridor from own head beyond basket up to far head
    in_corridor = (
        VISIBLE
        & np.isfinite(ranges)
        & (ranges > 0.35)
        & (ranges < wall - 0.025)
        & (xx > g["mouth"] + 0.35)
        & (xx < g["head"][1] + 0.15)
        & (yy > g["min_y"] + 0.03)
        & (yy < g["max_y"] - 0.03)
    )
    # Exclude points belonging to the detected basket itself (radius 0.1475 + 0.045 margin)
    dist_to_basket = np.hypot(xx - basket_xy[0], yy - basket_xy[1])
    foreign = in_corridor & (dist_to_basket > 0.195)
    count = int(np.count_nonzero(foreign))
    # Require >= 8 contiguous or clustered beams to avoid single-beam noise false positives
    if count < 8:
        return False, count
    idx = np.flatnonzero(foreign)
    runs = np.split(idx, np.flatnonzero(np.diff(idx) > 4) + 1)
    max_run = max(len(r) for r in runs)
    return max_run >= 8, count


def run_lidar_remeasurement(
    actual_robot_pose: tuple[float, float, float],
    nominal_robot_pose: tuple[float, float, float],
    true_basket_xy: tuple[float, float],
    cfg: TrialConfig,
) -> ScanReport:
    """Simulate 3 stationary low-position LiDAR sweeps from actual PhysX robot pose and estimate basket center.

    Parameters
    ----------
    actual_robot_pose:
        (x, y, cad_yaw_rad) of the 3-wheel PhysX robot during the scan hold.
    nominal_robot_pose:
        (x, y, cad_yaw_rad) commanded staging scan pose (used as initial guess for wood registration).
    true_basket_xy:
        Ground-truth basket center (x, y) in field frame (used only for raycasting and error scoring).
    cfg:
        Trial configuration (noise seed, range bias, basket yaw, occluder, opponent, moving-basket test).
    """
    g = LANES[cfg.lane_index]
    rng = np.random.default_rng(cfg.seed)
    noise_rng = np.random.default_rng(cfg.seed + 9000000)

    # Convert CAD robot heading to LiDAR forward heading (+X when CAD yaw = +90 deg)
    actual_lidar_pose = (actual_robot_pose[0], actual_robot_pose[1], actual_robot_pose[2] + CAD_YAW_RAD)
    nominal_lidar_pose = (nominal_robot_pose[0], nominal_robot_pose[1], nominal_robot_pose[2] + CAD_YAW_RAD)

    # Basket mesh optical parameters (matching 12/26 offset_scan)
    mesh_radius = float(rng.uniform(0.118, 0.129))
    wire_pitch = float(rng.uniform(0.009, 0.016))
    mix = float(rng.uniform(0.05, 0.20))
    optics = replace(sim.Optics(), wire_pitch=wire_pitch, mix=mix, bias=cfg.range_bias)
    # Basket yaw directly shifts wire phase
    wire_phase = float((rng.uniform(0.0, 2.0 * math.pi) + math.radians(cfg.yaw_deg)) % (2.0 * math.pi))

    # Optional floor-ball occluder positioned along the view ray in front of the basket
    occluder_xy = None
    if cfg.occluder_ball_rel_m is not None:
        lidar_origin = (
            actual_lidar_pose[0] + MOUNT * math.cos(actual_lidar_pose[2]),
            actual_lidar_pose[1] + MOUNT * math.sin(actual_lidar_pose[2]),
        )
        ray = minus(true_basket_xy, lidar_origin)
        view_ang = math.atan2(ray[1], ray[0])
        occluder_xy = plus(true_basket_xy, turn(cfg.occluder_ball_rel_m, view_ang))

    # Precompute timber wall ranges and optional opponent cylinder ranges from actual LiDAR pose
    wall, _ = timber(actual_lidar_pose)
    orig = np.array(
        [
            actual_lidar_pose[0] + MOUNT * math.cos(actual_lidar_pose[2]),
            actual_lidar_pose[1] + MOUNT * math.sin(actual_lidar_pose[2]),
        ]
    )
    dx = np.cos(actual_lidar_pose[2] - NATIVE)
    dy = np.sin(actual_lidar_pose[2] - NATIVE)

    opp_ranges = np.full(sim.N, np.inf, dtype=float)
    if cfg.opponent is not None:
        opp_ranges = _ray_circle_first_hit(
            orig, dx, dy, (cfg.opponent.x_m, cfg.opponent.y_m), cfg.opponent.radius_m
        )

    scans: list[np.ndarray] = []
    for sweep_idx in range(3):
        b_xy = true_basket_xy
        if sweep_idx == 2 and cfg.basket_moving_mm != 0.0:
            # Inject displacement on sweep 3 to verify stale-fix rejection
            shift_y = -cfg.basket_moving_mm * 0.001 if cfg.dy_mm >= 0 else cfg.basket_moving_mm * 0.001
            b_xy = (true_basket_xy[0], true_basket_xy[1] + shift_y)

        loc_basket = turn(minus(b_xy, actual_lidar_pose[:2]), -actual_lidar_pose[2])
        targets: dict[str, tuple[float, float]] = {"basket": loc_basket}
        if occluder_xy is not None:
            targets["ball"] = turn(minus(occluder_xy, actual_lidar_pose[:2]), -actual_lidar_pose[2])

        # Cargo balls inside the mesh basket also contribute partial reflections at 40 mm height
        raw, _, _ = sim.raycast(targets, mesh_radius, wire_phase, 0.0, 0.0, noise_rng, optics)

        # Combine timber walls and opponent cylinder (closest solid surface wins)
        solid = np.minimum(wall, opp_ranges)
        solid_noisy = np.round(
            solid * (1.0 + cfg.range_bias) + noise_rng.normal(0.0, optics.range_noise_m, len(solid)), 3
        )
        scan = np.where(VISIBLE, np.minimum(raw, solid_noisy), np.nan)
        scans.append(scan)

    # Extract visualization point cloud (subsampled every 3 beams from median scan)
    middle = np.median(scans, axis=0)
    reg = register(middle, nominal_lidar_pose)
    if reg is None:
        pts = _scan_to_field_points(middle, actual_lidar_pose, 1.0 / (1.0 + cfg.range_bias))
        return ScanReport(
            accepted=False,
            abort_reason="registration_failed",
            estimated_xy=None,
            true_xy=true_basket_xy,
            error_mm=None,
            registered_pose=None,
            registered_scale=None,
            opponent_detected=False,
            scan_points_xy=pts,
        )

    reg_pose, reg_scale = reg
    pts = _scan_to_field_points(middle, reg_pose, reg_scale)

    # Strict 3-sweep foreground mesh-rim estimator
    est = foreground_center(scans, g, nominal_lidar_pose, strict=True)
    if est is None:
        return ScanReport(
            accepted=False,
            abort_reason="no_basket_fix",
            estimated_xy=None,
            true_xy=true_basket_xy,
            error_mm=None,
            registered_pose=reg_pose,
            registered_scale=float(reg_scale),
            opponent_detected=False,
            scan_points_xy=pts,
        )

    # Sightline isolation & occlusion guard
    iso = isolated_center(scans, nominal_lidar_pose, est)
    if iso is None:
        err_mm = 1000.0 * math.dist(est, true_basket_xy)
        return ScanReport(
            accepted=False,
            abort_reason="occluded_or_foreign",
            estimated_xy=est,
            true_xy=true_basket_xy,
            error_mm=err_mm,
            registered_pose=reg_pose,
            registered_scale=float(reg_scale),
            opponent_detected=False,
            scan_points_xy=pts,
        )

    # Corridor opponent guard
    opp_blocked, foreign_count = _detect_corridor_opponent(scans, reg_pose, reg_scale, g, iso)
    err_mm = 1000.0 * math.dist(iso, true_basket_xy)
    if opp_blocked:
        return ScanReport(
            accepted=False,
            abort_reason="corridor_blocked_by_opponent",
            estimated_xy=iso,
            true_xy=true_basket_xy,
            error_mm=err_mm,
            registered_pose=reg_pose,
            registered_scale=float(reg_scale),
            opponent_detected=True,
            scan_points_xy=pts,
            corridor_foreign_count=foreign_count,
        )

    return ScanReport(
        accepted=True,
        abort_reason=None,
        estimated_xy=iso,
        true_xy=true_basket_xy,
        error_mm=err_mm,
        registered_pose=reg_pose,
        registered_scale=float(reg_scale),
        opponent_detected=False,
        scan_points_xy=pts,
        corridor_foreign_count=foreign_count,
    )


def _scan_to_field_points(
    scan: np.ndarray,
    pose: tuple[float, float, float],
    scale: float,
    stride: int = 3,
) -> list[list[float]]:
    """Convert valid LiDAR ranges into field XY points for video/HTML rendering."""
    x, y, h = pose
    ranges = scan * scale
    valid = VISIBLE & np.isfinite(ranges) & (ranges > 0.25) & (ranges < 4.5)
    idx = np.flatnonzero(valid)[::stride]
    ang = h - NATIVE[idx]
    px = x + MOUNT * math.cos(h) + ranges[idx] * np.cos(ang)
    py = y + MOUNT * math.sin(h) + ranges[idx] * np.sin(ang)
    return [[round(float(u), 4), round(float(v), 4)] for u, v in zip(px, py)]
