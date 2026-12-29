"""Offline /trial/sample review for DEV9 out-and-back logs. No hardware access."""

import json
import math
import sys
from pathlib import Path

import numpy as np
from mcap.reader import make_reader

from tools.constants.robot_constants import DRIVE


def review(folder):
    result = json.loads((folder / "result.json").read_text())
    if not result["off"] or not result["completed"]:
        raise ValueError(
            "Only completed, output-off trials have all three rest windows"
        )
    with next((folder / "bag").glob("*.mcap")).open("rb") as stream:
        samples = [
            json.loads(m.data[8:].rstrip(b"\0"))
            for _, _, m in make_reader(stream).iter_messages(topics=["/trial/sample"])
        ]
    first = next(i for i, r in enumerate(samples) if r["phase"] == "start")
    last = next(i for i, r in enumerate(samples) if r["phase"] == "stopping")
    rows = samples[first : last + 1]
    t = np.array([r["t"] for r in rows])
    if not np.all((np.diff(t) > 0) & (np.diff(t) < 0.1)):
        raise ValueError("unexpected sample spacing")
    rpm = rows[0]["trial_rpm_limit"]
    if any(r["trial_rpm_limit"] != rpm or r["run_id"] != folder.name for r in rows):
        raise ValueError("mixed trial or target")
    _, x, y, heading, vx, vy, omega = np.array([r["odometry"] for r in rows]).T
    dx, dy = x - x[0], y - y[0]
    c, s = np.cos(heading[0]), np.sin(heading[0])
    x, y = c * dx + s * dy, c * dy - s * dx
    yaw = np.unwrap(heading) - heading[0]
    forward = vx * np.cos(yaw) - vy * np.sin(yaw)
    command = np.array([r["vx"] for r in rows])
    ref = np.array([r["x_ref"] for r in rows])
    cap = rpm * math.tau * DRIVE["wheel_radius_m"] / 60
    report = {
        "trial": folder.name,
        "rpm": rpm,
        "max_sample_ms": 1000 * np.diff(t).max(),
    }
    for leg, direction, rest in [("out", 1, "turn"), ("back", -1, "home")]:
        stop = result["leg_stops"][leg]
        end = stop["t"]
        a, b = result["windows"][rest]
        still = (t >= a) & (t <= b)
        idx = np.flatnonzero([r["phase"] == leg for r in rows])

        def crossing(v, direction=direction, idx=idx):
            above = np.flatnonzero(direction * v[idx] >= cap / 2)
            if not len(above):
                raise ValueError("missing half speed crossing")
            return t[idx[above[0]]]

        goal = 0.8 if direction == 1 else 0
        remaining = direction * (goal - x[still].mean())
        lag = direction * (ref[idx] - x[idx])
        dist = stop["remaining_m"] - remaining
        at_cap = idx[direction * command[idx] > cap - 1e-6]
        cruise = (t >= t[at_cap[0]] + 0.5) & (t <= t[at_cap[-1]] - 0.5)
        first_move = np.flatnonzero(direction * (x[idx] - x[idx[0]]) >= 0.005)[0]
        # Recover the latest interrupted dwell from the same three conditions
        # as the deployed tape_cycle.Plan. Keep host time distinct from drive_ms.
        wait = np.flatnonzero((t >= end) & (t < a - 0.5))
        interrupted = []
        held = False
        for j in wait:
            wheel = rows[j]["drive"][4:7]
            speed = math.hypot(vx[j], vy[j])
            quiet = speed < 0.01 and abs(omega[j]) < 0.02 and max(map(abs, wheel)) < 3
            if held and not quiet:
                interrupted.append(
                    {
                        "after_stop_ms": 1000 * (t[j] - end),
                        "wheel_rpm": wheel,
                        "speed_mm_s": speed * 1000,
                        "yaw_rad_s": omega[j],
                        "drive_stamp_us": rows[j]["drive"][0],
                    }
                )
            held = quiet
        report[leg] = {
            "dwell_resets": interrupted,
            "ms_to_first_5mm": 1000 * (t[idx[first_move]] - t[idx[0]]),
            "time_of_peak_lag_s": t[idx[lag.argmax()]] - t[idx[0]],
            "timeout": stop["timeout"],
            "half_speed_lag_ms": 1000 * (crossing(forward) - crossing(command)),
            "mean_cruise_odom_mm_s": 1000 * direction * forward[cruise].mean(),
            "peak_lag_mm": 1000 * lag.max(),
            "lag_at_nominal_end_mm": 1000
            * direction
            * (goal - np.interp(t[idx[0]] + 0.8 / cap + cap / 0.25, t, x)),
            "braking_s": end - t[at_cap[-1]],
            "time_after_nominal_end_s": end - t[idx[0]] - 0.8 / cap - cap / 0.25,
            "predicted_coast_mm": 150 * max(0, direction * stop["vx_m_s"]),
            "coast_to_rest_mm": 1000 * dist,
            "remaining_at_rest_mm": 1000 * remaining,
            "rest_start_delay_ms": 1000 * (a - 0.5 - end),
            "rest_y_mm": 1000 * y[still].mean(),
            "rest_heading_deg": np.rad2deg(yaw[still].mean()),
            "max_abs_y_mm": 1000 * abs(y[idx]).max(),
            "max_abs_yaw_deg": np.rad2deg(abs(yaw[idx]).max()),
        }
    return report


if __name__ == "__main__":
    for path in sys.argv[1:]:
        print(json.dumps(review(Path(path)), allow_nan=False))
