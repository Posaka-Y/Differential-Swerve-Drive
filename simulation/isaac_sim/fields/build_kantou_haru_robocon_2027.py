"""Generate the meter-scale field from Kantou Haru Robocon 2027 Field 1.00 and Rule 2.00."""

from math import cos, sin, tau
from pathlib import Path

from pxr import Gf, Sdf, Usd, UsdGeom, UsdLux, UsdPhysics, UsdShade

from simulation.isaac_sim.perception.field import sphere_mesh

HERE = Path(__file__).resolve().parent
FIELD_NAME = "kantou_haru_robocon_2027.usda"
BASKET_NAME = "n7876_basket.usdc"
WIDTH, LENGTH = 7000, 6924
FRAME, FRAME_HEIGHT = 38, 89
TRENCH_LEFT, TRENCH_RIGHT = 1962, 5038
TRENCHES = ((5924, 6886), (3962, 4924), (2000, 2962), (38, 1000))
BALL_RADIUS = .0325
FLOOR_FRICTION = (.60, .50)

# N-7876 catalogue outer size. Bottom diameter and trim are photo estimates.
BASKET_RADIUS, BASKET_HEIGHT = .1475, .350
BASKET_BOTTOM_RADIUS = .1175
BASKET_MASS = .750


def stage_for(root, name, destination=None):
    stage = Usd.Stage.CreateNew(str(destination)) if destination else Usd.Stage.CreateInMemory()
    UsdGeom.SetStageUpAxis(stage, UsdGeom.Tokens.z)
    UsdGeom.SetStageMetersPerUnit(stage, 1)
    UsdPhysics.SetStageKilogramsPerUnit(stage, 1)
    prim = UsdGeom.Xform.Define(stage, root).GetPrim()
    prim.SetDisplayName(name)
    stage.SetDefaultPrim(prim)
    return stage


def material(stage, path, color, roughness, metallic=0):
    surface = UsdShade.Material.Define(stage, path)
    shader = UsdShade.Shader.Define(stage, f"{path}/Surface")
    shader.CreateIdAttr("UsdPreviewSurface")
    shader.CreateInput("diffuseColor", Sdf.ValueTypeNames.Color3f).Set(Gf.Vec3f(*color))
    shader.CreateInput("roughness", Sdf.ValueTypeNames.Float).Set(roughness)
    shader.CreateInput("metallic", Sdf.ValueTypeNames.Float).Set(metallic)
    shader.CreateOutput("surface", Sdf.ValueTypeNames.Token)
    surface.CreateSurfaceOutput().ConnectToSource(shader.ConnectableAPI(), "surface")
    return surface


def box(stage, path, bounds, surface, *, collision=False):
    low, high = bounds
    x0, y0, z0 = (value / 1000 for value in low)
    x1, y1, z1 = (value / 1000 for value in high)
    points = [(x, y, z) for z in (z0, z1) for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))]
    faces = ((3, 2, 1, 0), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5),
             (2, 3, 7, 6), (3, 0, 4, 7))
    prim = mesh(stage, path, points, faces).GetPrim()
    UsdShade.MaterialBindingAPI.Apply(prim).Bind(surface)
    if collision:
        UsdPhysics.CollisionAPI.Apply(prim)
        UsdPhysics.MeshCollisionAPI.Apply(prim).CreateApproximationAttr("boundingCube")
    return prim


def cylinder(stage, path, radius, height, xyz):
    shape = UsdGeom.Cylinder.Define(stage, path)
    shape.CreateAxisAttr(UsdGeom.Tokens.z)
    shape.CreateRadiusAttr(radius)
    shape.CreateHeightAttr(height)
    shape.CreateExtentAttr([Gf.Vec3f(-radius, -radius, -height / 2),
                            Gf.Vec3f(radius, radius, height / 2)])
    shape.AddTranslateOp().Set(Gf.Vec3d(*xyz))
    return shape


def mesh(stage, path, points, faces):
    geometry = UsdGeom.Mesh.Define(stage, path)
    vertices = [Gf.Vec3f(*point) for point in points]
    geometry.CreatePointsAttr(vertices)
    geometry.CreateExtentAttr(UsdGeom.PointBased.ComputeExtent(vertices))
    geometry.CreateFaceVertexCountsAttr([len(face) for face in faces])
    geometry.CreateFaceVertexIndicesAttr([i for face in faces for i in face])
    geometry.CreateSubdivisionSchemeAttr(UsdGeom.Tokens.none)
    return geometry


