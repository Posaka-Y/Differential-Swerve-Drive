"""Synthetic rim points, not RGB detections. Test camera-to-gripper transfer.
Diagnostic gates are simulation choices, not physical jaw tolerances.
"""

import json
import math

import front_sequence_trials as t
import numpy as np
from front_camera_trials import CAM, FOV, RADIUS, RING, SIZE


def fit(points, prior):
    center = prior.copy()
    for _ in range(5):
        delta = points - center
        radius = np.linalg.norm(delta, axis=1)
        center += np.linalg.lstsq(delta / radius[:, None], radius - t.RIM, rcond=None)[
            0
        ]
    return center


def evaluate(yaw, bias, sigma, tilt, seed=1212, count=256, extension=0.295):
    front = np.array([3.5, t.Y, 0.0])
    goal, (_pre, _close, _) = t.grip(front, yaw, 0)
    theta = (180 - yaw + bias) % 360 - 360
    q = np.array([np.deg2rad(theta), 0.199999, extension, 0.0])
    rot = t.yaw_matrix(np.deg2rad(yaw))
    base = np.r_[goal[:2], t.BASE_Z]
    frame = t.body.world(q)["r_link_3"] @ CAM
    eye = rot @ frame[:3, 3] + base
    axes = rot @ frame[:3, :3]
    ball = rot @ t.guard.motion.ball_local(q) + base - eye
    rng = np.random.default_rng(seed)
    # Same disturbances for all candidate observation poses
    offsets = rng.uniform(-sigma, sigma, (count, 2))
    tilt_angles = rng.uniform(-tilt, tilt, count)
    drift = rng.uniform(-np.pi, np.pi, count)
    noise = rng.normal(0, 1, (count, len(RING), 2))
    errors = []
    invalid = 0
    for i, offset in enumerate(offsets):
        true = front[:2] + offset
        a = math.radians(tilt_angles[i])
        # Tilt the basket about the centre of the rim, testing the
        # horizontal-plane backprojection assumption in isolation.
        points = RING.copy()
        points[:, 2] += np.sin(a) * points[:, 0]
        points[:, 0] *= np.cos(a)
        rays = points + np.r_[true, 0] - eye
        uv = rays @ axes
        visible = np.all(abs(uv[:, :2]) < -uv[:, 2:] * FOV, axis=1)
        u = np.clip((rays @ ball) / np.sum(rays**2, axis=1), 0, 1)
        visible &= np.linalg.norm(rays * u[:, None] - ball, axis=1) > RADIUS
        # At least 20 deg of sampled rim, plus a minimum chord length.
        if visible.sum() < 40:
            continue
        uv = uv[visible]
        xy = uv[:, :2] / (-uv[:, 2:]) + noise[i, visible] * 2 * FOV / SIZE
        directions = np.c_[xy, -np.ones(len(xy))] @ axes.T
        world = eye + directions * ((t.HEIGHT - eye[2]) / directions[:, 2:])
        if np.linalg.norm(np.ptp(world[:, :2], axis=0)) < 0.05:
            continue
        center = fit(world[:, :2], front[:2])
        # Target the near edge along the measured centre-to-chassis direction.
        unit = (center - goal[:2]) / np.linalg.norm(center - goal[:2])
        rim = center - unit * t.RIM
        target = rot.T @ (np.r_[rim, t.HEIGHT + 0.15] - base)
        route = t.guard.motion.planner.plan(q, target)
        if not route:
            invalid += 1
            continue
        down = t.guard.motion.planner.plan(route[-1], target - [0, 0, 0.15])
        if not down:
            invalid += 1
            continue
        tip = rot @ t.body.world(down[-1])[t.LINKS[-1]][:3, 3] + base
        shift = np.array([np.cos(drift[i]), np.sin(drift[i])])
        errors.append(
            [1000 * np.linalg.norm(center - true)]
            + [
                1000 * abs(np.linalg.norm(tip[:2] - true - d * shift) - t.RIM)
                for d in [0, 0.01, 0.03, 0.06]
            ]
        )
    result = {
        "extension": extension,
        "yaw": yaw,
        "bias": bias,
        "offset": sigma,
        "tilt": tilt,
        "n": count,
        "ik_reject": invalid,
        "valid": len(errors),
    }
    if errors:
        result.update(
            p95_mm=np.percentile(errors, 95, axis=0).round(2).tolist(),
            within5=(np.array(errors)[:, 1:] <= 5).sum(0).tolist(),
        )
    return result


if __name__ == "__main__":
    t.setup()
    rows = [
        evaluate(110, b, s, a)
        for b in [0, 8, 10, 12]
        for s, a in [(0.01, 0), (0.02, 0), (0.03, 0), (0.02, 2)]
    ]
    rows += [
        evaluate(115, b, s, a, seed=8731, extension=r)
        for b in [0, 12]
        for r in [0.300, 0.304]
        for s, a in [(0.01, 0), (0.02, 0), (0.03, 0), (0.02, 2)]
    ]
    (t.OUT / "errors.json").write_text(json.dumps(rows, indent=2))
    for row in rows:
        print(row)
