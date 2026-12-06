"""Replay the held-out grounded profile in the 1 ms firmware/PhysX CAD bench."""
import argparse
import csv
import ctypes
import gzip
import json
from pathlib import Path

import numpy as np

import drive
from float_physx import FloatModuleLoad


class ChassisOnly:
    def configure(self, robot):
        from pxr import Usd, UsdPhysics
        stage = robot.GetStage()
        upper = robot.GetPath().AppendPath("Geometry/base_link/tn__139_/z_frame_3")
        if not stage.GetPrimAtPath(upper):
            raise ValueError("Missing CAD upper body")
        for prim in list(Usd.PrimRange(robot)):
            if prim.IsA(UsdPhysics.Joint):
                joint = UsdPhysics.Joint(prim)
                bodies = joint.GetBody0Rel().GetTargets() + joint.GetBody1Rel().GetTargets()
                if any(body.HasPrefix(upper) for body in bodies):
                    prim.SetActive(False)
        stage.GetPrimAtPath(upper).SetActive(False)

    def bind(self, plant):
        if any(n in plant.articulation.shared_metatype.dof_names for n in ("link","z_link","r_link")):
            raise RuntimeError("Upper-body joint still active")


def read(path, fields):
    with gzip.open(path, "rt") as f:
        return np.array([[float(r[c]) for c in fields] for r in csv.DictReader(f) if all(r[c] for c in fields)])


def replay(args):
    events = [json.loads(s) for s in (args.run/"converted/events.jsonl").read_text().splitlines()]
    steps = [e for e in events if e.get("event")=="float_step"]
    folder = args.run/"converted/signals"
    time = np.arange(steps[0]["t"], steps[-1]["t"] + steps[-1]["seconds"], drive.DT)
    commands = []
    for u in range(1,4):
        arr = read(folder/f"u{u}_cmd.csv.gz",["t_host","steer_body_deg","steer_rate_dps","steer_accel_dps2","wheel_body_rpm","duration_us"])
        row = arr[np.searchsorted(arr[:,0],time,side="right").clip(1)-1]
        age = time-row[:,0]
        delta = np.clip(age,0,row[:,5]*1e-6)
        active = age < row[:,5]*1e-6
        commands.append(np.column_stack([row[:,1]+delta*row[:,2]+.5*delta**2*row[:,3],
                                         (row[:,2]+delta*row[:,3])*active,row[:,3]*active,row[:,4]]))
    targets = np.column_stack(commands)
    params = json.loads((Path(__file__).parent/"float_calibration/parameters.json").read_text())["axes"]
    trace = []
    with drive.open_bench(args.usd.resolve(),args.library.resolve(),initial_steer_deg=0.,arm=ChassisOnly()) as bench:
        load = FloatModuleLoad(bench.plant,*[[params[key][str(u)] for u in range(1,4)] for key in ("plant","steer")])
        for i, target in enumerate(targets):
            state = bench.plant.read_joints()
            load.step((ctypes.c_float*12)(*target),state)
            if i%10==0:
                trace.append([time[i],*bench.articulation.get_root_transforms()[0,:3],*state,*load.current])
            bench.advance()
    data = np.array(trace)
    assert np.isfinite(data).all()
    args.output.mkdir(parents=True,exist_ok=True)
    np.savez_compressed(args.output/"cad.npz",trace=data)
    for s in steps:
        if s["kind"]=="drive":
            a,b = np.searchsorted(data[:,0], [s["t"],s["t"]+s["seconds"]+.5])
            print("CAD leg",s["rpm"],"delta mm",1000*(data[b,1:3]-data[a,1:3]),flush=True)


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("run","usd","library","output"):
        parser.add_argument(key,type=Path)
    args=parser.parse_args()
    app=drive.start_app(cpu_threads=2)
    try:
        replay(args)
    finally:
        app.close()
