"""Plot one complete held-out firmware run and enlarge the launch and steering."""

import json
import sys
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from common import WORK, signal

run = next((WORK / "logs/2026-12-02/float").glob("*002743*"))
events = list(
    map(json.loads, (run / "converted/events.jsonl").read_text().splitlines())
)
steps = [e for e in events if e.get("event") == "float_step"]
start = steps[0]["t"]
forward = next(s["t"] for s in steps if s["kind"] == "drive" and s["rpm"] > 0)
reverse = next(s["t"] for s in steps if s["kind"] == "drive" and s["rpm"] < 0)
turn = next(s["t"] for s in steps if s["kind"] == "steer")
fig, axes = plt.subplots(3, 4, figsize=(14.5, 7.5), layout="constrained")
extra = WORK / ("module450-" + run.name + ".npz")
physx = np.load(extra) if extra.exists() else None
colors = {
    "Hardware": "#b24e29",
    "Firmware + fitted plant": "#086d87",
    "Isaac / PhysX": "#6a59a5",
}
for unit, row in enumerate(axes, 1):
    obs = signal(run, unit, "state", ["wheel_body_rpm", "steer_body_deg"])
    full = np.load(WORK / f"full-{unit}-{run.name}.npz")
    wd = json.loads((WORK / f"plant-id{unit}.json").read_text())["delay_ms"] * 0.001
    sd = json.loads((WORK / f"steer-id{unit}.json").read_text())["delay_ms"] * 0.001
    for col, (axis, t0, limit, result, ylabel) in enumerate(
        zip(
            row,
            [forward, reverse, turn, turn],
            [0.7, 0.7, 0.9, 0.9],
            ["wheel", "wheel", "angle", "wheel"],
            ["rpm", "rpm", "degrees", "rpm"],
        )
    ):
        delay = sd if col >= 2 else wd
        if physx:
            values = physx["feedback"][
                :, 3 * (unit - 1) + (0 if result == "angle" else 2)
            ]
            if result == "angle":
                values = np.rad2deg(np.unwrap(np.deg2rad(values)))
                values -= 360 * round(values[np.argmin(abs(physx["time"] - t0))] / 360)
            axis.plot(
                physx["time"] + delay - t0,
                values,
                color=colors["Isaac / PhysX"],
                ls="--",
                lw=1.5,
                label="Isaac / PhysX",
            )
        axis.plot(
            full["time"] + delay - t0,
            full[result],
            color=colors["Firmware + fitted plant"],
            lw=1.6,
            label="Firmware + fitted plant",
        )
        sub = (obs[:, 0] >= t0 - 0.08) & (obs[:, 0] <= t0 + limit)
        axis.plot(
            obs[sub, 0] - t0,
            obs[sub, 2 if result == "angle" else 1],
            color=colors["Hardware"],
            lw=1,
            marker=".",
            ms=3.5,
            label="Hardware",
        )
        axis.axvline(0, color=".65", lw=0.8)
        axis.set_xlim(-0.05, limit)
        axis.set_ylim([(-5, 52), (-52, 5), (-5, 52), (-21, 21)][col])
        axis.set_ylabel((f"ID {unit}  ·  " if col == 0 else "") + ylabel)
        axis.grid(alpha=0.2)
        if unit == 1:
            axis.set_title(
                [
                    "+20 rpm launch",
                    "−20 rpm launch",
                    "+45° steering angle",
                    "Wheel speed during steering",
                ][col],
                fontsize=11,
            )
        if unit == 3:
            axis.set_xlabel("Time from step (s)")
handles, labels = axes[0, 0].get_legend_handles_labels()
fig.legend(
    handles, labels, loc="outside lower center", ncols=len(labels), frameon=False
)
fig.suptitle(
    "Floated differential swerve  |  Held-out firmware 73b11c18\nRecorded per-wheel commands, 1 ms controller step, 00:27:43 JST",
    fontsize=15,
)
fig.savefig(sys.argv[1], dpi=158)
