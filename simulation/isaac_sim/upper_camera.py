"""Mount the CAD OV4689 camera and render RGB from an upper-body USD recording."""

import argparse
import json
import math
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

if __name__ == "__main__" and "--render-worker" in sys.argv:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
from perception.ak_camera import FOCAL, SIZE, distort

MODEL = "Waveshare OV4689 4MP USB Camera (A)"
CAMERA_NAME = "OV4689_rgb"
NATIVE_RESOLUTION = SIZE
FOCAL_LENGTH_MM = 2.88
DIAGONAL_FOV_DEG = math.degrees(2*math.atan(math.hypot(*SIZE)/(2*FOCAL)))


CAMERA_TO_LINK_USD = (
    0, -1, 0, 0,
    0, 0, 1, 0,
    -1, 0, 0, 0,
    0.0345, 0.000001, -0.055, 1,
)


def add_camera(stage, parent):
    from pxr import Gf, UsdGeom

    camera = UsdGeom.Camera.Define(stage, parent.AppendChild(CAMERA_NAME))
    xform = UsdGeom.Xformable(camera)
    # The optical axis runs from the PCB (+X = 18.6 mm) to the lens (+X = 34.25 mm).
    # USD cameras look down local -Z. Put the USB connector at the bottom of the image.
    xform.AddTransformOp().Set(Gf.Matrix4d(*CAMERA_TO_LINK_USD))
    width, height = NATIVE_RESOLUTION
    meters_per_unit = UsdGeom.GetStageMetersPerUnit(stage)
    focal = FOCAL_LENGTH_MM * 0.01 / meters_per_unit
    diagonal = 2 * focal * math.tan(math.radians(DIAGONAL_FOV_DEG) / 2)
    aperture = math.hypot(width, height)
    camera.CreateFocalLengthAttr(focal)
    camera.CreateHorizontalApertureAttr(diagonal * width / aperture)
    camera.CreateVerticalApertureAttr(diagonal * height / aperture)
    camera.CreateFStopAttr(0)  # Pinhole preview until working distance is calibrated.
    camera.CreateClippingRangeAttr(Gf.Vec2f(0.003 / meters_per_unit, 10 / meters_per_unit))
    camera.GetPrim().SetDisplayName(MODEL)
    return camera


def add_test_floor(stage):
    from pxr import Gf, UsdGeom, UsdLux

    root = "/CameraTest"
    UsdGeom.Xform.Define(stage, root)

    def rectangle(name, xyz, dimensions, color):
        cube = UsdGeom.Cube.Define(stage, f"{root}/{name}")
        cube.CreateSizeAttr(1)
        cube.AddTranslateOp().Set(Gf.Vec3d(*xyz))
        cube.AddScaleOp().Set(Gf.Vec3d(*dimensions))
        cube.CreateDisplayColorAttr([Gf.Vec3f(*color)])

    rectangle("Ground", (0, 0, -0.105), (3, 3, 0.04), (0.23, 0.26, 0.28))
    for i in range(-7, 8):
        offset = i * 0.15
        rectangle(f"LineX_{i+7}", (offset, 0, -0.084), (0.004, 3, 0.001), (0.51, 0.51, 0.51))
        rectangle(f"LineY_{i+7}", (0, offset, -0.083), (3, 0.004, 0.001), (0.51, 0.51, 0.51))
    rectangle("Target", (-0.34, -0.22, -0.08), (0.10, 0.10, 0.004), (0.05, 0.5, 0.25))
    light = UsdLux.DistantLight.Define(stage, f"{root}/Light")
    light.CreateIntensityAttr(2500)
    light.AddRotateXYZOp().Set(Gf.Vec3f(30, -25, 0))


