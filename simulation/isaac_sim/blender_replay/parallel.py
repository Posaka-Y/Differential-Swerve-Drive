"""Show 48 separate recordings in a single overhead view, sorted by controller."""

import argparse
import json
import sys
from hashlib import sha256
from pathlib import Path

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from director import lookup, put_pose, select_device
from story import FPS, SHOTS
from studio import box, group, linear, lines, obj, surface

COLS = ("base", "repeat", "t6", "t7", "t8", "t9", "t10", "t11")
ROWS = ("reference", "aligned", "grip35", "grip60", "delay", "shift")
NFRAME = SHOTS["parallel"].frames
WIDE = 50.0
SCALE = 1920 / WIDE


def read(path):
    return json.loads(path.read_text())


def export_lanes(work, night):
    root = night / "batches/search-001"
    cfg = read(root.with_suffix(".json"))
    report = read(root.with_suffix(".result.json"))
    assert cfg["contract"] == read(work / "tuned.json")["contract"] and cfg["gyro_hz"] == 1000
    assert report["trace_sha256"] == sha256(root.with_suffix(".npz").read_bytes()).hexdigest()
    with np.load(root.with_suffix(".npz"), allow_pickle=False) as raw:
        trace = raw["trace"]
        assert not any(json.loads(str(raw["meta"]))["failed"])
    slots = {(p["case"], p["setting"]): i for i, p in enumerate(cfg["lanes"])}
    assert len(slots) == 48
    order = [slots[key, c] for key in ROWS for c in COLS]
    badges = []
    for index in order:
        row = report["rows"][index]
        assert row["valid"] and row["setting"] == cfg["lanes"][index]["setting"]
        badges.append(
            {
                "slot": index,
                "mirror": cfg["lanes"][index]["mirrored"],
                **{k: row[k] for k in ("case", "setting", "motion_s", "finished", "success", "reason")},
            }
        )
    metadata = {
        "source": "search-001",
        "contract": cfg["contract"],
        "sha256": report["trace_sha256"],
        "rows": badges,
    }
    (work / "parallel.json").write_text(json.dumps(metadata, indent=2))
    np.savez_compressed(
        work / "parallel.npz",
        t=trace[0, :, 0],
        xy=trace[order, :, 1:3] / 1000.0,
        yaw=np.deg2rad(trace[order, :, 3] + 90),
    )


