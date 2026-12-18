"""Planar map localization shared by simulator replay and mini PC adapters."""

from collections import deque
from dataclasses import dataclass, replace
import math

import numpy as np

from .ekf import EkfConfig


def rotate(points, yaw):
    c, s = np.cos(yaw), np.sin(yaw)
    x, y = np.moveaxis(np.asarray(points), -1, 0)
    return np.stack((c * x - s * y, s * x + c * y), axis=-1)


@dataclass(frozen=True)
class Pose:
    x: float
    y: float
    yaw: float

    def compose(self, other):
        x, y = rotate((other.x, other.y), self.yaw)
        return Pose(self.x + x, self.y + y, self.yaw + other.yaw)

    def inverse(self):
        x, y = rotate((-self.x, -self.y), -self.yaw)
        return Pose(x, y, -self.yaw)


def predict_odom_pose(stamps, poses, now, *, body_twist=None, recovering=False):
    """Extrapolate ordered, same-generation odometry to a query on its capture clock."""
    pose = poses[-1].copy()
    age = now - stamps[-1]
    if len(stamps) < 2 or (recovering and len(stamps) == 2 and body_twist is not None):
        if body_twist is not None:
            vx, vy, omega = body_twist
            half_turn = omega * age / 2
            scale = age * (math.sin(half_turn) / half_turn if half_turn else 1.)
            pose[:2] += rotate((vx, vy), pose[2] + half_turn) * scale
            if len(stamps) == 1:
                pose[2] += 2 * half_turn
            else:
                # Preserve pose-derived heading while using fresh body speed for XY.
                dyaw = math.remainder(poses[-1,2] - poses[-2,2], math.tau)
                pose[2] += dyaw * age / (stamps[-1] - stamps[-2])
        return pose
    if age == 0:
        return pose
    dt = stamps[-1] - stamps[-2]
    pose[:2] += (poses[-1,:2] - poses[-2,:2]) * (age/dt)
    pose[2] += math.remainder(poses[-1,2] - poses[-2,2], math.tau) * (age/dt)
    # Use two consecutive 20–30 ms baselines, including streams where the
    # monitor alternates single and double 100 Hz capture intervals.
    def previous_baseline_end(end):
        for start in (end - 1, end - 2):
            if start < 0:
                break
            span = stamps[end] - stamps[start]
            if .020 * .98 - 1e-6 <= span <= .030 * 1.02 + 1e-6:
                return start
        return None

    last = len(stamps) - 1
    middle = previous_baseline_end(last)
    first = previous_baseline_end(middle) if middle is not None else None
    if first is None:
        return pose
    t0, t1 = stamps[middle]-stamps[first], stamps[-1]-stamps[middle]
    v0 = (poses[middle,:2]-poses[first,:2])/t0
    v1 = (poses[-1,:2]-poses[middle,:2])/t1
    accel = 2*(v1-v0)/(t0+t1)
    pose[:2] = poses[-1,:2]+v1*age+.5*accel*age*(age+t1)
    return pose


@dataclass(frozen=True)
class Odom:
    stamp: float
    generation: tuple[int, int, int]  # F405 boot, frame epoch, config revision
    pose: Pose | None  # None reports an invalid F405 pose at stamp.
    body_twist: tuple[float, float, float] | None = None  # vx, vy, omega in SI units.


@dataclass(frozen=True)
class Scan:
    stamp: float  # First beam acquisition in the common clock.
    angle_min: float
    angle_increment: float
    time_increment: float
    range_min: float
    range_max: float
    ranges: np.ndarray

    def __post_init__(self):
        values = (self.stamp, self.angle_min, self.angle_increment, self.time_increment,
                  self.range_min, self.range_max)
        if (not all(map(math.isfinite, values)) or self.angle_increment == 0
                or self.time_increment < 0 or not 0 <= self.range_min < self.range_max
                or self.ranges.ndim != 1 or not 1 <= len(self.ranges) <= 8192
                or not math.isfinite(self.end)):
            raise ValueError("Invalid scan geometry or timestamp")

    @property
    def end(self):
        return self.stamp + (len(self.ranges) - 1) * self.time_increment


