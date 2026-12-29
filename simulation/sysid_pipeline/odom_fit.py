"""Compare signed body-frame roller rates and gyro to pose increments."""

import json
import math
from pathlib import Path

from .drive_fit import score, solve


def fit(rows, cut, gap):
    geometry = json.loads(
        (
            Path(__file__).resolve().parents[2] / "config/robot_constants.json"
        ).read_text()
    )["odometry"]
    channels = ["imu_gyro_rad_s", "j4_m_s", "j5_m_s", "j6_m_s"]
    pairs = {k: [] for k in channels}
    previous = None
    block = []
    for r in rows:
        if not all(k in r for k in ("ref_t", "ref_x_m", "ref_y_m", "ref_yaw_rad")):
            previous = None
            block = []
            continue
        if previous and previous["ref_t"] != r["ref_t"]:
            h = r["ref_t"] - previous["ref_t"]
            if 0 < h <= gap:
                dx, dy, angle = [
                    r["ref_" + key] - previous["ref_" + key]
                    for key in ("x_m", "y_m", "yaw_rad")
                ]
                angle = math.remainder(angle, 2 * math.pi)
                yaw = previous["ref_yaw_rad"] + angle / 2
                vx = (dx * math.cos(yaw) + dy * math.sin(yaw)) / h
                vy = (dy * math.cos(yaw) - dx * math.sin(yaw)) / h
                omega = angle / h
                for key in channels:
                    if not all(key in sample for sample in block):
                        continue
                    value = sum(s[key] for s in block) / len(block)
                    target = omega
                    if key.startswith("j"):
                        g = geometry[key[:2]]
                        target = (
                            vx - g["y_m"] * omega
                            if g["axis"] == "x"
                            else vy + g["x_m"] * omega
                        )
                    pairs[key].append((previous["ref_t"], r["ref_t"], value, target))
            block = []
        previous = r
        block.append(r)
    result = {}
    slips = []
    for key, data in pairs.items():
        gyro = key == channels[0]
        train = [(v, 1, y) if gyro else (v, y) for t, end, v, y in data if end < cut]
        test = [p for p in data if p[0] >= cut]
        params = solve(train) if len(train) >= 5 else None
        if not params or not test or not params[0]:
            continue
        scale = params[0]
        bias = -params[1] / scale if gyro else 0
        pred = [scale * (v - bias) for _, _, v, _ in test]
        result[key] = {
            "scale": scale,
            "bias": bias,
            "holdout": score([p[-1] for p in test], pred),
        }
        if not gyro:
            for t, end, v, y in data:
                if abs(scale * v - y) > 0.1:
                    slips.append((t, end, "J4" if key.startswith("j4") else "pair"))
    windows = []
    last = {}
    for t, end, k in sorted(slips):
        if k in last and t <= last[k][2]:
            last[k][2] = end
        else:
            last[k] = [k, t, end]
            windows.append(last[k])
    return {"fits": result, "slip_windows": windows}
