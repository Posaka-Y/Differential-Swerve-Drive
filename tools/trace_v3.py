"""V3 trace codec and offline MCAP export. No serial command path."""

import argparse
import json
import math
from pathlib import Path
from struct import Struct

from tools.link import dsd_link as link

ENABLE, STARTS = 0x17, 0x18
GROUP, SHORT, STATUS = 0x94, 0x95, 0x96
SHORT_HEADER = Struct("<QQIHHI4B")
SHORT_WHEEL = Struct("<5iI2i")
BLOCK = Struct("<IHH20h")
TICK, CAN, POWER = 0x91, 0x92, 0x93
TICK_HEADER = Struct("<QQ6I3f4B")
WHEEL = Struct("<5i4I3i")
MOTOR = Struct("<IIff6h2H8B6h4H2BH")
POWER_PORT = Struct("<4I2f")
CAN_HEADER = Struct("<QHB")


def fields(layout, names, data, offset=0):
    return dict(zip(names.split(), layout.unpack_from(data, offset), strict=True))


def unpack_group(packet):
    """Validate the entire envelope before exposing log records. No nested commands."""
    if packet.type != GROUP:
        return [packet]
    result = []
    data = packet.payload
    pos = 0
    while pos < len(data):
        if len(data) - pos < 2:
            return []
        kind, n = data[pos : pos + 2]
        pos += 2
        if kind not in (TICK, SHORT, CAN) or not n or pos + n > len(data):
            return []
        result.append(link.Packet(kind, packet.seq, data[pos : pos + n], 0))
        pos += n
    return result


def current_block(us, unit, raw):
    ms, applied, flags, *currents = BLOCK.unpack(raw)
    samples = []
    for i in range(5):
        c1, c2, f1, f2 = currents[4 * i : 4 * i + 4]
        sent = bool(flags & (1 << (10 + i)))
        samples.append(
            dict(
                ms=(ms + i) & 0xFFFFFFFF,
                command1=c1 if sent else None,
                command2=c2 if sent else None,
                feedback1=f1 if flags & (1 << (2 * i)) else None,
                feedback2=f2 if flags & (2 << (2 * i)) else None,
            )
        )
    return dict(
        kind="current_burst",
        unit=unit,
        rx_us=us,
        first_ms=ms,
        first_applied16=applied,
        trigger=bool(flags & 0x8000),
        valid=flags,
        samples=samples,
    )


