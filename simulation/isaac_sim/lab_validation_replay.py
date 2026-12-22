"""Render synchronized 3-D Isaac Lab validation recordings with the original USD visuals.

Run with the Isaac Lab Python. --stills selects a small set of inspection frames.
Only the display placement of the independent environments is changed.
"""
import argparse
import json
import math
import os
from pathlib import Path
import sys
import traceback

import numpy as np

from drive import DEFAULT_ASSET

FPS = 25
SIZE = 1920, 1080
FOCAL = 46.0
WIDTH = 36.0
MU = (0.25, 0.30, 0.35, 0.40, 0.45, 0.65)
ROUTES = ("eight_2.6", "eight_2.8", "eight_3.2", "straight_900")


def layout(route, friction):
    column = MU.index(friction)
    if route == "straight_900":
        return np.array([5.1 + 1.24 * column, -9., 0.])
    return np.array([-10.8 + 2.64 * column, 2.85 - 4.45 * ROUTES.index(route), 0.])


def recording(folder, batch):
    """Express the recorded poses in each lane's initial heading, including every wheel."""
    from scipy.spatial.transform import Rotation

    with np.load(folder / "links" / (batch + ".npz")) as raw:
        poses = raw["poses"].astype(float)
        names = raw["names"].tolist()
        dt = raw["dt"].item()
        ids = raw["lanes"].tolist()
    rows = {r["lane"]: r for r in json.loads((folder / "batches" / (batch + ".json")).read_text())}
    assert math.isclose(dt, .02) and len(rows) == len(ids) == 24 and names[0] == "base_link"
    assert np.isfinite(poses).all()
    indices = {}
    for i, lane in enumerate(ids):
        row = rows[lane]
        key = (row["route"], row["friction"])
        indices[key] = i
        offset = layout(*key)
        start = poses[0, i, 0, :3].copy()
        start[2] = 0.
        angle = Rotation.from_quat(poses[0, i, 0, 3:]).as_euler("xyz")[2]
        rot = Rotation.from_euler("z", -angle)
        poses[:, i, :, :3] = (poses[:, i, :, :3] - start) @ rot.as_matrix().T + offset
        q = poses[:, i, :, 3:]
        q[:] = (rot * Rotation.from_quat(q.reshape(-1, 4))).as_quat().reshape(q.shape)
        trace = np.asarray(row.pop("trace"))
        # The CAD front is -Y. The scored coordinates are +X forward, +Y left.
        diff = poses[:len(trace), i, 0, :2] - offset[:2]
        np.testing.assert_allclose(diff, np.c_[trace[:, 3], -trace[:, 2]], atol=1e-5)
        row["trace"] = trace
    assert len(indices) == len(ids)
    return poses, names, [rows[i] for i in ids], indices


