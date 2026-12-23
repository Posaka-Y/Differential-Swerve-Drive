"""Blender side of trench_video.py. Renders the recorded chassis pose, no simulation."""
import argparse
import json
import math
import sys
from pathlib import Path

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from director import lens, lookup, put_pose, select_device
from studio import aim, field, group, lines, obj, robot, studio, surface

FPS, LEAD, TAIL = 30, 1.5, 3.5
UPPER = ("link", "z_link", "r_link", "gripper_link")


def scene(work, xy):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    robot(work/"meshes", "drive")
    for name in UPPER:  # The simulated chassis carries no upper body.
        bpy.data.objects[name].hide_render = True
    field(work/"meshes")
    for o in bpy.data.objects:
        if o.name.startswith("Baskets/Front") and o.parent is None:
            for part in (o, *o.children):
                part.hide_render = True
        if o.name.startswith("Supplies/") and np.min(np.hypot(*(xy-np.array(o.location)[:2]).T)) < .46:
            o.hide_render = True
    studio("opening")
    lights = bpy.data.collections["04 / Studio"]
    for o in list(lights.objects):
        if o.type == "LIGHT":
            bpy.data.objects.remove(o)
    for name, at, to, size, power, rgb in (
            ("Key", (7.5, .5, 5.5), (4.5, 3.4, 0), 4., 620, (1., .94, .87)),
            ("Fill", (3., 7.5, 4.5), (4.5, 3.4, 0), 4., 430, (.74, .89, 1.)),
            ("Top", (4.5, 3.4, 6.5), (4.5, 3.4, 0), 6., 520, (.9, .95, 1.))):
        data = bpy.data.lights.new(name, "AREA")
        data.energy, data.size, data.color = power, size, rgb
        o = obj(name, data, lights)
        o.location = at
        aim(o, to)
    trace = lines("Driven path", [xy], .022, surface("Trace | cyan", "00ded3", 0., .3, 1.2), group("Trace"))
    trace.scale.z, trace.location.z = .08, .0018
    trace.data.bevel_factor_mapping_end = "SPLINE"
    return trace


def smooth(v, width):
    k = np.hanning(width+2)[1:-1]
    return np.convolve(np.pad(v, width//2, mode="edge"), k/k.sum(), mode="valid")[:len(v)]


def view(cam, info, t, x, y):
    """Fixed or slowly following cameras, cut only at trench entries and exits."""
    s, e, ys = info["starts"], info["exits"], info["ys"]
    wide = ((4.75, 3.46, 0.), 14, 52, 10.6, 45.)
    if t < s[0]+.3 or t > info["main"]["settled"]-1.0:
        return lens(cam, *wide, (.13, -.045))
    j = max(i for i in range(4) if t >= s[i] or i == 0)
    leaving = t >= e[j]+.3
    if j == 0:      # chase in, then watch the exit from the supply side
        return (lens(cam, (x-.15, y, .12), 38, 30, 2.9, 45., (.10, 0.)) if not leaving
                else lens(cam, (4.7, ys[0]*.6+3.46*.4, .1), 14, 44, 6.4, 45., (.12, -.03)))
    if j == 1:      # follow in from the east, then overhead
        return (lens(cam, (x-.1, y, .12), 24, 26, 2.8, 45., (.10, 0.)) if not leaving
                else lens(cam, (x, y, 0.), 0, 89.9, 3.4, 0., (.10, 0.)))
    if j == 2:      # overhead entry shows the side clearance, then follow
        return (lens(cam, (x, y, 0.), 0, 89.9, 3.0, 0., (.10, 0.)) if not leaving
                else lens(cam, (x, y, .12), -35, 27, 2.9, 45., (.10, 0.)))
    return (lens(cam, (x-.1, y, .12), -28, 32, 3.1, 45., (.10, 0.)) if not leaving
            else lens(cam, *wide, (.13, -.045)))


def main(args):
    info = json.loads((args.work/"replay.json").read_text())
    with np.load(args.work/"main.npz") as z:
        data = dict(z)
    xy = data["root"][:, :2]
    trace = scene(args.work, xy[::5])
    sc = bpy.context.scene
    dist = np.r_[0., np.cumsum(np.linalg.norm(np.diff(xy, axis=0), axis=1))]
    dist /= dist[-1]
    fx, fy = (smooth(v, 61) for v in xy.T)
    total = round((LEAD+max(info[k]["settled"] for k in ("main", "rival"))+TAIL)*FPS)
    if args.engine == "eevee":
        sc.render.engine = "BLENDER_EEVEE"
        sc.eevee.taa_render_samples = args.samples
    else:
        sc.cycles.samples = args.samples
        select_device(sc, args.device)
    sc.render.resolution_percentage = args.percent
    sc.render.image_settings.compression = 5
    (args.work/"frames").mkdir(exist_ok=True)
    end = info["main"]["settled"]
    for f in args.check or range(args.first, (args.last or total)+1):
        path = args.work/f"frames/f{f:04d}.png"
        if path.exists() and not args.check:
            continue
        t = min(max(0., (f-1)/FPS-LEAD), end)
        put_pose(lookup(data, t), sc.camera, "course", 0., t)
        view(sc.camera, info, t, np.interp(t, data["t"], fx), np.interp(t, data["t"], fy))
        trace.data.bevel_factor_end = max(1e-4, float(np.interp(t, data["t"], dist)))
        temporary = path.with_name("part-"+path.name)
        sc.render.filepath = str(temporary)
        bpy.ops.render.render(write_still=True)
        temporary.replace(path)
        print("FRAME", f, total, flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("work", type=Path)
    p.add_argument("--check", nargs="+", type=int)
    p.add_argument("--first", type=int, default=1)
    p.add_argument("--last", type=int)
    p.add_argument("--percent", type=int, default=100)
    p.add_argument("--samples", type=int, default=16)
    p.add_argument("--engine", choices=("eevee", "cycles"), default="eevee")
    p.add_argument("--device", choices=("cpu", "optix", "cuda"), default="optix")
    a = p.parse_args(sys.argv[sys.argv.index("--")+1:])
    a.work = a.work.resolve()
    main(a)