@dataclass(frozen=True)
class Match:
    reason: str
    inliers: int = 0
    rms_m: float | None = None
    geometry_ratio: float | None = None
    correction: Pose | None = None
    wall_normal_xy: tuple[float, float] | None = None  # Observable direction in map.


@dataclass(frozen=True)
class Estimate:
    status: str
    stamp: float | None = None
    odom_T_base: Pose | None = None
    map_T_odom: Pose | None = None
    map_T_base: Pose | None = None
    last_match_stamp: float | None = None
    covariance: np.ndarray | None = None


class GridMatcher:
    """Find a bounded local SE(2) correction against occupied/free grid boundaries."""

    def __init__(self, occupied, free, origin, resolution):
        from scipy.ndimage import distance_transform_edt

        occupied, free = (np.asarray(grid, dtype=bool) for grid in (occupied, free))
        if (occupied.shape != free.shape or occupied.ndim != 2 or min(occupied.shape) < 2
                or not occupied.any() or not free.any() or (occupied & free).any()
                or len(origin) != 2 or not all(map(math.isfinite, (*origin, resolution)))
                or resolution <= 0):
            raise ValueError("Expected a metric grid with occupied and known free cells")
        self.origin = np.asarray(origin)
        self.resolution = resolution
        self.free = free.copy()
        # Provisional: allow ~3 sigma of 12 mm range noise behind a mapped face.
        to_occupied = distance_transform_edt(~occupied) * resolution
        self.supported = occupied | free | (to_occupied <= .04)
        # Approximate the cell face zero-crossing between occupied and free centers.
        self.field = np.where(
            occupied, .5 - distance_transform_edt(occupied),
            0.,
        ) * resolution
        # Unknown timber interiors lie behind the occupied shell. Keep the
        # gradient continuous across a one-cell shell, including its thickness.
        self.field[free] = to_occupied[free] - .5 * resolution
        interior = ~(occupied | free)
        self.field[interior] = -to_occupied[interior] - .5 * resolution

    def is_free(self, xy):
        cell = np.floor((xy - self.origin) / self.resolution)
        col, row = cell
        height, width = self.free.shape
        return 0 <= col < width and 0 <= row < height and self.free[int(row), int(col)]

    def distances(self, points):
        # Bilinear lookup at cell centers. Unsupported/outside samples carry an outlier penalty.
        uv = (points - self.origin) / self.resolution - .5
        height, width = self.field.shape
        inside = ((uv[:, 0] >= 0) & (uv[:, 0] < width - 1)
                  & (uv[:, 1] >= 0) & (uv[:, 1] < height - 1))
        neighbors = np.flatnonzero(inside)
        col, row = np.floor(uv[neighbors]).astype(int).T
        cell = np.floor(uv[neighbors] + .5).astype(int)
        known = self.supported[cell[:, 1], cell[:, 0]]
        neighbors, col, row = neighbors[known], col[known], row[known]
        x, y = (uv[neighbors] - np.column_stack((col, row))).T
        a, b = self.field[row, col], self.field[row, col + 1]
        c, d = self.field[row + 1, col], self.field[row + 1, col + 1]
        result = np.full(len(points), .30)
        jac_xy = np.zeros((len(points), 2))
        result[neighbors] = (1 - y) * ((1 - x) * a + x * b) + y * ((1 - x) * c + x * d)
        jac_xy[neighbors, 0] = ((1 - y) * (b - a) + y * (d - c)) / self.resolution
        jac_xy[neighbors, 1] = ((1 - x) * (c - a) + x * (d - b)) / self.resolution
        return result, jac_xy

    def match(self, points, prediction, mount):
        if len(points) < 24:
            return Match("too_few_returns")

        bounds = np.array([.22, .22, math.radians(10)])
        # A return deep in known free space cannot reach any surface even
        # under the largest allowed translation and rotation. Exclude these
        # occluders before fitting and freeze the overlap denominator.
        predicted = rotate(points, prediction.yaw) + (prediction.x, prediction.y)
        cells = np.floor((predicted - self.origin) / self.resolution).astype(int)
        height, width = self.free.shape
        col, row = cells.T
        inside = np.flatnonzero((col >= 0) & (col < width) & (row >= 0) & (row < height))
        free = inside[self.free[row[inside], col[inside]]]
        reach = bounds[0] + 2 * np.sin(bounds[2] / 2) * np.linalg.norm(points[free], axis=1)
        keep = np.ones(len(points), dtype=bool)
        keep[free] = self.field[row[free], col[free]] <= reach + self.resolution
        points = points[keep]
        if len(points) < 24:
            return Match("low_overlap")

        # When tracking already has consensus, fit only that support so
        # clustered foreground returns cannot pull the solution. Keep the
        # original overlap requirement, including for the reduced wall fit.
        required = max(24, .60 * len(points))
        tolerance = max(.045, 1.25 * self.resolution)
        consensus = np.abs(self.distances(predicted[keep])[0]) < tolerance

        def fit(subset):
            return self._fit(subset, prediction, mount, bounds, required, tolerance)

        if required <= consensus.sum() < len(points):
            # A minority end wall can be the only longitudinal constraint.
            # Override foreground rejection only if every return is explained.
            complete = fit(points)
            if complete.correction is not None and complete.inliers == len(points):
                return complete
            return fit(points[consensus])
        return fit(points)

    def _fit(self, points, prediction, mount, bounds, required, tolerance):
        from scipy.optimize import least_squares

        def evaluate(delta):
            offsets = rotate(points, prediction.yaw + delta[2])
            distances, jac_xy = self.distances(offsets + (prediction.x, prediction.y) + delta[:2])
            jac_yaw = -offsets[:, 1] * jac_xy[:, 0] + offsets[:, 0] * jac_xy[:, 1]
            return distances, np.column_stack((jac_xy, jac_yaw))

        def refine(seed):
            return least_squares(
                lambda delta: evaluate(delta)[0], seed, jac=lambda delta: evaluate(delta)[1],
                bounds=(-bounds, bounds), loss="soft_l1", f_scale=.035, max_nfev=24,
            )

        def surface_error(delta):
            residuals, jac = evaluate(delta)
            # Outward normals of visible surfaces point back toward the scanner.
            rays = rotate(points - (mount.x, mount.y), prediction.yaw + delta[2])
            back_face = np.sum(jac[:, :2] * rays, axis=1) > 0
            return np.minimum(np.abs(residuals) + .04 * back_face, .10).mean()

        fit = refine(np.zeros(3))
        # Thin walls have two faces. Retry a poor fit from a nearby pose and
        # prefer a solution supported by returns on the scanner-facing side.
        first_error = surface_error(fit.x)
        if first_error > .020:
            steps = (0., -bounds[0] / 4, bounds[0] / 4)
            seeds = (np.array([x, y, yaw]) for yaw in (0., -bounds[2] / 4, bounds[2] / 4)
                     for x in steps for y in steps)
            seed = min(seeds, key=surface_error)
            if np.any(seed):
                other = refine(seed)
                if other.success and surface_error(other.x) < first_error:
                    fit = other
        residuals, jac = evaluate(fit.x)
        inliers = np.abs(residuals) < tolerance
        count = int(inliers.sum())
        if count < required:
            return Match("low_overlap", count)
        rms = float(np.sqrt(np.mean(residuals[inliers] ** 2)))
        singular = np.linalg.svd(jac[inliers], compute_uv=False)
        ratio = float(singular[-1] / singular[0]) if singular[0] > 0 else 0.
        reason = "accepted"
        wall_normal = None
        delta = fit.x
        if ratio < .08:
            # In a straight corridor only translation normal to the wall and yaw are observable.
            _, strength, axes = np.linalg.svd(jac[inliers, :2], full_matrices=False)
            if strength[0] == 0 or strength[1] > .05 * strength[0]:
                return Match("weak_geometry", count, rms, ratio)
            normal = axes[0]
            basis = np.array([[normal[0], 0.], [normal[1], 0.], [0., 1.]])
            reduced_bounds = bounds[[0, 2]]
            fit = least_squares(
                lambda step: evaluate(basis @ step)[0], np.zeros(2),
                jac=lambda step: evaluate(basis @ step)[1] @ basis,
                bounds=(-reduced_bounds, reduced_bounds), loss="soft_l1", f_scale=.035,
                max_nfev=24,
            )
            delta = basis @ fit.x
            residuals, jac = evaluate(delta)
            inliers = np.abs(residuals) < tolerance
            count = int(inliers.sum())
            if count < required:
                return Match("low_overlap", count)
            rms = float(np.sqrt(np.mean(residuals[inliers] ** 2)))
            strength = np.linalg.svd(jac[inliers] @ basis, compute_uv=False)
            if strength[0] == 0 or strength[1] < .08 * strength[0]:
                return Match("weak_geometry", count, rms, ratio)
            if np.any(np.abs(fit.x) >= .98 * reduced_bounds):
                return Match("outside_local_fit", count, rms, ratio)
            reason = "accepted_partial"
            wall_normal = tuple(map(float, normal))
        if (not fit.success or np.any(np.abs(delta) > .98 * bounds)
                or math.hypot(*delta[:2]) > .22):
            return Match("outside_local_fit", count, rms, ratio)
        dx, dy, dyaw = map(float, delta)
        pose = Pose(prediction.x + dx, prediction.y + dy, prediction.yaw + dyaw)
        laser = pose.compose(mount)
        if not self.is_free((pose.x, pose.y)) or not self.is_free((laser.x, laser.y)):
            return Match("outside_free_space", count, rms, ratio)
        return Match(reason, count, rms, ratio, Pose(dx, dy, dyaw), wall_normal)


