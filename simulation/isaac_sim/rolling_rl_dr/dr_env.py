"""Domain randomization generators for training on dev rollouts only.

Combines:
1. Real recorded LiDAR stationary-ball drift (obj_back06 / obj_fwd06) with
   random time windows, optional sign/rotation augmentation, and amplitude scaling.
2. Synthetic correlated AR(1) / low-frequency LiDAR drift so the policy
   generalizes beyond the two recorded trajectories.
3. Ball trajectory perturbations (rolling deceleration / velocity jitter)
   keeping spheres inside the court walls.
4. Observation latency, scan noise, dropout, and chassis tracking sway
   disturbances during arm alignment/descent/lift.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class DriftReplay:
    """Drop-in replacement for rolling.recorded.Replay with DR augmentations."""

    name: str
    stamps: np.ndarray
    errors: np.ndarray
    start: float
    scale: float = 1.0
    angle_rad: float = 0.0

    def at(self, t: float) -> np.ndarray:
        dx, dy = (np.interp(self.start + t - 0.75, self.stamps, row) for row in self.errors.T)
        base = np.array([dy, -dx], dtype=float) * self.scale
        if self.angle_rad != 0.0:
            c, s = np.cos(self.angle_rad), np.sin(self.angle_rad)
            base = np.array([c * base[0] - s * base[1], s * base[0] + c * base[1]], dtype=float)
        return base


@dataclass(frozen=True)
class SyntheticDrift:
    """Correlated low-frequency + AR(1) synthetic LiDAR drift profile."""

    stamps: np.ndarray
    xy: np.ndarray
    name: str = "synthetic_ar1"
    start: float = 0.0

    def at(self, t: float) -> np.ndarray:
        return np.array(
            [np.interp(t, self.stamps, self.xy[:, 0]), np.interp(t, self.stamps, self.xy[:, 1])],
            dtype=float,
        )


def sample_synthetic_drift(rng: np.random.Generator) -> SyntheticDrift:
    stamps = np.linspace(0.70, 2.60, 191)
    dt = stamps[1] - stamps[0]
    tau = float(rng.uniform(0.30, 1.20))
    alpha = float(np.exp(-dt / tau))
    sigma = float(rng.uniform(0.004, 0.015))
    xy = np.zeros((len(stamps), 2), dtype=float)
    step_std = sigma * np.sqrt(max(1.0 - alpha * alpha, 1e-6))
    for i in range(1, len(stamps)):
        xy[i] = alpha * xy[i - 1] + rng.normal(0.0, step_std, 2)
    # Add slow linear/sinusoidal ramp mimicking odom/LiDAR scale or heading drift
    freq = float(rng.uniform(0.25, 0.90))
    phase = rng.uniform(0.0, 2.0 * np.pi, 2)
    amp = rng.uniform(0.002, 0.012, 2)
    xy += amp * np.sin(2.0 * np.pi * freq * (stamps[:, None] - 0.75) + phase)
    xy -= xy[0]
    return SyntheticDrift(stamps=stamps, xy=xy)


def sample_lidar_drift(records: dict | None, rng: np.random.Generator, mode: str = "mix"):
    """Sample a LiDAR drift model according to training DR mode.

    Modes:
      - 'clean': None (normal Gaussian scan noise only)
      - 'recorded': real recorded window with mild scale/rotation DR
      - 'synthetic': synthetic correlated AR(1)+sin drift
      - 'mix': 35% clean, 45% recorded+DR, 20% synthetic
    """
    if mode == "clean":
        return None
    if mode == "mix":
        u = float(rng.random())
        if u < 0.35:
            return None
        if u < 0.80 and records:
            mode = "recorded"
        else:
            mode = "synthetic"
    if mode == "recorded" and records:
        names = tuple(records.keys())
        name = names[int(rng.integers(0, len(names)))]
        times, errors = records[name]
        start = float(rng.uniform(times[0], times[-1] - 1.65))
        scale = float(rng.uniform(0.70, 1.30))
        angle = float(rng.choice([0.0, 0.0, np.pi / 2, np.pi, -np.pi / 2]) + rng.uniform(-0.25, 0.25))
        return DriftReplay(name=name, stamps=times, errors=errors, start=start, scale=scale, angle_rad=angle)
    return sample_synthetic_drift(rng)


def perturb_ball_trajectories(
    positions: np.ndarray, rng: np.random.Generator, *, strength: float = 1.0
) -> np.ndarray:
    """Apply smooth rolling-resistance / velocity DR to the 3 dynamic balls.

    Only perturbs balls that are already displaced and moving, keeping them
    within safe court bounds [0.08, 1.92] x [0.08, 2.52].
    """
    if strength <= 0.0:
        return positions
    out = positions.copy()
    n_steps = len(out)
    t = np.arange(n_steps, dtype=float) * 0.01
    for j in range(min(3, out.shape[1])):
        v0 = (out[min(50, n_steps - 1), j, :2] - out[0, j, :2]) / 0.50
        speed = float(np.linalg.norm(v0))
        if speed < 0.004:
            continue
        dv = rng.normal(0.0, 0.005 * strength, 2)
        decel = float(rng.uniform(-0.003, 0.006) * strength)
        direction = v0 / speed
        # Apply smooth perturbation after t=1.80s (post-scan rolling drag variation)
        tau = np.maximum(0.0, t - 1.80)
        shift = tau[:, None] * dv[None, :] - 0.5 * (tau * tau)[:, None] * (decel * direction)[None, :]
        # Clamp shift so it never reverses a decelerating ball artificially
        out[:, j, 0] = np.clip(out[:, j, 0] + shift[:, 0], 0.08, 1.92)
        out[:, j, 1] = np.clip(out[:, j, 1] + shift[:, 1], 0.08, 2.52)
    return out


@dataclass(frozen=True)
class ChassisDisturbance:
    """Simulated base tracking sway/lag for training robust arm control."""

    amp_xy: np.ndarray  # metres
    amp_yaw: float      # rad
    freq_hz: float
    phase: np.ndarray

    def offset(self, t: float) -> tuple[np.ndarray, np.ndarray]:
        w = 2.0 * np.pi * self.freq_hz
        dp = np.array(
            [
                self.amp_xy[0] * np.sin(w * t + self.phase[0]),
                self.amp_xy[1] * np.sin(w * t + self.phase[1]),
                self.amp_yaw * np.sin(w * t + self.phase[2]),
            ],
            dtype=float,
        )
        dv = np.array(
            [
                self.amp_xy[0] * w * np.cos(w * t + self.phase[0]),
                self.amp_xy[1] * w * np.cos(w * t + self.phase[1]),
                self.amp_yaw * w * np.cos(w * t + self.phase[2]),
            ],
            dtype=float,
        )
        return dp, dv


def sample_chassis_disturbance(rng: np.random.Generator, *, enabled: bool = True) -> ChassisDisturbance | None:
    if not enabled or rng.random() < 0.30:
        return None
    return ChassisDisturbance(
        amp_xy=rng.uniform(0.0008, 0.0030, 2),
        amp_yaw=float(rng.uniform(0.002, 0.008)),
        freq_hz=float(rng.uniform(0.4, 1.4)),
        phase=rng.uniform(0.0, 2.0 * np.pi, 3),
    )
