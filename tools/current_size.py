"""Measure candidate lossless sizes for DEV7 current records, without serial access."""
import argparse
import struct
from collections import Counter
from pathlib import Path

from tools.usb_margin import Decoder, reads


def records(packet):
    if packet.type != 0x94:
        yield packet.type, packet.payload
        return
    data = packet.payload
    while data:
        kind, size = struct.unpack_from("BB", data)
        if not size or size+2 > len(data):
            raise ValueError("invalid group")
        yield kind, data[2:2+size]
        data = data[2+size:]


def sizes(values):
    # New type identifies compressed blocks. Keep 4 initial int16s and four
    # 4-bit parameters. Retain the original type whenever raw is smaller.
    if len(values) != 20:
        raise ValueError("expected five rows")
    packed = rice = 0
    for channel in range(4):
        v = values[channel::4]
        delta = [x-y for x, y in zip(v[1:], v)]
        z = [2*d if d >= 0 else -2*d-1 for d in delta]
        width = max(z).bit_length()
        packed += 4*width if width <= 15 else 320
        rice += min(sum(1+k+(n >> k) for n in z) for k in range(16))
    return tuple(min(40, 10+(bits+7)//8) for bits in (packed, rice))


def measure(source):
    decoder = Decoder()
    hist = [Counter(), Counter()]
    for _, raw in source:
        for p in decoder.feed(raw):
            for kind, data in records(p):
                if kind != 0x92 or len(data) != 59:
                    continue
                ident, dlc = struct.unpack_from("<HB", data, 8)
                if ident in (0x5b1, 0x5b2, 0x5b3) and dlc == 48:
                    for h, size in zip(hist, sizes(struct.unpack_from("<20h", data, 19))):
                        h[size] += 1
    if decoder.drops or not hist[0]:
        raise ValueError("bad stream or no current samples")
    for name, h in zip(("bitpack", "rice"), hist):
        n = sum(h.values())
        mean = sum(k*v for k, v in h.items())/n
        dlc = Counter()
        for k, count in h.items():
            dlc[next(d for d in (20, 24, 32, 48) if k+8 <= d)] += count
        print(name, n, round(mean, 3), 'B, USB design B/s', round(112965-600*(40-mean)),
              'DLC counts', dict(sorted(dlc.items())))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mcap", type=Path)
    measure(reads(parser.parse_args().mcap))
