"""Resolve the probe's reported contact patches for a straight-line trial."""

import json
import sys
from pathlib import Path

import numpy as np


def resolve(patches, order, yaw_deg=None):
    """Return world normal and friction resultants, and forward normal torque/r.

    A report at tick t belongs to the step starting at t-1. The three wheels
    have opposite CAD polarities, so orient each axle toward the initial left direction.
    """
    center, axes = patches["arr_0"], patches["arr_1"]
    yaw = np.deg2rad(yaw_deg if yaw_deg is not None else np.zeros(len(order)))
    left = np.column_stack((np.cos(yaw), np.sin(yaw), np.zeros_like(yaw)))
    normal = np.zeros_like(center, dtype=float)
    friction = np.zeros_like(normal)
    equivalent = np.zeros(center.shape[:-1])
    for wheel, paths in enumerate(patches["paths"]):
        # Isaac get_contact_data (6 buffers) followed by get_friction_data (4).
        f, point, direction, _, count, start, tangential, _, nf, sf = (
            patches[f"arr_{2 + 10 * wheel + i}"] for i in range(10)
        )
        for sensor, path in enumerate(paths):
            lane = order.index(int(path.split("/env_")[1].split("/")[0]))
            for counts, starts, sliding in ((count, start, False), (nf, sf, True)):
                times, filters = np.nonzero(counts[:, sensor])
                for index in range(int(counts[:, sensor].max())):
                    valid = counts[times, sensor, filters] > index
                    t = times[valid]
                    ix = (t, starts[t, sensor, filters[valid]] + index)
                    if sliding:
                        np.add.at(friction[:, lane, wheel], t, tangential[ix])
                        continue
                    force = f[ix] * direction[ix]
                    np.add.at(normal[:, lane, wheel], t, force)
                    prev = np.maximum(t - 1, 0)
                    arm = point[ix] - center[prev, lane, wheel]
                    axis = axes[prev, lane, wheel]
                    moment = (np.cross(arm, force) * axis).sum(axis=1) * np.sign(
                        axis @ left[lane]
                    )
                    np.add.at(equivalent[:, lane, wheel], t, moment / 0.034)
    return normal, friction, equivalent


def main(root):
    from simulation.isaac_sim.axle_friction import raw_to_joint_nm

    with (
        np.load(root / "probe.npz") as probe,
        np.load(root / "contacts.npz") as patches,
    ):
        order = json.loads(str(probe["info"]))["order"]
        lanes = json.loads((root / "batch.json").read_text())["lanes"]
        normal, friction, equivalent = resolve(
            patches, order, [lanes[i]["yaw"] for i in order]
        )
        contact = normal.sum(2) + friction.sum(2) + probe["forces"][:, :, 3:].sum(2)
        contact[1:] += probe["roller"][:-1].sum(2)
        raw = probe["raw"] @ [1, -1, -1]
        print("lane, total XYZ N, normal torque/r N, commanded torque/r N")
        for window in [slice(1, 51), slice(-1000, None)]:
            print(window)
            print(
                np.round(
                    np.column_stack(
                        (
                            order,
                            contact[window].mean(0),
                            equivalent[window].sum(2).mean(0),
                            raw_to_joint_nm("drive", raw[window].mean(0)) / 0.034,
                        )
                    ),
                    4,
                )
            )


if __name__ == "__main__":
    main(Path(sys.argv[1]))
