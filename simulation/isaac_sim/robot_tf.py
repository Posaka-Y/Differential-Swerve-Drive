"""Map URDF frame names onto the actual USD articulation links."""

import xml.etree.ElementTree as ET

from pxr import Gf, Usd, UsdGeom, UsdPhysics


def rotation_xyzw(values):
    x, y, z, w = map(float, values)
    return Gf.Quatd(w, Gf.Vec3d(x, y, z)).GetNormalized()


class RobotFrames:
    def __init__(self, urdf, robot, articulation):
        document = ET.parse(urdf).getroot()
        links = {link.attrib["name"] for link in document.findall("link")}
        joints = document.findall("joint")
        children = {joint.find("child").attrib["link"] for joint in joints}
        if len(children) != len(joints) or len(links - children) != 1:
            raise ValueError(f"URDF does not describe a single link tree: {urdf}")
        self.root = next(iter(links - children))
        self.articulation = articulation

        usd_joints = {p.GetName(): p for p in Usd.PrimRange(robot) if p.IsA(UsdPhysics.Joint)}
        usd_kinds = {
            "fixed": UsdPhysics.FixedJoint,
            "continuous": UsdPhysics.RevoluteJoint,
            "revolute": UsdPhysics.RevoluteJoint,
            "prismatic": UsdPhysics.PrismaticJoint,
        }
        if usd_joints.keys() != {joint.attrib["name"] for joint in joints}:
            raise ValueError(f"URDF and USD joint names differ: {urdf}")

        xforms = UsdGeom.XformCache()
        stage = robot.GetStage()
        paths = {str(path): index for index, path in enumerate(articulation.link_paths[0])}
        usd_path_by_link = {}
        self.fixed, self.dynamic = [], []
        for joint in joints:
            name, kind = joint.attrib["name"], joint.attrib["type"]
            parent = joint.find("parent").attrib["link"]
            child = joint.find("child").attrib["link"]
            usd_joint = UsdPhysics.Joint(usd_joints[name])
            if kind not in usd_kinds or not usd_joints[name].IsA(usd_kinds[kind]):
                raise ValueError(f"URDF and USD joint types differ at {name}")
            parent_path, = usd_joint.GetBody0Rel().GetTargets()
            child_path, = usd_joint.GetBody1Rel().GetTargets()
            for link, path in ((parent, parent_path), (child, child_path)):
                if link not in links or usd_path_by_link.setdefault(link, path) != path:
                    raise ValueError(f"Inconsistent USD body for URDF link {link}")
            pair = (parent, child)
            if kind == "fixed":
                parent_world = xforms.GetLocalToWorldTransform(stage.GetPrimAtPath(parent_path))
                child_world = xforms.GetLocalToWorldTransform(stage.GetPrimAtPath(child_path))
                local = child_world * parent_world.GetInverse()
                self.fixed.append((*pair, local.ExtractTranslation(), local.ExtractRotationQuat()))
            else:
                self.dynamic.append((*pair, paths[str(parent_path)], paths[str(child_path)]))
        if set(usd_path_by_link) != links or len(set(usd_path_by_link.values())) != len(links):
            raise ValueError(f"URDF and USD link mapping is incomplete: {urdf}")

    def sample(self):
        rows = self.articulation.get_link_transforms()[0]
        for parent, child, parent_index, child_index in self.dynamic:
            a, b = rows[parent_index], rows[child_index]
            world_to_parent = rotation_xyzw(a[3:]).GetInverse()
            translation = world_to_parent.Transform(Gf.Vec3d(*map(float, b[:3] - a[:3])))
            rotation = world_to_parent * rotation_xyzw(b[3:])
            yield parent, child, translation, rotation
