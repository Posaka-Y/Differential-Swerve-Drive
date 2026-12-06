"""Replay the 300 rpm disagreement at the origin with a shared departure state."""
import argparse
import json
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import drive
from heading_hold_trials import trial, LIDAR_FORWARD_DEG
from straight_f405_drive_trials import F405Yaw, IMU, load_f405, tune_drive, write_json

FIELDS = ("root_transforms", "root_velocities", "dof_positions", "dof_velocities")


def snapshot(plant):
    art = plant.articulation
    return dict(names=list(art.shared_metatype.dof_names),
                **{key: getattr(art, "get_" + key)().tolist() for key in FIELDS})


def restore(plant, state):
    art = plant.articulation
    if list(art.shared_metatype.dof_names) != state["names"]:
        raise ValueError("Articulation joint order differs")
    for key in FIELDS:
        getattr(art, "set_" + key)(np.asarray(state[key], dtype=np.float32), plant.indices)
    actual = snapshot(plant)
    for key in FIELDS:
        np.testing.assert_allclose(actual[key], state[key], atol=1e-5, rtol=1e-5)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("backend", choices=["sim", "lab"])
    p.add_argument("directory", type=Path)
    args = p.parse_args()
    directory = args.directory
    directory.mkdir(parents=True, exist_ok=True)
    # Isaac Sim reference group 18: rpm, direction, friction, initial steer offset, sensor seed.
    case = (300, 1, .65, 0., 4051219)
    if args.backend == "sim":
        app = drive.start_app(cpu_threads=2)
    else:
        from isaaclab.app import AppLauncher
        app = AppLauncher(headless=True, device="cuda:0").app
    status = 1
    try:
        api = load_f405(drive.DEFAULT_LIBRARY.with_name("libdsd_sim_f405.so"))
        config = SimpleNamespace(usd=drive.DEFAULT_ASSET, library=drive.DEFAULT_LIBRARY, device="cuda:0", poses=None)
        state_file = directory / "departure.json"
        for profile in ("50hz_stock", "50hz_steer"):
            def align(plant):
                write_json(directory / f"{args.backend}-{profile}-before.json", snapshot(plant))
                if args.backend == "sim" and profile == "50hz_stock":
                    write_json(state_file, snapshot(plant))
                restore(plant, json.loads(state_file.read_text()))

            path = directory / f"{args.backend}-{profile}.json"
            if args.backend == "sim":
                def setup(driver, resources):
                    tune_drive(driver.bench.plant.firmware, None, profile.endswith("_steer"))
                    obs = F405Yaw(api, driver, IMU["50hz"], case[-1], resources)
                    driver.heading_hold.observe = obs.observe
                    return obs.sample
                trial(config, "current", case[:3], path, setup,
                      initial_steer_deg=LIDAR_FORWARD_DEG + case[3], before_drive=align)
            else:
                from lab_straight_compare import run_batch
                rows, = run_batch(config, [profile], case, before_drive=align)
                write_json(path, rows)
        if args.backend == "lab":
            result = {}
            for profile in ("50hz_stock", "50hz_steer"):
                a,b = [json.loads((directory / f"{backend}-{profile}.json").read_text()) for backend in ("sim","lab")]
                result[profile] = {name: max(abs(r["left_m"]) for r in rows[:300]) for name,rows in (("sim_peak_m",a),("lab_peak_m",b))}
                for key in ("targets_rpm","measured_rpm","steer_deg"):
                    result[profile][key+"_first_difference_s"] = next((r["t_s"] for r,s in zip(a,b) if np.max(np.abs(np.asarray(r[key])-s[key])) > .01), None)
            write_json(directory / "comparison.json", result)
        status = 0
    finally:
        app.close(exit_code=status)


if __name__ == "__main__":
    main()
