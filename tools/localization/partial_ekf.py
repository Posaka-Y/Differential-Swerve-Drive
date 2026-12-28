"""Partial-observation Extended Kalman Filter (SE(2)) for LiDAR + ODOM + Gyro localization.

Designed for corridors and trenches where parallel walls only constrain the
wall-normal translation and heading (leaving the along-wall tangent direction
unobserved):

- Prediction fuses body-frame ODOM increments with base-frame gyro yaw rate,
  propagating a 3x3 SE(2) covariance with distance-, rotation-, and cross-axis
  slip process noise.
- Observation updates distinguish:
    * Full 3-DOF fixes (x, y, yaw)
    * Partial 2-DOF wall fixes (wall-normal projection + yaw)
    * Partial 1-DOF axis fixes (wall-normal projection only)
- Partial updates project the Kalman gain onto the observable subspace and use
  the Joseph-form covariance update, guaranteeing exact zero drift injection
  and exact variance preservation along the unobserved tangent direction.
- A chi-squared Mahalanobis distance gate rejects outlier scans, occlusions,
  mixed-pixel returns, and sudden false-wall matches without pose jumps.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
import math

import numpy as np

from tools.constants.robot_constants import ODOMETRY
from .core import Estimate, Localizer, Match, Odom, Pose, Scan, predict_odom_pose, rotate

IMU_Z_TO_BASE_SIGN = float(ODOMETRY["imu_link"]["rotation_to_base"][2][2])


def wrap_angle(angle: float) -> float:
    """Wrap angle in radians to (-pi, pi]."""
    return math.remainder(angle, math.tau)


def imu_gyro_z_to_base(gyro_z_imu_rad_s: float) -> float:
    """Convert raw imu_link angular velocity Z to base_link CCW yaw rate."""
    return IMU_Z_TO_BASE_SIGN * float(gyro_z_imu_rad_s)


@dataclass(frozen=True)
class GyroSample:
    """Base-link CCW yaw rate measurement on the common capture clock."""

    stamp: float
    yaw_rate_rad_s: float


@dataclass(frozen=True)
class EKFConfig:
    """Tunable noise, fusion, and gating parameters for PartialObservationEKF."""

    # Initial state standard deviations (m, m, rad).
    init_pos_std_m: float = 0.030
    init_yaw_std_rad: float = math.radians(1.5)

    # Process noise (body-frame standard deviation factors).
    # alpha_xy models lateral-motion-induced longitudinal slip observed on 2026-12-18.
    alpha_xx: float = 0.025
    alpha_xy: float = 0.025
    alpha_yx: float = 0.015
    alpha_yy: float = 0.025
    alpha_pos_per_rad: float = 0.015
    pos_noise_floor_m_per_sqrt_s: float = 0.008
    alpha_yaw_per_rad: float = 0.035
    alpha_yaw_per_m: float = math.radians(0.80)
    yaw_noise_floor_rad_per_sqrt_s: float = math.radians(0.25)

    # Gyro + ODOM prediction fusion.
    gyro_weight: float = 0.70
    gyro_scale: float = 1.0
    gyro_bias_rad_s: float = 0.0
    max_gyro_gap_s: float = 0.050

    # Measurement noise floors and RMS scaling.
    meas_pos_std_min_m: float = 0.014
    meas_partial_normal_std_min_m: float = 0.016
    meas_rms_scale: float = 1.25
    meas_yaw_std_rad: float = math.radians(0.80)
    meas_partial_yaw_std_rad: float = math.radians(1.00)

    # Mahalanobis distance squared chi-squared gates by DOF (default ~99.5%).
    chi2_gate_1dof: float = 7.88
    chi2_gate_2dof: float = 10.60
    chi2_gate_3dof: float = 12.84

    # Anti-lockout recovery: if >= lockout_streak consecutive high-quality scans
    # are gate-rejected with mutually consistent innovations (spread <= consistency),
    # inflate covariance so genuine accumulated drift can smoothly re-lock while
    # transient/noisy outlier bursts remain rejected.
    lockout_streak: int = 6
    lockout_consistency_m: float = 0.035
    lockout_inflate_factor: float = 2.5

    # Per-step correction slew limit (smooth re-lock without control-disrupting jumps).
    max_step_pos_m: float = 0.040
    max_step_yaw_rad: float = math.radians(2.5)

    # Additional scan-quality guards before Kalman update.
    max_match_rms_m: float = 0.035
    min_match_inliers: int = 24

    # Covariance numerical bounds.
    min_pos_var_m2: float = (0.003) ** 2
    min_yaw_var_rad2: float = math.radians(0.10) ** 2
    max_pos_var_m2: float = 0.50 ** 2
    max_yaw_var_rad2: float = math.radians(20.0) ** 2

    def chi2_threshold(self, dof: int) -> float:
        if dof == 1:
            return self.chi2_gate_1dof
        if dof == 2:
            return self.chi2_gate_2dof
        if dof == 3:
            return self.chi2_gate_3dof
        raise ValueError(f"Unsupported measurement DOF: {dof}")


@dataclass(frozen=True)
class EKFUpdateResult:
    """Diagnostics for a single LiDAR observation update attempt."""

    accepted: bool
    reason: str
    mode: str  # "full", "partial_wall", "partial_axis", "none"
    dof: int = 0
    mahalanobis_sq: float | None = None
    chi2_threshold: float | None = None
    innovation: tuple[float, ...] = ()
    applied_delta: Pose | None = None
    wall_normal_xy: tuple[float, float] | None = None
    inliers: int = 0
    rms_m: float | None = None


def _extract_observation_spec(match: Match):
    """Build (mode, H, r, R_diag_std, Pi_obs, normal_xy) from a Match or TimberMatch.

    Returns None when the match carries no usable correction.
    """
    if match.correction is None:
        return None
    dx = float(match.correction.x)
    dy = float(match.correction.y)
    dyaw = wrap_angle(float(match.correction.yaw))

    constrained = getattr(match, "constrained", None)
    if match.reason == "accepted":
        return (
            "full",
            np.eye(3, dtype=float),
            np.array([dx, dy, dyaw], dtype=float),
            None,
            np.eye(3, dtype=float),
            None,
        )

    if match.reason != "accepted_partial":
        return None

    # Determine observable normal direction.
    normal = match.wall_normal_xy
    yaw_obs = True
    if normal is None and constrained is not None:
        cx, cy, cyaw = constrained
        yaw_obs = bool(cyaw)
        if cx and not cy:
            normal = (1.0, 0.0)
        elif cy and not cx:
            normal = (0.0, 1.0)
        elif cx and cy:
            return (
                "full",
                np.eye(3, dtype=float),
                np.array([dx, dy, dyaw], dtype=float),
                None,
                np.eye(3, dtype=float),
                None,
            )
    elif constrained is not None:
        yaw_obs = bool(constrained[2])

    if normal is None:
        return None
    nx, ny = float(normal[0]), float(normal[1])
    norm = math.hypot(nx, ny)
    if not math.isfinite(norm) or norm < 1e-9:
        return None
    nx, ny = nx / norm, ny / norm
    r_n = nx * dx + ny * dy

    if yaw_obs:
        H = np.array([[nx, ny, 0.0], [0.0, 0.0, 1.0]], dtype=float)
        r = np.array([r_n, dyaw], dtype=float)
        Pi = np.array(
            [
                [nx * nx, nx * ny, 0.0],
                [nx * ny, ny * ny, 0.0],
                [0.0, 0.0, 1.0],
            ],
            dtype=float,
        )
        return ("partial_wall", H, r, None, Pi, (nx, ny))

    H = np.array([[nx, ny, 0.0]], dtype=float)
    r = np.array([r_n], dtype=float)
    Pi = np.array(
        [
            [nx * nx, nx * ny, 0.0],
            [nx * ny, ny * ny, 0.0],
            [0.0, 0.0, 0.0],
        ],
        dtype=float,
    )
    return ("partial_axis", H, r, None, Pi, (nx, ny))


class PartialObservationEKF:
    """SE(2) Extended Kalman Filter with partial-wall projection and Mahalanobis gating.

    Drop-in compatible with Localizer's initialize / add_odom / match_scan / estimate
    interface, plus add_gyro for gyro+ODOM prediction fusion.
    """

    HISTORY_S = Localizer.HISTORY_S
    MAX_ODOM_GAP_S = Localizer.MAX_ODOM_GAP_S
    MAX_ODOM_AGE_S = Localizer.MAX_ODOM_AGE_S
    CLOCK_EPS_S = Localizer.CLOCK_EPS_S
    MAX_SCAN_AGE_S = Localizer.MAX_SCAN_AGE_S

    def __init__(self, matcher, base_T_laser: Pose, config: EKFConfig | None = None):
        if not all(map(math.isfinite, (base_T_laser.x, base_T_laser.y, base_T_laser.yaw))):
            raise ValueError("Expected a finite base_T_laser")
        self.matcher = matcher
        self.mount = base_T_laser
        self.config = config or EKFConfig()
        self.history: deque[Odom] = deque()
        self.gyro_history: deque[GyroSample] = deque()
        self.generation: tuple[int, int, int] | None = None
        self.generation_changed = False
        self.recovering_from_gap = False
        self.last_odom: float | None = None
        self.last_scan: float | None = None
        self.last_match: float | None = None
        self.partial = False
        self.map_T_odom: Pose | None = None
        self._state = np.zeros(3, dtype=float)
        self._cov = np.diag(
            [
                self.config.init_pos_std_m**2,
                self.config.init_pos_std_m**2,
                self.config.init_yaw_std_rad**2,
            ]
        )
        self.last_update: EKFUpdateResult | None = None
        self._rejected_streak: list[tuple[str, np.ndarray]] = []
        self.stats = {
            "odom_predictions": 0,
            "gyro_fused_predictions": 0,
            "scans_matched": 0,
            "updates_full": 0,
            "updates_partial": 0,
            "rejected_mahalanobis": 0,
            "rejected_quality": 0,
            "rejected_matcher": 0,
            "lockout_recoveries": 0,
        }

    @property
    def pose(self) -> Pose:
        return Pose(float(self._state[0]), float(self._state[1]), float(self._state[2]))

    @property
    def covariance(self) -> np.ndarray:
        return self._cov.copy()

    def initialize(self, sample: Odom, map_T_base: Pose, cov: np.ndarray | None = None):
        """Bind an explicit starting map pose to a valid sample of the chosen F405 generation."""
        Localizer.validate_odom(sample)
        if sample.pose is None or not all(
            map(math.isfinite, (map_T_base.x, map_T_base.y, map_T_base.yaw))
        ):
            raise ValueError("Initialization requires valid odom and map poses")
        self.generation = sample.generation
        self.generation_changed = False
        self.history.clear()
        self.history.append(sample)
        self.gyro_history.clear()
        self.recovering_from_gap = False
        self.last_odom = sample.stamp
        self.last_scan = self.last_match = None
        self.partial = False
        self.last_update = None
        self._rejected_streak.clear()
        self._state = np.array(
            [map_T_base.x, map_T_base.y, wrap_angle(map_T_base.yaw)], dtype=float
        )
        if cov is not None:
            cov_arr = np.asarray(cov, dtype=float)
            if cov_arr.shape != (3, 3) or not np.isfinite(cov_arr).all():
                raise ValueError("Expected finite 3x3 covariance matrix")
            self._cov = 0.5 * (cov_arr + cov_arr.T)
        else:
            c = self.config
            self._cov = np.diag(
                [c.init_pos_std_m**2, c.init_pos_std_m**2, c.init_yaw_std_rad**2]
            )
        self.map_T_odom = self.pose.compose(sample.pose.inverse())

    def add_gyro(self, sample: GyroSample) -> bool:
        """Buffer a base-link CCW yaw rate sample for prediction fusion."""
        if not (math.isfinite(sample.stamp) and math.isfinite(sample.yaw_rate_rad_s)):
            raise ValueError("Expected finite gyro timestamp and yaw rate")
        if self.gyro_history and sample.stamp <= self.gyro_history[-1].stamp:
            return False
        self.gyro_history.append(sample)
        cutoff = sample.stamp - self.HISTORY_S
        while self.gyro_history and self.gyro_history[0].stamp < cutoff:
            self.gyro_history.popleft()
        return True

    def _integrate_gyro(self, t0: float, t1: float) -> float | None:
        """Trapezoidally integrate buffered gyro yaw rate across [t0, t1], if continuous."""
        if len(self.gyro_history) < 2 or self.config.gyro_weight <= 0.0:
            return None
        if self.gyro_history[0].stamp > t0 + self.config.max_gyro_gap_s:
            return None
        if self.gyro_history[-1].stamp < t1 - self.config.max_gyro_gap_s:
            return None
        stamps = np.array([g.stamp for g in self.gyro_history], dtype=float)
        rates = np.array([g.yaw_rate_rad_s for g in self.gyro_history], dtype=float)
        # Check for gaps covering [t0, t1].
        lo = max(0, int(np.searchsorted(stamps, t0, side="right")) - 1)
        hi = min(len(stamps) - 1, int(np.searchsorted(stamps, t1, side="left")))
        if hi <= lo:
            return None
        if np.any(np.diff(stamps[lo : hi + 1]) > self.config.max_gyro_gap_s + self.CLOCK_EPS_S):
            return None
        ts = np.concatenate(([t0], stamps[(stamps > t0) & (stamps < t1)], [t1]))
        ws = np.interp(ts, stamps, rates) - self.config.gyro_bias_rad_s
        dtheta = float(np.sum(0.5 * (ws[1:] + ws[:-1]) * np.diff(ts)))
        return dtheta * self.config.gyro_scale

    def _clamp_covariance(self):
        """Enforce symmetry and prevent covariance collapse or runaway."""
        self._cov = 0.5 * (self._cov + self._cov.T)
        c = self.config
        min_vars = (c.min_pos_var_m2, c.min_pos_var_m2, c.min_yaw_var_rad2)
        max_vars = (c.max_pos_var_m2, c.max_pos_var_m2, c.max_yaw_var_rad2)
        for i in range(3):
            if self._cov[i, i] < min_vars[i]:
                self._cov[i, i] = min_vars[i]
            elif self._cov[i, i] > max_vars[i]:
                scale = math.sqrt(max_vars[i] / self._cov[i, i])
                self._cov[i, :] *= scale
                self._cov[:, i] *= scale
                self._cov[i, i] = max_vars[i]
        self._cov = 0.5 * (self._cov + self._cov.T)

    def _predict_step(self, prev: Odom, curr: Odom):
        """Propagate SE(2) state and covariance from prev to curr using ODOM + Gyro."""
        dt = curr.stamp - prev.stamp
        if dt <= 0.0:
            return
        # Body-frame incremental translation from ODOM.
        dx_odom = curr.pose.x - prev.pose.x
        dy_odom = curr.pose.y - prev.pose.y
        c0, s0 = math.cos(prev.pose.yaw), math.sin(prev.pose.yaw)
        dx_b = c0 * dx_odom + s0 * dy_odom
        dy_b = -s0 * dx_odom + c0 * dy_odom
        dyaw_odom = wrap_angle(curr.pose.yaw - prev.pose.yaw)

        dyaw_gyro = self._integrate_gyro(prev.stamp, curr.stamp)
        if dyaw_gyro is not None:
            w = float(np.clip(self.config.gyro_weight, 0.0, 1.0))
            dyaw = (1.0 - w) * dyaw_odom + w * dyaw_gyro
            self.stats["gyro_fused_predictions"] += 1
        else:
            dyaw = dyaw_odom

        yaw_mid = self._state[2] + 0.5 * dyaw
        cm, sm = math.cos(yaw_mid), math.sin(yaw_mid)
        dx_w = cm * dx_b - sm * dy_b
        dy_w = sm * dx_b + cm * dy_b

        self._state[0] += dx_w
        self._state[1] += dy_w
        self._state[2] = wrap_angle(self._state[2] + dyaw)

        # Jacobian of state transition w.r.t. previous state.
        F = np.array(
            [
                [1.0, 0.0, -dy_w],
                [0.0, 1.0, dx_w],
                [0.0, 0.0, 1.0],
            ],
            dtype=float,
        )

        # Process noise in body frame -> map frame.
        cfg = self.config
        adx, ady = abs(dx_b), abs(dy_b)
        ds = math.hypot(dx_b, dy_b)
        adyaw = abs(dyaw)
        var_xb = (
            (cfg.alpha_xx * adx) ** 2
            + (cfg.alpha_xy * ady) ** 2
            + (cfg.alpha_pos_per_rad * adyaw) ** 2
            + (cfg.pos_noise_floor_m_per_sqrt_s**2) * dt
        )
        var_yb = (
            (cfg.alpha_yx * adx) ** 2
            + (cfg.alpha_yy * ady) ** 2
            + (cfg.alpha_pos_per_rad * adyaw) ** 2
            + (cfg.pos_noise_floor_m_per_sqrt_s**2) * dt
        )
        var_yaw = (
            (cfg.alpha_yaw_per_rad * adyaw) ** 2
            + (cfg.alpha_yaw_per_m * ds) ** 2
            + (cfg.yaw_noise_floor_rad_per_sqrt_s**2) * dt
        )
        R_rot = np.array([[cm, -sm], [sm, cm]], dtype=float)
        Q_xy = R_rot @ np.diag([var_xb, var_yb]) @ R_rot.T
        Q = np.zeros((3, 3), dtype=float)
        Q[:2, :2] = Q_xy
        Q[2, 2] = var_yaw

        self._cov = F @ self._cov @ F.T + Q
        self._clamp_covariance()
        self.map_T_odom = self.pose.compose(curr.pose.inverse())
        self.stats["odom_predictions"] += 1

    def add_odom(self, sample: Odom) -> bool:
        """Ingest an odometry sample and advance the EKF prediction."""
        Localizer.validate_odom(sample)
        if self.generation is None or self.generation_changed:
            return False
        if sample.generation != self.generation:
            self.generation_changed = True
            self.history.clear()
            return False
        if sample.stamp <= self.last_odom:
            return False

        gap = Localizer.odom_gap(self.last_odom, sample.stamp)
        prev = self.history[-1] if self.history else None
        if gap or sample.pose is None:
            self.history.clear()
            self.last_match = None
            self.recovering_from_gap = gap
            if gap and sample.pose is not None:
                # Re-sync state from existing map_T_odom across gap and inflate covariance.
                dt_gap = sample.stamp - self.last_odom
                synced = self.map_T_odom.compose(sample.pose)
                self._state = np.array([synced.x, synced.y, wrap_angle(synced.yaw)], dtype=float)
                self._cov += np.diag([0.05**2 * dt_gap, 0.05**2 * dt_gap, math.radians(2.0) ** 2 * dt_gap])
                self._clamp_covariance()
        self.last_odom = sample.stamp
        if sample.pose is None:
            return False

        if not gap and prev is not None and prev.pose is not None:
            self._predict_step(prev, sample)

        self.history.append(sample)
        if len(self.history) > 2:
            self.recovering_from_gap = False
        while self.history[0].stamp < sample.stamp - self.HISTORY_S:
            self.history.popleft()
        return True

    def update_from_match(
        self,
        match: Match,
        scan_stamp: float,
        prediction_at_scan: Pose,
        odom_at_scan: Pose,
    ) -> EKFUpdateResult:
        """Apply a partial or full EKF measurement update with Mahalanobis gating."""
        spec = _extract_observation_spec(match)
        if spec is None:
            self.stats["rejected_matcher"] += 1
            res = EKFUpdateResult(
                accepted=False,
                reason=match.reason,
                mode="none",
                inliers=match.inliers,
                rms_m=match.rms_m,
            )
            self.last_update = res
            return res

        mode, H, r, _, Pi_obs, normal_xy = spec
        dof = len(r)
        cfg = self.config

        # Quality guards before computing Kalman gain.
        if match.inliers < cfg.min_match_inliers or (
            match.rms_m is not None and match.rms_m > cfg.max_match_rms_m
        ):
            self.stats["rejected_quality"] += 1
            res = EKFUpdateResult(
                accepted=False,
                reason="quality_rejected",
                mode=mode,
                dof=dof,
                innovation=tuple(float(v) for v in r),
                wall_normal_xy=normal_xy,
                inliers=match.inliers,
                rms_m=match.rms_m,
            )
            self.last_update = res
            return res

        rms_eff = float(match.rms_m) if match.rms_m is not None else 0.0
        if mode == "full":
            pos_std = max(cfg.meas_pos_std_min_m, cfg.meas_rms_scale * rms_eff)
            R = np.diag([pos_std**2, pos_std**2, cfg.meas_yaw_std_rad**2])
        elif mode == "partial_wall":
            n_std = max(cfg.meas_partial_normal_std_min_m, cfg.meas_rms_scale * rms_eff)
            R = np.diag([n_std**2, cfg.meas_partial_yaw_std_rad**2])
        else:  # partial_axis
            n_std = max(cfg.meas_partial_normal_std_min_m, cfg.meas_rms_scale * rms_eff)
            R = np.array([[n_std**2]], dtype=float)

        # Innovation covariance and Mahalanobis distance gate.
        S = H @ self._cov @ H.T + R
        try:
            S_inv = np.linalg.inv(S)
        except np.linalg.LinAlgError:
            self.stats["rejected_quality"] += 1
            res = EKFUpdateResult(False, "singular_innovation_cov", mode, dof)
            self.last_update = res
            return res

        mahal_sq = float(r.T @ S_inv @ r)
        gate = cfg.chi2_threshold(dof)
        if not math.isfinite(mahal_sq) or mahal_sq > gate:
            self.stats["rejected_mahalanobis"] += 1
            # Track consecutive high-quality rejections for anti-lockout recovery.
            pos_innov = np.array([match.correction.x, match.correction.y], dtype=float)
            self._rejected_streak.append((mode, pos_innov))
            if len(self._rejected_streak) >= cfg.lockout_streak:
                tail = [v for _, v in self._rejected_streak[-3:]]
                spread = max(
                    float(np.linalg.norm(a - b))
                    for i, a in enumerate(tail)
                    for b in tail[i + 1 :]
                )
                if spread <= cfg.lockout_consistency_m:
                    self._cov *= cfg.lockout_inflate_factor
                    self._clamp_covariance()
                    self._rejected_streak.clear()
                    self.stats["lockout_recoveries"] += 1
            res = EKFUpdateResult(
                accepted=False,
                reason="mahalanobis_rejected",
                mode=mode,
                dof=dof,
                mahalanobis_sq=mahal_sq,
                chi2_threshold=gate,
                innovation=tuple(float(v) for v in r),
                wall_normal_xy=normal_xy,
                inliers=match.inliers,
                rms_m=match.rms_m,
            )
            self.last_update = res
            return res

        self._rejected_streak.clear()

        # Projected Kalman gain: exact zero update along unobserved tangent / unconstrained axes.
        K_raw = self._cov @ H.T @ S_inv
        K = Pi_obs @ K_raw
        delta = K @ r

        # Smooth per-step slew cap: scale K proportionally so Joseph update stays consistent.
        pos_step = math.hypot(float(delta[0]), float(delta[1]))
        yaw_step = abs(float(delta[2]))
        scale = 1.0
        if pos_step > cfg.max_step_pos_m > 0.0:
            scale = min(scale, cfg.max_step_pos_m / pos_step)
        if yaw_step > cfg.max_step_yaw_rad > 0.0:
            scale = min(scale, cfg.max_step_yaw_rad / yaw_step)
        if scale < 1.0:
            K = K * scale
            delta = delta * scale

        # Joseph-form covariance update preserves PSD and unobserved-axis variance.
        I_KH = np.eye(3, dtype=float) - K @ H
        self._cov = I_KH @ self._cov @ I_KH.T + K @ R @ K.T
        self._clamp_covariance()

        # Apply additive map-frame correction at scan time, then re-anchor map_T_odom
        # and re-project current state from the latest odom sample.
        corrected_at_scan = Pose(
            prediction_at_scan.x + float(delta[0]),
            prediction_at_scan.y + float(delta[1]),
            wrap_angle(prediction_at_scan.yaw + float(delta[2])),
        )
        self.map_T_odom = corrected_at_scan.compose(odom_at_scan.inverse())
        latest = self.history[-1].pose
        updated_now = self.map_T_odom.compose(latest)
        self._state = np.array(
            [updated_now.x, updated_now.y, wrap_angle(updated_now.yaw)], dtype=float
        )
        self.last_match = scan_stamp
        self.partial = mode != "full"
        if mode == "full":
            self.stats["updates_full"] += 1
        else:
            self.stats["updates_partial"] += 1

        res = EKFUpdateResult(
            accepted=True,
            reason="accepted" if mode == "full" else "accepted_partial",
            mode=mode,
            dof=dof,
            mahalanobis_sq=mahal_sq,
            chi2_threshold=gate,
            innovation=tuple(float(v) for v in r),
            applied_delta=Pose(float(delta[0]), float(delta[1]), float(delta[2])),
            wall_normal_xy=normal_xy,
            inliers=match.inliers,
            rms_m=match.rms_m,
        )
        self.last_update = res
        return res

    def match_scan(self, scan: Scan, now: float) -> Match:
        """Deskew scan, run matcher, and apply gated partial/full EKF update."""
        if self.generation is None or self.generation_changed:
            return Match("needs_initialization")
        if not math.isfinite(now) or scan.end > now:
            return Match("future_scan")
        if now - scan.stamp > self.MAX_SCAN_AGE_S:
            return Match("stale_scan")
        if self.last_scan is not None and scan.stamp <= self.last_scan:
            return Match("old_scan")
        if not self.history or scan.stamp < self.history[0].stamp:
            return Match("no_odom_at_scan")
        if now < self.last_odom:
            return Match("future_odom")
        if now - self.last_odom > self.MAX_ODOM_AGE_S + self.CLOCK_EPS_S:
            return Match("odom_stale")
        if scan.end > self.last_odom:
            return Match("awaiting_odom")

        stamps = [sample.stamp for sample in self.history]
        poses = np.array([(p.pose.x, p.pose.y, p.pose.yaw) for p in self.history], dtype=float)
        poses[:, 2] = np.unwrap(poses[:, 2])
        values = scan.ranges
        indices = np.flatnonzero(
            np.isfinite(values) & (values >= scan.range_min) & (values <= scan.range_max)
        )
        stride = max(1, math.ceil(len(indices) / 300))
        indices = indices[::stride]
        times = scan.stamp + indices * scan.time_increment
        first = Pose(*(np.interp(scan.stamp, stamps, column) for column in poses.T))
        x, y, yaw = (np.interp(times, stamps, column) for column in poses.T)
        bearings = scan.angle_min + scan.angle_increment * indices
        endpoints = values[indices, None] * np.column_stack((np.cos(bearings), np.sin(bearings)))
        base_points = rotate(endpoints, self.mount.yaw) + (self.mount.x, self.mount.y)
        odom_points = rotate(base_points, yaw) + np.column_stack((x, y))
        points = rotate(odom_points - (first.x, first.y), -first.yaw)

        prediction = self.map_T_odom.compose(first)
        match = self.matcher.match(points, prediction, self.mount)
        self.last_scan = scan.stamp
        self.stats["scans_matched"] += 1

        update = self.update_from_match(match, scan.stamp, prediction, first)
        if not update.accepted and match.correction is not None:
            return Match(
                update.reason,
                inliers=match.inliers,
                rms_m=match.rms_m,
                geometry_ratio=match.geometry_ratio,
                correction=None,
                wall_normal_xy=match.wall_normal_xy,
            )
        return match

    def estimate(self, now: float, *, predict_to_now: bool = False) -> Estimate:
        """Read the latest map pose estimate, optionally extrapolating to now."""
        if self.generation is None or self.generation_changed:
            return Estimate("needs_initialization")
        if not self.history or not 0 <= now - self.last_odom <= self.MAX_ODOM_AGE_S + self.CLOCK_EPS_S:
            return Estimate("odom_unavailable")
        sample = self.history[-1]
        status = "odom_only"
        if self.last_match is not None and now - self.last_match <= self.MAX_SCAN_AGE_S:
            status = "partially_localized" if self.partial else "localized"
        pose, stamp = sample.pose, sample.stamp
        if predict_to_now and now > stamp and len(self.history) >= 2:
            recent = [self.history[i] for i in range(-min(5, len(self.history)), 0)]
            stamps = np.array([s.stamp for s in recent])
            poses = np.array([(s.pose.x, s.pose.y, s.pose.yaw) for s in recent], dtype=float)
            pose = Pose(
                *predict_odom_pose(
                    stamps,
                    poses,
                    now,
                    body_twist=sample.body_twist,
                    recovering=self.recovering_from_gap,
                )
            )
            stamp = now
        elif predict_to_now and now > stamp and sample.body_twist is not None:
            poses = np.array([[pose.x, pose.y, pose.yaw]])
            pose = Pose(*predict_odom_pose([stamp], poses, now, body_twist=sample.body_twist))
            stamp = now
        return Estimate(
            status,
            stamp,
            pose,
            self.map_T_odom,
            self.map_T_odom.compose(pose),
            self.last_match,
        )
