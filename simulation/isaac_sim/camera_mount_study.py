"""Single-camera trade study. Optical centres only, with current CAD occluders.
Run in the Isaac Python env with embreex available. No real robot commands.
"""

import json
import math
from pathlib import Path

import front_sequence_trials as t
import numpy as np
from arm_collision import visual_triangles
from camp_deposit_bench import DEFAULT_ASSET, RADIUS, link_paths
from embreex.mesh_construction import TriangleMesh
from embreex.rtcore_scene import EmbreeScene
from front_camera_trials import CAM, FOV, RING
from pxr import Usd, UsdGeom
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "tmp/camera-mount-1212"
# Coordinates for comparisons: +X along scanner, +Y to robot left, Z above floor.
B = t.yaw_matrix(np.pi / 2)
Z = np.array([0.0, 0.0, t.BASE_Z])
UP = np.array([0.0, 0.0, 1.0])


# Angles are in degrees. Wrist = image right, up [m], tip tilt, roll, pan.
# Fixed = robot forward, robot left, height [m], pitch down, azimuth, roll.
MOUNTS = [
    ("wrist", (0.0, 0.0, 0)),
    ("wrist", (0.04, 0.06, 32, 45, 10)),
    ("wrist", (0.06, 0.08, 24, 45, 0)),
    ("fixed", (0.0, -0.15, 0.62, 35, 0)),
    ("fixed", (-0.3, -0.30, 0.665, 50, 45, 60)),
    ("fixed", (-0.3, -0.25, 0.8, 60, 30, 60)),
    ("fixed", (0.2, 0.15, 0.95, 80, -75, 135)),
    ("fixed", (0.05, -0.15, 0.95, 70, 60, 0)),
    ("fixed", (-0.3, -0.3, 0.8, 57, 35, 60)),
    ("fixed", (-0.32, -0.30, 0.665, 49, 47, 56)),
]


def remove_old_camera(vertices, faces):
    # The current R-link contains the whole USB module as disconnected solids.
    # Remove the module and its old mount only in memory. No part of the beam
    # is removed. Ignore self-imaging through the lens and any new support.
    edges = np.vstack([faces[:, 0:2], faces[:, 1:3]])
    adjacency = coo_matrix((np.ones(len(edges)), edges.T), shape=(len(vertices),) * 2)
    n, groups = connected_components(adjacency, directed=False)
    components = []
    for i in range(n):
        points = vertices[groups == i] * 1000
        if np.all(points.min(0) > [4, -13, -68]) and np.all(
            points.max(0) < [36, 13, -42]
        ):
            components.append(i)
    if len(components) != 17:
        raise ValueError("R-link changed. Recheck the camera assembly bounds.")
    old = np.isin(groups[faces[:, 0]], components)
    return faces[~old]


def init(*, keep_wrist=False):
    global mesh
    OUT.mkdir(parents=True, exist_ok=True)
    t.setup()
    robot = Usd.Stage.Open(str(DEFAULT_ASSET))
    cache = UsdGeom.XformCache()
    paths = link_paths(robot.GetDefaultPrim().GetPath())
    mesh = {}
    for key in t.LINKS:
        verts, faces = visual_triangles(robot.GetPrimAtPath(paths[key]), cache)
        if key == "r_link_3" and not keep_wrist:
            faces = remove_old_camera(verts, faces)
        scene = EmbreeScene()
        data = TriangleMesh(
            scene,
            np.ascontiguousarray(verts, np.float32),
            np.ascontiguousarray(faces, np.int32),
        )
        mesh[key] = (scene, data)


def configuration(q):
    frames = t.body.world(q)
    return {key: (B @ frames[key][:3, 3] + Z, B @ frames[key][:3, :3]) for key in mesh}


