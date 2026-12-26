# /// script
# requires-python = ">=3.12"
# dependencies = ["numpy==2.5.5", "meshoptimizer==0.2.30a0", "embreex==4.4.0.post1"]
# ///
"""Pack the Fusion export's visual meshes and joint tree, never collision proxies.

Run 'npm ci && npm run build' here. Only the files in ../static are needed at
runtime. The converter intentionally accepts just this exporter's DAE subset.
"""

import json
import math
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

import meshoptimizer as opt
import numpy as np
from embreex.mesh_construction import TriangleMesh
from embreex.rtcore_scene import EmbreeScene

HERE = Path(__file__).resolve().parent
PACKAGE = HERE.parents[2] / "exports/urdf/URDF_description"
URDF = PACKAGE / "urdf/URDF.urdf"
OUTPUT = HERE.parent / "static" / "robot.glb"


def vector(s):
    return [float(x) for x in s.split()]


def origin(element):
    """URDF extrinsic XYZ to glTF xyzw quaternion. No axis changes inside the tree."""
    r, p, y = [a / 2 for a in vector(element.get("rpy", "0 0 0"))]
    cr, cp, cy = map(math.cos, (r, p, y))
    sr, sp, sy = map(math.sin, (r, p, y))
    return {
        "translation": vector(element.get("xyz", "0 0 0")),
        "rotation": [
            sr * cp * cy - cr * sp * sy,
            cr * sp * cy + sr * cp * sy,
            cr * cp * sy - sr * sp * cy,
            cr * cp * cy + sr * sp * sy,
        ],
    }


