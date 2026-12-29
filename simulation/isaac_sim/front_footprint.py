"""Project the held sphere's exact tangent contour and outer rim onto the CAD camera."""

import json

import front_sequence_trials as t
import numpy as np
from front_camera_trials import CAM, FOV, RADIUS, RING


def project(pts):
    assert np.all(pts[:, 2] < 0)
    return (pts[:, :2] / (-pts[:, 2:] * FOV) * [1, -1] + 1) * [168, 95]


def view(bias):
    front = np.array([3.5, t.Y, 0.0])
    goal, _ = t.grip(front, 115, 0)
    q = np.array([np.deg2rad(-295 + bias), 0.199999, 0.304, 0.0])
    frame = t.body.world(q)["r_link_3"] @ CAM
    origin = frame[:3, 3]
    R = frame[:3, :3]
    ring = project(
        (
            (RING + front - np.r_[goal[:2], t.BASE_Z]) @ t.yaw_matrix(np.deg2rad(115))
            - origin
        )
        @ R
    )
    c = (t.guard.motion.ball_local(q) - origin) @ R
    axis = c / np.linalg.norm(c)
    u = np.cross(axis, [1, 0, 0])
    u /= np.linalg.norm(u)
    v = np.cross(axis, u)
    angle = np.linspace(0, 2 * np.pi, 161)[:, None]
    factor = 1 - RADIUS**2 / (c @ c)
    edge = project(
        c * factor + RADIUS * np.sqrt(factor) * (np.cos(angle) * u + np.sin(angle) * v)
    )
    print(bias, "target", ring[360], "ball", edge.min(0), edge.max(0))
    return {
        "target": ring[360].round(2).tolist(),
        "rim": ring[::3].round(2).tolist(),
        "ball": edge.round(2).tolist(),
    }


if __name__ == "__main__":
    t.setup()
    (t.OUT / "projection.json").write_text(json.dumps([view(0), view(12)]))
