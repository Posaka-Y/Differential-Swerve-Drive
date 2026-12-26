"""Map trial samples and ROS topics to partial monitor snapshots, without importing ROS."""

import math
import struct

from tools.bagpack.mcap_reader import Cursor, decode
from tools.health_monitor.flight import scan_points
from tools.link import dsd_link as link

TOPICS = {
    "/central/state": "central",
    "/state/upper": "upper",
    "/upper/ob_status": "upper_dm",
    "/state/power": "power",
    "/state/drive": "drive",
    "/odom": "odom",
    "/diagnostics": "diagnostics",
    "/localization/pose": "map_pose",
    "/localization/status": "localization",
    "/odom/wheel_only": "wheel_pose",
    "/odom/f405_raw": "raw_pose",
    "/sysid/telemetry": "sysid",
    "/trial/status": "trial",
    "/mission/state": "mission",
    "/mission/plan_goal": "goal",
    "/trial/sample": "sample",
    "/cmd/teleop_input": "input",
    "/cmd/mode_req": "mode_req",
    "/cmd/polarity_mask": "polarity_set",
    "/state/polarity_ack": "polarity_ack",
    "/imu/data_raw": "imu",
    "/scan": "scan",
    "/joint_states": "joints",
    "/perception/camera_detections": "camera",
}


def cdr(kind, data):
    if data[:2] not in (b"\0\1", b"\0\0"):
        raise ValueError("expected CDR1")
    c = Cursor(data[4:], "<" if data[1] else ">")
    if kind == "UInt8":
        return c.get("B")
    if kind in ("UInt64MultiArray", "UInt8MultiArray", "ByteMultiArray"):
        for _ in range(c.get("I", 4)):
            c.string(True)
            c.get("II", 4)
        offset, n = c.get("II", 4)
        if offset or n > 64:
            raise ValueError("invalid control array")
        return [c.get("Q", 8) if kind == "UInt64MultiArray" else c.get("B") for _ in range(n)]
    sec, ns = c.get("iI", 4)
    result = {"stamp_ns": sec * 10**9 + ns, "frame_id": c.string(True)}
    if kind == "LaserScan":
        keys = "angle_min angle_max angle_increment time_increment scan_time range_min range_max"
        result.update(zip(keys.split(), c.get("7f", 4)))
        size = c.get("I", 4)
        if size > 65536:
            raise ValueError("oversize scan")
        result["ranges"] = struct.unpack(c.order + str(size) + "f", c.take(size * 4))
    elif kind == "JointState":
        result["name"] = [c.string(True) for _ in range(c.get("I", 4))]
        result["position"] = [c.get("d", 8) for _ in range(c.get("I", 4))]
    elif kind == "DetectedObjectArray":
        result["objects"] = []
        for _ in range(c.get("I", 4)):
            k, color, source = c.get("3B")
            result["objects"].append({"kind": k, "color": color, "source": source})
            c.get("3d3fH", 8)
            c.get("4f", 4)
    elif kind == "TeleopInput":
        seq, age, con, neutral, r1, l1, opt, circle = c.get("IH6?", 4)
        result.update(
            seq=seq, age_ms=age, connected=con, neutral=neutral, r1=r1, l1=l1, options=opt, circle=circle
        )
    return result


def decode_topic(topic, name, enc, data):
    kind = name.rsplit("/", 1)[-1]
    if (
        kind
        in (
            "LaserScan",
            "JointState",
            "UInt64MultiArray",
            "ByteMultiArray",
            "UInt8MultiArray",
            "UInt8",
            "TeleopInput",
            "DetectedObjectArray",
        )
        and enc != "json"
    ):
        value = cdr(kind, data)
    else:
        value = decode(name, data, enc)
    return topic_record(topic, value)


def drive_slots(v):
    result = []
    for i in range(3):
        w = {"fresh": v.get("fresh", True), "age_ms": v.get("age_ms")}
        for key in (
            "steer_rad",
            "wheel_rad_s",
            "motor_current_a",
            "unit_state",
            "fault_code",
            "can_tec",
            "can_rec",
            "m1_current_a",
            "m2_current_a",
        ):
            if isinstance(v.get(key), (list, tuple)) and i < len(v[key]):
                w[key] = v[key][i]
        result.append(w)
    return result


