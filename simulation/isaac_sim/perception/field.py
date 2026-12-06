"""Add a 65 mm ball and open-basket perception fixture to a robot trajectory."""

import argparse
import json
import math
from pathlib import Path

BALL_DIAMETER_M = 0.065
DEFAULT_LAYOUT = Path(__file__).resolve().parent / "layouts/ball_basket.json"


def build(trajectory, layout, destination):
    from pxr import Gf, Sdf, Usd, UsdGeom, UsdLux, UsdPhysics, UsdShade

    source = Usd.Stage.Open(str(trajectory))
    if source is None or not source.GetDefaultPrim():
        raise ValueError("Robot trajectory must have a default prim")
    if UsdGeom.GetStageMetersPerUnit(source) != 1 or UsdGeom.GetStageUpAxis(source) != UsdGeom.Tokens.z:
        raise ValueError("Field layout requires a Z-up trajectory in meters")

    stage = Usd.Stage.CreateInMemory()
    UsdGeom.SetStageUpAxis(stage, UsdGeom.Tokens.z)
    UsdGeom.SetStageMetersPerUnit(stage, 1)
    stage.SetStartTimeCode(source.GetStartTimeCode())
    stage.SetEndTimeCode(source.GetEndTimeCode())
    stage.SetTimeCodesPerSecond(source.GetTimeCodesPerSecond())
    stage.SetFramesPerSecond(source.GetFramesPerSecond())
    robot = stage.DefinePrim("/Robot")
    robot.GetReferences().AddReference(str(trajectory), source.GetDefaultPrim().GetPath())
    stage.SetDefaultPrim(robot)
    UsdGeom.Xform.Define(stage, "/Field")

    def material(name, color):
        path = f"/Field/Materials/{name}"
        surface = UsdShade.Material.Define(stage, path)
        shader = UsdShade.Shader.Define(stage, f"{path}/Surface")
        shader.CreateIdAttr("UsdPreviewSurface")
        shader.CreateInput("diffuseColor", Sdf.ValueTypeNames.Color3f).Set(Gf.Vec3f(*color))
        shader.CreateInput("roughness", Sdf.ValueTypeNames.Float).Set(0.72)
        surface.CreateSurfaceOutput().ConnectToSource(shader.ConnectableAPI(), "surface")
        return surface

    grey = material("Floor", (.33, .37, .40))
    blue = material("Basket", (.04, .22, .62))
    orange = material("Ball", (.85, .15, .006))

    def mesh(path, xyz, points, faces, surface):
        geometry = UsdGeom.Mesh.Define(stage, path)
        geometry.CreatePointsAttr([Gf.Vec3f(*p) for p in points])
        geometry.CreateFaceVertexCountsAttr([len(face) for face in faces])
        geometry.CreateFaceVertexIndicesAttr([i for face in faces for i in face])
        geometry.CreateSubdivisionSchemeAttr(UsdGeom.Tokens.none)
        geometry.AddTranslateOp().Set(Gf.Vec3d(*xyz))
        UsdShade.MaterialBindingAPI.Apply(geometry.GetPrim()).Bind(surface)
        return geometry

    def box(path, xyz, size, surface):
        cube = UsdGeom.Cube.Define(stage, path)
        cube.CreateSizeAttr(1)
        cube.AddTranslateOp().Set(Gf.Vec3d(*xyz))
        cube.AddScaleOp().Set(Gf.Vec3d(*size))
        cube.CreatePurposeAttr(UsdGeom.Tokens.guide)
        UsdPhysics.CollisionAPI.Apply(cube.GetPrim())
        hx, hy, hz = (n / 2 for n in size)
        points = [(-hx, -hy, -hz), (hx, -hy, -hz), (hx, hy, -hz), (-hx, hy, -hz),
                  (-hx, -hy, hz), (hx, -hy, hz), (hx, hy, hz), (-hx, hy, hz)]
        faces = [(3, 2, 1, 0), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5),
                 (2, 3, 7, 6), (3, 0, 4, 7)]
        mesh(path + "_RGB", xyz, points, faces, surface)

    floor = layout["floor_z_m"]
    if not math.isfinite(floor):
        raise ValueError("Floor height must be finite")
    box("/Field/Floor", (0, 0, floor - .02), (3, 3, .04), grey)
    basket = layout["basket"]
    x, y = basket["xy_m"]
    width, depth = basket["inner_size_m"]
    height, wall = basket["height_m"], basket["wall_m"]
    if (not all(map(math.isfinite, (x, y, width, depth, height, wall)))
            or min(width, depth) <= BALL_DIAMETER_M or not 0 < wall < height):
        raise ValueError("Basket needs valid dimensions and a ball-sized opening")
    UsdGeom.Xform.Define(stage, "/Field/Basket")
    box("/Field/Basket/Bottom", (x, y, floor + wall / 2), (width + 2 * wall, depth + 2 * wall, wall), blue)
    for sign, label in ((-1, "Min"), (1, "Max")):
        box(f"/Field/Basket/X{label}", (x + sign * (width + wall) / 2, y, floor + height / 2),
            (wall, depth + 2 * wall, height), blue)
        box(f"/Field/Basket/Y{label}", (x, y + sign * (depth + wall) / 2, floor + height / 2),
            (width, wall, height), blue)

    UsdGeom.Xform.Define(stage, "/Field/Balls")
    names = set()
    radius = BALL_DIAMETER_M / 2
    points, faces = sphere_mesh(radius)
    for spec in layout["balls"]:
        name = spec["name"]
        x, y = spec["xy_m"]
        if (not Sdf.Path.IsValidIdentifier(name) or name in names or not all(map(math.isfinite, (x, y)))):
            raise ValueError(f"Invalid or duplicate ball placement: {name}")
        names.add(name)
        sphere = UsdGeom.Sphere.Define(stage, f"/Field/Balls/{name}")
        sphere.CreateRadiusAttr(radius)
        xyz = (x, y, floor + radius)
        sphere.AddTranslateOp().Set(Gf.Vec3d(*xyz))
        sphere.CreatePurposeAttr(UsdGeom.Tokens.guide)
        UsdPhysics.CollisionAPI.Apply(sphere.GetPrim())
        visible = mesh(f"/Field/Balls/{name}_RGB", xyz, points, faces, orange)
        visible.CreateNormalsAttr([Gf.Vec3f(*(value / radius for value in p)) for p in points])
        visible.SetNormalsInterpolation(UsdGeom.Tokens.vertex)

    light = UsdLux.DistantLight.Define(stage, "/Field/KeyLight")
    light.CreateIntensityAttr(1500)
    light.AddRotateXYZOp().Set(Gf.Vec3f(20, -18, 0))
    fill = UsdLux.DistantLight.Define(stage, "/Field/FillLight")
    fill.CreateIntensityAttr(500)
    fill.AddRotateXYZOp().Set(Gf.Vec3f(-42, 24, 0))
    destination.parent.mkdir(parents=True, exist_ok=True)
    if not stage.GetRootLayer().Export(str(destination)):
        raise OSError(f"Could not write {destination}")


