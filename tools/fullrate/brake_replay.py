"""Replay a moving interval of a trench trial, offline only."""
import argparse
from bisect import bisect_right
import json
from pathlib import Path
import struct
import subprocess

from mcap.reader import make_reader
from tools.current_size import records
from tools.fullrate.usb_mcap import indexed
from tools.link import dsd_link as link


def read_chunks(folder, epoch):
    chunks = {}
    bag, = folder.glob("*/*.mcap")
    with bag.open("rb") as source:
        for _, channel, msg in make_reader(source).iter_messages(topics=["/cmd/trajectory_chunk"]):
            # ByteMultiArray CDR, empty layout, little endian.
            d = msg.data
            if (channel.message_encoding != "cdr" or d[:2] != b"\0\1"
                    or struct.unpack_from("<II", d, 4) != (0, 0)):
                raise ValueError("unexpected trajectory layout")
            size, = struct.unpack_from("<I", d, 12)
            if not 0 <= len(d)-16-size <= 3:
                raise ValueError("invalid CDR padding")
            d = d[:16+size]
            seq, e, _, count = link.CHUNK.unpack_from(d, 16)
            if (e != epoch or seq in chunks or count != 3
                    or len(d)-16 != link.CHUNK.size + count*link.SEGMENT.size):
                raise ValueError("invalid or ambiguous trajectory packet")
            chunks[seq] = d[16:]
    return chunks


def inputs(folder, window_us, end_ms=None):
    capture = folder / "fullrate"
    meta = json.loads((capture / "fullrate_capture.json").read_text())
    if meta["error"] or meta["dropped_batches"] or not meta["binding"]:
        raise ValueError("incomplete capture")
    _, epoch = meta["binding"]
    chunks = read_chunks(folder, epoch)
    decoder = link.Decoder()
    raw, states = [], []
    for _, data in indexed(capture):
        for packet in decoder.feed(data):
            for kind, payload in records(packet):
                if kind == link.IMU_ODOM_RAW:
                    raw.append(link.LAYOUT[kind].unpack(payload)[0])
                elif kind == link.STATE_FAST:
                    state = link.LAYOUT[kind].unpack(payload)
                    if state[7] == 3:
                        states.append(state)
    if decoder.drops or not states or not raw or any(b <= a for a, b in zip(raw, raw[1:])):
        raise ValueError("missing or unordered capture")
    end = states[-1][0] if end_ms is None else states[0][0]+end_ms*1000
    if window_us <= 0 or end > states[-1][0] or end-window_us < states[0][0]:
        raise ValueError("window outside RUN")
    out = bytearray()
    for state in states:
        tick = state[0]
        if not end-window_us <= tick <= end:
            continue
        i = bisect_right(raw, tick)
        if not i or tick-raw[i-1] > 10500 or state[10]:
            raise ValueError("stale or degraded state")
        # Match the actual applied sequence, not the most recently sent chunk.
        out.extend((" ".join(map(str, [tick, raw[i-1], *state[1:7]]))+"\n").encode())
        out.extend(chunks[state[11]])
    return out


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trial", type=Path)
    parser.add_argument("--window-ms", type=int, default=1200)
    parser.add_argument("--end-ms", type=int, help="window end relative to first RUN state")
    args = parser.parse_args()
    binary = Path(__file__).resolve().parents[2] / "central_firmware/build/host/sil/brake_replay"
    subprocess.run([binary], input=inputs(args.trial, args.window_ms*1000, args.end_ms), check=True)