def render_preview(usd, output, frames, fps, divisor, test_floor):
    import imageio_ffmpeg
    from PIL import Image
    import numpy as np
    from pxr import Usd

    stage = Usd.Stage.Open(str(usd))
    first, last = stage.GetStartTimeCode(), stage.GetEndTimeCode()
    duration = (last - first) / stage.GetTimeCodesPerSecond()
    frames = frames or max(1, round(duration * fps) + 1)
    times = [first + (last - first) * i / (frames - 1) for i in range(frames)] if frames > 1 else [first]
    resolution = tuple(n // divisor for n in NATIVE_RESOLUTION)
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="dsd-camera-", dir=output.parent) as folder:
        work = Path(folder)
        if test_floor:
            add_test_floor(stage)
        render_stage = work / "camera.usda"
        # The capture stage can resolve the same assets from the temporary folder.
        flattened = stage.Flatten()
        if not flattened.Export(str(render_stage)):
            raise OSError("Could not export camera capture stage")
        plan = work / "plan.json"
        plan.write_text(json.dumps({"stage": str(render_stage), "times": times, "resolution": resolution}))
        subprocess.run([
            "blender", "--background", "--factory-startup", "--threads", "4",
            "--python-exit-code", "1", "--python", str(Path(__file__).resolve()),
            "--", "--render-worker", str(plan),
        ], check=True)
        temp_video = work / "video.mp4"
        writer = imageio_ffmpeg.write_frames(
            str(temp_video), resolution, fps=fps, codec="libx264", macro_block_size=1,
            output_params=["-movflags", "+faststart"],
        )
        try:
            writer.send(None)
            for i in range(frames):
                with Image.open(work / f"frame-{i:05d}.png") as image:
                    rgb = distort(np.asarray(image.convert("RGB")))
                    writer.send(rgb.tobytes())
                    if i == 0:
                        Image.fromarray(rgb).save(work / "sensor.png")
        finally:
            writer.close()
        temp_video.replace(output)
        (work / "sensor.png").replace(output.with_suffix(".png"))
    return frames


def render_worker(plan_path):
    import bpy

    plan = json.loads(plan_path.read_text())
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.wm.usd_import(filepath=plan["stage"], set_frame_range=True,
                          import_textures_mode="IMPORT_PACK", support_scene_instancing=True)
    scene = bpy.context.scene
    cameras = [obj for obj in scene.objects if obj.type == "CAMERA" and obj.name == CAMERA_NAME]
    if len(cameras) != 1:
        raise ValueError(f"Expected one {CAMERA_NAME} camera in the USD")
    scene.camera = cameras[0]
    scene.camera.data.dof.use_dof = False
    # Reapply calibrated focal length even when replaying older nominal USD files.
    scene.camera.data.sensor_fit = 'HORIZONTAL'
    scene.camera.data.lens = scene.camera.data.sensor_width * FOCAL / SIZE[0]
    scene.render.resolution_x, scene.render.resolution_y = plan["resolution"]
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.eevee.taa_render_samples = 8
    for index, timecode in enumerate(plan["times"]):
        whole = math.floor(timecode)
        scene.frame_set(whole, subframe=timecode - whole)
        scene.render.filepath = str(plan_path.parent / f"frame-{index:05d}.png")
        bpy.ops.render.render(write_still=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("usd", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--frames", type=int, help="override the number of sampled frames")
    parser.add_argument("--fps", type=int, default=12)
    parser.add_argument("--divisor", type=int, choices=(1, 2, 4, 8), default=4)
    parser.add_argument("--test-floor", action="store_true")
    args = parser.parse_args()
    if args.output.suffix != ".mp4" or (args.frames is not None and args.frames < 1) or args.fps < 1:
        parser.error("provide positive frame count and FPS and an MP4 output path")
    count = render_preview(args.usd.resolve(strict=True), args.output.resolve(), args.frames,
                           args.fps, args.divisor, args.test_floor)
    print(f"Saved {count} RGB frames to {args.output}", flush=True)


if __name__ == "__main__":
    if "--render-worker" in sys.argv:
        render_worker(Path(sys.argv[sys.argv.index("--render-worker") + 1]))
    else:
        main()
