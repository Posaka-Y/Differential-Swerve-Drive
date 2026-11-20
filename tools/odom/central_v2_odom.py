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
        else:
            end = buffer.find(b"\n")
            if end == -1:
                break
            line = bytes(buffer[:end])
            del buffer[:end + 1]
            yield json.loads(line)


def capture(port, duration):
    decoder = Decoder()
    frames = Counter()
    status = None
    with serial.Serial(str(port), 115200, timeout=0.05, exclusive=True) as link:
        link.reset_input_buffer()
        pending = bytearray()
        link.write(b"odom-bin\n")
        try:
            deadline = time.monotonic() + duration
            while time.monotonic() < deadline:
                pending.extend(link.read(max(1, min(link.in_waiting, 4096))))
                for record in records(pending):
                    if isinstance(record, dict):
                        if record.get("port") == "J401" and "monitor" in record:
                            status = record
                        continue
                    tick, ident, payload = record
                    frames[hex(ident)] += 1
                    decoder.feed(ident, payload, tick / 1000)
        finally:
            link.write(b"stop\n")
            link.flush()
    return dict(central=status, frames=dict(frames), decoder=decoder.summary())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port")
    parser.add_argument("--seconds", type=float, default=12)
    args = parser.parse_args()
    if args.port is None:
        ports = list(Path("/dev/serial/by-id").glob("*Central_V2*"))
        if len(ports) != 1:
            parser.error("expected one Central V2 USB port, or specify --port")
        args.port = ports[0]
    summary = capture(args.port, args.seconds)
    print(json.dumps(summary, indent=2))
    samples = summary["decoder"]["samples"]
    if not summary["central"] or not all(samples.get(can_id) for can_id in ("0x304", "0x314")):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
