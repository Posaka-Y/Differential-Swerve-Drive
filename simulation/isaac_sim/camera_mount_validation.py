"""Check proposed single lens mounting options against placement and FOV uncertainty."""

import json

import camera_mount_study as c
import numpy as np
from front_camera_trials import SIZE


def assess():
    configs = [("wrist", (0.0, 0.0, 0)), ("fixed", (0.0, -0.15, 0.62, 35, 0))]
    configs += [
        ("wrist", (x * 0.001, z * 0.001, p))
        for x in [30, 40, 50, 60, 70]
        for z in [40, 60, 80, 100]
        for p in [18, 21, 24, 27, 30, 33]
    ]
    configs += [
        ("fixed", (x, 0, z, p, 0))
        for x in [0, 0.05, 0.1, 0.15]
        for z in [0.66, 0.8, 0.9, 0.95]
        for p in [55, 60, 65, 70, 75, 80, 85, 90]
    ]
    configs += [
        ("wrist", (x * 0.001, z * 0.001, p, roll, pan))
        for x in [40, 60]
        for z in [40, 60, 80, 100]
        for p in [20, 24, 28, 32, 36]
        for roll in [0, 45, 90, -45]
        for pan in [-10, 0, 10]
    ]
    configs.extend(
        [
            ("wrist", (0.0, 0.06, 0)),
            ("wrist", (0.0, 0.0, 32, 45, 10)),
            ("wrist", (0.04, 0.06, 0)),
            ("wrist", (0.06, 0.08, 0)),
        ]
    )

    configs.extend(config for config in c.MOUNTS if config not in configs)
    test = next(
        t for t in c.basket_scenarios() if t["yaw"] == 90 and t["bearing"] == -3
    )
    q = test["states"][0][1]
    results = []
    jitter = np.arange(12) * np.pi / 6
    widths = np.array([86, 92])
    aperture = np.tan(np.deg2rad(widths / 2))[:, None] * SIZE / np.linalg.norm(SIZE)
    ring = c.RING[::4]
    offsets = np.vstack(
        (
            [0, 0, 0],
            0.02 * np.stack((np.cos(jitter), np.sin(jitter), 0 * jitter), axis=1),
        )
    )

    def frame_counts(q, pts, held):
        bases = [c.pose(q, *config) for config in configs]
        eyes = np.array([e for e, r in bases])
        axes = np.array([r for e, r in bases])
        rays = pts[None, :, :] - eyes[:, None, :]
        uv = rays @ axes
        width = (
            np.abs(uv[:, :, :2])[:, None, :, :]
            < uv[:, None, :, 2:] * aperture[None, :, None, :]
        )
        inside = width.all(axis=-1)
        length = np.linalg.norm(rays, axis=-1)
        dirs = rays / length[:, :, None]
        ball = c.B @ c.t.guard.motion.ball_local(q) + c.Z if held else None
        # Share ray tests between different pitches from the same eye.
        places, index, inverse = np.unique(
            eyes, axis=0, return_index=True, return_inverse=True
        )
        vec = dirs[index]
        o = np.broadcast_to(places[:, None, :], vec.shape)
        depth, _ = c.trace(
            o.reshape(-1, 3), vec.reshape(-1, 3), c.configuration(q), ball
        )
        good = (depth.reshape(len(index), -1) > length[index] - 0.0001)[inverse]
        return inside & good[:, None, :]

    tests = (test["basket"] + ring[None, :, :] + offsets[:, None, :]).reshape(-1, 3)
    counts = frame_counts(q, tests, True).reshape(
        len(configs), 2, len(offsets), len(ring)
    )
    arcs = counts.sum(axis=-1) * 2
    index = test["index"]
    grip = frame_counts(q, test["basket"] + c.RING[index] + offsets, True)
    release, basket = c.release_scene()
    points = (basket + ring[None, :, :] + offsets[:, None, :]).reshape(-1, 3)
    dropped = frame_counts(release, points, True).reshape(
        len(configs), 2, len(offsets), len(ring)
    )
    drops = dropped.sum(axis=-1) * 2
    floor = []
    for name, j, point in c.floor_scenarios():
        # 3 orthogonal great circles to approximate the ball silhouette.
        phi = np.deg2rad(np.arange(0, 360, 10))
        circle = np.column_stack((np.cos(phi), np.sin(phi), np.zeros(len(phi))))
        surface = np.vstack([np.roll(circle, k, axis=1) for k in range(3)]) * c.RADIUS
        pts = (surface[None, :, :] + point + offsets[:, None, :]).reshape(-1, 3)
        ok = frame_counts(j, pts, False).reshape(
            len(configs), 2, len(offsets), len(surface)
        )
        floor.append(ok.mean(-1))
    floor = np.stack(floor, axis=2)
    for i, params in enumerate(configs):
        results.append(
            {
                "params": params,
                "min_arc": np.min(arcs[i], axis=1).tolist(),
                "deposit": drops[i, :, 0].tolist(),
                "deposit_min": drops[i].min(axis=1).tolist(),
                "nominal_arc": arcs[i, :, 0].tolist(),
                "grip_visible": grip[i].sum(axis=1).tolist(),
                "floor_min": np.min(floor[i], axis=(1, 2)).round(3).tolist(),
                "floor_good": (floor[i] >= 0.95).sum(axis=(1, 2)).tolist(),
                "floor_nominal": floor[i, :, :, 0].round(3).tolist(),
            }
        )
    (c.OUT / "variation.json").write_text(json.dumps(results, indent=1))
    for r in (
        results[:2]
        + sorted(
            results, key=lambda k: (k["floor_good"][0], k["min_arc"][0]), reverse=True
        )[:6]
    ):
        print(r)
    print(
        "fixed",
        sorted(
            (r for r in results if r["params"][0] == "fixed"),
            key=lambda k: (k["floor_good"][1], k["min_arc"][1]),
            reverse=True,
        )[:2],
    )


if __name__ == "__main__":
    c.init()
    assess()
