"""Negative control: simulate both untouched camps for 13 s without any motion."""

import argparse
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "isaac_sim"))
from drive import start_app
from fast_four_ball import calm_contacts, plane_contact
from four_ball_physx import DT


def measure(plane):
    from omni.physics.tensors import create_simulation_view
    from omni.physx import get_physx_simulation_interface
    from opening_four_ball import make_stage
    from pxr import UsdUtils

    stage = make_stage()
    stage.GetPrimAtPath("/World/Pusher").SetActive(False)
    if plane:
        plane_contact(stage)
    for team in ("Red", "Blue"):
        calm_contacts(stage, team + "Camp", [f"{team}{n:02d}" for n in range(1, 16)])
    cache = UsdUtils.StageCache.Get()
    cid = cache.Insert(stage)
    engine = get_physx_simulation_interface()
    if not engine.attach_stage(cid.ToLongInt()):
        raise RuntimeError("PhysX failed to attach")
    try:
        engine.simulate(DT, 0.0)
        engine.fetch_results()
        tensor = create_simulation_view("numpy", stage_id=cid.ToLongInt())
        cams = [
            tensor.create_rigid_body_view(f"/World/Field/Baskets/{side}Camp") for side in ("Red", "Blue")
        ]
        samples = []
        for i in range(1, round(13.0 / DT) + 1):
            engine.simulate(DT, i * DT)
            engine.fetch_results()
            samples.append([v.get_transforms()[0, :3].copy() for v in cams])
        data = np.array(samples)
        result = {}
        for i, x in enumerate([1.787, 5.213]):
            delta = data[:, i, :] - [x, 3.462, 0.0]
            result[("red", "blue")[i]] = {
                "peak_xy_mm": float(np.linalg.norm(delta[:, :2], axis=1).max() * 1000),
                "low_z_mm": float(delta[:, 2].min() * 1000),
                "high_z_mm": float(delta[:, 2].max() * 1000),
                "final_xyz_m": data[-1, i].tolist(),
            }
        return result
    finally:
        engine.detach_stage()
        cache.Erase(cid)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    app = start_app(cpu_threads=4)
    status = 1
    try:
        results = {k: measure(k == "plane") for k in ("original", "plane")}
        args.out.write_text(json.dumps(results, indent=2) + "\n")
        status = 0
    finally:
        app.close(exit_code=status)