def trial_sample(row):
    state = row.get("state") or []
    o, d, raw = (row.get(k) or [] for k in ("odometry", "drive", "imu_odom"))
    trial = {
        k: row[k]
        for k in ("phase", "preset", "condition", "error", "first_stop", "polarity_phase", "scenario")
        if k in row
    }
    out = {"trial": trial}
    if len(state) >= 4:
        c = dict(zip(("op_state", "op_reason", "motor_en", "degraded_flags"), state))
        c.update(boot_id=row.get("boot"), control_epoch=row.get("epoch"), polarity_mask=row.get("mask"))
        if len(raw) >= 14:
            c.update(
                quality=raw[-1],
                raw_finite=int(all(isinstance(x, (int, float)) and math.isfinite(x) for x in raw[1:-1])),
            )
            out["sysid"] = dict(zip(("t_central_us", "j4_m_s", "j5_m_s", "j6_m_s"), raw))
        if len(o) >= 7:
            c["central_time_us"] = o[0]
            out["odom"] = dict(zip(("x_m", "y_m", "yaw_rad", "vx_mps", "vy_mps", "omega_rad_s"), o[1:]))
            if raw:
                c["raw_age_ms"] = max(0, (o[0] - raw[0]) / 1000)
        if len(d) >= 26:
            c["bus_off"] = d[25]
            out["drive"] = {
                "central_time_us": d[0],
                "steer_rad": [math.radians(x) for x in d[1:4]],
                "wheel_rad_s": [x * math.pi / 30 for x in d[4:7]],
                "m1_current_a": [x / 1000 for x in d[7:13:2]],
                "m2_current_a": [x / 1000 for x in d[8:13:2]],
                "unit_state": d[13:16],
                "fault_code": d[16:19],
                "can_tec": d[19:22],
                "can_rec": d[22:25],
            }
        out["central"] = c
    pad = row.get("input")
    if isinstance(pad, list) and len(pad) == 4:
        options, r1, circle, axes = pad
        raw_pad = row.get("raw_pad") or {}
        keys = raw_pad.get("keys") or []
        extra = [k for k in keys if k not in (315, 311, 305, "BTN_START", "BTN_TR", "BTN_EAST")]
        out["input"] = {
            "connected": True,
            "options": options,
            "neutral": not any(axes),
            "pad_r1": row.get("pad_r1", r1),
            "r1": row.get("host_r1", r1),
            "circle": circle,
            "extra": extra or any((raw_pad.get("axes") or [])[6:8]),
        }
    elif isinstance(pad, dict):
        out["input"] = pad
    return out


def topic_record(topic, v):
    key = TOPICS.get(topic)
    if not key:
        return {}
    if key == "sample":
        return trial_sample(v)
    if key == "central":
        if isinstance(v, dict) and "data" in v:
            v = v["data"]
        if isinstance(v, list):
            if len(v) != 6:
                raise ValueError("invalid central state")
            v = dict(
                zip(
                    (
                        "central_time_us",
                        "control_epoch",
                        "op_state",
                        "applied_chunk_seq",
                        "stamp_ns",
                        "boot_id",
                    ),
                    v,
                )
            )
        for src, dest in (
            ("central_boot_id", "boot_id"),
            ("fault_reason", "op_reason"),
            ("motor_enabled", "motor_en"),
        ):
            if src in v:
                v[dest] = int(v[src])
    if key == "input" and isinstance(v, dict) and "data" in v:
        v = v["data"]
    if key == "input" and isinstance(v, list):
        seq, age, flags, *_ = link.LAYOUT[link.TELEOP_INPUT].unpack(bytes(v))
        v = {
            "seq": seq,
            "age_ms": age,
            "connected": bool(flags & link.CONNECTED),
            "options": bool(flags & link.OPTIONS),
            "r1": bool(flags & link.R1),
            "l1": bool(flags & link.L1),
            "circle": bool(flags & link.CIRCLE),
            "neutral": bool(flags & link.NEUTRAL),
        }
    if key in ("mode_req", "polarity_set"):
        if isinstance(v, dict):
            v = v.get("data")
        return {key: v[0] if isinstance(v, list) else v}
    if key == "scan":
        v = {"points": scan_points(v), "stamp_ns": v.get("stamp_ns")}
    if key == "imu":
        v = {"valid": v.get("valid", math.isfinite(v.get("gyro_rad_s", 0.0)))}
    if key == "joints":
        p = dict(zip(v.get("name", []), v.get("position", [])))
        if all(f"wheel_link_{i}" in p for i in range(1, 4)):
            return {"spin": [p[f"wheel_link_{i}"] for i in range(1, 4)]}
        return {}
    if key == "odom":
        for src, dest in (("vx_m_s", "vx_mps"), ("vy_m_s", "vy_mps"), ("yaw_rate_rad_s", "omega_rad_s")):
            if src in v:
                v[dest] = v[src]
    if key == "goal":
        v = {k: v[k] for k in ("boot_id", "epoch", "frame_id") if k in v}
    if key == "camera":
        v = {
            "color_received": any(
                o.get("kind") == 1 and o.get("color") in (1, 2) for o in v.get("objects", [])
            )
        }
    return {key: v} if isinstance(v, dict) and v else {}


def normalize(row):
    if "topic" in row:
        return topic_record(row["topic"], row.get("data"))
    if isinstance(row.get("state"), list) and "phase" in row:
        return trial_sample(row)
    if ("wheels" in row or "spin" in row or any(k in row for k in TOPICS.values())) and "monitor" not in row:
        if isinstance(row.get("scan"), bytes):
            return {"scan": {"payload": row["scan"]}}
        if "ranges" in (row.get("scan") or {}):
            row = dict(row)
            row["scan"] = topic_record("/scan", row["scan"])["scan"]
        return row
    return {}
