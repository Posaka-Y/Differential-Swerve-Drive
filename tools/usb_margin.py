"""Offline DEV7 host-bin/3 service measurements from /trial/usb (pip install mcap)."""
import argparse
import json
import math
import struct
from pathlib import Path

from tools.link.dsd_link import Decoder

FIFO = 49152
TRACE = {0x91, 0x92, 0x94, 0x95, 0x97}
SECOND = 1_000_000_000


def reads(path):
    try:
        from mcap.reader import make_reader
    except ImportError:
        import rosbag2_py as rb
        from rclpy.serialization import deserialize_message
        from std_msgs.msg import String
        reader = rb.SequentialReader()
        reader.open(rb.StorageOptions(uri=str(path), storage_id="mcap"), rb.ConverterOptions("", ""))
        reader.set_filter(rb.StorageFilter(topics=["/trial/usb"]))
        while reader.has_next():
            _, data, _ = reader.read_next()
            for direction, ns, raw in json.loads(deserialize_message(data, String).data):
                if direction == "rx":
                    yield ns, bytes.fromhex(raw)
        return

    with path.open("rb") as stream:
        for _, _, msg in make_reader(stream).iter_messages(topics=["/trial/usb"]):
            size = struct.unpack_from("<I", msg.data, 4)[0]
            if msg.data[:2] != b"\0\1" or size < 1 or len(msg.data) < 8 + size or msg.data[7+size]:
                raise ValueError("expected little-endian CDR std_msgs/String")
            for direction, ns, raw in json.loads(msg.data[8:7+size]):
                if direction == "rx":
                    yield ns, bytes.fromhex(raw)


def summary(values):
    v = sorted(values)
    if not v:
        raise ValueError("no qualifying data")
    return dict(n=len(v), min=v[0], **{k: v[math.ceil(q*len(v))-1] for k, q in
                              [('p05', .05), ('p50', .5), ('p95', .95), ('max', 1)]})


def windows(status, duration_ms):
    # Status arrives at about 10 Hz. Measure between actual read timestamps.
    for i, (start, _, total, other) in enumerate(status):
        for j in range(i+1, len(status)):
            end, _, sent, aux = status[j]
            if end-start < duration_ms*1_000_000:
                continue
            span = status[i:j+1]
            if all(0 < b[0]-a[0] <= 200_000_000 for a, b in zip(span, span[1:])):
                scale = SECOND/(end-start)
                yield min(r[1] for r in span), round((sent-total)*scale), round((aux-other)*scale)
            break


def budget(other, reserve):
    # DEV7 tick, motor, odometry and continuous current records with FIFO headers.
    streams = [(50, 202), (150, 130), (150, 77), (200, 21), (600, 61)]
    fifo = sum(rate*size for rate, size in streams)
    # Singleton host-bin/3 adds 12 B and removes the 2 B FIFO header.
    wire = fifo + 10*sum(rate for rate, _ in streams) + other
    return dict(fifo_Bps=fifo, wire_design_Bps=wire, reserve=reserve,
                target_Bps=math.ceil(wire/(1-reserve)),
                fifo_growth_B_by_stall_ms={str(ms): math.ceil(fifo*ms/1000) for ms in (100, 200, 400, 600)})


def analyze(rows, reserve):
    decoder = Decoder()
    total = other = last = 0
    status, counters = [], []
    for ns, raw in rows:
        if ns < last:
            raise ValueError("non-monotonic host read time")
        last = ns
        total += len(raw)
        for p in decoder.feed(raw):
            if p.type not in TRACE:
                other += len(p.payload)+12
            if p.type == 0x96:
                us, queued, peak, drops, retries, failures, _ = struct.unpack("<Q6I", p.payload)
                if counters and us <= counters[-1][0]:
                    raise ValueError("split by central boot before analysis")
                counters.append((us, peak, drops, retries, failures))
                status.append((ns, queued, total, other))
    if decoder.drops or len(status) < 2:
        raise ValueError("corrupt stream or missing DEV7 status")
    rates = {}
    for ms in (500, 1000, 2000):
        spans = list(windows(status, ms))
        rates[ms] = summary(s for q, s, _ in spans if q >= 4096)
        if ms == 1000:
            other_max = max(a for _, _, a in spans)
    return dict(status_count=len(status), first_us_peak_drop_retry_fail=counters[0],
                last_us_peak_drop_retry_fail=counters[-1],
                max_status_gap_ms=max((b[0]-a[0])/1e6 for a, b in zip(status, status[1:])),
                backlogged_Bps=rates, other_max_Bps=other_max, design=budget(other_max, reserve))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mcap", type=Path)
    parser.add_argument("--reserve", type=float, default=.30)
    args = parser.parse_args()
    if not 0 <= args.reserve < 1:
        parser.error("reserve must be in [0, 1)")
    print(json.dumps(analyze(reads(args.mcap), args.reserve), indent=2))
