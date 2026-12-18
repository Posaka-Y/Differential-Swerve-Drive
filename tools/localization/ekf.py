"""Map-frame planar EKF. The mean is represented by Localizer's map_T_odom."""
from dataclasses import dataclass
import math

import numpy as np


@dataclass(frozen=True)
class EkfConfig:
    # Provisional simulation priors and variance rates (SI), pending field replay.
    initial_xy_m: float = .008
    initial_yaw_rad: float = math.radians(.20)
    xy_var_per_m: float = 4e-6
    yaw_var_per_m: float = math.radians(.60)**2
    xy_var_per_rad: float = 4e-6
    yaw_var_per_rad: float = math.radians(.80)**2
    observation_floor_m: float = .003
    lever_arm_m: float = 2.
    gate_squared: float = 16.

    def __post_init__(self):
        for key, value in vars(self).items():
            if not math.isfinite(value) or value < 0 or (value == 0 and '_var_' not in key):
                raise ValueError("Invalid EKF parameter " + key)

    def initial(self):
        return np.diag([self.initial_xy_m**2]*2 + [self.initial_yaw_rad**2])

    def predict(self, cov, a, b, map_yaw):
        dx, dy = b.x - a.x, b.y - a.y
        distance = math.hypot(dx, dy)
        turn = abs(math.remainder(b.yaw - a.yaw, math.tau))
        c, s = math.cos(map_yaw), math.sin(map_yaw)
        # Derivative of the rotated odom displacement w.r.t. heading.
        f = np.eye(3)
        f[0, 2], f[1, 2] = -s*dx - c*dy, c*dx - s*dy
        xy = distance*self.xy_var_per_m + turn*self.xy_var_per_rad
        yaw = distance*self.yaw_var_per_m + turn*self.yaw_var_per_rad
        return f @ cov @ f.T + np.diag([xy, xy, yaw])

    def observation(self, cov, match):
        delta = match.correction
        h = np.eye(3)
        if match.reason == "accepted_partial":
            nx, ny = match.wall_normal_xy
            h = np.array([[nx, ny, 0.], [0., 0., 1.]])
            if not getattr(match, "constrained", (True, True, True))[2]:
                h = h[:1]  # Timber front-only has no heading observation.
        innovation = h @ [delta.x, delta.y, math.remainder(delta.yaw, math.tau)]
        # Provisional shared residual component survives dense scans.
        sigma = max(self.observation_floor_m, match.rms_m * math.sqrt(1 / match.inliers + .25**2))
        r = h @ np.diag([sigma**2, sigma**2, (sigma/self.lever_arm_m)**2]) @ h.T
        s = h @ cov @ h.T + r
        return h, innovation, r, s

    def update(self, cov, match):
        h, innovation, r, s = self.observation(cov, match)
        if innovation @ np.linalg.solve(s, innovation) > self.gate_squared:
            return None
        gain = np.linalg.solve(s, h @ cov).T
        # Cross correlations must not move or tighten the unobserved tangent.
        gain = h.T @ (h @ gain)
        residual = np.eye(3) - gain @ h
        posterior = residual @ cov @ residual.T + gain @ r @ gain.T
        return gain @ innovation, (posterior + posterior.T) / 2
