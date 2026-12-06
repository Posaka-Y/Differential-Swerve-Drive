"""Bake conservative LiDAR and catcher collision boxes from the Fusion visual meshes."""
import xml.etree.ElementTree as ET

import numpy as np
import trimesh

from upper_motion import DEFAULT_URDF, origin


def material_vertices(dae, prefixes):
    """Read the position indices of the requested material groups in this Fusion export."""
    positions = None
    groups = {}
    for _, node in ET.iterparse(dae):
        tag = node.tag.split("}")[-1]
        if tag == "float_array":
            if node.get("id").endswith("-positions-array"):
                positions = np.fromstring(node.text, sep=" ").reshape(-1, 3)
            node.clear()
        elif tag == "triangles":
            material = node.get("material")
            prefix = next((p for p in prefixes if material.startswith(p)), None)
            if prefix:
                inputs = node.findall("{*}input")
                stride = 1 + max(int(i.get("offset")) for i in inputs)
                vertex, = [i for i in inputs if i.get("semantic") == "VERTEX"]
                indices = np.fromstring(node.findtext("{*}p"), sep=" ", dtype=int)
                indices = indices[int(vertex.get("offset"))::stride]
                groups.setdefault(prefix, []).append(positions[np.unique(indices)])
            node.clear()
    return {prefixes[key]: np.concatenate(groups[key]) for key in prefixes}


def main():
    robot = ET.parse(DEFAULT_URDF)
    package = DEFAULT_URDF.parent.parent
    chassis_frame = origin(robot.find(".//joint[@name='_29']/origin"))
    for link, frame, materials in [
        ("139", chassis_frame, {"Hokuyo_UTM_30LX": "lidar_housing",
                                "lidar_base_10mm": "lidar_mount", "pillar_6mm_aluminium": "lidar_pillar"}),
        ("r_link_3", np.eye(4), {"fan_bracket__": "catcher_fan_bracket",
                                 "mat_10_10_aluminium_pipe__": "catcher_pipe",
                                 "mat_30mm_duct_fan__": "catcher_fan"}),
    ]:
        visual = robot.find(f".//link[@name='{link}']/visual")
        mesh = visual.find("geometry/mesh")
        dae = package / mesh.get("filename").split(f"package://{package.name}/")[1]
        visual_frame = frame @ origin(visual.find("origin"))
        boxes = {}
        for name, points in material_vertices(dae, materials).items():
            points = points * np.fromstring(mesh.get("scale", "1 1 1"), sep=" ")
            points = points @ visual_frame[:3, :3].T + visual_frame[:3, 3]
            if name == "lidar_pillar":
                for side, sign in (("left", 1), ("right", -1)):
                    boxes[f"{name}_{side}"] = points[sign * points[:, 0] > 0]
            else:
                boxes[name] = points
        for name, points in boxes.items():
            collision = robot.find(f".//link[@name='{link}']/collision[@name='{name}']/origin")
            collision_frame = origin(collision) if collision is not None else np.eye(4)
            box_frame = frame @ collision_frame
            points = points - box_frame[:3, 3] + frame[:3, 3]
            low = np.floor(points.min(axis=0) * 10000) / 10000
            high = np.ceil(points.max(axis=0) * 10000) / 10000
            box = trimesh.creation.box(extents=high-low)
            box.apply_translation((low+high)/2)
            box.apply_transform(np.linalg.inv(frame))
            box.export(dae.parent / f"{name}_collision.stl")
            print(name, low, high)


if __name__ == "__main__":
    main()
