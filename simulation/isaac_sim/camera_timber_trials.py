"""Offline Trench 3 line visibility. Map geometry only, no ideal pose sent to a controller."""

import itertools

import camera_mount_study as c
import numpy as np
from arm_collision import visual_triangles
from camp_deposit_bench import FIELD
from embreex.mesh_construction import TriangleMesh
from embreex.rtcore_scene import EmbreeScene
from pxr import Usd, UsdGeom

OUT = c.ROOT / "tmp/camera-timber-1212"
EYE = np.array([-0.225, -0.300, 0.665])
BASE = [
    (40, 14, 0),
    (42, 14, 0),
    (21, 14, 0),
    (35, 14, 0),
    (45, 14, 0),
    (55, 14, 0),
    (70, 14, 0),
    (90, 0, 0),
    (90, 0, 90),
    (45, 0, 0),
    (45, 0, 90),
    (35, 0, 0),
]


def geometry():
    stage = Usd.Stage.Open(str(FIELD))
    root = stage.GetPrimAtPath("/Field/Timber")
    v, f = visual_triangles(root, UsdGeom.XformCache())
    scene = EmbreeScene()
    obj = TriangleMesh(
        scene, np.ascontiguousarray(v, np.float32), np.ascontiguousarray(f, np.int32)
    )
    names = []
    points = []
    groups = []
    widths = []
    for parent in [root, stage.GetPrimAtPath("/Field/Tape")]:
        for p in parent.GetChildren():
            n = p.GetName()
            if not (
                n.startswith("Trench3_")
                or n
                in [
                    "West",
                    "East",
                    "Bay1_North",
                    "Bay2_South",
                    "Bay1_West",
                    "Bay1_East",
                    "Bay2_West",
                    "Bay2_East",
                ]
            ):
                continue
            lo, hi = np.array(UsdGeom.Mesh(p).GetExtentAttr().Get(), float)
            axis = int(np.argmax(hi[:2] - lo[:2]))
            middle = (lo + hi) / 2
            middle[2] = hi[2]
            line = np.tile(middle, (round((hi[axis] - lo[axis]) / 0.01) + 1, 1))
            line[:, axis] = np.linspace(lo[axis], hi[axis], len(line))
            names.append(n)
            groups.append(
                "side" if axis == 0 else "tape" if n.startswith("Trench") else "end"
            )
            points.append(line)
            widths.append(
                np.tile(
                    np.eye(3)[1 - axis] * (hi[1 - axis] - lo[1 - axis]), (len(line), 1)
                )
            )
    return (
        (scene, obj),
        names,
        np.array(groups),
        np.cumsum([0] + [len(p) for p in points]),
        np.vstack(points),
        np.vstack(widths),
    )


def route():
    t = c.t
    static = np.array([3.5, t.Y, 0.0])
    goal, (_, _, lift) = t.grip(static, 90, -3)
    placed = goal.copy()
    placed[:2] += t.PLACE[:2] - static[:2]
    dock = np.array([4.318, t.Y, 90.0])
    for label, a, b, q in [
        ("approach", t.START, goal, t.stow),
        ("carry", goal, placed, lift[-1]),
        ("dock", placed, dock, t.stow),
    ]:
        for u in np.linspace(
            0, 1, int(np.ceil(np.linalg.norm(b[:2] - a[:2]) / 0.01)) + 1
        ):
            xyz = np.r_[(a * (1 - u) + b * u)[:2], 0.0]
            basket = (
                static
                if label == "approach"
                else t.PLACE
                if label == "dock"
                else static * (1 - u) + t.PLACE * u + [0, 0, 0.03]
            )
            yield label, xyz, q, basket


def basket_blocked(o, rays, b):
    # Treat the mesh basket as an opaque cylinder.
    v = o - b
    aa = (rays[:, :2] ** 2).sum(1)
    bb = rays[:, :2] @ v[:2]
    disc = bb**2 - aa * (v[:2] @ v[:2] - c.t.RIM**2)
    root = np.sqrt(np.maximum(0, disc))
    enter = np.maximum(
        (v[2] - c.t.HEIGHT) / (-rays[:, 2]), (-bb - root) / np.maximum(aa, 1.0e-12)
    )
    leave = np.minimum(v[2] / (-rays[:, 2]), (-bb + root) / np.maximum(aa, 1.0e-12))
    return (disc >= 0) & (np.maximum(enter, 0.0) <= np.minimum(leave, 1.0))


def clear(xyz, q, b, field, P):
    eye = EYE + xyz
    r = P - eye
    length = np.linalg.norm(r, axis=1)
    dirs = r / length[:, None]
    origins = np.broadcast_to(EYE, r.shape)
    d, _ = c.trace(
        origins, dirs, c.configuration(q), c.B @ c.t.guard.motion.ball_local(q) + c.Z
    )
    dw = field[0].run(
        np.ascontiguousarray(origins + xyz, np.float32),
        np.ascontiguousarray(dirs, np.float32),
        output=1,
    )["tfar"]
    return (np.minimum(d, dw) > length - 0.0001) & ~basket_blocked(eye, r, b)


