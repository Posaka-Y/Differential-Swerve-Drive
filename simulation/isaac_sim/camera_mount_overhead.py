"""Coarse fixed-lens search. Check both ends of the existing opening route.
Each candidate must see all four pickup locations. Rank by multiply visible rim
samples at several arm positions and headings. A bracket is not modelled.
"""

import itertools
import json

import camera_mount_study as c
import numpy as np


def candidates(refine=False):
    tests = list(c.basket_scenarios())
    q0 = next(x for x in tests if x["bearing"] == -3)
    ends = [tests[0], q0]
    floor = list(c.floor_scenarios())
    # Heights are lens heights, not the outer dimensions of any mounting plate.
    positions = np.arange(-0.3, 0.301, 0.05)
    eyes = np.round(
        np.array(
            list(itertools.product(positions, positions, [0.665, 0.8, 0.9, 0.95]))
        ),
        4,
    )
    if refine:
        xy = np.arange(-0.32, -0.199, 0.02)
        eyes = np.round(np.array(list(itertools.product(xy, xy, [0.665, 0.8]))), 4)
    phi = np.deg2rad(np.arange(0, 360, 30))
    delta = np.vstack(([0, 0, 0], np.c_[np.cos(phi), np.sin(phi), 0 * phi] * 0.02))
    phi = np.deg2rad(np.arange(0, 360, 20))
    circle = np.column_stack((np.cos(phi), np.sin(phi), np.zeros(len(phi))))
    surface = np.vstack([np.roll(circle, k, axis=1) for k in range(3)]) * c.RADIUS

    def masks(q, points, held):
        rays = points[None, :, :] - eyes[:, None, :]
        lengths = np.linalg.norm(rays, axis=2)
        o = np.broadcast_to(eyes[:, None, :], rays.shape)
        b = c.B @ c.t.guard.motion.ball_local(q) + c.Z if held else None
        depth, _ = c.trace(
            o.reshape(-1, 3),
            (rays / lengths[:, :, None]).reshape(-1, 3),
            c.configuration(q),
            b,
        )
        return depth.reshape(len(eyes), -1) > lengths - 0.0001

    seen = np.stack(
        [
            masks(
                q, ((p + surface[None, :, :]) + delta[:, None, :]).reshape(-1, 3), False
            )
            .reshape(len(eyes), len(delta), -1)
            .mean(-1)
            for _, q, p in floor
        ],
        axis=1,
    )
    eyes = eyes[seen.min(axis=(1, 2)) >= 0.95]
    ballpts = np.array([p for _, _, p in floor])
    drop, center = c.release_scene()
    phases = [([q for _, q in t["states"]], t["basket"]) for t in ends] + [
        ([drop], center)
    ]
    circles = np.array([pos + c.RING[::10] for _, pos in phases])
    visible = [
        np.stack([masks(q, pts, True) for q in qs], 1)
        for (qs, _), pts in zip(phases, circles)
    ]
    options = list(
        itertools.product(range(25, 91, 5), range(-180, 180, 15), range(0, 180, 15))
    )
    if refine:
        options = list(
            itertools.product(range(39, 69, 2), range(7, 62, 2), range(20, 111, 2))
        )
    bases = np.array([c.pose(None, "fixed", (0, 0, 0, *p))[1] for p in options])
    results = []
    aperture = c.FOV.copy()
    if refine:
        aperture *= np.tan(np.deg2rad(88 / 2)) / np.tan(np.deg2rad(92 / 2))

    for i, e in enumerate(eyes):
        xyz = (ballpts - e) @ bases
        clearance = xyz[:, :, 2:] * aperture - np.abs(xyz[:, :, :2])
        # Each floor sphere plus 20 mm isotropic margin must be fully in frame.
        projected = (clearance / np.sqrt(1 + aperture**2)).min(axis=(1, 2)) - c.RADIUS
        pool = np.flatnonzero(projected >= 0.02)
        if not len(pool):
            continue
        scores = []
        for pts, occ in zip(circles, visible):
            uv = (pts - e) @ bases[pool]
            fits = (np.abs(uv[:, :, :2]) < uv[:, :, 2:] * aperture).all(2)
            scores.append((fits[:, None, :] & occ[i, None, :, :]).sum(2) * 5)
        arc = np.concatenate(scores, 1)
        # Give priority to the weakest view and reduce sensitivity to FOV error.
        score = arc.min(1) + 0.15 * arc.mean(1) + 200 * np.minimum(projected[pool], 0.1)
        best = int(np.argmax(score))
        j = pool[best]
        results.append(
            {
                "params": [*e.tolist(), *options[j]],
                "min_arc": int(arc[best].min()),
                "arc": arc[best].tolist(),
                "score": round(float(score[best]), 3),
                "extra_mm": round(float(projected[j]) * 1000, 1),
            }
        )
    results.sort(key=lambda r: -r["score"])
    for h in sorted({r["params"][2] for r in results}):
        rows = [r for r in results if r["params"][2] == h]
        print(h, len(rows), rows[:2], flush=True)
    (c.OUT / ("overhead-detail.json" if refine else "overhead.json")).write_text(
        json.dumps(results, indent=1)
    )


if __name__ == "__main__":
    c.init()
    candidates()
    candidates(True)
