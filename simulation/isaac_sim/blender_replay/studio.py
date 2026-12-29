"""Build the Blender sets from CAD, preserving the physical link hierarchy (metres)."""

import json
import math
from pathlib import Path

import bpy
import numpy as np
from mathutils import Matrix, Vector


def linear(hexcolor):
    c = np.array(list(bytes.fromhex(hexcolor)), dtype=float) / 255
    return tuple(np.where(c > 0.04045, ((c + 0.055) / 1.055) ** 2.4, c / 12.92)) + (1.0,)


def surface(name, rgb, metal=0.0, rough=0.40, glow=0.0, tooth=0.0):
    existing = bpy.data.materials.get(name)
    if existing:
        return existing
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    color = linear(rgb)
    m.diffuse_color = color
    bsdf = m.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = color
    bsdf.inputs["Metallic"].default_value = metal
    bsdf.inputs["Roughness"].default_value = rough
    if name.startswith(("Floor", "Grid", "Ticks", "Lonleum")):
        bsdf.inputs["Specular IOR Level"].default_value = 0.14
    if name.startswith(("Trace", "Target", "Origin")):
        bsdf.inputs["Specular IOR Level"].default_value = 0.0
        bsdf.inputs["Base Color"].default_value = (0.0, 0.0, 0.0, 1.0)
    if glow:
        bsdf.inputs["Emission Color"].default_value = color
        bsdf.inputs["Emission Strength"].default_value = glow
    if tooth:
        nodes, links = m.node_tree.nodes, m.node_tree.links
        space = nodes.new("ShaderNodeTexCoord")
        noise = nodes.new("ShaderNodeTexNoise")
        noise.inputs["Scale"].default_value = tooth
        noise.inputs["Detail"].default_value = 2.0
        noise.inputs["Roughness"].default_value = 0.64
        bump = nodes.new("ShaderNodeBump")
        bump.inputs["Strength"].default_value = 0.17
        bump.inputs["Distance"].default_value = 0.000065
        links.new(space.outputs["Object"], noise.inputs["Vector"])
        links.new(noise.outputs["Fac"], bump.inputs["Height"])
        links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
        space.location = (-940, -360)
        noise.location = (-720, -360)
        bump.location = (-430, -360)
    return m


def finish(key, item):
    name, rgb = item
    name = name.lower()
    r, g, b = (np.array(rgb) ** (1 / 2.2) * 255).round()
    if "utm_30lx" in name and b > 185:
        return surface("LiDAR | graphite", "212a34", 0.37, 0.27)
    if "lens_glass" in name:
        return surface("Lens | coated", "1a4652", 0.65, 0.11)
    if "80xl_belt" in name or name == "wheel" or ("omni_wheel" in key and r < 120):
        return surface("Tread | elastomer", "1d2027", 0.01, 0.68, tooth=730)
    if g > 225 and b > 185 and r < 120:
        return surface("Printed | turquoise", "05bebd", 0.08, 0.34)
    if "pla_white" in name or "connector" in name and r > 230:
        return surface("Printed | ceramic white", "ebf1ec", 0.025, 0.34)
    if "lipo" in name or "ds3225" in name:
        return surface("Pack | black wrap", "232e38", 0.24, 0.37)
    if "fr4" in name or "pcb" in name or g > 100 and g > r * 1.6 and g > b * 1.15:
        return surface("PCB | solder mask", "11705e", 0.32, 0.34)
    if r < 60 and b > 130 and b > g * 1.3:
        return surface("PCB | blue", "124272", 0.25, 0.38)
    if r > 115 and g < r * 0.49 and b < r * 0.5:
        return surface("Wire | signal red", "e4352a", 0.10, 0.36)
    if "contact" in name or (r > 135 and g > 85 and b < 0.77 * r):
        return surface("Contact | brass", "d8a353", 0.79, 0.27)
    if max(r, g, b) <= 48:
        return surface("Anodized | black", "18212c", 0.34, 0.42)
    if max(r, g, b) <= 112:
        return surface("Graphite | satin", "364150", 0.46, 0.32)
    if "iso_" in name or r == 159 or "bearing" in name:
        return surface("Fasteners | stainless", "aab7c6", 0.83, 0.255)
    if r >= 230:
        return surface("Frame | aluminium", "dde4ea", 0.70, 0.295)
    if min(r, g, b) < 105:
        return surface("Electronics | coated", "293341", 0.31, 0.37)
    return surface("Hardware | titanium", "9aabba", 0.69, 0.31)


