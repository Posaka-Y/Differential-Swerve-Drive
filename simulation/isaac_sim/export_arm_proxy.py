"""Bake conservative chassis height cells and moving link boxes from the pinned USD."""
from itertools import product
from pathlib import Path
import numpy as np
from pxr import Usd, UsdGeom
from arm_collision import visual_triangles
from upper_motion import DEFAULT_ASSET, DEFAULT_URDF, LINKS, UpperBody, link_paths, load_limit_profile

HERE = Path(__file__).resolve().parent
MODEL = HERE.parents[1] / "firmware/upper_body/arm_model.inc"
CELL = .02


def values(array):
    return "{" + ", ".join(f"{v:.9f}f" for v in array) + "}"


def main():
    profile = load_limit_profile(HERE / "upper_limits_2026-11-28.json", DEFAULT_URDF, DEFAULT_ASSET)
    body = UpperBody(DEFAULT_URDF, {"limit_profile": profile})
    frames = body.world(np.zeros(4))
    pivot = np.linalg.inv(frames[LINKS[1]])
    stage = Usd.Stage.Open(str(DEFAULT_ASSET))
    paths = link_paths(stage.GetDefaultPrim().GetPath())
    cache = UsdGeom.XformCache()
    boxes = []
    for index in range(len(LINKS)):
        name = LINKS[index]
        points, faces = visual_triangles(stage.GetPrimAtPath(paths[name]), cache)
        frame = pivot @ frames[name]
        tris = (points @ frame[:3, :3].T + frame[:3, 3])[faces]
        if index == 0:
            # Each cell covers the full XY bounds of every triangle it may touch.
            bins = np.floor(tris[:, :, :2] / CELL).astype(int)
            spans = np.c_[bins.min(axis=1), bins.max(axis=1)]
            unique, groups = np.unique(spans, axis=0, return_inverse=True)
            tops = np.full(len(unique), -np.inf)
            np.maximum.at(tops, groups, tris[:, :, 2].max(axis=1))
            # Cover the same conservative chassis keepouts used by the URDF guard.
            corners = np.array(list(product((-1, 1), repeat=3)))
            for box in body.chassis_keepouts.values():
                box = box.placed(pivot)
                vertices = box.center + (corners * box.half) @ box.axes.T
                cells = np.floor(vertices[:, :2] / CELL).astype(int)
                unique = np.vstack((unique, np.r_[cells.min(axis=0), cells.max(axis=0)]))
                tops = np.append(tops, vertices[:, 2].max())
            low = unique[:, :2].min(axis=0)
            high = unique[:, 2:].max(axis=0)
            heights = np.full(high - low + 1, -32768, dtype=np.int16)
            for (x, y, xx, yy), top in zip(unique, tops):
                cells = heights[x-low[0]:xx-low[0]+1, y-low[1]:yy-low[1]+1]
                np.maximum(cells, int(np.ceil(top * 1000)), out=cells)
        elif index == 1:
            lo, hi = tris.min(axis=(0,1)), tris.max(axis=(0,1))
            boxes.append("{1, " + values((lo+hi)/2) + ", " + values((hi-lo)/2) + "}")
        else:
            _, groups = np.unique(np.floor(tris.mean(axis=1) / .10), axis=0, return_inverse=True)
            for group in range(groups.max() + 1):
                vertices = tris[groups == group].reshape(-1, 3)
                a, b = vertices.min(axis=0), vertices.max(axis=0)
                # Link index selects which slides translate this box.
                boxes.append("{" + f"{index}, " + values((a+b)/2) + ", " + values((b-a)/2) + "}")
    # The compact kinematics assume vertical lift and two negative-X slides in pivot coordinates.
    for i, axis in enumerate(([0,0,1], [-1,0,0], [-1,0,0]), 2):
        np.testing.assert_allclose((pivot @ frames[LINKS[i]])[:3,:3] @ body.axes[i-1], axis, atol=1e-6)
    np.testing.assert_allclose(body.axes[0], [0,0,1], atol=1e-6)
    limits = np.vstack((body.limits, body.gripper_limits))
    tip = (pivot @ frames[LINKS[-1]])[:3,3]
    if tip[0] - limits[2:,1].sum() <= 0:
        raise ValueError("Inverse kinematics requires a positive radial branch")
    rows = ",\n".join("{" + ",".join(map(str, row)) + "}" for row in heights)
    # Nonadjacent moving links rotate together. Their separating axes are
    # fixed in the yaw frame, so each test is affine in the slide positions.
    self_pairs = []
    shifts = np.array([[0, 0, 0], [0, 0, 0], [1, 0, 0], [1, 1, 0], [1, 1, 1]])
    for first, second in body.pairs:
        if first in body.moving_proxies or second in body.fixtures:
            continue
        i, j = LINKS.index(first), LINKS.index(second)
        if i == 0:
            continue
        a, b = [body.boxes[k].placed(pivot @ frames[LINKS[k]]) for k in (i, j)]
        cross = np.cross(a.axes.T[:, None, :], b.axes.T[None, :, :]).reshape(-1, 3)
        lengths = np.linalg.norm(cross, axis=1)
        keep = lengths > 1e-8
        axes = np.vstack((a.axes.T, b.axes.T, cross[keep] / lengths[keep, None]))
        planes = []
        for axis in axes:
            span = np.abs(axis @ a.axes) @ a.half + np.abs(axis @ b.axes) @ b.half
            slopes = (shifts[j] - shifts[i]) * [axis[2], -axis[0], -axis[0]]
            planes.append(values([axis @ (b.center-a.center), *slopes, span]))
        self_pairs.append("{" + str(len(planes)) + ", {" + ", ".join(planes) + "}}")
    detailed_count = len(boxes)
    for link, proxy in body.moving_proxies.values():
        index = LINKS.index(link)
        box = proxy.placed(pivot @ frames[link])
        half = np.abs(box.axes) @ box.half
        boxes.append("{" + f"{index}, " + values(box.center) + ", " + values(half) + "}")
    content = [
        "/* Generated by simulation/isaac_sim/export_arm_proxy.py. SI units. */",
        "static const float base_to_pivot[3][4] = {" + ", ".join(map(values, pivot[:3])) + "};",
        "static const float tip_zero[3] = " + values(tip) + ";",
        "static const float limits[4][2] = {" + ", ".join(map(values, limits)) + "};",
        f"#define NX {heights.shape[0]}\n#define NY {heights.shape[1]}\n#define CELL {CELL}f",
        "static const float grid_origin[2] = " + values(low * CELL) + ";",
        "static const int16_t heights[NX][NY] = {\n" + rows + "\n};",
        "static const struct BoxPair self_pairs[] = {\n" + ",\n".join(self_pairs) + "\n};",
        f"#define DETAIL_BOX_COUNT {detailed_count}u",
        "static const struct Box boxes[] = {\n" + ",\n".join(boxes) + "\n};",
    ]
    MODEL.write_text("\n".join(content) + "\n")
    print(f"{heights.shape} height cells, {len(boxes)} moving boxes")


if __name__ == "__main__":
    main()