@dataclass(frozen=True)
class LossLimits:
    # Provisional evaluation thresholds, pending field replay. Elapsed time alone
    # only degrades: a stationary robot cannot drift, and LOST needs manual reseeding.
    degraded_s: float = .35
    degraded_m: float = .5
    lost_m: float = 1.5
    degraded_rad: float = .5
    lost_rad: float = 1.5
    degraded_failures: int = 3
    lost_failures: int = 8
    degraded_sigma_m: float = .010
    lost_sigma_m: float = .020
    degraded_sigma_rad: float = math.radians(.5)
    lost_sigma_rad: float = math.radians(1.)

    def __post_init__(self):
        if not 0 < self.degraded_s < math.inf:
            raise ValueError("Expected a positive finite degraded_s")
        for unit in ("m", "rad", "failures", "sigma_m", "sigma_rad"):
            low, high = getattr(self, "degraded_" + unit), getattr(self, "lost_" + unit)
            if not 0 < low < high or not math.isfinite(high):
                raise ValueError("Expected positive ordered loss thresholds: " + unit)


class Localizer:
    HISTORY_S = 1.
    MAX_ODOM_GAP_S = .050
    MAX_ODOM_AGE_S = .100
    CLOCK_EPS_S = 1e-9  # Numeric tolerance when comparing mapped timestamps.
    MAX_SCAN_AGE_S = .350
    CORRECTION_GAIN = .5
    PARTIAL_GAIN = .5

    def __init__(self, matcher, base_T_laser, limits=LossLimits(), *,
                 filter="ekf", ekf=EkfConfig()):
        if filter not in ("ekf", "fixed_gain"):
            raise ValueError("Expected ekf or fixed_gain")
        self.ekf = ekf if filter == "ekf" else None
        if not all(map(math.isfinite, (base_T_laser.x, base_T_laser.y, base_T_laser.yaw))):
            raise ValueError("Expected a finite base_T_laser")
        self.limits = limits
        self.matcher = matcher
        self.mount = base_T_laser
        self.history = deque()
        self.generation = None
        self.generation_changed = False

    @classmethod
    def odom_gap(cls, previous, current):
        """Accept the 50 ms boundary despite float rounding of mapped capture times."""
        return current - previous > cls.MAX_ODOM_GAP_S + cls.CLOCK_EPS_S

    @staticmethod
    def validate_odom(sample):
        pose = sample.pose
        if not math.isfinite(sample.stamp) or (
            pose is not None and not all(map(math.isfinite, (pose.x, pose.y, pose.yaw)))
        ):
            raise ValueError("Expected a finite F405 timestamp and valid pose")
        if sample.body_twist is not None and (
            len(sample.body_twist) != 3 or not all(map(math.isfinite, sample.body_twist))
        ):
            raise ValueError("Expected finite body velocity and yaw rate")

    def initialize(self, sample, map_T_base):
        """Bind an explicit starting map pose to a valid sample of the chosen F405 generation."""
        self.validate_odom(sample)
        if sample.pose is None or not all(map(math.isfinite, (map_T_base.x, map_T_base.y, map_T_base.yaw))):
            raise ValueError("Initialization requires valid odom and map poses")
        self.generation = sample.generation
        self.generation_changed = False
        self.history.clear()
        self.history.append(sample)
        self.recovering_from_gap = False
        self.last_odom = sample.stamp
        self.last_scan = self.last_match = None
        self.partial = self.lost = False
        self.anchor = sample.stamp if self.matcher is not None else None
        self.distance = self.turn = 0.
        self.failures = 0
        self.last_pose = sample.pose
        self.map_T_odom = map_T_base.compose(sample.pose.inverse())
        self.checkpoints = deque()
        if self.ekf:
            self.checkpoints.append((sample.stamp, sample.pose, self.ekf.initial()))

    def _predict_cov(self, checkpoint, pose):
        _, previous, cov = checkpoint
        return self.ekf.predict(cov, previous, pose, self.map_T_odom.yaw)

    def _health(self, now):
        if self.lost:
            return "lost"
        if self.matcher is None:
            return "odom_only"
        if self.anchor is None:
            self.anchor = now
        age = now - self.anchor
        lim = self.limits
        xy = yaw = 0.
        if self.ekf:
            p = self.checkpoints[-1][2]
            # Largest eigenvalue of the symmetric XY block.
            xy = math.sqrt((p[0, 0] + p[1, 1] + math.hypot(p[0, 0]-p[1, 1], 2*p[0, 1])) / 2)
            yaw = math.sqrt(p[2, 2])
        if (xy >= lim.lost_sigma_m or yaw >= lim.lost_sigma_rad or
                self.distance >= lim.lost_m or
                self.turn >= lim.lost_rad or self.failures >= lim.lost_failures):
            self.lost = True
            return "lost"
        if (xy >= lim.degraded_sigma_m or yaw >= lim.degraded_sigma_rad or
                age >= lim.degraded_s or self.distance >= lim.degraded_m or
                self.turn >= lim.degraded_rad or self.failures >= lim.degraded_failures):
            return "degraded"
        if self.last_match is None:
            return "odom_only"
        return "partially_localized" if self.partial else "localized"

    def _travel(self, a, b):
        self.distance += math.hypot(b.x - a.x, b.y - a.y)
        self.turn += abs(math.remainder(b.yaw - a.yaw, math.tau))

    def add_odom(self, sample):
        self.validate_odom(sample)
        if self.generation is None or self.generation_changed:
            return False
        if sample.generation != self.generation:
            self.generation_changed = True
            self.history.clear()
            return False
        if sample.stamp <= self.last_odom:
            return False
        # F405 integrates continuously, so a transport gap is reported as stale
        # (odom_unavailable) but not latched. Count the motion across the gap.
        if self.matcher is not None and sample.pose is not None:
            self._travel(self.last_pose, sample.pose)
        if sample.pose is not None:
            if self.ekf:
                cov = self._predict_cov(self.checkpoints[-1], sample.pose)
                while self.checkpoints and self.checkpoints[0][0] < sample.stamp - self.HISTORY_S:
                    self.checkpoints.popleft()
                self.checkpoints.append((sample.stamp, sample.pose, cov))
            self.last_pose = sample.pose
        self._health(sample.stamp)
        gap = self.odom_gap(self.last_odom, sample.stamp)
        if gap or sample.pose is None:
            self.history.clear()
            self.last_match = None
            self.recovering_from_gap = gap
        self.last_odom = sample.stamp
        if sample.pose is None:
            self.lost = True
            return False
        self.history.append(sample)
        if len(self.history) > 2:
            self.recovering_from_gap = False
        while self.history[0].stamp < sample.stamp - self.HISTORY_S:
            self.history.popleft()
        return True

    def match_scan(self, scan, now):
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

        if self._health(now) == "lost":
            return Match("lost")
        if self.matcher is None:
            return Match("no_map")
        stamps = [sample.stamp for sample in self.history]
        poses = np.array([(p.pose.x, p.pose.y, p.pose.yaw) for p in self.history], dtype=float)
        poses[:, 2] = np.unwrap(poses[:, 2])
        values = scan.ranges
        indices = np.flatnonzero(np.isfinite(values) & (values >= scan.range_min) & (values <= scan.range_max))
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
        if match.correction is not None:
            delta = match.correction
            if self.ekf:
                # Accepted scans are strictly ordered. Retain the interpolated
                # posterior too, for two scans within one odom interval.
                prior = next(c for c in reversed(self.checkpoints) if c[0] <= scan.stamp)
                update = self.ekf.update(self._predict_cov(prior, first), match)
                if update is None:
                    self.failures += 1
                    self._health(now)
                    return replace(match, reason="innovation_outlier", correction=None)
                (dx, dy, dyaw), posterior = update
                self.checkpoints.clear()
                self.checkpoints.append((scan.stamp, first, posterior))
            else:
                gain = self.PARTIAL_GAIN if match.reason == "accepted_partial" else self.CORRECTION_GAIN
                dx, dy, dyaw = gain * delta.x, gain * delta.y, gain * delta.yaw
            corrected = Pose(prediction.x + dx, prediction.y + dy, prediction.yaw + dyaw)
            self.map_T_odom = corrected.compose(first.inverse())
            self.anchor = self.last_match = scan.stamp
            self.failures = 0
            self.distance = self.turn = 0.
            # Include motion during scan acquisition and delivery.
            previous = first
            for sample in self.history:
                if sample.stamp > scan.stamp:
                    self._travel(previous, sample.pose)
                    if self.ekf:
                        cov = self._predict_cov(self.checkpoints[-1], sample.pose)
                        self.checkpoints.append((sample.stamp, sample.pose, cov))
                    previous = sample.pose
            self.partial = match.reason == "accepted_partial"
        elif match.reason in ("outside_local_fit", "outside_free_space"):
            self.failures += 1
            self._health(now)
        return match

    def estimate(self, now, *, predict_to_now=False):
        """Read the latest pose, optionally predicting from received frames to now."""
        if self.generation is None or self.generation_changed:
            return Estimate("needs_initialization")
        if not self.history or not 0 <= now - self.last_odom <= self.MAX_ODOM_AGE_S + self.CLOCK_EPS_S:
            return Estimate("odom_unavailable")
        sample = self.history[-1]
        status = self._health(now)
        pose, stamp = sample.pose, sample.stamp
        if predict_to_now and now > stamp and len(self.history) >= 2:
            recent = [self.history[i] for i in range(-min(5, len(self.history)), 0)]
            stamps = np.array([s.stamp for s in recent])
            poses = np.array([(s.pose.x, s.pose.y, s.pose.yaw) for s in recent], dtype=float)
            pose = Pose(*predict_odom_pose(stamps, poses, now, body_twist=sample.body_twist,
                                           recovering=self.recovering_from_gap))
            stamp = now
        elif predict_to_now and now > stamp and sample.body_twist is not None:
            poses = np.array([[pose.x, pose.y, pose.yaw]])
            pose = Pose(*predict_odom_pose([stamp], poses, now, body_twist=sample.body_twist))
            stamp = now
        cov = None
        if self.ekf:
            cov = self._predict_cov(self.checkpoints[-1], pose)
        return Estimate(status, stamp, pose, self.map_T_odom,
                        self.map_T_odom.compose(pose), self.last_match, cov)