def measure(xyz, q, b, geometry, angles, aperture=c.FOV):
    field, names, groups, bounds, P, widths = geometry
    good = clear(xyz, q, b, field, P)
    # Physical and pixel support for each stripe. Width is measured normal to its image line.
    bases = np.array([c.pose(None, "fixed", (*EYE, *a))[1] for a in angles])
    nlines = len(names)
    scores = np.zeros((len(angles), nlines), float)
    focal = 336 / aperture[0]
    for i, (start, end) in enumerate(itertools.pairwise(bounds)):
        ids = np.flatnonzero(good[start:end]) + start
        if len(ids) < 16:
            continue
        rays = P[ids] - xyz - EYE
        uv = rays @ bases
        z = uv[:, :, 2:]
        width = widths[ids[0]] @ bases
        tangent = np.eye(3)[0 if groups[i] == "side" else 1] @ bases
        left = uv - width[:, None, :] * 0.5
        right = uv + width[:, None, :] * 0.5
        inside = (np.abs(left[:, :, :2]) <= aperture * left[:, :, 2:]).all(2) & (
            np.abs(right[:, :, :2]) <= aperture * right[:, :, 2:]
        ).all(2)
        with np.errstate(divide="ignore", invalid="ignore"):
            w = focal * (
                right[:, :, :2] / right[:, :, 2:] - left[:, :, :2] / left[:, :, 2:]
            )
            t = tangent[:, None, :2] * z - uv[:, :, :2] * tangent[:, None, 2:]
            pix = np.abs(
                w[:, :, 0] * t[:, :, 1] - w[:, :, 1] * t[:, :, 0]
            ) / np.maximum(1.0e-9, np.linalg.norm(t, axis=2))
            uv2 = focal * uv[:, :, :2] / z
        valid = inside & (pix >= 4.0)
        step = np.linalg.norm(P[start + 1] - P[start])
        count = int(np.ceil(0.15 / step))
        continuous = np.zeros((len(angles), end - start), np.int32)
        continuous[:, ids - start] = valid
        # A run can exceed 150 mm before reaching 40 pixels.
        marked = np.diff(np.pad(continuous, ((0, 0), (1, 1))), axis=1)
        rows, first = np.where(marked == 1)
        _, last = np.where(marked == -1)
        ok = last - first - 1 >= count
        rows = rows[ok]
        first = first[ok]
        last = last[ok] - 1
        if len(rows):
            span = np.linalg.norm(
                uv2[rows, np.searchsorted(ids, last + start)]
                - uv2[rows, np.searchsorted(ids, first + start)],
                axis=1,
            )
            np.maximum.at(scores[:, i], rows, span)
    return scores


def rim_test():
    import json

    # Same uncertainty set used by the two-camera study. No need to assume
    # the basket at a known field coordinate in the localisation code.
    candidates = [("fixed", (*EYE, *angles)) for angles in BASE]
    phi = np.deg2rad(np.arange(0, 360, 30))
    offsets = np.vstack(
        ([0, 0, 0], 0.02 * np.c_[np.cos(phi), np.sin(phi), np.zeros_like(phi)])
    )
    summary = []
    bases = np.array([c.pose(None, *config)[1] for config in candidates])
    for s in c.basket_scenarios():
        points = s["basket"] + c.RING[None] + offsets[:, None, :]
        for phase, q in [("stow", c.t.stow), ("above", dict(s["states"])["above"])]:
            rays = points - EYE
            length = np.linalg.norm(rays, axis=2)
            origins = np.broadcast_to(EYE, points.shape)
            depth, _ = c.trace(
                origins.reshape(-1, 3),
                (rays / length[:, :, None]).reshape(-1, 3),
                c.configuration(q),
                c.B @ c.t.guard.motion.ball_local(q) + c.Z,
            )
            blocked = depth.reshape(length.shape) < length - 0.0001
            uv = rays.reshape(-1, 3) @ bases
            for angle in (86, 92):
                aperture = (
                    c.FOV * np.tan(np.deg2rad(angle / 2)) / np.tan(np.deg2rad(46))
                )
                seen = (
                    np.all(
                        np.abs(uv[:, :, :2]) < uv[:, :, 2:] * aperture, axis=2
                    ).reshape(len(BASE), len(offsets), -1)
                    & ~blocked
                )
                summary.append(
                    {
                        "yaw": s["yaw"],
                        "bearing": s["bearing"],
                        "phase": phase,
                        "fov": angle,
                        "min_arc": (seen.sum(2).min(1) * 0.5).tolist(),
                        "full": seen.all(2).sum(1).tolist(),
                    }
                )
    (OUT / "rim.json").write_text(json.dumps({"views": BASE, "runs": summary}))


def run():
    c.init(keep_wrist=True)
    g = geometry()
    _, names, groups, *_ = g
    OUT.mkdir(exist_ok=True, parents=True)
    rim_test()
    records = []
    vis = []
    for label, pos, q, b in route():
        records.append([label, *pos[:2]])
        vis.append(measure(pos, q, b, g, BASE))
    scores = np.array(vis)
    np.savez_compressed(
        OUT / "lines.npz",
        views=BASE,
        names=names,
        groups=groups,
        positions=np.array([r[1:] for r in records]),
        leg=[r[0] for r in records],
        score=scores,
    )
    for i, view in enumerate(BASE):
        marks = scores[:, i] >= 40
        side, end, tape = [
            marks[:, groups == g].any(1) for g in ["side", "end", "tape"]
        ]
        print(
            view,
            len(side),
            "side, end, tape, both wood, both all",
            *[
                int(mask.sum())
                for mask in [side, end, tape, side & end, side & (end | tape)]
            ],
            flush=True,
        )


if __name__ == "__main__":
    run()
