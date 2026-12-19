"""ROS-free MCAP ingestion. Install numpy, mcap and mcap-ros2-support."""

import argparse
import hashlib
import json
import math
from collections import defaultdict
from pathlib import Path

import numpy as np
from mcap.reader import make_reader
from mcap_ros2.decoder import DecoderFactory

from tools.constants.robot_constants import CONSTANTS_HASH

CONFIG = Path(__file__).resolve().parents[2] / "config/robot_constants.json"
TOPICS = {
    "/state/drive": "drive",
    "/odom": "odom",
    "/imu/data_raw": "imu",
    "/scan": "scan",
    "/trial/sample": "cmd",
    "/trial/cross": "cross",
    "/clock": "clock",
    "/cmd_vel": "velocity",
    "/joint_states": "joint",
}
FIELDS = {
    "drive": {"drive_us": (), "steer_rad": (3,), "wheel_rad_s": (3,)},
    "odom": {"odom_pose": (3,), "odom_twist": (3,)},
    "imu": {"gyro_z": (), "accel": (2,)},
    "scan": {"scan": (1081,)},
    "cmd": {"cmd_twist": (3,), "phase": ()},
    "cross": {"cross": (4,)},
}


def locate(path):
    if path.is_file():
        return path
    files = [*path.glob("*.mcap"), *path.glob("bag/*.mcap")]
    if len(files) != 1:
        raise ValueError("expected one MCAP file")
    return files[0]


def ns(stamp):
    return stamp.sec * 10**9 + stamp.nanosec


def twist(v):
    return [v.linear.x, v.linear.y, v.angular.z]


def joint_drive(d):
    names = [n.split("/")[-1] for n in d.name]
    keys = [f"{kind}_link_{i}" for kind in ("steering", "wheel") for i in range(1, 4)]
    if not set(keys) <= set(names) or len(d.position) != len(names):
        return None
    a, b, c, x, y, z = map(names.index, keys)
    rates = (
        [d.velocity[i] for i in (x, y, z)]
        if len(d.velocity) == len(names)
        else [np.nan] * 3
    )
    return np.nan, [d.position[i] for i in (a, b, c)], rates