def radial_point(angle, z, inset=0):
    radius = BASKET_BOTTOM_RADIUS + (BASKET_RADIUS - BASKET_BOTTOM_RADIUS) * z / BASKET_HEIGHT
    radius -= inset
    return radius * cos(angle), radius * sin(angle), z


def ring(stage, path, bottom, top, surface, inset):
    count = 128
    points = [radial_point(tau * i / count, z, depth)
              for z, depth in ((bottom, 0), (bottom, inset), (top, 0), (top, inset))
              for i in range(count)]
    faces = []
    for i in range(count):
        j = (i + 1) % count
        faces.extend(((i, j, j + 2 * count, i + 2 * count),
                      (i + count, i + 3 * count, j + 3 * count, j + count),
                      (i, i + count, j + count, j),
                      (i + 2 * count, j + 2 * count, j + 3 * count, i + 3 * count)))
    UsdShade.MaterialBindingAPI.Apply(mesh(stage, path, points, faces).GetPrim()).Bind(surface)


def mesh_screen(stage, surface, bottom, top):
    # A diamond pattern with real openings so floor and balls remain visible through the sides.
    columns, rows = 120, 52
    points, faces = [], []
    for row in range(rows):
        half_height = (top - bottom) / (rows + 1)
        z = bottom + (row + 1) * half_height
        for column in range(columns):
            angle = tau * (column + .5 * (row % 2)) / columns
            half_width = tau / (2 * columns)
            corners = ((angle, z - half_height), (angle + half_width, z),
                       (angle, z + half_height), (angle - half_width, z))
            start = len(points)
            for fraction in (1, .80):
                points.extend(radial_point(angle + (a - angle) * fraction,
                                           z + (h - z) * fraction, .0015) for a, h in corners)
            for i in range(4):
                j = (i + 1) % 4
                faces.append((start + i, start + j, start + 4 + j, start + 4 + i))
    surface_mesh = mesh(stage, "/Basket/Visual/Screen", points, faces)
    surface_mesh.CreateDoubleSidedAttr(True)
    UsdShade.MaterialBindingAPI.Apply(surface_mesh.GetPrim()).Bind(surface)


def build_basket():
    stage = stage_for("/Basket", "Pearl Metal N-7876 (photo-based geometry)")
    root = stage.GetDefaultPrim()
    root.SetCustomDataByKey("source", "https://www.monotaro.com/p/0394/6350/")
    root.SetCustomDataByKey("geometryStatus", "Catalog outer dimensions; tapered base and wire geometry estimated")
    silver = material(stage, "/Basket/Materials/Silver", (.49, .51, .53), .42, .65)
    UsdGeom.Xform.Define(stage, "/Basket/Visual")
    ring(stage, "/Basket/Visual/Foot", 0, .014, silver, .004)
    ring(stage, "/Basket/Visual/Rim", .344, BASKET_HEIGHT, silver, .005)
    mesh_screen(stage, silver, .014, .344)
    disk(stage, "/Basket/Visual/Bottom", .117, (0, 0, .011), silver)

    colliders = UsdGeom.Xform.Define(stage, "/Basket/Colliders")
    colliders.CreatePurposeAttr(UsdGeom.Tokens.guide)
    colliders.CreateVisibilityAttr(UsdGeom.Tokens.invisible)
    base = cylinder(stage, "/Basket/Colliders/Bottom", .118, .012, (0, 0, .006))
    UsdPhysics.CollisionAPI.Apply(base.GetPrim())
    # Solid, convex wall sections let PhysX move the basket without closing its opening.
    count = 32
    faces = ((3, 2, 1, 0), (4, 5, 6, 7), (0, 1, 5, 4),
             (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7))
    for index in range(count):
        a, b = tau * index / count, tau * (index + 1) / count
        points = [radial_point(angle, z, inset)
                  for z in (.006, BASKET_HEIGHT)
                  for angle, inset in ((a, .005), (a, 0), (b, 0), (b, .005))]
        panel = mesh(stage, f"/Basket/Colliders/Side_{index + 1:02d}", points, faces)
        UsdPhysics.CollisionAPI.Apply(panel.GetPrim())
        UsdPhysics.MeshCollisionAPI.Apply(panel.GetPrim()).CreateApproximationAttr("convexHull")

    if not stage.GetRootLayer().Export(str(HERE / BASKET_NAME)):
        raise OSError(f"Could not export {BASKET_NAME}")