def stage_setup(stage, names, count, routes):
    from pxr import Gf, Usd, UsdGeom, UsdLux, UsdPhysics, Vt

    UsdGeom.SetStageUpAxis(stage, UsdGeom.Tokens.z)
    UsdGeom.SetStageMetersPerUnit(stage, 1.)
    sky = UsdLux.DomeLight.Define(stage, "/World/Sky")
    sky.CreateIntensityAttr(620.)
    sun = UsdLux.DistantLight.Define(stage, "/World/Sun")
    sun.CreateIntensityAttr(2200.)
    sun.CreateAngleAttr(6.)
    sun.AddRotateXYZOp().Set(Gf.Vec3f(32., -28., -30.))
    cam = UsdGeom.Camera.Define(stage, "/World/Camera")
    cam.CreateFocalLengthAttr(FOCAL)
    cam.CreateHorizontalApertureAttr(WIDTH)
    cam.CreateVerticalApertureAttr(WIDTH * SIZE[1] / SIZE[0])
    cam.CreateClippingRangeAttr((.01, 1500.))
    cam_op = cam.AddTransformOp()

    def box(path, pos, dims, color):
        cube = UsdGeom.Cube.Define(stage, "/World/Floor/" + path)
        cube.CreateSizeAttr(1.)
        cube.AddTranslateOp().Set(pos)
        cube.AddScaleOp().Set(dims)
        cube.CreateDisplayColorAttr([color])

    def stripe(key, pts, thickness, color):
        # Flat ribbons keep the floor markings stable at grazing angles.
        direction = np.gradient(pts, axis=0)
        normal = np.c_[-direction[:, 1], direction[:, 0]]
        normal *= thickness * .5 / np.linalg.norm(normal, axis=1, keepdims=True).clip(min=1.e-8)
        strip = np.stack((pts - normal, pts + normal), axis=1).reshape(-1, 2)
        vertices = np.c_[strip, np.full(len(strip), .003)].astype(np.float32)
        faces = np.arange(len(pts)-1, dtype=np.int32)[:, None] * 2 + np.array([0, 2, 3, 1], np.int32)
        mesh = UsdGeom.Mesh.Define(stage, "/World/Floor/" + key)
        mesh.CreatePointsAttr(Vt.Vec3fArray.FromNumpy(vertices))
        mesh.CreateFaceVertexCountsAttr([4] * len(faces))
        mesh.CreateFaceVertexIndicesAttr(Vt.IntArray.FromNumpy(faces.ravel()))
        mesh.CreateSubdivisionSchemeAttr("none")
        mesh.CreateDoubleSidedAttr(True)
        mesh.CreateDisplayColorAttr([color])

    box("ground", (0., 0., -.085), (240., 240., .12), (.022, .033, .048))
    for i in range(-20, 21):
        box(f"meridian_{i+20}", (i, 0., -.023), (.009, 60., .002), (.063, .09, .11))
        box(f"parallel_{i+20}", (0., i, -.023), (60., .009, .002), (.063, .09, .11))
    for r, route in enumerate(ROUTES):
        trajectory = routes[route]
        line = np.array([trajectory.path.eval(s)[:2] for s in np.linspace(0., trajectory.path.total_length_m, 480)])
        line = np.c_[line[:, 1], -line[:, 0]]
        for m, mu in enumerate(MU):
            pos = layout(route, mu)
            x, y, _ = pos.tolist()
            key = f"r{r}m{m}"
            straight = route == "straight_900"
            if straight:
                box("lane" + key, (x, 0., -.01), (1.20, 19.4, .02), (.065, .091, .115))
                for i in range(19):
                    size = .33 if i % 3 == 0 else .16
                    box(f"tick{key}_{i}", (x-.55+size/2, y+i, .001), (size, .023, .001), (.36, .48, .53))
                box("finish"+key, (x, y+18., .001), (1.19, .06, .001), (.71, .79, .83))
            else:
                box("pad" + key, (x, y+1.6, -.01), (2.56, 4.37, .02), (.063, .09, .116))
                box("start"+key, (x, y, .001), (.05, .43, .001), (.56, .70, .79))
            stripe("path" + key, line + pos[:2], .036, (.91, .48, .092) if straight else (.04, .57, .75))

    # References preserve the CAD's authored per-part materials, offsets and mesh instances.
    source = Usd.Stage.Open(str(DEFAULT_ASSET))
    visuals = []
    for body in source.Traverse():
        if not body.HasAPI(UsdPhysics.RigidBodyAPI):
            continue
        for child in body.GetChildren():
            if child.IsInstance() and "collision" not in child.GetName().lower():
                visuals.append((names.index(body.GetName()), str(child.GetPath())))
    if len(visuals) != len(names) - 1:
        raise ValueError("Check CAD visual links against the recorded articulation")
    transforms = []
    for env in range(count):
        for k, path in visuals:
            base = f"/World/Replay/lane_{env}/body_{k}"
            op = UsdGeom.Xform.Define(stage, base).AddTransformOp()
            child = stage.DefinePrim(base + "/Model")
            child.GetReferences().AddReference(str(DEFAULT_ASSET), path)
            child.SetInstanceable(True)
            transforms.append((env, k, op))
    return cam_op, transforms


