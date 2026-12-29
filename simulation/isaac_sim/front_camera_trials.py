"""CAD pinhole projection of the upper rim, including held ball and moving links."""

import json
import math

import front_sequence_trials as t
import numpy as np
import trimesh
from arm_collision import visual_triangles
from camp_deposit_bench import DEFAULT_ASSET, RADIUS, link_paths
from pxr import Usd, UsdGeom
from upper_camera import CAMERA_TO_LINK_USD, DIAGONAL_FOV_DEG, NATIVE_RESOLUTION

SIZE = np.array(NATIVE_RESOLUTION)
FOV = SIZE / np.linalg.norm(SIZE) * math.tan(math.radians(DIAGONAL_FOV_DEG / 2))
CAM = np.array(CAMERA_TO_LINK_USD).reshape(4, 4).T
A = np.deg2rad(np.arange(720) * 0.5)
RING = np.stack([t.RIM * np.cos(A), t.RIM * np.sin(A), A * 0 + t.HEIGHT], 1)


def arc(q, goal, front, mesh=True, bearing=0):
    R = t.yaw_matrix(math.radians(goal[2]))
    frames = t.body.world(q)
    camera = frames["r_link_3"] @ CAM
    eye = camera[:3, 3]
    rays = (RING + front - np.r_[goal[:2], t.BASE_Z]) @ R - eye
    uv = rays @ camera[:3, :3]
    good = np.all(abs(uv[:, :2]) < -uv[:, 2:] * FOV, axis=1)
    raw = int(good.sum())
    after_ball = raw
    if raw and mesh:
        v = t.guard.motion.ball_local(q) - eye
        s = np.clip((rays @ v) / np.sum(rays**2, axis=1), 0, 1)
        good &= np.linalg.norm(rays * s[:, None] - v, axis=1) > RADIUS
        after_ball = int(good.sum())
        for name, (verts, faces) in links.items():
            if not good.any():
                break
            mat = frames[name]
            xyz = verts @ mat[:3, :3].T + mat[:3, 3] - eye
            # Reject triangles outside the box containing every visible ray.
            lo = np.minimum(0, rays[good].min(0))
            hi = np.maximum(0, rays[good].max(0))
            use = np.ones(len(faces), bool)
            for j in range(3):
                v = xyz[:, j][faces]
                use &= (v.max(1) >= lo[j]) & (v.min(1) <= hi[j])
            if not use.any():
                continue
            model = trimesh.Trimesh(vertices=xyz, faces=faces[use], process=False)
            ids = np.flatnonzero(good)
            d = rays[ids]
            start = 0.003 * d / np.linalg.norm(d, axis=1)[:, None]
            pts, index, _ = model.ray.intersects_location(start, d, multiple_hits=False)
            if len(index):
                block = np.linalg.norm(pts, axis=1) < np.linalg.norm(d[index], axis=1)
                good[ids[index[block]]] = False
    return [
        raw / 2,
        int(good.sum()) / 2,
        after_ball / 2,
        bool(good[round((180 + bearing) * 2) % 720]),
    ]


if __name__ == "__main__":
    t.setup()
    stage = Usd.Stage.Open(str(DEFAULT_ASSET))
    paths = link_paths(stage.GetDefaultPrim().GetPath())
    cache = UsdGeom.XformCache()
    links = {n: visual_triangles(stage.GetPrimAtPath(paths[n]), cache) for n in t.LINKS}
    front = np.array([3.5, t.Y, 0.0])
    results = []
    tests = [(y, b, 0.295) for y, b in [(-90, 0), (90, -3), (110, 0)]]
    tests.extend(
        (115, b, r) for r in [0.300, 0.304] for b in [0, -25, -22, -18, -10, 10, 18, 22]
    )
    for yaw, bearing, extension in tests:
        if yaw == 115:
            front[1] = (
                t.Y
                + {
                    0: 0,
                    -25: -0.30,
                    -22: -0.25,
                    -18: -0.2,
                    -10: -0.1,
                    10: 0.1,
                    18: 0.2,
                    22: 0.25,
                }[bearing]
            )
        goal, (pre, close, lift) = t.grip(front, yaw, bearing)
        cs = np.vstack((t.leg.other_camps, front))
        direct = [arc(q, goal, front, False)[0] for q in t.guard.motion.samples(close)]
        row = {
            "front": front.tolist(),
            "extension": extension,
            "bearing": bearing,
            "yaw": yaw,
            "grasp_arc_max": max(direct),
            "observations": [],
        }
        for bias in (
            [-12, -8, -5, 0, 5, 8, 12]
            if yaw != 115
            else ([0, 12] if bearing == 0 else [12])
        ):
            theta = (180 - yaw + bearing + bias) % 360 - 360
            q = np.array([np.deg2rad(theta), 0.199999, extension, 0.0])
            test = {
                "theta": theta,
                "bias": bias,
                "arc": arc(q, goal, front, bearing=bearing),
            }
            row["observations"].append(test)
            try:
                prev = t.stow
                for step, end in [("inspect", q), ("direct", np.asarray(pre[-1]))]:
                    target = t.body.world(end)[t.LINKS[-1]][:3, 3]
                    route = t.guard.motion.planner.plan(prev, target)
                    if not route or np.linalg.norm(end - route[-1]) > 0.0001:
                        raise ValueError("IK")
                    test[step] = t.leg.arm(goal, route, None, 0.0, cs, step)[
                        "estimate_s"
                    ]
                    prev = route[-1]
                test["after_s"] = test["direct"] + sum(
                    0.01 for _ in t.guard.motion.samples(close)
                )
                test["delta_deg"] = math.degrees(prev[0] - q[0])
                test["route"] = [p.tolist() for p in route]
            except (ValueError, RuntimeError) as err:
                test["error"] = str(err)
        results.append(row)
        print(
            yaw,
            [
                (v["bias"], v["arc"], v.get("after_s", v.get("error")))
                for v in row["observations"]
            ],
            flush=True,
        )
    (t.OUT / "camera.json").write_text(json.dumps(results, indent=2))