def pose(q, kind, params):
    # Basis columns are image right, image up, look direction
    if kind == "fixed":
        x, y, z, pitch, az = params[:5]
        roll = params[5] if len(params) == 6 else 0
        a, p = np.deg2rad([az, pitch])
        along = np.array([np.cos(a), np.sin(a), 0])
        right = np.cross(along, UP)
        return np.array([x, y, z]), np.column_stack(
            (
                right,
                along * np.sin(p) + UP * np.cos(p),
                along * np.cos(p) - UP * np.sin(p),
            )
        ) @ t.yaw_matrix(np.deg2rad(roll))
    side, raise_by, tilt = params[:3]
    roll, pan = params[3:] or (0.0, 0.0)
    f = t.body.world(q)["r_link_3"] @ CAM
    right, up, out = (B @ f[:3, :3]).T
    eye = B @ f[:3, 3] + Z + right * side + raise_by * out
    p = np.deg2rad(tilt)
    camera = np.column_stack(
        (right, up * np.cos(p) + out * np.sin(p), -out * np.cos(p) + up * np.sin(p))
    )
    a = np.deg2rad(pan)
    camera = camera @ np.array(
        [[np.cos(a), 0, np.sin(a)], [0, 1, 0], [-np.sin(a), 0, np.cos(a)]]
    )
    return eye, camera @ t.yaw_matrix(np.deg2rad(roll))


def trace(origins, dirs, frames, ball):
    d = np.full(len(dirs), np.inf)
    obj = np.zeros(len(dirs), np.int8)
    for i, (name, (scene, _)) in enumerate(mesh.items(), 1):
        center, rotation = frames[name]
        v = np.ascontiguousarray(dirs @ rotation, np.float32)
        o = np.ascontiguousarray((origins - center) @ rotation + 0.003 * v, np.float32)
        hit = scene.run(o, v, output=1)["tfar"] + 0.003
        valid = hit < d
        obj[valid] = i
        d[valid] = hit[valid]
    if ball is not None:
        ray = ball - origins
        depth = np.sum(ray * dirs, axis=-1)
        det = depth**2 - np.sum(ray * ray, axis=-1) + RADIUS**2
        near = depth - np.sqrt(np.maximum(0, det))
        mask = (det >= 0) & (near > 0) & (near < d)
        d[mask] = near[mask]
        obj[mask] = 6
    return d, obj


def basket_scenarios():
    trials = [
        json.loads(line)
        for name in ["forward", "forward-random"]
        for line in (ROOT / f"tmp/front-drop/{name}.jsonl").read_text().splitlines()
    ]
    seen = set()
    for rows in sorted(trials, key=lambda rows: (rows[-1]["dy"], rows[-1]["x"])):
        a = rows[-1]
        hit = a["attempts"][-1]
        key = (a["yaw"], hit["bearing"])
        if key in seen:
            continue
        seen.add(key)
        yaw, bearing = key
        # Displacements and rotations transformed into the scanner-aligned frame.
        R = t.yaw_matrix(np.deg2rad(90 - yaw))
        basket = R @ np.r_[np.array([a["x"], t.Y + a["dy"]]) - hit["goal"][:2], 0.0]
        inspect = np.array([math.radians(hit["theta"]), 0.199999, a["extension"], 0.0])
        _, (pre, close, _) = t.grip(
            np.array([a["x"], t.Y + a["dy"], 0.0]), yaw, bearing
        )
        route = t.guard.motion.planner.plan(
            inspect, t.body.world(pre[-1])[t.LINKS[-1]][:3, 3]
        )
        assert len(route) == 2
        states = [
            ("observe", inspect),
            ("swing25", inspect * 0.75 + pre[-1] * 0.25),
            ("swing50", (inspect + pre[-1]) / 2),
            ("swing75", inspect * 0.25 + pre[-1] * 0.75),
            ("above", pre[-1]),
            ("lower", (pre[-1] + close[-1]) / 2),
            ("grasp", close[-1]),
        ]
        yield {
            "yaw": yaw,
            "bearing": bearing,
            "basket": basket,
            "index": round((180 + bearing + 90 - yaw) * 2) % 720,
            "states": states,
        }


