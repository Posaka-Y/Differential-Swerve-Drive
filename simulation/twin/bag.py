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

from tools import trace_v3 as trace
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


def delta(ms, origin):
    return (ms - origin + 2**31) % 2**32 - 2**31


def usb(groups, log, decoders, rows, errors):
    for item in groups:
        try:
            direction, _, raw = item
            decoder = decoders[direction]
            data = bytes.fromhex(raw)
        except (ValueError, TypeError, KeyError):
            errors["invalid_chunk"] += 1
            continue
        for outer in decoder.feed(data):
            if direction != "rx":
                continue
            packets = trace.unpack_group(outer)
            if not packets:
                errors["invalid_group"] += 1
            for packet in packets:
                if packet.type not in (trace.TICK, trace.SHORT, trace.CAN):
                    continue
                v = trace.decode(packet)
                if v is None:
                    errors["invalid_trace"] += 1
                elif v["kind"] in ("tick", "motor", "encoder"):
                    rows[v["kind"]].append(dict(v, log=log))


def check_block(v):
    if not (
        v["unit"] in (1, 2, 3)
        and len(v["samples"]) == 5
        and 0 <= v["first_ms"] < 2**32
        and 0 <= v["first_applied16"] < 65536
        and isinstance(v["trigger"], bool)
    ):
        raise ValueError
    for k in ("boot", "epoch", "first_ms", "unit", "first_applied16"):
        if type(v[k]) is not int:
            raise ValueError
    for i, s in enumerate(v["samples"]):
        if s["ms"] != (v["first_ms"] + i) % 2**32:
            raise ValueError
        for key in ("command1", "command2", "feedback1", "feedback2"):
            x = s[key]
            if x is not None and (type(x) is not int or not -32768 <= x < 32768):
                raise ValueError


def bursts(a, m, rows, index, seconds):
    # A command must precede its application. A motor sample must precede
    # its CAN reception. Bound the local clock offset from both sides.
    shape = (2, 3, 905)
    cmd = a["burst_cmd_raw"] = np.full((*shape, 2), np.nan)
    fb = a["burst_current"] = np.full_like(cmd, np.nan)
    a["burst_log_ns"] = np.zeros(shape, np.int64)
    for key in ("t", "t_error_s", "ms", "applied16", "delay_lo_s", "delay_hi_s"):
        a["burst_" + key] = np.full(shape, np.nan)
    stats = m["burst"] = trace.summarize_bursts(rows["burst"], index)
    commands = defaultdict(list)
    for epoch, us, num, _ in index.ticks:
        if num is not None:
            commands[epoch, num & 65535].append(us)
    for unit in range(1, 4):
        windows = stats[str(unit)]["windows"]
        for leg, name in enumerate(("out", "back")):
            matches = [w for w in windows if w["leg"] == name]
            if len(matches) != 1:
                continue
            w = matches[0]
            t = w["trigger_block_ms"]
            marker = next(
                b
                for b in rows["burst"]
                if b["unit"] == unit
                and b["first_ms"] == t
                and b["trigger"]
                and index.leg(b) == name
            )
            epoch = marker["epoch"]
            start = index.starts[epoch, name]
            points = {}
            for b in rows["burst"]:
                if (b["unit"], b["epoch"], b["boot"]) != (unit, epoch, marker["boot"]):
                    continue
                for j, s in enumerate(b["samples"]):
                    k = delta(s["ms"], t)
                    if not -100 <= k < 805:
                        continue
                    point = (s, b["first_applied16"] if j == 0 else None, b["log"])
                    if k not in points:
                        points[k] = point
                    elif points[k] and points[k][:2] != point[:2]:
                        points[k] = None
            loc = (leg, unit - 1)
            anchors = {}
            for k, point in points.items():
                if point is None:
                    continue
                s, num, log = point
                i = (*loc, k + 100)
                cmd[i] = s["command1"], s["command2"]
                fb[i] = s["feedback1"], s["feedback2"]
                a["burst_ms"][i] = s["ms"]
                a["burst_log_ns"][i] = log
                if num is not None:
                    a["burst_applied16"][i] = num
                    hits = [
                        us
                        for us in commands[epoch, num]
                        if abs(us - start - k * 1000) < 200000
                    ]
                    if len(hits) == 1:
                        anchors[k] = hits[0] - k * 1000
            bounds = list(anchors.values())
            upper = [
                v["us"] - delta(v["ms"], t) * 1000
                for v in rows["motor"]
                if v["unit"] == unit
                and -100 <= delta(v["ms"], t) < 805
                and abs(v["us"] - start) < 1200000
            ]
            if not bounds or not upper or min(upper) < max(bounds):
                continue
            lo, hi = max(bounds), min(upper)
            mid = (hi + lo) / 2
            valid = np.isfinite(a["burst_ms"][loc])
            a["burst_t"][loc][valid] = seconds(mid + 1000 * np.arange(-100, 805)[valid])
            a["burst_t_error_s"][loc][valid] = (hi - lo) / 2e6
            # Changed sequence between consecutive block starts. Earliest
            # application is the next local tick after the previous block start.
            for k, offset in anchors.items():
                if (
                    k - 5 not in anchors
                    or anchors[k - 5] + (k - 5) * 1000 >= offset + k * 1000
                ):
                    continue
                i = (*loc, k + 100)
                a["burst_delay_lo_s"][i] = max(0, lo - offset - 4000) / 1e6
                a["burst_delay_hi_s"][i] = (hi - offset) / 1e6
            w.update(
                anchors=len(bounds),
                clock_half_width_ms=(hi - lo) / 2000,
                applied_age_ms=distribution((mid - np.array(bounds)) / 1000),
            )
    a["burst_cmd_valid"] = np.isfinite(cmd)
    a["burst_valid"] = np.isfinite(fb)


