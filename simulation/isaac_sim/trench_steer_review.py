"""Offline only: align saved 100 Hz steer jumps to V3 inhibit logs and isolate the input."""
import csv
import json
import math
import re
import sys
from pathlib import Path

import numpy as np
from pxr import Gf, Usd, UsdGeom, UsdPhysics
from drive import DEFAULT_ASSET
from field_alignment import FRONT, WHEEL_SIGNS, MODULES
from v3_field_lab import library, Vec, Raw


def wheel_zeros():
    # Same USD wheel axes and field_lab motor order, without starting a physics scene.
    stage = Usd.Stage.Open(str(DEFAULT_ASSET))
    cache = UsdGeom.XformCache()
    root, = [p for p in stage.Traverse() if p.HasAPI(UsdPhysics.ArticulationRootAPI)]
    inv = cache.GetLocalToWorldTransform(root).GetInverse()
    zeros = {}
    for p in stage.Traverse():
        if p.IsA(UsdPhysics.RevoluteJoint) and p.GetName().startswith("wheel_link_"):
            joint = UsdPhysics.RevoluteJoint(p)
            parent = stage.GetPrimAtPath(joint.GetBody0Rel().GetTargets()[0])
            axis = Gf.Vec3d.Axis("XYZ".index(joint.GetAxisAttr().Get()))
            local = Gf.Quatd(joint.GetLocalRot0Attr().Get()).Transform(axis)
            x, y, _ = (cache.GetLocalToWorldTransform(parent)*inv).TransformDir(local)
            zeros[p.GetName()] = math.degrees(math.atan2(-x, y))
    return np.array([zeros[f"wheel_link_{i}"] for i in (2,1,3)])


def isolate(lib, module, before, after):
    # Hold a constant target and zero rotor speeds. Inject just the sample discontinuity.
    angles = Vec(*FRONT)
    angles[module] = before
    ctx = lib.v3_sim_create(Vec(*MODULES), 0, 0, 0, 0, 0, 0, .2, 2, 600)
    try:
        if not ctx or not lib.v3_sim_arm_and_seed(ctx, 0, angles):
            raise ValueError("failed to seed V3")
        for ms in (0, 1):
            if ms:
                angles[module] = after
            ok = lib.v3_sim_step_1ms(ctx, ms*1000, *([0.]*6), angles, Vec(), Vec(), Raw(), Vec())
            if not ms and not ok:
                raise ValueError("initial hold failed")
        return bool(ok)
    finally:
        lib.v3_sim_destroy(ctx)


def review(folder):
    lib, zeros = library(), wheel_zeros()
    with np.load(folder/"inputs/cross20.npz") as inputs:
        initial = inputs["initial"][:,0]
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(["batch","lane","case","module","stop_s","before_deg","after_deg",
                     "joint_before_deg","joint_after_deg","jump_deg","encoder_delta_deg",
                     "jump_end_s","inhibit_steer","inhibit_target","raw_error","continuous_error",
                     "status","raw_permitted","accumulated_permitted"])
    total = stops = jumps = aligned = 0
    for path in sorted(folder.glob("*.npz")):
        lanes = json.loads(path.with_suffix(".json").read_text())["lanes"]
        # v3_isaac_bridge starts 30 ms before the lane clock. Log has no lane ID.
        log = path.with_suffix(".log").read_text()
        events = re.findall(r"V3 inhibit module (\d+) at (\d+) ms: errors 16, steer ([-.\d]+), target ([-.\d]+)", log)
        with np.load(path) as data:
            traces = data["trace"]
            closed = json.loads(str(data["meta"]))["closed"]
        for i, (lane, a, stop) in enumerate(zip(lanes, traces, closed, strict=True)):
            total += 1
            stopped = stop["reason"] == "firmware_stop"
            stops += stopped
            toe = np.array([lane["params"][f"toe{k}"] for k in (1,2,3)])
            start = (-90*WHEEL_SIGNS + toe + initial - FRONT - zeros + 180)%360-180
            for j, k in np.argwhere(abs(np.diff(a[:,10:13],axis=0)) > 360):
                jumps += 1
                at_stop = stopped and a[j,0] < stop["motion_s"] <= a[j+1,0]+1e-8
                aligned += at_stop
                before, after = a[j:j+2,10+k]
                u, v = np.rint(np.array([before,after])*4096/360).astype(int)
                delta = ((v-u+2048)%4096-2048)*360/4096
                offset = initial[k]-start[k]
                hits = [(float(m),float(t)) for mod,ms,m,t in events
                        if int(mod)==k+1 and int(ms)==round(stop["motion_s"]*1000)+30]
                if at_stop and len(hits)==1:
                    measured, target = hits[0]
                    continuous = measured-(after-before-delta)
                    detail = [measured, target, round(measured-target,3), round(continuous-target,3)]
                    raw = isolate(lib,k,target,measured)
                    corrected = isolate(lib,k,target,continuous)
                else:
                    detail = [None]*4
                    raw = corrected = None
                writer.writerow([path.stem,i,lane["case"],k+1,stop["motion_s"],
                                 *[round(x,3) for x in (before,after,before-offset,after-offset,after-before,delta)],
                                 round(a[j+1,0],3), *detail,
                                 "at_stop" if at_stop else "other", raw, corrected])
    print(f"{total} lanes, {stops} firmware stops, {jumps} jumps, {aligned} aligned",file=sys.stderr)


if __name__ == "__main__":
    review(Path(sys.argv[1]))