def make_grid(args):
    work = args.work.resolve()
    if args.night:
        export_lanes(work, args.night)
    bpy.ops.wm.open_mainfile(filepath=str(work / "rig-drive.blend"), load_ui=False)
    scene = bpy.context.scene
    source = bpy.data.collections["01 / Differential swerve"]
    with np.load(work / "tuned.npz") as raw:
        at_zero = lookup(dict(raw), 0.0)
        path = raw["plan"]
    put_pose(at_zero, scene.camera, "course", 0.0, 0.0)
    bpy.data.objects["Robot"].rotation_euler.z = 0.0
    scene.collection.children.unlink(source)
    scene.collection.children.unlink(bpy.data.collections["02 / Test floor"])
    for o in list(scene.objects):
        if o.type == "LIGHT":
            bpy.data.objects.remove(o, do_unlink=True)
    group_0 = group("01 / Six conditions")
    group_1 = group("02 / Recorded tracks")
    box("Track surface", (-50, -50, -0.1), (50, 50, 0), surface("Floor | navy", "111e2e"), group_0)
    for az, tilt, power, hue in [(-0.55, 0.48, 6.1, (1.0, 0.95, 0.88)), (1.5, -0.78, 3.7, (0.58, 0.78, 1.0))]:
        light = bpy.data.lights.new("Flood", "SUN")
        light.energy = power
        light.angle = 0.3
        light.color = hue
        obj("Flood", light, group_0).rotation_euler = (tilt, 0.2, az)
    cam = scene.camera
    cam.data.type = "ORTHO"
    cam.data.ortho_scale = WIDE
    cam.location = (0, 0, 30)
    cam.rotation_euler = (0, 0, 0)
    cam.data.shift_x = cam.data.shift_y = 0
    cfg = read(work / "parallel.json")
    with np.load(work / "parallel.npz") as data:
        times, positions, headings = data["t"], data["xy"], data["yaw"]
    chalk = surface("Target | parallel", "000000", 0.0, 0.5, 0.56)
    bsdf = chalk.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Emission Color"].default_value = linear("49627a")
    bsdf.inputs["Specular IOR Level"].default_value = 0.0
    gridtime = np.minimum(times[-1], np.arange(NFRAME) * 2.0 / FPS)
    for i, row in enumerate(cfg["rows"]):
        r, c = divmod(i, 8)
        x = (292 + c * 208 - 960) / SCALE + 2.125
        y = (540 - 260 - r * 115) / SCALE
        label = f"{i + 1:02d}  {row['case']}  {row['setting']}"
        inst = obj(label, None, group_0)
        inst.instance_type = "COLLECTION"
        inst.instance_collection = source
        original = path * (1, -1 if row["mirror"] else 1)
        guide = lines("Target / " + label, [original[::3]], 0.026, chalk, group_1)
        guide.location = (x, y, 0.002)
        guide.scale.z = 0.1
        stroke_mat = surface("Trace | " + label, "00dfd1", 0.0, 0.5, 1.75)
        stroke = lines("Trace / " + label, [positions[i]], 0.087, stroke_mat, group_1)
        stroke.data.bevel_factor_mapping_end = "SPLINE"
        stroke.location = (x, y, 0.006)
        stroke.scale.z = 0.065
        if not row["finished"]:
            change = int(np.ceil(row["motion_s"] * FPS / 2.0)) + 1
            emit = stroke_mat.node_tree.nodes.get("Principled BSDF").inputs["Emission Color"]
            emit.keyframe_insert("default_value", frame=change - 1)
            emit.default_value = linear("ff940d")
            emit.keyframe_insert("default_value", frame=change)
        travelled = np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(positions[i], axis=0), axis=1))]
        data = [*positions[i].T, headings[i], travelled / travelled[-1]]
        for f, (px, py, q, progress) in enumerate(
            np.array([np.interp(gridtime, times, a) for a in data]).T, 1
        ):
            inst.location = (x + px, y + py, 0.0)
            inst.rotation_euler.z = q
            inst.keyframe_insert("location", frame=f)
            inst.keyframe_insert("rotation_euler", index=2, frame=f)
            stroke.data.bevel_factor_end = max(0.0001, progress)
            stroke.data.keyframe_insert("bevel_factor_end", frame=f)
    scene["trial_record"] = (work / "parallel.json").read_text()
    scene["source"] = "parallel"
    scene["speed"] = 2.0
    scene["start_sim_s"] = 0.0
    scene.frame_start, scene.frame_end = 1, NFRAME
    scene.render.resolution_percentage = args.percent
    scene.cycles.samples = args.samples
    scene.render.filepath = str(work / "frames/parallel/f")
    scene.render.use_overwrite = False
    scene.render.use_motion_blur = False
    select_device(scene, args.device)
    scene.frame_set(1)
    bpy.context.preferences.filepaths.save_version = 0
    (work / "frames/parallel").mkdir(parents=True, exist_ok=True)
    (work / "shots").mkdir(parents=True, exist_ok=True)
    if args.check:
        for f in args.check:
            scene.frame_set(f)
            scene.render.filepath = str(work / "checks" / f"parallel-{f:04d}.png")
            bpy.ops.render.render(write_still=True)
    else:
        bpy.ops.wm.save_as_mainfile(filepath=str(work / "shots/parallel.blend"), compress=False)
        if args.animate:
            bpy.ops.render.render(animation=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("work", type=Path)
    ap.add_argument("--night", type=Path)
    ap.add_argument("--percent", type=int, default=100)
    ap.add_argument("--samples", type=int, default=12)
    ap.add_argument("--device", choices=("cpu", "optix", "cuda"), default="cpu")
    ap.add_argument("--check", nargs="+", type=int)
    ap.add_argument("--animate", action="store_true")
    make_grid(ap.parse_args(sys.argv[sys.argv.index("--") + 1 :]))