def extended(a, m, rows, index):
    us = a["drive_us"]
    if rows["current"]:
        by_us = {d.central_time_us: (d, log) for d, log in rows["current"]}
        a["current_log_ns"] = np.zeros(len(us), np.int64)
        a["current_ms"] = np.full((len(us), 3), np.nan)
        for i, u in enumerate(us):
            if u in by_us:
                d, log = by_us[u]
                a["current_log_ns"][i] = log
                a["current_ms"][i] = d.unit_ms
                ok = (
                    np.array(d.feedback_valid).reshape(3, 2)
                    & np.array(d.unit_fresh)[:, None]
                )
                a["current"][i] = np.where(
                    ok, np.array(d.feedback_raw).reshape(3, 2), np.nan
                )
        if not np.any(np.nan_to_num(a["current"])):
            a["current"][:] = np.nan
    if rows["power"]:
        d, log = zip(*rows["power"])
        a["power_log_ns"] = np.array(log)
        a["power_t"] = (np.array([ns(p.header.stamp) for p in d]) - m["t0_ns"]) / 1e9
        a["power_v"] = np.array([[p.battery_v, p.aux_v] for p in d])
    if not len(us):
        return
    order = np.argsort(us)

    def seconds(x):
        # Interpolate the recorded central-to-ROS offset, including clock drift.
        return x / 1e6 + np.interp(x, us[order], (a["drive_t"] - us / 1e6)[order])

    for kind in ("motor", "encoder", "tick"):
        data = sorted(rows[kind], key=lambda v: v["us"])
        if not data:
            continue

        def col(key, data=data):
            return np.array([v[key] for v in data])

        a[kind + "_log_ns"] = col("log")
        a[kind + "_us"] = col("us")
        a[kind + "_t"] = seconds(col("us"))
        if kind == "encoder":
            a["encoder_count"] = np.stack([col(k) for k in ("j4", "j5", "j6")], 1)
            a["encoder_ms16"] = col("ms16")
        elif kind == "motor":
            for key in ("unit", "ms", "applied", "flags"):
                a["motor_" + key] = col(key)
            for key in ("angle", "rpm", "command", "age"):
                a["motor_" + key + "_raw"] = np.stack(
                    [col(key + str(i)) for i in (1, 2)], 1
                )
            a["motor_feedback_raw"] = np.where(
                ((col("flags")[:, None] & 2) != 0) & (a["motor_age_raw"] < 20),
                np.stack([col("feedback1"), col("feedback2")], 1),
                np.nan,
            )
            for axis in ("steer", "drive"):
                a[axis + "_pi_ff_raw"] = np.stack(
                    [col(axis + "_" + k) for k in ("p", "i", "accel_ff")], 1
                )
        else:
            for key in ("epoch", "command", "committed", "permitted"):
                a["tick_" + key] = col(key)
            for key in (
                "applied",
                "target_mdeg",
                "rpm_milli",
                "rate_mdeg_s",
                "accel_mdeg_s2",
                "rpm_milli_s",
                "steer_mdeg",
                "measured_rpm_milli",
                "sample_us",
            ):
                a["tick_" + key] = np.array(
                    [[w.get(key, np.nan) for w in v["units"]] for v in data]
                )
            times = col("us")
            ix = np.searchsorted(times, us, side="right") - 1
            ok = (ix >= 0) & (us - times[ix] < 7500) & (col("committed")[ix] != 0)
            for key, src, scale in (
                ("wheel_cmd_rad_s", "rpm_milli", np.pi / 30000),
                ("steer_cmd_rad", "target_mdeg", np.pi / 180000),
            ):
                raw = a["tick_" + src]
                x = a["tick_" + key] = np.where(
                    (col("committed")[:, None] != 0) & (raw != -(2**31)),
                    raw * scale,
                    np.nan,
                )
                a[key][ok] = x[ix[ok]]
            # First central observation of each applied sequence, not CAN latency.
            index.ticks = [
                (
                    v["epoch"],
                    v["us"],
                    v["command"] if v["committed"] else None,
                    tuple(w["applied"] for w in v["units"]),
                )
                for v in data
                if v["permitted"]
            ]
            sent = {}
            seen = set()
            delay = a["tick_delay_s"] = np.full((len(data), 3), np.nan)
            for i, v in enumerate(data):
                if not v["permitted"]:
                    continue
                if v["committed"]:
                    sent[v["epoch"], v["command"]] = v["us"]
                for j, w in enumerate(v["units"]):
                    k = v["epoch"], w["applied"]
                    if k in sent and (k, j) not in seen:
                        delay[i, j] = (v["us"] - sent[k]) / 1e6
                        seen.add((k, j))
    if rows["burst"]:
        bursts(a, m, rows, index, seconds)