def simplify(points, indices):
    # Weld positions before reducing hard-surface CAD. Operate per material so
    # small colored controls survive even when the chassis dominates the mesh.
    ids, remap = np.unique(indices, return_inverse=True)
    xyz = np.ascontiguousarray(points[ids])
    src = remap.ravel().astype(np.uint32)
    target = min(len(src), max(36, int(len(src) * 0.015) // 3 * 3))
    out = np.empty_like(src)
    count = opt.simplify(
        out,
        src,
        xyz,
        target_index_count=target,
        target_error=0.0007,
        options=opt.SIMPLIFY_ERROR_ABSOLUTE | opt.SIMPLIFY_PRUNE,
    )
    faces = out[:count].reshape(-1, 3)
    tri = xyz[faces]
    normal = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    length = np.linalg.norm(normal, axis=1)
    keep = length > 1e-12
    corners = faces[keep].ravel()
    normals = np.repeat(normal[keep] / length[keep, None], 3, axis=0)
    # Smooth curved faces but keep the sharp edges of plates and extrusions.
    # Cap the neighbourhood for large planar triangle fans.
    adjacent = np.argsort(corners)
    start = np.searchsorted(corners, corners, sorter=adjacent)
    total = np.zeros_like(normals)
    for i in range(32):
        ids = adjacent[np.minimum(start + i, len(corners) - 1)]
        ok = (start + i < len(corners)) & (corners[ids] == corners)
        if not ok.any():
            break
        ok &= np.einsum("ij,ij->i", normals, normals[ids]) > 0.72
        total[ok] += normals[ids[ok]]
    valid = np.linalg.norm(total, axis=1)
    normals[valid > 0] = total[valid > 0] / valid[valid > 0, None]
    return xyz[corners], normals


def geometry(path):
    """Read one baked link. Combine diffuse colors into one vertex-colored primitive."""
    with path.open("rb") as f:
        if f.read(7) == b"version":
            raise ValueError(
                f"Git LFS pointer instead of mesh, run git lfs pull for {path.name}"
            )
        f.seek(0)
        root = ET.parse(f).getroot()
    for tag in root.iter():
        tag.tag = tag.tag.split("}")[-1]
    meshes = root.findall("library_geometries/geometry/mesh")
    if (
        len(meshes) != 1
        or root.findtext("asset/up_axis") != "Z_UP"
        or float(root.find("asset/unit").get("meter")) != 1
        or any(
            node.tag != "instance_geometry"
            for node in root.findall(".//visual_scene/node/*")
        )
    ):
        raise ValueError(f"Unexpected coordinate system or geometry: {path}")
    mesh = meshes[0]
    rgb = {
        fx.get("id"): vector(fx.findtext(".//diffuse/color"))[:3]
        for fx in root.findall("library_effects/effect")
    }
    colors = {
        mat.get("id"): rgb[mat.find("instance_effect").get("url")[1:]]
        for mat in root.findall("library_materials/material")
    }
    source = mesh.find("vertices/input[@semantic='POSITION']").get("source")[1:]
    array = mesh.find(f"source[@id='{source}']/float_array")
    points = np.fromstring(array.text, dtype=np.float32, sep=" ").reshape(-1, 3)
    pieces, original = [], 0
    for group in mesh.findall("triangles"):
        if [(i.get("semantic"), i.get("offset")) for i in group.findall("input")] != [
            ("VERTEX", "0"),
            ("NORMAL", "1"),
        ]:
            raise ValueError(f"Unexpected vertex inputs: {path}")
        count = int(group.get("count"))
        indices = np.fromstring(group.findtext("p"), dtype=np.uint32, sep=" ").reshape(
            count, 3, 2
        )
        original += count
        verts, normals = simplify(points, indices[:, :, 0])
        if not len(verts):
            continue
        color = np.array(colors[group.get("material")])  # Fusion writes sRGB swatches
        linear = np.where(
            color < 0.04045, color / 12.92, ((color + 0.055) / 1.055) ** 2.4
        )
        pieces.append((verts, normals, np.broadcast_to(linear, verts.shape)))
    if not pieces:
        raise ValueError(f"No visual triangles: {path}")
    attrs = [np.concatenate(attr).astype("<f4") for attr in zip(*pieces)]
    bake_occlusion(*attrs)
    return attrs, original


def bake_occlusion(verts, normals, colors):
    """Bake only self-occlusion within a rigid link, never across a moving joint."""
    scene = EmbreeScene()
    TriangleMesh(scene, verts.reshape(-1, 3, 3))
    # Fixed Fibonacci directions, shifted by the surface normal for cosine weighting.
    samples = 32
    i = np.arange(samples)
    z = 1 - (2 * i + 1) / samples
    r = np.sqrt(1 - z * z)
    phi = i * math.pi * (3 - math.sqrt(5))
    sphere = np.column_stack((r * np.cos(phi), r * np.sin(phi), z)).astype("f")
    for start in range(0, len(verts), 16384):
        batch = slice(start, start + 16384)
        n = normals[batch]
        origins = np.repeat(verts[batch] + n * 0.00015, samples, axis=0)
        rays = (sphere[None, :, :] + n[:, None, :]).reshape(-1, 3)
        rays /= np.maximum(np.linalg.norm(rays, axis=1, keepdims=True), 1e-8)
        distance = scene.run(
            origins, rays, np.full(len(rays), 0.048, dtype="f"), query="DISTANCE"
        )
        visible = np.sqrt(distance.reshape(-1, samples) / 0.048).mean(axis=1)
        colors[batch] *= (0.23 + 0.77 * np.round(visible * 6) / 6)[:, None]


def build(folder):
    robot = ET.parse(URDF).getroot()
    # Convert Z-up to glTF Y-up once. The player undoes just this rotation
    # and aligns the CAD's forward -Y axis with the robot's +X.
    nodes = [{"name": "base_link", "rotation": [-math.sqrt(0.5), 0, 0, math.sqrt(0.5)]}]
    ids = {"base_link": 0}
    for joint in robot.findall("joint"):
        link = joint.find("child").get("link")
        ids[link] = len(nodes)
        extra = {"link": link, "motion": joint.get("type")}
        if joint.find("axis") is not None:
            extra["axis"] = vector(joint.find("axis").get("xyz"))
        nodes.append(
            {"name": joint.get("name"), "extras": extra, **origin(joint.find("origin"))}
        )
    for joint in robot.findall("joint"):
        node = nodes[ids[joint.find("parent").get("link")]]
        node.setdefault("children", []).append(ids[joint.find("child").get("link")])

    accessors, views, meshes = [], [], []
    raw = reduced = size = 0
    with (folder / "data.bin").open("wb") as stream:
        for link in robot.findall("link"):
            for visual in link.findall("visual"):
                mesh = visual.find("geometry/mesh")
                filename = mesh.get("filename").removeprefix(
                    "package://URDF_description/"
                )
                path = PACKAGE / filename
                attributes, count = geometry(path)
                raw += count
                size += path.stat().st_size
                reduced += len(attributes[0]) // 3
                print(
                    f"{link.get('name')}: {count:,} -> {len(attributes[0]) // 3:,}",
                    flush=True,
                )
                attrs = {}
                for name, values in zip(("POSITION", "NORMAL", "COLOR_0"), attributes):
                    attrs[name] = len(accessors)
                    bounds = (
                        {
                            "min": values.min(axis=0).tolist(),
                            "max": values.max(axis=0).tolist(),
                        }
                        if name == "POSITION"
                        else {}
                    )
                    accessors.append(
                        {
                            "bufferView": len(views),
                            "componentType": 5126,
                            "count": len(values),
                            "type": "VEC3",
                            **bounds,
                        }
                    )
                    views.append(
                        {
                            "buffer": 0,
                            "byteOffset": stream.tell(),
                            "byteLength": values.nbytes,
                        }
                    )
                    stream.write(values.tobytes())
                nodes[ids[link.get("name")]].setdefault("children", []).append(
                    len(nodes)
                )
                nodes.append(
                    {
                        "mesh": len(meshes),
                        "scale": vector(mesh.get("scale", "1 1 1")),
                        **origin(visual.find("origin")),
                    }
                )
                meshes.append({"primitives": [{"attributes": attrs, "material": 0}]})
        scene = {
            "asset": {"version": "2.0"},
            "scene": 0,
            "scenes": [{"nodes": [0]}],
            "nodes": nodes,
            "buffers": [{"uri": "data.bin", "byteLength": stream.tell()}],
            "bufferViews": views,
            "accessors": accessors,
            "meshes": meshes,
            "materials": [
                {
                    "pbrMetallicRoughness": {
                        "metallicFactor": 0.34,
                        "roughnessFactor": 0.42,
                    }
                }
            ],
        }
    (folder / "robot.gltf").write_text(json.dumps(scene))
    subprocess.run(
        [
            HERE / "node_modules/.bin/gltfpack",
            "-i",
            "robot.gltf",
            "-o",
            "robot.glb",
            "-kn",
            "-ke",
            "-cc",
            "-ce",
            "ext",
            "-vp",
            "15",
            "-v",
        ],
        cwd=folder,
        check=True,
    )
    OUTPUT.write_bytes((folder / "robot.glb").read_bytes())
    print(
        f"{len(meshes)} meshes, {raw:,} -> {reduced:,} triangles, {size:,} -> {OUTPUT.stat().st_size:,} bytes"
    )


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        build(Path(tmp))