def decode(path):
    rows, received = defaultdict(list), []
    meta = {"boot": None, "tag": None, "polarity_mask": None}
    decoder = DecoderFactory()
    sources = set()
    currents = []
    clock = None
    peers = ("drive1", "drive2", "drive3", "odom")
    versions = {"constants_hash", "build_id", "boot_id"} | {
        f"{p}_{k}" for p in peers for k in ("boot", "tag")
    }
    counters = {
        "drops",
        "can1_rx_loss_events",
        "can3_rx_loss_events",
        "odom_tx_drops",
        *(f"drive{i}_sequence_gaps" for i in range(1, 4)),
    }
    diag = defaultdict(list)
    with path.open("rb") as stream:
        for schema, channel, msg in make_reader(stream).iter_messages(
            log_time_order=False
        ):
            log = msg.log_time
            received.append(log)
            topic = channel.topic.removeprefix("/dsd_sim")
            key = TOPICS.get(topic)
            sim = topic != channel.topic
            if topic == "/diagnostics" and not sim:
                d = decoder.decoder_for(channel.message_encoding, schema)(msg.data)
                for status in d.status:
                    for kv in status.values:
                        if kv.key in versions | counters:
                            diag[kv.key].append(kv.value)
                continue
            if not key or (not sim and key in ("clock", "joint")):
                continue
            sources.add("sim" if sim else "real")
            d = decoder.decoder_for(channel.message_encoding, schema)(msg.data)
            if key == "clock":
                clock = ns(d.clock)
                rows[key].append((clock, log))
                continue
            stamp = (
                ns(d.header.stamp) if hasattr(d, "header") else clock if sim else log
            )
            if sim and stamp == 0 and clock is not None:
                stamp = clock
            if key == "drive":
                data = d.central_time_us, d.steer_rad, d.wheel_rad_s
                currents.extend(d.motor_current_a)
            elif key == "joint":
                data = joint_drive(d)
                if data is None:
                    continue
            elif key == "odom":
                p = d.pose.pose
                q = p.orientation
                yaw = math.atan2(
                    2 * (q.w * q.z + q.x * q.y), 1 - 2 * (q.y * q.y + q.z * q.z)
                )
                data = [p.position.x, p.position.y, yaw], twist(d.twist.twist)
            elif key == "imu":
                meta["gyro_frame"] = d.header.frame_id
                a = d.linear_acceleration
                xyz = (
                    [a.x, a.y, a.z]
                    if d.linear_acceleration_covariance[0] != -1
                    else [np.nan] * 3
                )
                gyro = (
                    d.angular_velocity.z
                    if d.angular_velocity_covariance[0] != -1
                    else np.nan
                )
                data = gyro, xyz
            elif key == "scan":
                r = np.asarray(d.ranges, float)
                if r.size != 1081:
                    raise ValueError("expected 1081 scan rays")
                r[
                    ~np.isfinite(r) | (r <= 0) | (r < d.range_min) | (r > d.range_max)
                ] = np.nan
                data = (r,)
            elif key == "velocity":
                data = twist(d), ""
            else:
                v = json.loads(d.data)
                stamp = v.get("stamp_ns", stamp)
                if key == "cross":
                    data = (v.get("tape_mm_deg") or [np.nan] * 4,)
                else:
                    for attr, field in (
                        ("boot", "boot"),
                        ("polarity_mask", "mask"),
                        ("tag", "tag"),
                    ):
                        if v.get(field) is not None:
                            if meta[attr] not in (None, v[field]):
                                raise ValueError(f"multiple {field} values in one run")
                            meta[attr] = v[field]
                    data = (
                        [v["vx"], v.get("vy", np.nan), v.get("wz", np.nan)],
                        v["phase"],
                    )
            if stamp is None:
                raise ValueError("unstamped sim sample before clock")
            rows[key].append((stamp, log, *data))
    if len(sources) != 1:
        raise ValueError("expected one real or sim source")
    meta["source"] = sources.pop()
    meta["aggregate_current_all_zero"] = (
        bool(not np.any(currents)) if currents else None
    )
    mcu = {k: v[-1] for k, v in diag.items() if k in versions}
    meta["firmware"] = mcu
    meta["version_changes"] = {
        k: list(dict.fromkeys(v))
        for k, v in diag.items()
        if k in versions and len(set(v)) > 1
    }
    meta["counters"] = {k: [v[0], v[-1]] for k, v in diag.items() if k in counters}
    meta["constants_hash"] = mcu.get("constants_hash")
    meta["constants_match"] = (
        meta["constants_hash"] == hex(CONSTANTS_HASH)
        if meta["constants_hash"]
        else None
    )
    if meta["tag"] is None:
        meta["tag"] = mcu.get("build_id")
    if meta["boot"] is None and mcu.get("boot_id", "").isdigit():
        meta["boot"] = int(mcu["boot_id"])
    if not rows["drive"]:
        rows["drive"] = rows["joint"]
    if not rows["cmd"]:
        rows["cmd"] = rows["velocity"]
    return rows, np.asarray(received), meta


def traces(arrays):
    n = len(arrays["drive_t"])
    for name, shape in (
        ("current", (n, 3, 2)),
        ("wheel_cmd_rad_s", (n, 3)),
        ("steer_cmd_rad", (n, 3)),
    ):
        arrays[name] = np.full(shape, np.nan)


def distribution(ms):
    return dict(
        zip(
            ("min", "p50", "p95", "p99", "max"),
            np.percentile(ms, [0, 50, 95, 99, 100]).tolist(),
        )
    )


def drift(t, offset):
    if len(t) < 2 or not np.ptp(t):
        return {}
    x = t - t.mean()
    y = offset - offset.mean()
    slope = float((x @ y) / (x @ x))
    return {
        "drift_ppm": slope * 1e6,
        "residual_abs_ms": distribution(abs(y - x * slope) * 1000),
    }


def timing(t):
    dt = np.diff(t)
    period = float(np.median(dt[dt > 0])) if np.any(dt > 0) else None
    ordered = np.unique(t)
    gaps = (
        []
        if period is None
        else [
            [float(ordered[i]), float(ordered[i + 1])]
            for i in np.flatnonzero(np.diff(ordered) > 1.5 * period)
        ]
    )
    return {
        "n": len(t),
        "duplicates": len(t) - len(ordered),
        "reversals": int(sum(dt < 0)),
        "period_s": period,
        "max_step_s": float(max(dt, default=0)),
        "gaps_s": gaps,
    }