def group(name):
    c = bpy.data.collections.new(name)
    bpy.context.scene.collection.children.link(c)
    return c


def obj(name, data, target, parent=None):
    o = bpy.data.objects.new(name, data)
    target.objects.link(o)
    if parent:
        o.parent = parent
    if data is None:
        o.empty_display_type = "PLAIN_AXES"
        o.empty_display_size = 0.022
    return o


def mesh_object(name, target, verts, faces, materials, slots=None, parent=None, smooth=False):
    mesh = bpy.data.meshes.new(name)
    points = np.ascontiguousarray(verts, dtype=np.float32)
    faces = np.ascontiguousarray(faces, dtype=np.int32)
    mesh.vertices.add(len(points))
    mesh.vertices.foreach_set("co", points.ravel())
    mesh.loops.add(faces.size)
    mesh.loops.foreach_set("vertex_index", faces.ravel())
    mesh.polygons.add(len(faces))
    mesh.polygons.foreach_set("loop_start", np.arange(0, faces.size, faces.shape[1], dtype=np.int32))
    distinct = list(dict.fromkeys(materials))
    for mat in distinct:
        mesh.materials.append(mat)
    if slots is not None:
        table = np.array([distinct.index(mat) for mat in materials], dtype=np.int32)
        mesh.polygons.foreach_set("material_index", table[slots])
    if smooth:
        mesh.polygons.foreach_set("use_smooth", np.ones(len(faces), dtype=bool))
    mesh.update(calc_edges=True)
    if smooth:
        mesh.set_sharp_from_angle(angle=math.radians(32.0))
    return obj(name, mesh, target, parent)


def robot(folder, variant):
    frames = json.loads((folder / (variant + ".json")).read_text())
    collection = group("01 / Differential swerve")
    parts = {"root": obj("Robot", None, collection)}
    for k, link in frames.items():
        data = np.load(folder / f"{variant}-{k}.npz")
        parts[k] = mesh_object(
            k,
            collection,
            data["v"],
            data["f"],
            [finish(k, m) for m in link["materials"]],
            data["m"],
            smooth=True,
        )
        data.close()
    for k, link in frames.items():
        mount = obj("Pivot / " + k, None, collection, parts[link["parent"]])
        mount.matrix_basis = Matrix(link["rest"])
        parts[k].parent = mount
        parts[k]["axis"] = link["axis"]
        parts[k]["slide"] = link["slide"]
    return parts["root"]


def box(name, low, high, material, target, bevel=0.0, parent=None):
    a, b = np.array(low), np.array(high)
    verts = [
        (x, y, z) for z in (a[2], b[2]) for x, y in ((a[0], a[1]), (b[0], a[1]), (b[0], b[1]), (a[0], b[1]))
    ]
    faces = [(3, 2, 1, 0), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]
    o = mesh_object(name, target, verts, faces, [material], parent=parent)
    if bevel:
        m = o.modifiers.new("Edge radius", "BEVEL")
        m.width = bevel
        m.segments = 3
        m.harden_normals = True
    return o


def lines(name, segments, width, mat, coll, z=0.0):
    c = bpy.data.curves.new(name, "CURVE")
    c.dimensions = "3D"
    c.resolution_u = 1
    c.bevel_depth = width / 2
    c.bevel_resolution = 2
    c.use_fill_caps = True
    for seg in segments:
        coords = np.asarray(seg)
        if coords.shape[1] == 2:
            coords = np.column_stack((coords, np.full(len(coords), z)))
        s = c.splines.new("POLY")
        s.points.add(len(coords) - 1)
        s.points.foreach_set("co", np.c_[coords, np.ones(len(coords))].astype(np.float32).ravel())
    c.materials.append(mat)
    o = obj(name, c, coll)
    o.visible_shadow = False
    o.visible_diffuse = False
    return o


def floor():
    coll = group("02 / Test floor")
    box(
        "Floor",
        (-32, -32, -0.08),
        (32, 32, 0),
        surface("Floor | navy", "111e2e", 0.03, 0.76, tooth=270),
        coll,
    )
    grid, ticks = [], []
    for i in range(-24, 25):
        v = i * 0.5
        grid.extend([[(v, -12), (v, 12)], [(-12, v), (12, v)]])
        if -6 <= v <= 2:
            for y in np.arange(-3.0, 3.01, 0.5):
                ticks.extend([[(v - 0.016, y), (v + 0.016, y)], [(v, y - 0.016), (v, y + 0.016)]])
    lines("Grid / 500 mm", grid, 0.0021, surface("Grid", "263746", 0.0, 0.68, 0.05), coll, -0.00015)
    lines("Cross ticks", ticks, 0.0032, surface("Ticks", "475e6e", 0.0, 0.68, 0.10), coll, 0.0001)


