import csv
import ctypes
import json
import sys
from pathlib import Path
import numpy as np

from common import WORK as work, signal

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import drive
from float_physx import FloatModuleLoad, FloatWheelLoad

calibrated = "--calibrated" in sys.argv

full = "--module" in sys.argv
candidate = "--ff450" in sys.argv
label = (
    ("module450-" if candidate else "module-")
    if full
    else ("cal-" if calibrated else "")
)


def simulate(run):
    from pxr import Gf, Usd, UsdPhysics

    events = [
        json.loads(line)
        for line in (run / "converted/events.jsonl").read_text().splitlines()
    ]
    steps = [
        e
        for e in events
        if e["event"] == "float_step" and e["kind"] in ("drive", "steer")
    ]
    cmd = [
        signal(
            run,
            u,
            "cmd",
            [
                "steer_body_deg",
                "steer_rate_dps",
                "steer_accel_dps2",
                "wheel_body_rpm",
                "wheel_accel_rpm_s",
                "duration_us",
            ],
        )
        for u in (1, 2, 3)
    ]
    obs = [
        signal(run, u, "state", ["steer_body_deg", "wheel_body_rpm"]) for u in (1, 2, 3)
    ]
    start = max(s[0, 0] for s in cmd)
    end = steps[-1]["t"] + steps[-1]["seconds"]
    times = np.arange(start, end + drive.DT, drive.DT)
    series = []
    for samples in cmd:
        c = samples[np.searchsorted(samples[:, 0], times, side="right") - 1]
        age = times - c[:, 0]
        dt = np.minimum(age, c[:, 6] * 1e-6)
        moving = age < c[:, 6] * 1e-6
        series.append(
            np.column_stack(
                [
                    c[:, 1] + dt * c[:, 2] + 0.5 * dt * dt * c[:, 3],
                    (c[:, 2] + dt * c[:, 3]) * moving,
                    c[:, 3] * moving,
                    c[:, 4] + dt * c[:, 5],
                ]
            )
            if full
            else c[:, 1:5]
        )
    targets = np.column_stack(series)
    stage = Usd.Stage.CreateInMemory()
    mount = UsdPhysics.FixedJoint.Define(stage, "/World/Stand")
    mount.CreateBody1Rel().SetTargets(["/World/Robot/Geometry/base_link"])
    mount.CreateLocalPos0Attr(Gf.Vec3f(0, 0, 0.5))
    trace = np.empty((len(times), 9))
    with drive.open_bench(
        drive.DEFAULT_ASSET,
        work / "physx450.so" if candidate else drive.DEFAULT_LIBRARY,
        stage=stage,
    ) as bench:
        plant = bench.plant
        pos = bench.articulation.get_dof_positions().copy()
        for u, (steer, _) in enumerate(plant.dofs):
            pos[0, steer] = (
                np.deg2rad(targets[0, u * 4] - plant.zero_deg[u]) * plant.signs[u]
            )
        bench.articulation.set_dof_positions(pos, plant.indices)
        load = None
        if full:
            load = FloatModuleLoad(
                plant,
                *[
                    [
                        json.loads((work / f"{axis}-id{u}.json").read_text())
                        for u in (1, 2, 3)
                    ]
                    for axis in ("plant", "steer")
                ],
            )
        elif calibrated:
            load = FloatWheelLoad(
                plant,
                [
                    json.loads((work / f"plant-id{u}.json").read_text())
                    for u in (1, 2, 3)
                ],
            )
        heights = []
        for i, row in enumerate(targets):
            trace[i] = plant.read_joints()
            target = (ctypes.c_float * 12)(*row)
            if load:
                load.step(target, trace[i])
            else:
                plant.apply_currents(plant.firmware.module_currents(target, trace[i]))
            bench.advance()
            if i % 100 == 0:
                heights.append(float(bench.articulation.get_root_transforms()[0, 2]))
        assert min(heights) > 0.48 and max(heights) < 0.52, (min(heights), max(heights))
    np.savez_compressed(
        work / (label + run.name + ".npz"), time=times, feedback=trace, targets=targets
    )
    rows = []
    for step in steps:
        for u, s in enumerate(obs):
            w = s[(s[:, 0] >= step["t"]) & (s[:, 0] < step["t"] + step["seconds"])]
            rpm = np.interp(w[:, 0], times, trace[:, 3 * u + 2])
            angle = np.interp(
                w[:, 0], times, np.rad2deg(np.unwrap(np.deg2rad(trace[:, 3 * u])))
            )
            tail = w[:, 0] >= step["t"] + step["seconds"] - 1
            sign = np.sign(step["rpm"]) or 1
            for name, real, sim in [
                ("peak_rpm", max(sign * w[:, 2]), max(sign * rpm))
                if step["kind"] == "drive"
                else ("coupling_rpm", max(abs(w[:, 2])), max(abs(rpm))),
                ("tail_rpm", np.mean(sign * w[tail, 2]), np.mean(sign * rpm[tail])),
                (
                    "angle_change_deg",
                    np.mean(w[-10:, 1]) - w[0, 1],
                    np.mean(angle[-10:]) - angle[0],
                ),
            ]:
                rows.append(
                    [
                        run.name,
                        step["index"],
                        step["kind"],
                        step["rpm"] or step["deg"],
                        u + 1,
                        name,
                        real,
                        sim,
                    ]
                )
    return rows


app = drive.start_app(cpu_threads=2)
try:
    with (work / (label + "comparison.csv")).open("w") as f:
        writer = csv.writer(f)
        writer.writerow(
            ["run", "step", "kind", "target", "unit", "metric", "real", "sim"]
        )
        for run in sorted((work / "logs/2026-12-02/float").iterdir())[
            4 if candidate else 2 if (calibrated or full) else 0 : 5 if candidate else 3
        ]:
            writer.writerows(simulate(run))
            f.flush()
            print("completed", run.name, flush=True)
except Exception:
    import traceback

    traceback.print_exc()
    raise
finally:
    app.close()