def correlation(t, v, u, a):
    """Positive lag means acceleration appears later. Never bridge missing samples."""
    if min(len(t), len(u)) < 20 or np.any(np.diff(t) <= 0) or np.any(np.diff(u) <= 0):
        return None
    rate = np.diff(v) / np.diff(t)
    mid = (t[1:] + t[:-1]) / 2
    scores = []
    for lag in range(-200, 201, 10):
        query = mid + lag / 1000
        i = np.searchsorted(u, query).clip(1, len(u) - 1)
        valid = (
            (np.diff(t) <= 0.0151)
            & (u[i] - u[i - 1] <= 0.0151)
            & (query >= u[0])
            & (query <= u[-1])
        )
        x, y = rate[valid], np.interp(query[valid], u, a)
        ok = np.isfinite(x + y)
        if ok.sum() >= 20 and x[ok].std() > 0 and y[ok].std() > 0:
            scores.append((float(np.corrcoef(x[ok], y[ok])[0, 1]), lag, int(ok.sum())))
    if scores:
        r, lag, n = max(scores)
        return {"r": r, "lag_ms": lag, "n": n}


def legs(a):
    result = {}
    for name in ("out", "back"):
        idx = np.flatnonzero(a["phase"] == name)
        if not len(idx):
            continue
        lo, hi = a["cmd_t"][idx[[0, -1]]]

        def select(key, lo=lo, hi=hi):
            t = a[key + "_t"]
            return (lo <= t) & (t <= hi)

        d, o, i = map(select, ("drive", "odom", "imu"))
        wheel = a["wheel_rad_s"][d]
        signs = (
            np.sign(np.median(wheel, axis=0)).astype(int).tolist()
            if wheel.size and np.isfinite(wheel).all()
            else None
        )
        result[name] = {
            "interval_s": [lo, hi],
            "drive_n": int(d.sum()),
            "odom_n": int(o.sum()),
            "imu_n": int(i.sum()),
            "wheel_sign": signs,
            "imu_vs_odom": correlation(
                a["odom_t"][o], a["odom_twist"][o, 0], a["imu_t"][i], a["accel"][i, 0]
            ),
        }
    return result


