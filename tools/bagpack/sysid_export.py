"""Resample onto a common grid with bounded causal holds."""

import csv
import json
import math
import struct
import zipfile

from tools.constants.robot_constants import DRIVE

from .mcap_reader import read, sha


def table(out, name, fields, rows):
    with (out / (name + ".csv")).open("w") as f:
        w = csv.DictWriter(f, fields)
        w.writeheader()
        w.writerows(rows)
    # NPY 1.0, one little-endian float64 vector per column.
    with zipfile.ZipFile(out / (name + ".npz"), "w", zipfile.ZIP_DEFLATED) as archive:
        h = repr(
            {"descr": "<f8", "fortran_order": False, "shape": (len(rows),)}
        ).encode()
        h += b" " * (-(len(h) + 11) % 64) + b"\n"
        for key in fields:
            archive.writestr(
                key + ".npy",
                b"\x93NUMPY\x01\x00"
                + struct.pack("<H", len(h))
                + h
                + b"".join(struct.pack("<d", r.get(key, math.nan)) for r in rows),
            )


def motor_rates(previous, data):
    """Invert differential gearing using consecutive central samples before resampling."""
    if not previous or "t_central_us" not in data or "t_central_us" not in previous:
        return
    dt = (data["t_central_us"] - previous["t_central_us"]) * 1e-6
    if not 0 < dt <= 0.1:
        return
    angles = data.get("steer_rad", [])
    last = previous.get("steer_rad", [])
    wheels = data.get("wheel_rad_s", [])
    if not len(angles) == len(last) == len(wheels) == 3:
        return
    steer = [
        math.remainder(a - b, math.tau) / dt / DRIVE["steer_ratio"]
        for a, b in zip(angles, last)
    ]
    drive = [w / DRIVE["drive_ratio"] for w in wheels]
    for motor, sign in (("a", 1), ("b", -1)):
        data.setdefault(
            f"motor_{motor}_rad_s", [s + sign * d for s, d in zip(steer, drive)]
        )


def export(path, out, dt=0.005, *, rows=None):
    if not math.isfinite(dt) or dt <= 0:
        raise ValueError("positive dt required")
    if rows is None:
        rows = read(path)
    out.mkdir(parents=True, exist_ok=True)
    drive = []
    odom = []
    samples = []
    latest = {}
    index = 0
    signals = (
        "wheel_rad_s",
        "motor_current_a",
        "steer_rad",
        "cmd_rad_s",
        "current_cmd_a",
        "motor_a_rad_s",
        "motor_b_rad_s",
        "current_a_cmd_a",
        "current_b_cmd_a",
    )
    age = max(0.1, 2 * dt)

    def current(topic):
        t, d = latest.get(topic, (-math.inf, {}))
        return (t, d) if now - t <= age else (None, {})

    for tick in range(math.floor(rows[-1][0] / dt + 1e-7) + 1):
        now = round(tick * dt, 9)
        while index < len(rows) and rows[index][0] <= now + 1e-10:
            t, k, d = rows[index]
            if k == "/sysid/telemetry":
                motor_rates(current(k)[1], d)
            latest[k] = (t, d)
            index += 1
        stamp, data = current("/state/drive")
        sysid_t, telemetry = current("/sysid/telemetry")
        if telemetry:
            stamp = sysid_t
            data = {**data, **telemetry}
        for i in range(3):
            row = {"t": now, "id": i + 1}
            if stamp is not None:
                row["source_t"] = stamp
            for key in signals:
                v = data.get(key, [])
                if i < len(v) and v[i] is not None and math.isfinite(v[i]):
                    row[key] = v[i]
            if data:
                drive.append(row)
        r = {"t": now}
        for topic, prefix, keys in [
            ("/odom", "odom_", ("x_m", "y_m", "yaw_rad")),
            ("/localization/pose", "ref_", ("x_m", "y_m", "yaw_rad")),
            ("/imu/data_raw", "imu_", ("gyro_rad_s",)),
        ]:
            stamp, d = current(topic)
            if d:
                r[prefix + "t"] = stamp
                for key in keys:
                    if key in d:
                        r[prefix + key] = d[key]
        for topic in ("/odom", "/state/odom", "/central/state", "/sysid/telemetry"):
            stamp, d = current(topic)
            for key in ("j4_m_s", "j5_m_s", "j6_m_s"):
                if d.get(key) is not None:
                    r[key] = d[key]
        if "imu_gyro_rad_s" not in r and telemetry.get("gyro_rad_s") is not None:
            r["imu_t"] = sysid_t
            r["imu_gyro_rad_s"] = telemetry["gyro_rad_s"]
        odom.append(r)
        if all("odom_" + k in r for k in ("x_m", "y_m", "yaw_rad")):
            rpm = [abs(x) * 30 / math.pi for x in data.get("wheel_rad_s", [])]
            sample = [
                now,
                1000 * r["odom_x_m"],
                1000 * r["odom_y_m"],
                math.degrees(r["odom_yaw_rad"]),
                1,
                *rpm,
            ]
            if len(sample) == 8 and all(map(math.isfinite, sample)):
                samples.append(sample)
    table(out, "drive_sysid", ["t", "id", "source_t", *signals], drive)
    table(
        out,
        "odom_sysid",
        [
            "t",
            "odom_t",
            "odom_x_m",
            "odom_y_m",
            "odom_yaw_rad",
            "ref_t",
            "ref_x_m",
            "ref_y_m",
            "ref_yaw_rad",
            "imu_t",
            "imu_gyro_rad_s",
            "j4_m_s",
            "j5_m_s",
            "j6_m_s",
        ],
        odom,
    )
    replay = {
        "columns": [
            "elapsed_s",
            "f405_x_mm",
            "f405_y_mm",
            "f405_yaw_deg",
            "speed_scale",
            "wheel1_abs_rpm",
            "wheel2_abs_rpm",
            "wheel3_abs_rpm",
        ],
        "routes": {"bag": {"samples": samples}},
    }
    (out / "trajectory_replay.json").write_text(json.dumps(replay, allow_nan=False))
    manifest = {
        "schema": "dsd-sysid-dataset/1",
        "source": str(path),
        "sha256": sha(path),
        "dt_s": dt,
        "max_age_s": age,
        "clock": "relative MCAP log time",
        "drive_rows": len(drive),
        "odom_rows": len(odom),
        "replay_rows": len(samples),
    }
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2))
    return manifest
