"""Create keyframed Blender replays and render frames without accessing the simulator."""

import argparse
import math
import sys
from pathlib import Path

import bpy
import numpy as np
from mathutils import Quaternion, Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
from story import FPS, PUSH_VIEW, SHOTS
from studio import aim, stage_path


def lens(cam, target, az, elev, width, focal=55.0, shift=(0.0, 0.0), focus=None, fstop=5.6):
    """Angle about +Z, elevation from floor, and frame width at the target, in metres."""
    az, elev = np.radians((az, elev))
    offset = Vector((math.cos(az) * math.cos(elev), math.sin(az) * math.cos(elev), math.sin(elev)))
    if focal == 0:
        cam.data.type = "ORTHO"
        cam.data.ortho_scale = width
        distance = 9.0
    else:
        cam.data.type = "PERSP"
        cam.data.lens = focal
        distance = width * focal / cam.data.sensor_width
    cam.data.shift_x, cam.data.shift_y = shift
    cam.location = Vector(target) + offset * distance
    previous = cam.rotation_euler.copy()
    aim(cam, target)
    cam.rotation_euler.make_compatible(previous)
    cam.data.dof.use_dof = focus is not None
    if focus is not None:
        cam.data.dof.focus_distance = (cam.location - Vector(focus)).dot(offset)
        cam.data.dof.aperture_fstop = fstop


def camera(cam, view, raw, u, t):
    x, y, _z, yaw = raw["root"]
    if view == "portrait":
        lens(cam, (x, y, 0.274), -51 + 26 * u, 23 + 4 * u, 1.81 - 0.11 * u, 58.0, (-0.194, 0.0))
    elif view == "module":
        tx = x + 0.135 * math.sin(yaw) - 0.234 * math.cos(yaw)
        ty = y - 0.234 * math.sin(yaw) - 0.135 * math.cos(yaw)
        lens(
            cam,
            (tx, ty, 0.062),
            -94 + 37 * u,
            9 + 7 * u,
            0.355 + 0.085 * u,
            72.0,
            (-0.10, 0.01),
            (tx, ty - 0.017, 0.06),
            9.0,
        )
    elif view == "course":
        lens(cam, (-2.125, 0.0, 0.153), -90, 55, 5.91, 0.0)
    elif view == "track":
        lens(cam, (x - 0.045, y, 0.258), -48 + 14 * u, 29 + 6 * u, 1.87 + 0.18 * u, 56.0, (0.185, 0.0))
    elif view == "clear":
        lens(cam, *PUSH_VIEW)
    elif view == "sweep":
        lens(
            cam,
            (0.55 * x + 0.45 * 1.15, 0.45 * y + 0.55 * 3.1, 0.24),
            -60 - 17 * u,
            56 - 9 * u,
            3.14 - 0.42 * u,
            63.0,
        )
    elif view == "pickup":
        target = (1.187, 2.87, 0.228)
        lens(cam, target, -139 - 19 * u, 26 - 10 * u, 1.14, 62.0, (0.028, 0.0), (1.088, 2.862, 0.16), 8.0)
    elif view == "lift":
        lens(cam, (1.47, 2.977, 0.302), -164 - 16 * u, 46 - 11 * u, 2.04, 59.0)
    elif view == "basket":
        lens(
            cam,
            (1.74, 3.45, 0.249),
            46 - 16 * u,
            30 + 7 * u,
            1.18,
            69.0,
            (-0.045, 0.0),
            (1.771, 3.477, 0.251),
            8.0,
        )
    elif view == "overview":
        lens(cam, (1.465, 3.153, 0.242), -151 - 38 * u, 57 - 16 * u, 2.23, 57.0)
    elif view == "red09":
        lens(cam, (1.777, 3.46, 0.257), 93 + 4 * u, 56 + 4 * u, 1.02, 65.0)
    elif view == "third":
        lens(cam, (1.45, 3.215, 0.265), 122 - 22 * u, 49 - 10 * u, 2.05, 56.0)
    elif view == "red10":
        lens(cam, (1.773, 3.444, 0.235), 39 + 14 * u, 52 - 12 * u, 1.055, 62.0)
    elif view == "around":
        lens(cam, (1.255, 3.134, 0.182), -89 + 9 * u, 55 + 5 * math.cos(math.pi * u), 2.68, 61.0)
    elif view == "red11":
        lens(cam, (1.765, 3.425, 0.275), 80 + 13 * u, 52 + 11 * u, 1.19, 64.0)
    elif view == "finale":
        lens(cam, (1.78, 3.475, 0.125), 90, 84 + 4 * u, 0.876 - 0.073 * u, 0.0, (-0.192, 0.0))
    else:
        raise KeyError(view)


def lookup(data, time):
    times = data["t"]
    if time < times[0] or time > times[-1] + 1e-6:
        raise ValueError(f"time {time} outside source {times[0]}..{times[-1]}")
    j = int(np.clip(np.searchsorted(times, time), 1, len(times) - 1))
    i = j - 1
    w = (time - times[i]) / (times[j] - times[i])
    return {k: v[i] * (1 - w) + v[j] * w for k, v in data.items() if k not in ("t", "plan")}