def stage_path(plan, positions, stop):
    coll = group("03 / Trajectories")
    chalk = surface("Target | dotted", "a8c3d7", 0.0, 0.45, 1.0)
    cyan = surface("Trace | cyan", "00ded3", 0.0, 0.3, 1.55)
    amber = surface("Trace | amber", "ff8f15", 0.0, 0.38, 1.7)
    hint = surface("Origin | cold white", "c7e9ef", 0.0, 0.36, 1.25)
    length = np.r_[0, np.cumsum(np.linalg.norm(np.diff(plan, axis=0), axis=1))]

    def sample(d):
        return np.column_stack([np.interp(d, length, a) for a in plan.T])

    dashed = [sample(np.linspace(d, min(d + 0.068, length[-1]), 6)) for d in np.arange(0, length[-1], 0.112)]
    target = lines("Planned path", dashed, 0.014, chalk, coll)
    target.scale.z = 0.1
    target.location.z = 0.00052
    arc = np.linspace(0, math.tau, 161)
    ring = np.column_stack((np.cos(arc), np.sin(arc)))
    mark = lines("Start / return", [ring * 0.119, ring * 0.055], 0.009, hint, coll, 0.001)
    mark.scale.z = 0.45
    p = np.asarray(positions)
    # Use an arc-length spline to draw the recorded ground track as the robot moves.
    trace = lines("Driven path", [p], 0.036, amber if stop else cyan, coll)
    trace.scale.z = 0.07
    trace.location.z = 0.00175
    trace.data.bevel_factor_mapping_end = "SPLINE"
    return trace


def field(folder):
    coll = group("02 / Kantou Haru Robocon 2027")
    mats = {
        "Wood": surface("Timber", "b98956", 0.02, 0.57, tooth=290),
        "Lonleum": surface("Lonleum | green", "267356", 0.01, 0.57, tooth=410),
        "White": surface("Line | white", "e2e8df", 0.01, 0.55),
        "Red": surface("Line | red", "cc342d", 0.05, 0.45),
        "Blue": surface("Line | blue", "2663c6", 0.04, 0.42),
    }
    silver = surface("Basket | satin silver", "c0cbd4", 0.67, 0.31)
    red = surface("Supply | vermilion", "f62222", 0.02, 0.32, tooth=2200)
    blue = surface("Supply | blue", "1050be", 0.02, 0.32, tooth=2200)
    baskets = {}
    for path, low, high, slot in json.loads((folder / "field.json").read_text()):
        pt = (np.array(low) + np.array(high)) * 0.5
        if path.startswith("Supplies/"):
            path = path.removesuffix("/Visual")
            if not baskets.get("ball"):
                bpy.ops.mesh.primitive_uv_sphere_add(segments=64, ring_count=32, radius=0.0325)
                o = bpy.context.object
                o.name = path
                bpy.context.collection.objects.unlink(o)
                coll.objects.link(o)
                for face in o.data.polygons:
                    face.use_smooth = True
                o.data.materials.append(red)
                baskets["ball"] = o.data
            else:
                o = obj(path, baskets["ball"], coll)
            o.material_slots[0].link = "OBJECT"
            o.material_slots[0].material = red if "Red" in path else blue
            o.location = pt
        elif path.startswith("Plants/"):
            phi = np.linspace(0, math.tau, 48, endpoint=False)
            vertices = np.c_[0.010 * np.cos(phi), 0.010 * np.sin(phi), np.zeros(len(phi))]
            mesh_object(path, coll, vertices, [range(len(phi))], [mats["White"]]).location = pt
        elif path.startswith("Baskets/"):
            base = obj(path, None, coll)
            base.location = pt
            for part in ("Bottom", "Foot", "Screen", "Rim"):
                if part not in baskets:
                    with np.load(folder / ("basket-" + part + ".npz")) as mesh:
                        o = mesh_object(
                            path + " / " + part,
                            coll,
                            mesh["v"],
                            mesh["f"],
                            [silver],
                            parent=base,
                            smooth=(part not in ("Bottom", "Screen")),
                        )
                        baskets[part] = o.data
                else:
                    o = obj(path + " / " + part, baskets[part], coll, base)
                if part in ("Foot", "Rim"):
                    mod = o.modifiers.new("Rolled rim", "BEVEL")
                    mod.width, mod.segments = 0.00055, 3
        else:
            box(path, low, high, mats[slot], coll, 0.0016 if slot == "Wood" else 0)
    box(
        "Backdrop",
        (-40, -40, -0.15),
        (40, 40, -0.025),
        surface("Hall | charcoal", "1d2d40", 0.08, 0.65),
        coll,
    )