def convert(path, out):
    path = locate(path)
    rows, received, m = decode(path)
    sim = m["source"] == "sim"
    with path.open("rb") as f:
        m["sha256"] = hashlib.file_digest(f, "sha256").hexdigest()
    config = CONFIG.read_bytes()
    m["constants_sha256"] = hashlib.sha256(config).hexdigest()
    cfg = json.loads(config)
    for k in ("position_deg", "front_local_deg", "wheel_sign"):
        m[k] = [u[k] for u in cfg["drive_installation"]]
    m["wheel_radius_m"] = cfg["drive"]["wheel_radius_m"]
    m["wheel_sign_constants"] = m["wheel_sign"].copy()
    if m["polarity_mask"] is not None:
        for i in range(3):
            if m["polarity_mask"] & (1 << i):
                m["wheel_sign"][i] *= -1
    origin = next((rows[k] for k in ("clock", *FIELDS) if rows[k]), None)
    if not origin:
        raise ValueError("no usable MCAP samples")
    t0 = origin[0][0]
    m["t0_ns"] = t0
    m["receipt_origin_ns"] = int(received.min()) if sim else t0
    m["quality"] = {}
    a = {}
    for k, fields in FIELDS.items():
        items = rows[k]
        stamp = np.array([r[0] for r in items], np.int64)
        log = np.array([r[1] for r in items], np.int64)
        t = a[k + "_t"] = (stamp - t0) / 1e9
        a[k + "_log_ns"] = log
        q = m["quality"][k] = timing(t)
        q["receipt"] = timing((log - m["receipt_origin_ns"]) / 1e9)
        if items and not sim and k != "cmd":
            delay = (log - stamp) / 1e9
            q["delay_ms"] = distribution(delay * 1000)
            q.update(drift(t, delay))
        for j, (field, shape) in enumerate(fields.items(), 2):
            x = np.asarray([r[j] for r in items], str if field == "phase" else float)
            if field == "accel":
                xyz = x.reshape(-1, 3)
                norm = np.linalg.norm(xyz, axis=1)
                norm = norm[np.isfinite(norm)]
                median = float(np.median(norm)) if norm.size else None
                # V3 removes gravity. Planar acceleration near 1 m/s² alone
                # must never trigger a conversion to g.
                z = abs(xyz[:, 2])
                vertical = float(np.median(z[np.isfinite(z)])) if norm.size else None
                scale = (
                    9.80665
                    if median and 0.8 <= median <= 1.2 and vertical >= 0.8
                    else 1
                )
                q.update(
                    norm_median=median,
                    to_m_s2=scale,
                    unit_basis="gravity_g"
                    if scale != 1
                    else "gravity_SI"
                    if median and 8 <= median <= 12
                    else "assumed_SI_no_gravity_check",
                )
                x = xyz[:, :2] * scale
            a[field] = x.reshape((len(items), *shape))
    if rows["clock"]:
        a["clock_t"] = (np.array([r[0] for r in rows["clock"]]) - t0) / 1e9
        a["clock_log_ns"] = np.array([r[1] for r in rows["clock"]])
        m["quality"]["clock"] = timing(a["clock_t"])
    traces(a)
    m["unavailable"] = [
        k
        for k, x in a.items()
        if (not np.any(x != "") if k == "phase" else not np.isfinite(x).any())
    ]
    us = a["drive_us"]
    if us.size and np.isfinite(us).all():
        p = (us - us[0]) / 1e6
        offset = a["drive_t"] - p
        m["time_sync"] = dict(
            offset0_ns=int(rows["drive"][0][0] - int(us[0]) * 1000),
            offset_change_ms=distribution((offset - offset[0]) * 1000),
            **drift(p, offset),
        )
    logs = (np.unique(received) - m["receipt_origin_ns"]) / 1e9
    m["all_receipt_gaps_s"] = [
        [logs[i], logs[i + 1]] for i in np.flatnonzero(np.diff(logs) > 0.1)
    ]
    m["legs"] = legs(a)
    if rows["cmd"]:
        m["cmd_time_basis"] = (
            "simulation"
            if sim
            else "receipt"
            if np.array_equal(a["cmd_log_ns"], [r[0] for r in rows["cmd"]])
            else "stamp"
        )
        m["unavailable"].extend(
            k
            for i, k in enumerate(("vx", "vy", "wz"))
            if not np.isfinite(a["cmd_twist"][:, i]).any()
        )
    for name, leg in m["legs"].items():
        expected = [sign if name == "out" else -sign for sign in m["wheel_sign"]]
        leg["sign_match"] = leg["wheel_sign"] == expected if leg["wheel_sign"] else None
        lo, hi = leg["interval_s"]
        leg["gaps_s"] = {
            k: [[x, y] for x, y in m["quality"][k]["gaps_s"] if x < hi and y > lo]
            for k in FIELDS
        }
    if not sim:
        m["late_samples_in_receipt_gaps"] = [
            {
                k: int(
                    np.sum(
                        (a[k + "_t"] > x)
                        & (a[k + "_t"] < y)
                        & ((a[k + "_log_ns"] - t0) / 1e9 >= y)
                    )
                )
                for k in FIELDS
            }
            for x, y in m["all_receipt_gaps_s"]
        ]
    if "out" in m["legs"]:
        m["wheel_sign_observed_forward"] = m["legs"]["out"]["wheel_sign"]
    out.mkdir(parents=True, exist_ok=True)
    (out / "run.json").write_text(json.dumps(m, indent=2, allow_nan=False) + "\n")
    np.savez(out / "run.npz", **a)
    return m


def scalar_records(path):
    rows, _, _ = decode(path)
    records = []
    for k, fields in FIELDS.items():
        if k == "scan":
            continue
        for stamp, log, *data in rows[k]:
            values = {"stamp_ns": stamp}
            for name, x in zip(fields, data):
                if isinstance(x, (list, tuple)):
                    values.update({f"{name}_{i}": v for i, v in enumerate(x)})
                else:
                    values[name] = x
            records.append((log / 1e9, k, values))
    return sorted(records, key=lambda r: r[0])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path)
    parser.add_argument("-o", type=Path, required=True)
    args = parser.parse_args()
    convert(args.path, args.o)