def floor_scenarios():
    plan = json.loads(
        Path(__file__).with_name("opening_four_ball_plan.json").read_text()
    )
    for a in plan["route"]:
        q = np.asarray(a["pickup"]["approach"][-2])
        target = B @ t.guard.motion.ball_local(q) + Z
        target[2] = RADIUS
        x, y, yaw = a["pickup"]["pose"]
        xyz = t.yaw_matrix(np.deg2rad(yaw - 90)) @ target + [x, y, 0]
        assert np.linalg.norm(xyz - t.guard.field.supplies[a["ball"]]) < 1e-5
        yield a["ball"], q, target


def release_scene():
    m = t.guard.motion
    target = np.r_[B.T[:2, :2] @ np.array([0.485, 0.0]), m.ball_local(t.stow)[2]]
    q = m.catcher_route(t.stow, target)[-1]
    assert np.linalg.norm((B @ m.ball_local(q))[:2] - [0.485, 0.0]) < 1.0e-5
    return q, np.array([0.52, 0, 0])


def optics(q, configs, points, held=True):
    views = [pose(q, *config) for config in configs]
    eyes = np.array([e for e, r in views])
    axes = np.array([r for e, r in views])
    rays = points[None, :, :] - eyes[:, None, :]
    uv = rays @ axes
    inside = np.all(np.abs(uv[:, :, :2]) < uv[:, :, 2:] * FOV, axis=2)
    lengths = np.linalg.norm(rays, axis=2)
    which, idx = np.where(inside)
    ball = B @ t.guard.motion.ball_local(q) + Z if held else None
    good = inside.copy()
    if len(idx):
        depth, _ = trace(
            eyes[which],
            rays[which, idx] / lengths[which, idx, None],
            configuration(q),
            ball,
        )
        good[which, idx] = depth > lengths[which, idx] - 0.0001
    return inside, good


def configs():
    w = [
        ("wrist", (side, up, p))
        for side in (0.0, 0.04, -0.04, 0.07, -0.07)
        for up in (0.0, 0.06, 0.1)
        for p in (0, 15, 30, 45)
    ]
    return w + [
        ("fixed", (x, y, z, p, az))
        for x in (0.0, 0.12, 0.2)
        for y in (0.0, -0.15, 0.15)
        for z in (0.62, 0.66, 0.8)
        for p in (25, 35, 45, 55, 65)
        for az in (-15, 0, 15)
    ]


def evaluate():
    cs = configs()
    stats = []
    for test in basket_scenarios():
        print(test["yaw"], test["bearing"], test["basket"], flush=True)
        for stage, q in test["states"]:
            within, visible = optics(q, cs, test["basket"] + RING)
            stats.append(
                {
                    "yaw": test["yaw"],
                    "bearing": test["bearing"],
                    "stage": stage,
                    "framed": (within.sum(1) * 0.5).tolist(),
                    "arc": (visible.sum(1) * 0.5).tolist(),
                    "target": visible[:, test["index"]].tolist(),
                }
            )
    balls = []
    for name, q, point in floor_scenarios():
        # Visibility of each ball centre and the entire projected silhouette.

        for step, j in [("stow", t.stow), ("positioned", q)]:
            _inside, visible = optics(j, cs, point[None, :], False)
            sizes = []
            for c in cs:
                e, r = pose(j, *c)
                v = (point - e) @ r
                sz = 0
                if v[2] > 0 and np.all(
                    v[2] * FOV - np.abs(v[:2]) > RADIUS * np.sqrt(1 + FOV**2)
                ):
                    sz = 2 * RADIUS / v[2] * 336 / FOV[0]
                sizes.append(round(sz, 1))
            balls.append(
                {
                    "name": name,
                    "step": step,
                    "target": visible[:, 0].tolist(),
                    "pixels": sizes,
                    "point": point.tolist(),
                }
            )
    (OUT / "comparison.json").write_text(
        json.dumps({"configs": cs, "stats": stats, "balls": balls})
    )


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True, parents=True)
    init()
    evaluate()
