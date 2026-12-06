"""Compose the competition field with a recorded OV4689 robot trajectory."""

import argparse
import math
from pathlib import Path

from pxr import Gf, Usd, UsdGeom, UsdLux

FIELD = Path(__file__).resolve().parents[1] / "fields/kantou_haru_robocon_2027.usda"
# The recording uses the CAD origin 85 mm above the floor. Each placement moves
# the field under the same camera sweep and keeps the official prop coordinates.
VIEWS = {
    "red": ((1.088, 3.462), (-.24, .17), 180),
    "blue": ((5.912, 3.462), (-.24, .17), 0),
    "basket": ((3.5, 4.443), (-.64, 0), 0),
}


def check_basket_clearance(stage):
    """Measure a conservative gap between basket cylinders and visible CAD bounds."""
    purposes = (UsdGeom.Tokens.default_, UsdGeom.Tokens.render)
    geometry = [prim for prim in Usd.PrimRange(stage.GetPrimAtPath("/Robot"), Usd.TraverseInstanceProxies())
                if prim.IsA(UsdGeom.Gprim) and UsdGeom.Imageable(prim).ComputePurpose() in purposes]
    if not geometry:
        raise ValueError("No robot geometry available for the basket clearance check")
    static_bounds = UsdGeom.BBoxCache(Usd.TimeCode.Default(), purposes)
    baskets = []
    for prim in stage.GetPrimAtPath("/Field/Baskets").GetChildren():
        bounds = static_bounds.ComputeWorldBound(prim).ComputeAlignedRange()
        center = bounds.GetMidpoint()
        baskets.append((prim.GetName(), center, bounds.GetSize()[0] / 2,
                        bounds.GetMin()[2], bounds.GetMax()[2]))
    if not baskets:
        raise ValueError("No basket geometry available for the clearance check")

    minimum = (math.inf, "", 0)
    first, last = stage.GetStartTimeCode(), stage.GetEndTimeCode()
    # The arm recording stores one pose per time code (50 Hz).
    samples = [first + index for index in range(math.ceil(last - first))] + [last]
    for time in samples:
        cache = UsdGeom.BBoxCache(Usd.TimeCode(time), purposes)
        for prim in geometry:
            if UsdGeom.Imageable(prim).ComputeVisibility(time) == UsdGeom.Tokens.invisible:
                continue
            bounds = cache.ComputeWorldBound(prim).ComputeAlignedRange()
            if bounds.IsEmpty():
                continue
            low, high = bounds.GetMin(), bounds.GetMax()
            for name, center, radius, bottom, top in baskets:
                if low[2] > top or high[2] < bottom:
                    continue
                dx = max(low[0] - center[0], center[0] - high[0], 0)
                dy = max(low[1] - center[1], center[1] - high[1], 0)
                minimum = min(minimum, (math.hypot(dx, dy) - radius, name, time))
    distance, basket, time = minimum
    if distance < .005:
        raise ValueError(f"{basket} clearance {distance * 1000:.1f} mm at time code {time:g}; need 5 mm")
    return distance


def build(trajectory, view, destination):
    source = Usd.Stage.Open(str(trajectory))
    if not source or not source.GetDefaultPrim():
        raise ValueError("Trajectory needs a default prim")
    if UsdGeom.GetStageUpAxis(source) != "Z" or UsdGeom.GetStageMetersPerUnit(source) != 1:
        raise ValueError("Trajectory must be Z-up in meters")
    cameras = [prim for prim in source.Traverse() if prim.GetName() == "OV4689_rgb"]
    if len(cameras) != 1 or not cameras[0].GetPath().HasPrefix(source.GetDefaultPrim().GetPath()):
        raise ValueError("Trajectory needs one OV4689_rgb camera inside the default prim")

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

    field = UsdGeom.Xform.Define(stage, "/Field")
    field.GetPrim().GetReferences().AddReference(str(FIELD))
    map_xy, local_xy, yaw = VIEWS[view]
    rotated = Gf.Rotation(Gf.Vec3d(0, 0, 1), yaw).TransformDir(Gf.Vec3d(*map_xy, 0))
    field.AddTranslateOp().Set(Gf.Vec3d(local_xy[0] - rotated[0], local_xy[1] - rotated[1], -.085))
    field.AddRotateZOp().Set(yaw)

    for name, intensity, angles in (("Key", 1500, (20, -18, 0)), ("Fill", 500, (-42, 24, 0))):
        light = UsdLux.DistantLight.Define(stage, f"/{name}")
        light.CreateIntensityAttr(intensity)
        light.AddRotateXYZOp().Set(Gf.Vec3f(*angles))
    if stage.GetCompositionErrors():
        raise ValueError("Could not compose field and trajectory")
    clearance = check_basket_clearance(stage)
    destination.parent.mkdir(parents=True, exist_ok=True)
    if not stage.GetRootLayer().Export(str(destination)):
        raise OSError(f"Could not write {destination}")
    return clearance


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trajectory", type=Path)
    parser.add_argument("--view", choices=VIEWS, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    trajectory, destination = args.trajectory.resolve(strict=True), args.output.resolve()
    if destination.suffix != ".usda" or destination in (trajectory, FIELD):
        parser.error("choose a separate .usda output")
    clearance = build(trajectory, args.view, destination)
    print(f"Minimum basket clearance at recorded poses: {clearance * 1000:.1f} mm")


if __name__ == "__main__":
    main()
