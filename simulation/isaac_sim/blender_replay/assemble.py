"""Assemble an offline editable Blender file. Each strip references a real 3D scene."""

import argparse
import json
import re
import sys
from pathlib import Path

import bpy
import numpy as np
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
from director import lookup
from story import FPS, SHOTS

CAPTIONS = {
    "cover": "機体全景",
    "module": "駆動と操舵",
    "parallel": "48レーン",
    "baseline": "基準設定",
    "cross": "8の字走行",
    "offset": "取付角ずれあり",
    "clear": "進路の確保",
    "approach": "回り込み",
    "pickup": "1球目の吸着",
    "lift": "旋回と搬送",
    "drop": "1球目の投入",
    "second": "2球目の回収",
    "red09": "2球目の投入",
    "third": "3球目の回収",
    "red10": "3球目の投入",
    "around": "4球目の回収",
    "red11": "4球目の投入",
    "finale": "収納の確認",
}


def plain(name):
    return re.sub(r"\.\d{3,}$", "", name)


def validate_scene(scene, label, work, stride):
    shot = SHOTS[label]
    errors = []
    focus = []
    held = []
    objects = {plain(o.name): o for o in scene.objects}
    with np.load(work / f"{shot.source}.npz") as data:
        source = dict(data)
    assert scene.frame_end == shot.frames and scene.frame_start == 1 and scene.camera
    if label == "parallel":
        instances = [o for o in scene.objects if o.instance_type == "COLLECTION"]
        assert len(instances) == 48
        details = json.loads(scene["trial_record"])
        assert len(details["rows"]) == 48
        assert sum(r["finished"] for r in details["rows"]) == 23
        assert sum(r["success"] for r in details["rows"]) == 15
    for f in sorted({1, shot.frames, *range(1, shot.frames + 1, stride)}):
        scene.frame_set(f)
        t = min(shot.time(f), source["t"][-1])
        if label == "parallel":
            for ob in instances:
                index = int(ob.name[:2]) - 1
                r, c = divmod(index, 8)
                origin = ((292 + c * 208 - 960) / 38.4 + 2.125, (540 - 260 - r * 115) / 38.4)
                p = np.array([np.interp(t, source["t"], v) for v in source["xy"][index].T])
                errors.append(float(np.linalg.norm(np.array(ob.matrix_world.translation[:2]) - origin - p)))
            continue
        raw = lookup(source, t)
        root = objects["Robot"]
        p = root.matrix_world.translation
        errors.append(float(np.linalg.norm(np.asarray(p) - raw["root"][:3])))
        for key, value in raw.items():
            if key not in objects:
                continue
            ob = objects[key]
            a = np.array(ob["axis"])
            q = np.asarray(ob.location if ob["slide"] else ob.rotation_euler)
            if abs(a @ q - value) > 1.0e-4:
                raise AssertionError((label, f, key, a @ q, value))
        if shot.source == "opening":
            for j, b in enumerate(raw["balls"]):
                pos = objects[f"Supplies/Red{j + 1:02d}"].matrix_world.translation
                errors.append(float(np.linalg.norm(b - np.asarray(pos))))
            errors.append(
                float(
                    np.linalg.norm(
                        raw["basket"][:3] - np.array(objects["Baskets/RedCamp"].matrix_world.translation)
                    )
                )
            )
            k = next((j for j, n in enumerate((4, 9, 10, 11)) if abs(raw["held"] - n) < 1.0e-6), None)
            if k is not None:
                on_cup = objects["r_link"].matrix_world @ Vector((0.1695, 0, 0.00925))
                held.append(float(np.linalg.norm(np.array(on_cup) - raw["balls"][(3, 8, 9, 10)[k]])))
        if scene.camera.data.dof.use_dof:
            focus.append(float(scene.camera.data.dof.focus_distance))
    scene.frame_set(1)
    if max(errors) > 1e-5 or max(held, default=0) > 0.0003 or min(focus, default=1) <= 0:
        raise ValueError(f"{label} animation alignment: {max(errors)} m, held {max(held, default=0)} m")
    return {
        "shot": label,
        "frames": shot.frames,
        "xyz_error_mm": max(errors) * 1000,
        "held_frames": len(held),
        "cup_error_mm": max(held, default=0) * 1000,
    }


