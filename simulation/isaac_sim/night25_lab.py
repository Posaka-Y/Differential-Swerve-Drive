"""One matched GPU batch, with identical neutral pre-roll and static upper pose."""

import json
import os
import subprocess
import time

import numpy as np
from control_cases import layout, scenario
from night25_data import TMP, save
from night25_model import CURRENT, ROUTES, e
from simulation_process import run_simulation
from v3_field_lab import data_root
from v3_overnight import DEFAULT, HERE, UPPER, prepare


def batch(controls, deadline, probe=False):
    path = (TMP / "lab").resolve()
    root = data_root(None)
    if not (path / "inputs/cross20.npz").exists():
        prepare(path, root)
    # Align all lanes to the control comparison instead of cross20's initial steering.
    with np.load(path / "inputs/cross20.npz") as data:
        cmd, initial = data["cmd"].copy(), data["initial"].copy()
    initial[:, 0] = [90, 90, 270]
    initial[:, 1] = 0
    cmd[:, :, 0] = initial[:, 0]
    cmd[:, :, 1:] = 0
    np.savez(path / "inputs/cross20.npz", cmd=cmd, initial=initial)
    lanes = []
    for route in ROUTES:
        a, b, cap = e.tr.ROUTES[route]
        gains = {
            str(i): dict(DEFAULT, drive_accel_ff_gain=c[0] / 2, kp_yaw=c[3])
            for i, c in enumerate(controls)
        }
        for l in layout(
            [
                scenario(
                    route,
                    {"delay_ms": 5, "friction": 0.45, "toe1": 0, "toe2": 0, "toe3": 0},
                )
            ],
            gains,
            0,
        ):
            _, ff, p, _, lead = controls[int(l["setting"])]
            l.update(
                arch="v3",
                fixed_upper_deg_mm=UPPER,
                preview_ms=40,
                lead_ms=lead,
                map_feedback=True,
                night_gains=[ff, p],
                lidar=True,
                seed=20261223,
                trench={"speed": 2.0, "accel": a, "brake": b, "cap": cap},
            )
            lanes.append(l)
    cfg = path / ("probe.json" if probe else "final.json")
    save(
        cfg,
        {
            "rig": "stowed_rollers",
            "gyro_hz": 1000,
            "closed": True,
            "duration_s": 0.25 if probe else 55,
            "lanes": lanes,
            "data_root": str(root),
        },
    )
    env = dict(os.environ, OMNI_KIT_ACCEPT_EULA="YES", ACCEPT_EULA="Y")
    env.pop("OPENAI_API_KEY", None)
    cfg.with_suffix(".npz").unlink(missing_ok=True)
    with cfg.with_suffix(".log").open("w") as log:
        run_simulation(
            [env["DSD_LAB_PYTHON"], str(HERE / "v3_field_lab.py"), str(cfg)],
            timeout=max(0.01, deadline - time.time()),
            env=env,
            stdout=log,
            stderr=subprocess.STDOUT,
        )
    with np.load(cfg.with_suffix(".npz")) as data:
        meta = json.loads(str(data["meta"]))
    results = []
    for lane, row, failed in zip(lanes, meta["closed"], meta["failed"], strict=True):
        result = {
            "route": lane["case"],
            "control": controls[int(lane["setting"])],
            "reason": row["reason"],
            "failed": bool(failed or row.get("rest_fault")),
        }
        for k in ("yaw", "position", "steer95"):
            result[k] = row.get(k)
        results.append(result)
    return results


if __name__ == "__main__":
    print(
        batch(
            [CURRENT, (4, 0.8, 0.9, 5, 20), (2, 0.9, 1.1, 7, 30)],
            time.time() + 120,
            True,
        )
    )
