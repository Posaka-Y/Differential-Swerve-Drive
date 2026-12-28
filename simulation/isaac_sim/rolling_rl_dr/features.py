"""Sensor-only feature extractors for pre-camera LiDAR planning and arm tracking.

Strictly uses anonymous LiDAR tracks, camera-derived target estimates, and
measured odom/joint kinematics. Never accesses ground-truth ball positions,
ball IDs, true velocities, or simulator fault flags.
"""

from __future__ import annotations

import math

import numpy as np
from rolling.intercept import point_velocity

PLANNER_FEATURES = (
    "x_norm",
    "y_norm",
    "vx_norm",
    "vy_norm",
    "speed_norm",
    "rms_norm",
    "sigma_v_norm",
    "frames_norm",
    "dv_split_x",
    "dv_split_y",
    "dv_split_mag",
    "v_rel_common_x",
    "v_rel_common_y",
    "v_rel_common_mag",
    "global_rms_norm",
    "n_tracks_norm",
)

ARM_FEATURES = (
    "radial_error",
    "tangent_error",
    "radial_dv",
    "tangent_dv",
    "radial_feed",
    "tangent_feed",
    "gap_norm",
    "is_descend",
)


def _split_half_velocity_diff(samples: list[tuple[float, np.ndarray]]) -> np.ndarray:
    """Difference between second-half and first-half OLS velocities of a track."""
    if len(samples) < 8:
        return np.zeros(2, dtype=float)
    t, xy = map(np.asarray, zip(*samples))
    mid = len(t) // 2

    def _fit_v(ts: np.ndarray, pts: np.ndarray) -> np.ndarray:
        dt = ts - ts.mean()
        energy = float(dt @ dt)
        if energy < 1e-9:
            return np.zeros(2, dtype=float)
        return (dt @ (pts - pts.mean(axis=0))) / energy

    return _fit_v(t[mid:], xy[mid:]) - _fit_v(t[:mid], xy[:mid])


def common_mode_velocity(tracks: list) -> np.ndarray:
    """Median velocity across anonymous usable tracks (>= 2 tracks required)."""
    if len(tracks) < 2:
        return np.zeros(2, dtype=float)
    vels = np.asarray([tr.cue.velocity for tr in tracks], dtype=float)
    return np.median(vels, axis=0)


def planner_observations(tracks: list, as_of: float) -> tuple[np.ndarray, np.ndarray]:
    """Build (N, 16) float32 sensor-only features for N usable anonymous tracks.

    Returns (features, v_common).
    """
    if not tracks:
        return np.zeros((0, len(PLANNER_FEATURES)), dtype=np.float32), np.zeros(2, dtype=float)
    v_common = common_mode_velocity(tracks)
    mean_rms = float(np.mean([tr.cue.rms for tr in tracks]))
    n_norm = min(len(tracks), 4) / 4.0
    rows = []
    for tr in tracks:
        cue = tr.cue
        p = cue.at(as_of)
        v = cue.velocity
        speed = float(np.linalg.norm(v))
        dv_split = _split_half_velocity_diff(tr.samples)
        v_rel = v - v_common
        feat = np.array(
            [
                (p[0] - 1.0) / 0.9,
                (p[1] - 1.3) / 1.2,
                v[0] / 0.08,
                v[1] / 0.08,
                speed / 0.08,
                (cue.rms - 0.002) / 0.003,
                tr.sigma_v / 0.008,
                cue.frames / 42.0,
                dv_split[0] / 0.03,
                dv_split[1] / 0.03,
                float(np.linalg.norm(dv_split)) / 0.03,
                v_rel[0] / 0.05,
                v_rel[1] / 0.05,
                float(np.linalg.norm(v_rel)) / 0.05,
                (mean_rms - 0.002) / 0.003,
                n_norm,
            ],
            dtype=np.float32,
        )
        rows.append(np.clip(feat, -3.0, 3.0))
    return np.stack(rows, axis=0), v_common


def arm_observation(fb, ref, theta: float, phase: str) -> tuple[np.ndarray, np.ndarray]:
    """Build 8D sensor-only tool-frame observation and 2x2 rotation matrix."""
    angle = fb.pose[2] + theta + math.pi
    c, s = math.cos(angle), math.sin(angle)
    axes = np.array([[c, s], [-s, c]], dtype=float)
    error = axes @ (ref.xy - fb.xy)
    delta = axes @ (ref.velocity - fb.velocity)
    feed = axes @ (ref.velocity - point_velocity(fb.xy, fb.pose, fb.twist))
    gap_norm = float(np.clip(fb.gap / 0.145, 0.0, 1.5))
    is_descend = 1.0 if phase == "descend" else 0.0
    values = np.array(
        [
            error[0] / 0.010,
            error[1] / 0.010,
            delta[0] / 0.050,
            delta[1] / 0.050,
            feed[0] / 0.018,
            feed[1] / 0.018,
            gap_norm,
            is_descend,
        ],
        dtype=np.float32,
    )
    return np.clip(values, -3.0, 3.0), axes