def decode(packet):
    kind, data = packet.type, packet.payload
    if kind == STATUS and len(data) == 32:
        return dict(
            kind="trace_status",
            **fields(Struct("<Q6I"), "us queued peak trace_drops retries usb_drops reserved", data),
        )
    if kind == SHORT and len(data) == 128:
        row = fields(
            SHORT_HEADER,
            "us epoch command period_us work_us trace_drops staged committed permitted mask",
            data,
        )
        row["units"] = [
            fields(
                SHORT_WHEEL,
                "target_mdeg rate_mdeg_s accel_mdeg_s2 rpm_milli rpm_milli_s "
                "applied steer_mdeg measured_rpm_milli",
                data,
                SHORT_HEADER.size + i * SHORT_WHEEL.size,
            )
            for i in range(3)
        ]
        return dict(kind="tick", compact=True, **row)
    if kind == TICK and len(data) == TICK_HEADER.size + 3 * WHEEL.size:
        row = fields(
            TICK_HEADER,
            "us epoch command period_us work_us trace_drops tx_losses late_ticks "
            "vx vy yaw_rate staged committed permitted mask",
            data,
        )
        row["units"] = [
            fields(
                WHEEL,
                "target_mdeg rate_mdeg_s accel_mdeg_s2 rpm_milli rpm_milli_s "
                "sequence applied sample_us errors steer_mdeg measured_rate_mdeg_s measured_rpm_milli",
                data,
                TICK_HEADER.size + i * WHEEL.size,
            )
            for i in range(3)
        ]
        return dict(kind="tick", **row)
    if kind == POWER and len(data) == 56:
        row = dict(kind="ina228", us=int.from_bytes(data[:8], "little"))
        for i, name in enumerate(("J511", "J512")):
            port = fields(POWER_PORT, "status valid_count failures age_ms V A", data, 8 + 24 * i)
            for field in ("V", "A"):
                if not math.isfinite(port[field]):
                    port[field] = None
            row[name] = port
        return row
    if kind == CAN and len(data) >= CAN_HEADER.size:
        us, ident, dlc = CAN_HEADER.unpack_from(data)
        raw = data[CAN_HEADER.size :]
        if dlc != len(raw):
            return None
        if 0x5B1 <= ident <= 0x5B3 and dlc == BLOCK.size:
            return current_block(us, ident - 0x5B0, raw)
        if 0x5A1 <= ident <= 0x5A3 and dlc == MOTOR.size:
            d = fields(
                MOTOR,
                "ms applied target_deg target_rpm command1 command2 feedback1 feedback2 "
                "rpm1 rpm2 angle1 angle2 temp1 temp2 age1 age2 tec1 tec2 rec1 rec2 "
                "steer_p steer_i steer_accel_ff drive_p drive_i drive_accel_ff period_us work_us "
                "tx_fail missed flags bus errors",
                raw,
            )
            d["burst_overflow"] = bool(d["bus"] & 16)
            d["burst_gap"] = bool(d["bus"] & 32)
            d["burst_armed"] = bool(d["bus"] & 64)
            d["bus"] &= 15
            d["feedback_valid"] = bool(d["flags"] & 2) and max(d["age1"], d["age2"]) < 20
            return dict(kind="motor", us=us, unit=ident - 0x5A0, **d)
        if 0x376 <= ident <= 0x379 and dlc == 8:
            name, fmt, keys = [
                ("encoder", "<4H", "ms16 j4 j5 j6"),
                ("accel", "<H3h", "ms16 x y z"),
                ("gyro", "<H3h", "ms16 x y z"),
                ("odom_timing", "<4H", "ms16 period_us work_us skipped"),
            ][ident - 0x376]
            return dict(kind=name, us=us, **fields(Struct(fmt), keys, raw))
    if kind == link.IMU_ODOM_RAW and len(data) == link.LAYOUT[kind].size:
        return dict(
            kind="imu_odom",
            **fields(link.LAYOUT[kind], "us j4_mps j5_mps j6_mps ax ay az gx gy gz r0 r1 r2 quality", data),
        )
    return None


class BurstLegIndex:
    """Map a trigger to a leg by applied sequence, never by delayed USB arrival."""

    def __init__(self):
        self.rx = link.Decoder()
        self.ticks = []
        self.starts = {}

    def sample(self, row):
        phase = row.get("phase")
        if phase in ("out", "back") and row.get("odometry"):
            self.starts.setdefault((row["epoch"], phase), row["odometry"][0])

    def usb(self, groups):
        for direction, _, raw in groups:
            if direction != "rx":
                continue
            for outer in self.rx.feed(bytes.fromhex(raw)):
                for packet in unpack_group(outer):
                    if packet.type not in (TICK, SHORT):
                        continue
                    tick = decode(packet)
                    if tick and tick["permitted"]:
                        self.ticks.append(
                            (
                                tick["epoch"],
                                tick["us"],
                                tick["command"] if tick["committed"] else None,
                                tuple(w["applied"] for w in tick["units"]),
                            )
                        )

    def leg(self, row):
        epoch = row.get("epoch")
        number = row["first_applied16"]
        # The first sample may precede the nonzero command by four ticks.
        # Include the last static command and the initial ramp, not the entire leg.
        matches = set()
        for (e, phase), start in self.starts.items():
            if e != epoch:
                continue
            for te, us, committed, applied in self.ticks:
                if te == e and -50000 <= us - start <= 150000:
                    if any(
                        n is not None and n & 0xFFFF == number for n in (applied[row["unit"] - 1], committed)
                    ):
                        matches.add(phase)
                        break
        return next(iter(matches)) if len(matches) == 1 else None