def add_basket(stage, name, x, y):
    basket = UsdGeom.Xform.Define(stage, f"/Field/Baskets/{name}")
    prim = basket.GetPrim()
    prim.GetReferences().AddReference(f"./{BASKET_NAME}")
    basket.AddTranslateOp().Set(Gf.Vec3d(x / 1000, y / 1000, 0))
    UsdPhysics.RigidBodyAPI.Apply(prim)
    UsdPhysics.MassAPI.Apply(prim).CreateMassAttr(BASKET_MASS)


def disk(stage, path, radius, xyz, surface):
    count = 48
    points = [(radius * cos(tau * index / count), radius * sin(tau * index / count), 0)
              for index in range(count)]
    geometry = mesh(stage, path, points, [tuple(range(count))])
    geometry.AddTranslateOp().Set(Gf.Vec3d(*xyz))
    UsdShade.MaterialBindingAPI.Apply(geometry.GetPrim()).Bind(surface)


def add_supply(stage, name, xyz, surface, ball_points, ball_faces):
    ball = UsdGeom.Xform.Define(stage, f"/Field/Supplies/{name}")
    ball.AddTranslateOp().Set(Gf.Vec3d(*xyz, BALL_RADIUS))
    UsdPhysics.RigidBodyAPI.Apply(ball.GetPrim())
    UsdPhysics.MassAPI.Apply(ball.GetPrim()).CreateMassAttr(.030)
    collider = UsdGeom.Sphere.Define(stage, ball.GetPath().AppendChild("Collider"))
    collider.CreateRadiusAttr(BALL_RADIUS)
    collider.CreatePurposeAttr(UsdGeom.Tokens.guide)
    collider.CreateVisibilityAttr(UsdGeom.Tokens.invisible)
    UsdPhysics.CollisionAPI.Apply(collider.GetPrim())
    visual = mesh(stage, ball.GetPath().AppendChild("Visual"), ball_points, ball_faces)
    visual.CreateNormalsAttr([Gf.Vec3f(*(value / BALL_RADIUS for value in point)) for point in ball_points])
    visual.SetNormalsInterpolation(UsdGeom.Tokens.vertex)
    UsdShade.MaterialBindingAPI.Apply(visual.GetPrim()).Bind(surface)