def viewpoint(shot, frame, poses, indices):
    """Use the recorded lane positions to aim a camera without changing the dynamics."""
    if shot == "wide":
        target = np.array([.35, -1.22, .08])
        eye = target + np.array([.4, -32., 24.5])
    elif shot == "cruise":
        lead = [indices["straight_900", mu] for mu in MU]
        y = np.median(poses[frame, lead, 0, 1])
        target = np.array([8.44, y, .22])
        eye = target + [2.3, -9.25, 4.42]
    elif shot == "detail":
        target = poses[frame, indices["straight_900", .45], 0, :3] + [0., 0., .125]
        eye = target + [.70, -1.43, .255]
    elif shot == "arc":
        target = layout("eight_3.2", .30) + [0., 1.43, .15]
        eye = target + [0., -6.5, 8.7]
    else:
        target = layout("eight_2.8", .40) + [0., 1.45, .15]
        eye = target + [0., -6.5, 8.7]
    return eye, target


def render(app, args):
    import carb
    import omni.replicator.core as rep
    import omni.usd
    from pxr import Gf, Sdf
    from PIL import Image
    from curve_validation import path_planner

    contract = json.loads((args.run / "validation-contract.json").read_text())
    routes = {k: path_planner.plan_from_dict(spec) for k, spec in contract["routes"].items()}
    poses, names, rows, indices = recording(args.run, args.batch)
    ctx = omni.usd.get_context()
    if ctx.get_stage() is None:
        ctx.new_stage()
    stage = ctx.get_stage()
    cam, transforms = stage_setup(stage, names, len(rows), routes)
    settings = carb.settings.get_settings()
    settings.set("/rtx/post/aa/op", 3)
    product = rep.create.render_product("/World/Camera", SIZE)
    rgb = rep.AnnotatorRegistry.get_annotator("rgb", device="cpu")
    rgb.attach([product])
    for shot in args.shots:
        target_dir = args.output / shot
        target_dir.mkdir(parents=True, exist_ok=True)
        start = 130 if shot == "detail" else 0
        stop = min(len(poses), 270 if shot == "detail" else 435 if shot == "cruise" else len(poses))
        stride = 1 if shot == "detail" else 2
        frames = list(range(start, stop, stride))
        if args.stills:
            frames = [frames[i] for i in (0, len(frames)//2, -1)]
        print(f"RENDER {shot} {len(frames)}", flush=True)
        for n, frame in enumerate(frames):
            path = target_dir / f"{frame:04d}.png"
            if path.is_file() and not args.stills:
                continue
            eye, target = viewpoint(shot, frame, poses, indices)
            view = Gf.Matrix4d().SetLookAt(Gf.Vec3d(*eye), Gf.Vec3d(*target), Gf.Vec3d(0, 0, 1))
            with Sdf.ChangeBlock():
                cam.Set(view.GetInverse())
                for env, k, op in transforms:
                    x, y, z, a, b, c, d = poses[frame, env, k]
                    mat = Gf.Matrix4d().SetRotate(Gf.Quatd(d, a, b, c))
                    op.Set(mat.SetTranslateOnly(Gf.Vec3d(x, y, z)))
            # Let the RTX scene converge after a cut. The headless Lab app waits for Hydra.
            for _ in range(24 if n == 0 else (6 if args.stills else args.updates)):
                app.update()
            data = rgb.get_data()
            if not data.size or data.shape[:2] != SIZE[::-1]:
                raise RuntimeError(f"No RGB frame at {frame}: {data.shape}")
            Image.fromarray(data[:, :, :3]).save(path, compress_level=1)
            if n % 50 == 0 or args.stills:
                print(f"  {shot} {n+1}/{len(frames)}  t={frame*.02:.2f}s", flush=True)
    rgb.detach()
    product.destroy()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--batch", default="01-176")
    parser.add_argument("--shots", nargs="+", default=["wide", "cruise", "detail", "arc"],
                        choices=["wide", "cruise", "detail", "arc", "middle"])
    parser.add_argument("--stills", action="store_true")
    parser.add_argument("--updates", type=int, default=1)
    args = parser.parse_args()
    from isaaclab.app import AppLauncher
    launcher = AppLauncher(headless=True, enable_cameras=True, device="cuda:0")
    app = launcher.app
    try:
        render(app, args)
    except Exception:
        traceback.print_exc()
        sys.stderr.flush()
        os._exit(1)
    app.close()


if __name__ == "__main__":
    main()