def decode(path):
    index = trace.BurstLegIndex()
    decoders = {k: trace.link.Decoder() for k in ("tx", "rx")}
    errors = defaultdict(int)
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
            if (
                topic
                in (
                    "/trial/usb",
                    "/state/current_burst",
                    "/state/motor_currents",
                    "/state/power",
                )
                and not sim
            ):
                try:
                    d = decoder.decoder_for(channel.message_encoding, schema)(msg.data)
                    if topic == "/trial/usb":
                        usb(json.loads(d.data), log, decoders, rows, errors)
                    elif topic == "/state/current_burst":
                        v = json.loads(d.data)
                        check_block(v)
                        rows["burst"].append(dict(v, log=log))
                    else:
                        rows["power" if topic == "/state/power" else "current"].append(
                            (d, log)
                        )
                except (ValueError, KeyError, TypeError, IndexError):
                    errors[topic] += 1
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
                    if "epoch" in v:
                        index.sample(v)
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
    rows["index"] = index
    if rows["tick"] or errors or any(d.drops for d in decoders.values()):
        meta["usb_drops"] = {**{k: d.drops for k, d in decoders.items()}, **errors}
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


def fullrate(a, folder):
    """Match each decoder CSV against the same drive's MCAP clock."""
    units = []
    for i in range(1, 4):
        d = np.genfromtxt(folder / f"motor_{i}.csv", names=True, delimiter=",")
        ms = d["drive_ms"]
        if not np.all(np.diff(ms) == 1):
            raise ValueError("non-contiguous drive clock")
        mask = a["motor_unit"] == i
        x, t = a["motor_ms"][mask], a["motor_t"][mask]
        match, ix, j = np.intersect1d(x - 1, ms, return_indices=True)
        angle = np.column_stack([d["angle1"], d["angle2"]])
        if len(match) < 10 or np.mean(angle[j] == a["motor_angle_raw"][mask][ix]) < 0.8:
            raise ValueError("CSV and MCAP disagree")
        clock = np.polyval(np.polyfit(match, t[ix], 1), ms)

        def pair(key, d=d):
            return np.column_stack([d[key + "1"], d[key + "2"]])

        units.append(
            {
                "t": clock,
                "ms": ms,
                "angle": angle,
                "rpm": pair("rpm"),
                "current": pair("feedback"),
                "valid": pair("fresh").astype(bool),
                "cmd_raw": pair("cmd"),
            }
        )
    for i, u in enumerate(units, 1):
        for key, v in u.items():
            a[f"full{i}_{key}"] = v
    starts = [a["cmd_t"][a["phase"] == leg][0] for leg in ("out", "back")]
    for key in ("t", "ms", "current", "valid", "cmd_raw"):

        def window(u, start, key=key):
            j = np.searchsorted(u["t"], start)
            if j < 100 or j + 805 > len(u["t"]):
                raise ValueError("incomplete full-rate launch")
            return u[key][j - 100 : j + 805]

        a["burst_" + key] = np.array([[window(u, s) for u in units] for s in starts])
    a["burst_cmd_valid"] = np.isfinite(a["burst_cmd_raw"])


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
    if not sim:
        extended(a, m, rows, rows["index"])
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
    if not sim and (path.parent.parent / "fullrate.json").exists():
        fullrate(a, path.parent.parent)
        m["fullrate"] = True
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
