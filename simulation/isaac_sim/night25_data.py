"""Frozen train/score split. No log scans on import."""

import csv
import json
import os
import struct
from pathlib import Path

import numpy as np
import upper_explore as e
from mcap.reader import make_reader

from tools.bagpack.mcap_reader import decode
from tools.fullrate import trench_yaw
from tools.fullrate.bus_errors import TRACE
from tools.fullrate.identify_response import indexed, link, records

TRAIN = ("232836", "181938", "223812")
HOLD = ("184927", "185235")
KEYS = ("yaw", "steer95", "position", "lag")
LIMIT = np.array([0.7, 0.4, 6.0, 8.0])
TMP = Path("tmp/night25")
OUT = Path("output/sim-review/night-20261225")
R6 = Path("tmp/r6.so")


def save(path, data):
    path.parent.mkdir(exist_ok=True, parents=True)
    temp = path.with_suffix(".partial")
    temp.write_text(
        json.dumps(
            data,
            allow_nan=False,
            ensure_ascii=False,
            indent=1,
            default=lambda v: v.item(),
        )
    )
    temp.replace(path)


def read(path):
    return json.loads(path.read_text())


def motor_lag(folder, r, end):
    # Same local-ms to central-us fit and fresh replies as wheel_load.extract / upper_load.evaluate.
    rows = [[] for _ in range(3)]
    decoder = link.Decoder()
    for _, data in indexed(folder):
        for packet in decoder.feed(data):
            for k, b in records(packet):
                if k != link.TRACE_CAN:
                    continue
                us, ident, n = struct.unpack_from("<QHB", b)
                if (
                    0x5A1 <= ident <= 0x5A3
                    and n == 64
                    and r.time[0] <= us <= r.time[end - 1]
                ):
                    z = TRACE.unpack(b[11:])
                    if r.seq[0] <= z[1] <= r.seq[end - 1]:
                        rows[ident - 0x5A1].append((us, *z))
    lag = []
    for u, a in enumerate(r.motors):
        z = np.array(rows[u])
        ms = z[:, 1]
        ix = (ms - a[0, 0]).astype(int)
        if not np.array_equal(a[ix, 0], ms) or not np.array_equal(
            a[ix, 7:13], z[:, 5:11]
        ):
            raise ValueError("trace alignment")
        k, b = np.polyfit(ms, z[:, 0] / 1000, 1)
        b += np.percentile(z[:, 0] / 1000 - k * ms - b, 2)
        t = k * a[:, 0] + b - r.time[0] / 1000
        tc = (r.time[:end] - r.time[0]) / 1000
        keep = (t >= 0) & (t < tc[-1]) & (a[:, 5:7].min(axis=1) > 0)
        if t[-1] < tc[-1] - 5 or t[0] > 5 or not keep.any():
            raise ValueError("motor coverage")
        v = (a[keep, 11] - a[keep, 12]) * e.w.R / (2 * e.w.ROTOR_RATIO)
        lag.append(e.w.register(tc * 1000, r.wheels[:end, u, 3], t[keep] * 1000, v)[1])
    return np.median(lag)


def measure(name, stage):
    if name not in (TRAIN if stage == 1 else HOLD if stage == 2 else ()):
        raise ValueError("sealed")
    (folder,) = Path(os.environ["LOGS"]).glob(f"trench_four_*_{name}_*")
    path = folder / "fullrate"
    tag = read(path / "fullrate_capture.json")["central_tag"]
    allowed = (
        ("165e5bc5",)
        if name == "223812"
        else ("5d8efb4a", "6c341bc2")
        if name in HOLD
        else ("6c341bc2",)
    )
    if tag not in allowed:
        raise ValueError("unexpected central pairing")
    r = e.w.load(path)
    cut = r.time[0] + 40400000 if name == "185235" else r.time[-1]
    if r.mask != 2 or cut > r.time[-1]:
        raise ValueError("coverage or polarity")
    end = np.searchsorted(r.time, cut, side="right")
    s = r.states[r.states[:, 0] <= cut]
    chunks = e.read_chunks(folder, r.epoch)
    target = np.array([e.reference_at(x, chunks) for x in s])
    ref = np.unwrap([e.heading(chunks[int(x[-1])]) for x in s])
    pos = s[:, 1] + 1j * s[:, 2] - target
    diff = np.angle(np.exp(1j * (s[:, 3] - ref)))
    peak = np.argmax(abs(diff))
    (bag,) = folder.glob("*/*.mcap")
    with bag.open("rb") as src:
        power = [
            decode(schema.name, msg.data, ch.message_encoding)
            for schema, ch, msg in make_reader(src).iter_messages(
                topics=["/state/power"]
            )
        ]
    volts = [p["battery_v"] for p in power if r.time[0] <= p["central_time_us"] <= cut]
    if not volts or not 15 < min(volts) <= max(volts) < 30:
        raise ValueError("battery")
    offset = pos[0] * np.exp(-1j * ref[0])
    w = r.wheels[:end]
    steer = np.percentile(abs(w[:, :, 0] - w[:, :, 6]), 95, axis=0)
    # Integral through peak only, with sign from the installed IMU.
    raw = r.raw[r.raw[:, 0] <= cut]
    gyro = trench_yaw.cumulative_trapezoid(
        raw[:, 9] * trench_yaw.ODOMETRY["imu_link"]["rotation_to_base"][2][2],
        raw[:, 0] * 1e-6,
        initial=0,
    )
    g = np.interp(s[[0, peak], 0], raw[:, 0], gyro)
    return {
        "name": name,
        "central": tag,
        "route": "standard" if name in ("223812", "185235") else "slow",
        "seconds": 40.4 if name == "185235" else None,
        "initial": w[0, :, 6].tolist(),
        "volts": volts[0],
        "pose": [offset.real, offset.imag, diff[0]],
        "yaw": np.degrees(abs(diff[peak])),
        "position": 1000 * abs(pos).max(),
        "lag": motor_lag(path, r, end),
        "steer95": np.median(steer),
        "mean95": steer.mean(),
        "start": np.degrees(diff[0]),
        "peak": np.degrees(diff[peak]),
        "rotation": np.degrees(np.unwrap(s[:, 3])[peak] - s[0, 3]),
        "gyro": np.degrees(g[1] - g[0]),
        "correction": np.degrees(ref[peak] - ref[0]),
        "jump": np.degrees(abs(np.diff(ref)).max()),
    }


def reproduce(name):
    e.ul.R6 = R6
    rows = e.check(name)
    with (e.OUT / "closed_check.csv").open() as f:
        expected = [r for r in csv.DictReader(f) if r["run"] == name]
    if len(expected) != 4:
        raise ValueError("closed check rows")
    for r, q in zip(rows, expected, strict=True):
        if r["metric"] != q["metric"] or any(
            round(r[k], 4) != float(q[k]) for k in ("actual", "model", "error")
        ):
            raise ValueError("closed check drift")
    return rows