def sphere_mesh(radius, segments=48, rings=24):
    points = [(0, 0, radius)]
    for ring in range(1, rings):
        inclination = math.pi * ring / rings
        ring_radius = radius * math.sin(inclination)
        for segment in range(segments):
            angle = math.tau * segment / segments
            points.append((ring_radius * math.cos(angle), ring_radius * math.sin(angle),
                           radius * math.cos(inclination)))
    points.append((0, 0, -radius))
    faces = []
    for segment in range(segments):
        following = (segment + 1) % segments
        faces.append((0, 1 + segment, 1 + following))
        for ring in range(rings - 2):
            top = 1 + ring * segments
            bottom = top + segments
            faces.append((top + segment, bottom + segment, bottom + following, top + following))
        last = 1 + (rings - 2) * segments
        faces.append((len(points) - 1, last + following, last + segment))
    return points, faces


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trajectory", type=Path)
    parser.add_argument("--layout", type=Path, default=DEFAULT_LAYOUT)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    trajectory = args.trajectory.resolve(strict=True)
    output = args.output.resolve()
    if output.suffix != ".usda" or output == trajectory:
        parser.error("choose a separate .usda field output")
    try:
        build(trajectory, json.loads(args.layout.read_text()), output)
    except (ValueError, OSError, KeyError, TypeError) as error:
        parser.exit(1, f"{error}\n")
    print(output)


if __name__ == "__main__":
    main()