def assemble(work, output, labels):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.preferences.filepaths.save_version = 0
    master = bpy.context.scene
    master.name = "00   /   全カット"
    master.render.resolution_x = 1920
    master.render.resolution_y = 1080
    master.render.resolution_percentage = 100
    master.render.fps = FPS
    master.render.image_settings.file_format = "PNG"
    master.render.filepath = "//frames/composite/"
    master.view_settings.view_transform = "AgX"
    master.view_settings.look = "AgX - Medium High Contrast"
    master.view_settings.exposure = -0.25
    timeline = master.sequence_editor_create()
    start = 1
    known = {}
    seen = set()
    for i, label in enumerate(labels, 1):
        source = work / "shots" / f"{label}.blend"
        with bpy.data.libraries.load(str(source), link=False) as (src, dst):
            assert len(src.scenes) == 1
            dst.scenes = src.scenes
        scene = dst.scenes[0]
        # Distinct test rigs have different LiDAR and catcher parts. Reuse mesh data only
        # within the same source assembly. Each object keeps its own animation/action.
        variant = "opening" if SHOTS[label].source == "opening" else "drive"
        for ob in list(bpy.data.objects):
            if ob in seen or ob.type != "MESH" or "axis" not in ob:
                continue
            seen.add(ob)
            identity = variant, plain(ob.name)
            if identity in known:
                mesh = ob.data
                other = known[identity]
                if len(mesh.polygons) != len(other.polygons) or len(mesh.vertices) != len(other.vertices):
                    raise ValueError("mismatched CAD link")
                ob.data = other
                if not mesh.users:
                    bpy.data.meshes.remove(mesh)
            else:
                known[identity] = ob.data
        scene.name = f"{i:02d}   /   {CAPTIONS[label]}"
        scene["shot_id"] = label
        scene["playback"] = SHOTS[label].speed
        scene.render.filepath = f"//frames/{label}/"
        scene.render.use_overwrite = True
        scene.cycles.device = "CPU"
        scene.cycles.denoising_use_gpu = False
        scene.frame_set(1)
        strip = timeline.strips.new_scene(scene.name, scene, 1, start)
        strip.scene_camera = scene.camera
        assert strip.frame_final_duration == SHOTS[label].frames
        master.timeline_markers.new(scene.name, frame=start)
        start += strip.frame_final_duration
        print("Assembled", label, scene.name, start - 1, flush=True)
    master.frame_end = start - 1
    master.frame_set(1)
    master["contents"] = "Original 3D shots. For the Japanese captions see the accompanying MP4 files."
    intro = bpy.data.texts.new("README")
    intro.write(
        "差動スワーブ  /  走行と開幕4球\n\n"
        "シーン「00」は全カットをつなぐビデオシーケンサー。シーン一覧から01以降を選ぶと個別の3Dシーンを編集できます。\n"
        "字幕と速度計はMP4への書き出し時に合成しています。各シーンのプロパティ trial_record に元試験の条件を収録。\n"
        "走行はIsaac Labの車体真値と舵角を再生。48レーンの俯瞰は固定姿勢の機体にXY・方位を適用。\n"
        "開幕は車体とアームを計画再生し、球とかごはPhysXの記録。吸着中は先端位置に球を拘束。\n"
    )
    # Open into the first editable camera, with a separate VSE master in the scene list.
    bpy.context.window.scene = timeline.strips[0].scene
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type == "VIEW_3D":
                v = area.spaces.active
                v.region_3d.view_perspective = "CAMERA"
                v.overlay.show_overlays = False
                v.shading.color_type = "MATERIAL"
                v.shading.light = "STUDIO"
                v.clip_start = 0.004
    output.parent.mkdir(exist_ok=True, parents=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(output), compress=True)


def check(work, output, labels, step):
    bpy.ops.wm.open_mainfile(filepath=str(output), load_ui=False)
    master = bpy.data.scenes["00   /   全カット"]
    assert len(master.sequence_editor.strips) == len(labels)
    assert not bpy.data.libraries
    assert not any(
        image.filepath and image.source == "FILE" and not image.packed_file for image in bpy.data.images
    )
    report = []
    for strip, label in zip(
        sorted(master.sequence_editor.strips, key=lambda s: s.frame_start), labels, strict=True
    ):
        scene = strip.scene
        assert scene["shot_id"] == label
        bpy.context.window.scene = scene
        item = validate_scene(scene, label, work, step)
        print(item, flush=True)
        report.append(item)
    assert master.frame_end == sum(r["frames"] for r in report)
    if len(labels) == len(SHOTS):
        (work / "blender-validation.json").write_text(json.dumps(report, indent=2))


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("work", type=Path)
    ap.add_argument("output", type=Path)
    ap.add_argument("--labels", nargs="+")
    ap.add_argument("--step", type=int, default=1)
    ap.add_argument("--verify-only", action="store_true")
    a = ap.parse_args(sys.argv[sys.argv.index("--") + 1 :])
    labels = a.labels or list(SHOTS)
    if not a.verify_only:
        assemble(a.work.resolve(), a.output.resolve(), labels)
    check(a.work.resolve(), a.output.resolve(), labels, a.step)