def aim(o, at):
    o.rotation_euler = (Vector(at) - o.location).to_track_quat("-Z", "Y").to_euler()


def studio(variant):
    scene = bpy.context.scene
    scene.world = bpy.data.worlds.new("Soft ambient")
    scene.world.use_nodes = True
    bg = scene.world.node_tree.nodes.get("Background")
    bg.inputs[0].default_value = (0.32, 0.43, 0.60, 1)
    bg.inputs[1].default_value = 0.44
    lightset = group("04 / Studio")

    def area(name, xyz, point, size, size_y, power, rgb):
        data = bpy.data.lights.new(name, "AREA")
        data.energy = power
        data.shape = "RECTANGLE"
        data.size, data.size_y = size, size_y
        data.color = rgb
        o = obj(name, data, lightset)
        o.location = xyz
        aim(o, point)

    if variant == "drive":
        area("Key softbox", (0, -2.8, 4.7), (-1.7, 0, 0.16), 5.0, 2.5, 400, (1.0, 0.92, 0.82))
        area("North strip", (-2.1, 2.35, 2.8), (-2.1, 0, 0.16), 5.6, 0.66, 335, (0.55, 0.82, 1.0))
        area("Left strip", (-5.4, -1, 2.2), (-2.0, 0, 0.14), 1.6, 2.6, 225, (0.72, 0.89, 1.0))
        area("Kicker", (2, 0.62, 1.35), (0, 0, 0.21), 0.55, 1.65, 78, (0.45, 0.91, 1.0))
    else:
        area("Daylight", (-0.8, 1.1, 4.5), (1.0, 3.0, 0), 3.4, 3.3, 375, (1.0, 0.94, 0.87))
        area("North strip", (1, 6.3, 3.0), (1.45, 3.22, 0), 3.5, 1.0, 255, (0.74, 0.89, 1.0))
        area("West fill", (4.0, 2.9, 2.2), (1.3, 3.0, 0.25), 1.75, 2.9, 165, (0.84, 0.9, 1.0))
        area("Far half", (5, 3.4, 6.1), (5, 3.4, 0), 5.1, 4.2, 370, (0.8, 0.9, 1.0))
    camera = bpy.data.cameras.new("Lens")
    camera.clip_start = 0.008
    camera.clip_end = 150.0
    scene.camera = obj("Camera", camera, lightset)
    scene.view_settings.view_transform = "AgX"
    scene.view_settings.look = "AgX - Medium High Contrast"
    scene.view_settings.exposure = -0.25
    scene.render.engine = "CYCLES"
    scene.cycles.samples = 16
    scene.cycles.use_adaptive_sampling = True
    scene.cycles.adaptive_threshold = 0.045
    scene.cycles.use_denoising = True
    scene.cycles.denoising_use_gpu = False
    scene.cycles.max_bounces = 4
    scene.cycles.diffuse_bounces = 2
    scene.cycles.glossy_bounces = 2
    scene.cycles.caustics_reflective = False
    scene.cycles.caustics_refractive = False
    scene.cycles.sample_clamp_indirect = 3.5
    scene.cycles.use_animated_seed = False
    scene.render.use_persistent_data = True
    scene.render.resolution_x = 1920
    scene.render.resolution_y = 1080
    scene.render.resolution_percentage = 100
    scene.render.fps = 30
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    scene.render.image_settings.compression = 15
    scene.render.film_transparent = False
    scene.render.use_motion_blur = False
    scene.render.motion_blur_shutter = 0.32
    scene.render.use_file_extension = True
    scene.render.use_overwrite = True
    scene.unit_settings.system = "METRIC"
    scene.unit_settings.length_unit = "MILLIMETERS"


def build(work, variant):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    folder = work / "meshes"
    robot(folder, variant)
    if variant == "drive":
        floor()
    else:
        field(folder)
    studio(variant)
    bpy.context.preferences.filepaths.save_version = 0
    bpy.ops.wm.save_as_mainfile(filepath=str(work / f"rig-{variant}.blend"), compress=False)


if __name__ == "__main__":
    import sys

    work, variant = sys.argv[sys.argv.index("--") + 1 :]
    build(Path(work).resolve(), variant)