def summarize_bursts(records, index=None):
    """Count observed points only. Missing captures never decide a motion verdict."""
    results = {}
    for unit in range(1, 4):
        rows = [v for v in records if v["unit"] == unit]
        markers = {}
        for row in rows:
            if row["trigger"]:
                markers.setdefault((row.get("boot"), row.get("epoch"), row["first_ms"]), row)
        windows = []
        for (boot, epoch, t), marker in markers.items():
            samples = {}
            duplicates = 0
            for row in rows:
                if row.get("boot") != boot or row.get("epoch") != epoch:
                    continue
                for sample in row["samples"]:
                    offset = ((sample["ms"] - t + 2**31) % 2**32) - 2**31
                    if -100 <= offset < 805:
                        # Conflicting duplicates are not valid evidence for a peak.
                        if offset in samples:
                            duplicates += 1
                            if samples[offset] != sample:
                                samples[offset] = None
                        else:
                            samples[offset] = sample
            keys = ("feedback1", "feedback2", "command1", "command2")
            counts = {
                key: sum(v is not None and v[key] is not None for v in samples.values()) for key in keys
            }
            early = {
                key: sum(0 <= i < 400 and v is not None and v[key] is not None for i, v in samples.items())
                for key in keys
            }
            windows.append(
                dict(
                    leg=index.leg(marker) if index else None,
                    first_400ms=early,
                    first_applied16=marker["first_applied16"],
                    trigger_block_ms=t,
                    slots=len(samples),
                    valid=counts,
                    duplicates=duplicates,
                    complete=not duplicates and min(counts.values()) == 905,
                )
            )
        by_leg = {}
        for leg in ("out", "back"):
            matching = [w["first_400ms"] for w in windows if w["leg"] == leg]
            by_leg[leg] = matching[0] if len(matching) == 1 else None
        results[str(unit)] = dict(
            first_400ms_by_leg=by_leg,
            blocks=len(rows),
            windows=windows,
            complete=len(rows) == 362 and len(windows) == 2 and all(w["complete"] for w in windows),
        )
    return results


def burst_lines(stats):
    for unit, row in stats.items():

        def show(v):
            if v is None:
                return "照合不可"
            return f"指令 {v['command1']}/{v['command2']} 返信 {v['feedback1']}/{v['feedback2']}"

        legs = row["first_400ms_by_leg"]
        line = f"ID{unit} 発進400 ms（M1/M2、各400点） 往路 {show(legs['out'])} 復路 {show(legs['back'])}"
        for w in row["windows"]:
            if not w["leg"]:
                line += f" 未照合 #{w['first_applied16']} {show(w['first_400ms'])}"
        yield line


def export(path):
    import rosbag2_py as bag
    from rclpy.serialization import deserialize_message
    from std_msgs.msg import String

    reader = bag.SequentialReader()
    reader.open(bag.StorageOptions(uri=str(path), storage_id="mcap"), bag.ConverterOptions("cdr", "cdr"))
    reader.set_filter(bag.StorageFilter(topics=["/trial/usb"]))
    decoders = {k: link.Decoder() for k in ("tx", "rx")}
    while reader.has_next():
        _, data, _ = reader.read_next()
        block = json.loads(deserialize_message(data, String).data)
        for direction, mono, raw in block:
            for outer in decoders[direction].feed(bytes.fromhex(raw)):
                for index, packet in enumerate(unpack_group(outer)):
                    details = decode(packet)
                    print(
                        json.dumps(
                            dict(
                                direction=direction,
                                mono_ns=mono,
                                seq=packet.seq,
                                group_index=index,
                                type=packet.type,
                                **(details or dict(payload_hex=packet.payload.hex())),
                            ),
                            allow_nan=False,
                        )
                    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bag", type=Path)
    export(parser.parse_args().bag)
