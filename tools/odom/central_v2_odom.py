"""Read Central V2 ODOM CAN records and validate the existing sensor-v2 streams."""

import argparse
from collections import Counter
import json
from pathlib import Path
import struct
import time

import serial

from sensor_v2 import Decoder

PACKET = struct.Struct("<BIHB8s")
DRIVE_HEADER = struct.Struct("<BIHB")


def records(buffer):
    """Yield whole binary frame records and JSON status lines from a stream."""
    while buffer:
        if buffer[0] == 0:
            if len(buffer) < PACKET.size:
                break
            _, tick, ident, length, payload = PACKET.unpack_from(buffer)
            del buffer[:PACKET.size]
            if length > len(payload) or ident > 0x7FF:
                raise ValueError("invalid Central V2 CAN record")
            yield tick, ident, payload[:length]
        elif buffer[0] == 1:
            if len(buffer) < DRIVE_HEADER.size:
                break
            _, tick, flags_id, length = DRIVE_HEADER.unpack_from(buffer)
            if length > 64 or flags_id & 0x7800:
                raise ValueError("invalid Central V2 drive record")
            end = DRIVE_HEADER.size + length
            if len(buffer) < end:
                break
            data = bytes(buffer[DRIVE_HEADER.size:end])
            del buffer[:end]
            yield dict(port="J301", rx_ms=tick, id=flags_id & 0x7FF, fd=1,
                       brs=int(bool(flags_id & 0x8000)), ext=0, rtr=0, data=data.hex())
        else:
            end = buffer.find(b"\n")
            if end == -1:
                break
            line = bytes(buffer[:end])
            del buffer[:end + 1]
            yield json.loads(line)


def capture(port, duration, both_after=None):
    decoder = Decoder()
    frames = Counter()
    status = None
    drive = Counter()
    with serial.Serial(str(port), 115200, timeout=0.05, exclusive=True) as link:
        link.reset_input_buffer()
        pending = bytearray()
        link.write(b"odom-bin\n" if both_after is None else f"both {both_after}\n".encode("ascii"))
        expected_port = "J401" if both_after is None else "both"
        try:
            deadline = time.monotonic() + duration
            next_keep = time.monotonic() + 0.3
            while (now := time.monotonic()) < deadline:
                if both_after is not None and now >= next_keep:
                    link.write(b"keep\n")
                    next_keep = now + 0.3
                pending.extend(link.read(max(1, min(link.in_waiting, 4096))))
                for record in records(pending):
                    if isinstance(record, dict):
                        if record.get("port") == expected_port and "monitor" in record:
                            status = record
                        if record.get("port") == "J301" and "id" in record:
                            drive[hex(record["id"])] += 1
                        continue
                    tick, ident, payload = record
                    frames[hex(ident)] += 1
                    decoder.feed(ident, payload, tick / 1000)
        finally:
            link.write(b"stop\n")
            link.flush()
    return dict(central=status, frames=dict(frames), drive_frames=dict(drive), decoder=decoder.summary())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port")
    parser.add_argument("--seconds", type=float, default=12)
    parser.add_argument("--both-after", type=int, metavar="SEQUENCE",
                        help="observe both buses and renew the ODOM/drive subscriptions")
    args = parser.parse_args()
    if args.both_after is not None and not 0 <= args.both_after <= 4294967195:
        parser.error("--both-after requires a valid unsigned drive subscription sequence")
    if args.port is None:
        ports = list(Path("/dev/serial/by-id").glob("*Central_V2*"))
        if len(ports) != 1:
            parser.error("expected one Central V2 USB port, or specify --port")
        args.port = ports[0]
    summary = capture(args.port, args.seconds, args.both_after)
    print(json.dumps(summary, indent=2))
    samples = summary["decoder"]["samples"]
    if not summary["central"] or not all(samples.get(can_id) for can_id in ("0x304", "0x314")):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
