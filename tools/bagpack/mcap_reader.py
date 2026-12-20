"""Offline readers. Preserve integer log timestamps until origin subtraction."""

import hashlib
import io
import json
import math
import os
import struct
from pathlib import Path

MAGIC = b"\x89MCAP0\r\n"


def files(path):
    p = Path(path)
    return sorted(p.glob("*.mcap")) if p.is_dir() else [p]


def sha(path):
    h = hashlib.sha256()
    for p in files(path):
        with p.open("rb") as f:
            for block in iter(lambda: f.read(1048576), b""):
                h.update(block)
    return h.hexdigest()


class Cursor:
    def __init__(self, b, order="<"):
        self.b, self.i, self.order = b, 0, order

    def take(self, n):
        i = self.i
        self.i += n
        if self.i > len(self.b):
            raise ValueError("truncated MCAP/CDR")
        return self.b[i : self.i]

    def get(self, fmt, align=1):
        self.i += -self.i % align
        s = struct.Struct(self.order + fmt)
        vals = s.unpack(self.take(s.size))
        return vals[0] if len(vals) == 1 else list(vals)

    def string(self, cdr=False):
        return self.take(self.get("I", 4 if cdr else 1)).rstrip(b"\0").decode()


LAYOUT = {
    "CentralState": "Q:central_time_us Q:central_boot_id Q:control_epoch B:op_state B:fault_reason ?:motor_enabled H:degraded_flags I:applied_chunk_seq",
    "DriveState": "Q:central_time_us 3f:steer_rad 3f:wheel_rad_s 3f:motor_current_a 3B:unit_state 3B:fault_code 3B:can_tec 3B:can_rec",
    "UpperState": "Q:central_time_us f:z_m f:r_m f:theta_rad B:limit_flags B:gripper_state ?:homed ?:guard_active",
    "PowerState": "Q:central_time_us f:battery_v f:battery_a f:aux_v f:aux_a I:usb_drops I:can_drops",
    "LocalizationStatus": "B:mode ?:constrained_x ?:constrained_y ?:constrained_yaw f:residual_m H:matched_points ?:tf_published",
}


def decode(name, b, encoding):
    kind = name.split("/")[-1]
    if encoding == "json":
        return json.loads(b)
    if kind not in {
        *LAYOUT,
        "String",
        "Imu",
        "Odometry",
        "PoseStamped",
        "PoseWithCovarianceStamped",
        "DiagnosticArray",
    }:
        return {}
    if b[:2] not in (b"\0\1", b"\0\0"):
        raise ValueError("expected CDR1")
    c = Cursor(b[4:], "<" if b[1] else ">")
    if kind == "String":
        s = c.string(True)
        try:
            v = json.loads(s)
        except ValueError:
            v = s
        return v if isinstance(v, dict) else {"data": v}
    sec, ns = c.get("iI", 4)
    d = {"stamp_ns": sec * 10**9 + ns, "frame_id": c.string(True)}
    if kind in LAYOUT:
        for item in LAYOUT[kind].split():
            fmt, key = item.split(":")
            d[key] = c.get(fmt, struct.calcsize(fmt[-1]))
    elif kind == "DiagnosticArray":
        d["status"] = []
        for _ in range(c.get("I", 4)):
            level = c.get("B")
            label, msg, _hw = [c.string(True) for _ in range(3)]
            values = {c.string(True): c.string(True) for _ in range(c.get("I", 4))}
            d["status"].append(
                {"name": label, "level": level, "message": msg, "values": values}
            )
    elif kind == "Imu":
        d["gyro_rad_s"] = c.get("16d", 8)[-1]
    else:
        if kind == "Odometry":
            d["child_frame_id"] = c.string(True)
        x, y, _, a, b1, z, w = c.get("7d", 8)
        d.update(
            x_m=x,
            y_m=y,
            yaw_rad=math.atan2(2 * (w * z + a * b1), 1 - 2 * (b1 * b1 + z * z)),
        )
        if kind == "Odometry":
            v = c.get("42d", 8)
            d.update(vx_m_s=v[-6], vy_m_s=v[-5], yaw_rate_rad_s=v[-1])
    return d


def pure(f):
    if f.read(8) != MAGIC:
        raise ValueError("invalid MCAP header")
    schemas, channels = {}, {}

    def scan(stream):
        while header := stream.read(9):
            if header == MAGIC:
                return
            op, n = struct.unpack("<BQ", header)
            c = Cursor(stream.read(n))
            if len(c.b) != n:
                raise ValueError("truncated MCAP record")
            if op == 15:
                return
            if op == 3:
                sid = c.get("H")
                schemas[sid] = c.string()
            elif op == 4:
                cid, sid = c.get("HH")
                channels[cid] = (c.string(), schemas.get(sid, ""), c.string())
            elif op == 5:
                cid, _, t, _ = c.get("HIQQ")
                yield t, *channels[cid], c.b[c.i :]
            elif op == 6:
                _, _, size, _ = c.get("QQQI")
                codec = c.string()
                data = c.take(c.get("Q"))
                if codec:
                    try:
                        if codec == "zstd":
                            import zstandard

                            data = zstandard.ZstdDecompressor().decompress(
                                data, max_output_size=size
                            )
                        elif codec == "lz4":
                            import lz4.frame

                            data = lz4.frame.decompress(data)
                        else:
                            raise ValueError("unsupported MCAP codec " + codec)
                    except ImportError as e:
                        raise ValueError("install mcap for compressed MCAP") from e
                if len(data) != size:
                    raise ValueError("bad MCAP chunk")
                yield from scan(io.BytesIO(data))

    yield from scan(f)


def raw(p, backend):
    if backend == "rosbags":
        from rosbags.rosbag2 import Reader

        with Reader(p) as r:
            for conn, t, b in r.messages():
                yield t, conn.topic, conn.msgtype, "cdr", b
        return
    if backend == "rosbag2_py":
        import rosbag2_py as ros

        r = ros.SequentialReader()
        r.open(
            ros.StorageOptions(uri=str(p), storage_id="mcap"),
            ros.ConverterOptions("cdr", "cdr"),
        )
        names = {x.name: x.type for x in r.get_all_topics_and_types()}
        while r.has_next():
            topic, b, t = r.read_next()
            yield t, topic, names[topic], "cdr", b
        return
    if backend not in ("auto", "pure", "mcap"):
        raise ValueError("unknown reader")
    for file in files(p):
        with file.open("rb") as f:
            if backend != "pure":
                try:
                    from mcap.reader import make_reader
                except ImportError:
                    if backend == "mcap":
                        raise
                else:
                    for s, ch, m in make_reader(f).iter_messages(log_time_order=False):
                        yield (
                            m.log_time,
                            ch.topic,
                            s.name if s else "",
                            ch.message_encoding,
                            m.data,
                        )
                    continue
            yield from pure(f)


def read(path):
    p = Path(path)
    rows = []
    if p.suffix == ".jsonl":
        with p.open() as f:
            for line in f:
                r = json.loads(line)
                rows.append(
                    (
                        r["t_ns"] if "t_ns" in r else round(r["t"] * 1e9),
                        r["topic"],
                        r["data"],
                    )
                )
    else:
        try:
            for t, topic, name, enc, b in raw(p, os.getenv("BAGPACK_READER", "auto")):
                rows.append((t, topic, decode(name, b, enc)))
        except Exception as e:
            raise ValueError(f"MCAP {p}: {e}") from e
    if not rows:
        raise ValueError("empty MCAP or JSONL")
    rows.sort(key=lambda r: r[0])
    start = rows[0][0]
    return [((t - start) * 1e-9, k, d) for t, k, d in rows]