def add_field(stage):
    path = "/Field"
    floor = material(stage, f"{path}/Materials/Lonleum", (.065, .20, .055), .82)
    wood = material(stage, f"{path}/Materials/Wood", (.43, .26, .12), .80)
    white = material(stage, f"{path}/Materials/White", (.88, .88, .86), .70)
    red = material(stage, f"{path}/Materials/Red", (.58, .025, .020), .65)
    blue = material(stage, f"{path}/Materials/Blue", (.020, .075, .40), .65)

    floor_prim = box(stage, f"{path}/Floor", ((0, 0, -20), (WIDTH, LENGTH, 0)),
                     floor, collision=True)
    contact = UsdShade.Material.Define(stage, f"{path}/Materials/LonleumContact")
    contact.GetPrim().SetCustomDataByKey("calibration", "Provisional simulation values")
    physics_material = UsdPhysics.MaterialAPI.Apply(contact.GetPrim())
    physics_material.CreateStaticFrictionAttr(FLOOR_FRICTION[0])
    physics_material.CreateDynamicFrictionAttr(FLOOR_FRICTION[1])
    physics_material.CreateRestitutionAttr(0)
    UsdShade.MaterialBindingAPI(floor_prim).Bind(contact, materialPurpose="physics")

    def frame(name, x0, y0, x1, y1):
        box(stage, f"{path}/Timber/{name}", ((x0, y0, 0), (x1, y1, FRAME_HEIGHT)),
            wood, collision=True)

    def tape(name, x0, y0, x1, y1, surface):
        box(stage, f"{path}/Tape/{name}", ((x0, y0, 0), (x1, y1, .3)), surface)

    def zone(name, x, y, size, surface):
        tape(f"{name}_South", x, y, x + size, y + FRAME, surface)
        tape(f"{name}_North", x, y + size - FRAME, x + size, y + size, surface)
        tape(f"{name}_West", x, y + FRAME, x + FRAME, y + size - FRAME, surface)
        tape(f"{name}_East", x + size - FRAME, y + FRAME, x + size, y + size - FRAME, surface)

    for group in ("Timber", "Tape", "Plants", "Supplies", "Baskets"):
        UsdGeom.Xform.Define(stage, f"{path}/{group}")

    frame("West", 0, FRAME, FRAME, LENGTH - FRAME)
    frame("East", WIDTH - FRAME, FRAME, WIDTH, LENGTH - FRAME)
    frame("South", 0, 0, WIDTH, FRAME)
    frame("North", 0, LENGTH - FRAME, WIDTH, LENGTH)
    for bay, (y0, y1) in enumerate(zip((1000, 2962, 4924), (2000, 3962, 5924)), 1):
        frame(f"Bay{bay}_South", TRENCH_LEFT, y0, TRENCH_RIGHT, y0 + FRAME)
        frame(f"Bay{bay}_North", TRENCH_LEFT, y1 - FRAME, TRENCH_RIGHT, y1)
        frame(f"Bay{bay}_West", TRENCH_LEFT, y0 + FRAME, TRENCH_LEFT + FRAME, y1 - FRAME)
        frame(f"Bay{bay}_East", TRENCH_RIGHT - FRAME, y0 + FRAME, TRENCH_RIGHT, y1 - FRAME)

    tape_left_edges = (TRENCH_LEFT, TRENCH_LEFT + 400 - FRAME, WIDTH / 2 - FRAME / 2,
                       TRENCH_RIGHT - 400, TRENCH_RIGHT - FRAME)
    for number, (y0, y1) in enumerate(TRENCHES, 1):
        for name, x in zip(("West", "RedHead", "Center", "BlueHead", "East"), tape_left_edges):
            tape(f"Trench{number}_{name}", x, y0, x + FRAME, y1, white)
        add_basket(stage, f"Front{number}", WIDTH / 2, (y0 + y1) / 2)

    # Plan detail A: first column 150 mm inside the side frame. Corner plants
    # belong to both a horizontal row and the vertical column.
    red_plant_x = [FRAME + 150 + 300 * column for column in range(4)]
    plant_xy = [(x, y) for y in (2862, 4062) for x in red_plant_x]
    plant_xy.extend((red_plant_x[-1], y) for y in range(3012, 4062, 150))
    ball_points, ball_faces = sphere_mesh(BALL_RADIUS, segments=20, rings=10)
    for team, surface, start_x, base_x in (("Red", red, FRAME, TRENCH_LEFT - 350),
                                          ("Blue", blue, WIDTH - FRAME - 700, TRENCH_RIGHT)):
        zone(f"{team}Start", start_x, 3112, 700, surface)
        zone(f"{team}Base", base_x, 3287, 350, white)
        add_basket(stage, f"{team}Camp", base_x + 175, LENGTH / 2)
        for index, (red_x, y) in enumerate(plant_xy, 1):
            x = red_x if team == "Red" else WIDTH - red_x
            name = f"{team}{index:02d}"
            xy = x / 1000, y / 1000
            disk(stage, f"{path}/Plants/{name}", .010, (*xy, .0002), white)
            add_supply(stage, name, xy, surface, ball_points, ball_faces)


def build_field(destination):
    stage = stage_for("/Field", "Kantou Haru Robocon 2027", destination)
    stage.GetRootLayer().customLayerData = {
        "fieldDrawing": "KantouHaruRobocon_2027_Field_1.00.pdf",
        "rulebook": "KantouHaruRobocon_2027_Rule_2.00.pdf",
        "coordinates": "Plan lower-left outer corner. +X right toward blue; +Y toward Trench 1; Z=0 playing surface.",
    }
    add_field(stage)
    # These top-level prims are for opening the field as a standalone scene.
    physics = UsdPhysics.Scene.Define(stage, "/PhysicsScene")
    physics.CreateGravityDirectionAttr(Gf.Vec3f(0, 0, -1))
    physics.CreateGravityMagnitudeAttr(9.81)
    sun = UsdLux.DistantLight.Define(stage, "/Sun")
    sun.CreateIntensityAttr(1700)
    sun.CreateAngleAttr(4)
    sun.AddRotateXYZOp().Set(Gf.Vec3f(25, -25, 0))
    sky = UsdLux.DomeLight.Define(stage, "/Fill")
    sky.CreateIntensityAttr(300)
    camera = UsdGeom.Camera.Define(stage, "/PlanCamera")
    camera.CreateProjectionAttr(UsdGeom.Tokens.orthographic)
    camera.CreateHorizontalApertureAttr(80)
    camera.CreateVerticalApertureAttr(80)
    camera.AddTranslateOp().Set(Gf.Vec3d(WIDTH / 2000, LENGTH / 2000, 10))
    stage.GetRootLayer().Save()


def main():
    build_basket()
    build_field(HERE / FIELD_NAME)


if __name__ == "__main__":
    main()