def put_pose(raw, cam, view, u, t, key=None):
    def mark(o, name, index=-1):
        if key is not None:
            o.keyframe_insert(data_path=name, index=index, frame=key)

    objects = bpy.data.objects
    base = objects["Robot"]
    base.location = raw["root"][:3]
    base.rotation_euler.z = raw["root"][3]
    mark(base, "location")
    mark(base, "rotation_euler", 2)
    for label, value in raw.items():
        if label not in objects:
            continue
        o = objects[label]
        axis = np.array(o["axis"])
        idx = int(np.argmax(abs(axis)))
        if not math.isclose(abs(axis[idx]), 1.0, abs_tol=1e-6):
            raise ValueError(label)
        if o["slide"]:
            o.location = axis * value
            mark(o, "location", idx)
        else:
            o.rotation_euler[idx] = value * axis[idx]
            mark(o, "rotation_euler", idx)
    if "balls" in raw:
        for i, p in enumerate(raw["balls"]):
            ball = objects[f"Supplies/Red{i + 1:02d}"]
            ball.location = p
            mark(ball, "location")
        xyz = raw["basket"]
        basket = objects["Baskets/RedCamp"]
        basket.location = xyz[:3]
        basket.rotation_mode = "QUATERNION"
        basket.rotation_quaternion = Quaternion((xyz[-1], *xyz[3:6])).normalized()
        mark(basket, "location")
        mark(basket, "rotation_quaternion")
    camera(cam, view, raw, u, t)
    mark(cam, "location")
    mark(cam, "rotation_euler")
    mark(cam.data, "lens")
    mark(cam.data, "ortho_scale")
    if cam.data.dof.use_dof:
        mark(cam.data, "dof.focus_distance")


def select_device(scene, name):
    scene.cycles.device = "CPU"
    if name == "cpu":
        return
    prefs = bpy.context.preferences.addons["cycles"].preferences
    prefs.compute_device_type = name.upper()
    prefs.refresh_devices()
    for device in prefs.devices:
        device.use = device.type == name.upper()
    if not any(d.use for d in prefs.devices):
        raise RuntimeError(f"No {name} backend")
    scene.cycles.device = "GPU"
    scene.cycles.denoising_use_gpu = True


def make_shot(work, label, args):
    shot = SHOTS[label]
    variant = "opening" if shot.source == "opening" else "drive"
    bpy.ops.wm.open_mainfile(filepath=str(work / f"rig-{variant}.blend"), load_ui=False)
    scene = bpy.context.scene
    bpy.context.preferences.filepaths.save_version = 0
    scene.name = label
    scene.frame_start, scene.frame_end = 1, shot.frames
    scene.render.fps = FPS
    scene.render.resolution_percentage = args.percent
    scene.cycles.samples = args.samples
    scene.render.use_motion_blur = args.blur
    scene.render.filepath = str(work / "frames" / label / "f")
    scene.render.use_overwrite = False
    select_device(scene, args.device)
    with np.load(work / f"{shot.source}.npz") as npz:
        data = dict(npz)
    trace = None
    if shot.lens == "course":
        xy = data["root"][:, :2]
        trace = stage_path(data["plan"], xy, label == "baseline")
        trace.cycles.use_motion_blur = False
        scene.render.motion_blur_shutter = 0.21
        dist = np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(xy, axis=0), axis=1))]
        dist /= dist[-1]
    scene["source"] = shot.source
    scene["start_sim_s"] = shot.first
    scene["speed"] = shot.speed
    scene["trial_record"] = (work / (shot.source + ".json")).read_text()

    def put(f, animate):
        t = shot.time(f)
        put_pose(
            lookup(data, t),
            scene.camera,
            shot.lens,
            (f - 1) / max(1, shot.frames - 1),
            t,
            f if animate else None,
        )
        if trace:
            trace.data.bevel_factor_end = max(0.0001, float(np.interp(t, data["t"], dist)))
            if animate:
                trace.data.keyframe_insert(data_path="bevel_factor_end", frame=f)

    if args.check:
        for f in args.check:
            if f < 0:
                f = shot.frames + f + 1
            if f > shot.frames:
                continue
            put(f, False)
            bpy.context.view_layer.update()
            scene.render.filepath = str(work / "checks" / f"{label}-{f:04d}.png")
            print("FRAME", label, f, flush=True)
            bpy.ops.render.render(write_still=True)
        return
    for f in range(1, shot.frames + 1):
        put(f, True)
    for action in bpy.data.actions:
        for layer in action.layers:
            for strip in layer.strips:
                for bag in strip.channelbags:
                    for curve in bag.fcurves:
                        for point in curve.keyframe_points:
                            point.interpolation = "LINEAR"
    scene.frame_set(1)
    (work / "shots").mkdir(exist_ok=True)
    (work / "frames" / label).mkdir(exist_ok=True, parents=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(work / "shots" / (label + ".blend")), compress=False)
    if args.animate:
        scene.frame_start, scene.frame_end = args.first, args.last or shot.frames
        bpy.ops.render.render(animation=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("work", type=Path)
    parser.add_argument("shot", nargs="+", choices=tuple(k for k in SHOTS if k != "parallel"))
    parser.add_argument("--check", nargs="+", type=int)
    parser.add_argument("--percent", type=int, default=100)
    parser.add_argument("--samples", type=int, default=16)
    parser.add_argument("--device", choices=("cpu", "optix", "cuda"), default="cpu")
    parser.add_argument("--blur", action="store_true")
    parser.add_argument("--animate", action="store_true")
    parser.add_argument("--first", type=int, default=1)
    parser.add_argument("--last", type=int)
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1 :])
    for label in args.shot:
        make_shot(args.work.resolve(), label, args)
