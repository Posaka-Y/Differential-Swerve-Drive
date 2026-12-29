"""Free rolling on the competition surface in PhysX. No arm or suction here.

Run before the RGB/servo study. Passive motion is independent of the
controller until seating. A 2 ms trace can therefore be paired exactly
between controllers. Include both native floor and diagnostic plane.
"""

import argparse
from pathlib import Path

import numpy as np
from drive import start_app


def record(floor, out):
    from fast_four_ball import calm_contacts, plane_contact
    from four_ball_physx import DT, FieldPhysics
    from omni.physics.tensors import create_simulation_view
    from omni.physx import get_physx_simulation_interface
    from opening_four_ball import make_stage
    from perception.occluded_ball import RADIUS_M
    from pxr import UsdUtils

    stage = make_stage()
    if floor == "plane":
        plane_contact(stage)
    stage.RemovePrim("/World/Pusher")
    name = "Red04"
    calm_contacts(stage, names=[name])
    cache = UsdUtils.StageCache.Get()
    key = cache.Insert(stage)
    engine = get_physx_simulation_interface()
    engine.attach_stage(key.ToLongInt())
    try:
        engine.simulate(DT, 0.0)
        engine.fetch_results()
        tensor = create_simulation_view("numpy", stage_id=key.ToLongInt())
        sim = FieldPhysics(engine, tensor, [name])
        view = sim.balls[name]
        for _ in range(200):
            sim.step()
        traces = {}
        for vx, vy in [(v, 0) for v in (0, 10, 20, 30, 40, 50, 60, 80, 120, -30, -50)] + [
            (0, 30),
            (0, 50),
            (20, 20),
            (40, 25),
        ]:
            # Clear floor just west of the timber. Ball spin satisfies
            # v + omega x (0, 0, -radius) = 0 at the contact point.
            pos = np.array([[1.45, 1.90, RADIUS_M, 0, 0, 0, 1]], np.float32)
            vel = np.array([[vx, vy, 0.0, -vy / RADIUS_M, vx / RADIUS_M, 0.0]], np.float32) * 0.001
            view.set_transforms(pos, sim.indices)
            view.set_velocities(vel, sim.indices)
            trace = []
            for _ in range(round(4.0 / DT) + 1):
                trace.append([*view.get_transforms()[0, :3], *view.get_velocities()[0]])
                sim.step()
            samples = np.array(trace, dtype=float)
            samples[:, :2] -= samples[0, :2].copy()
            traces[f"{vx}_{vy}"] = samples
            print(
                floor,
                vx,
                vy,
                "displacement and speed at 1 s [mm, mm/s]",
                np.round(samples[round(1 / DT), [0, 1, 3, 4]] * 1000, 2),
                flush=True,
            )
        np.savez_compressed(out / f"{floor}.npz", dt=DT, **traces)
    finally:
        engine.detach_stage()
        cache.Erase(key)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("work", type=Path)
    args = ap.parse_args()
    args.work.mkdir(parents=True, exist_ok=True)
    app = start_app(cpu_threads=4)
    status = 1
    try:
        for surface in ("native", "plane"):
            record(surface, args.work)
        status = 0
    except Exception:  # noqa: BLE001 - Kit terminates the process at close, preserve the traceback.
        import traceback

        traceback.print_exc()
    finally:
        app.close(exit_code=status)
