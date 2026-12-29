"""Read-only comparison of full-rate CSV, grouped MCAP and non-fullrate traces."""

import json
import struct
from tools.fullrate.decode import batches
import sys
from collections import Counter
from pathlib import Path

import numpy as np

from tools.fullrate.decode import Decoder, Stream, reads, records

TRIALS = (
    "061605-c79d4f9d",
    "064212-ac0ee402",
    "064521-739093d9",
    "064806-ff484b26",
    "065121-f8eeb033",
    "065940-fc68eecf",
    "070136-00ac4c96",
    "070302-dbd93447",
    "073715-7a12a8ff",
)


def frames(folder):
    decoder = Decoder()
    streams = [Stream() for _ in range(3)]
    diag = [{} for _ in streams]
    center = [{} for _ in streams]
    for _, raw in batches(folder):
        for packet in decoder.feed(raw):
            for kind, d in records(packet):
                if kind in (0x91, 0x95):
                    base, stride = (56, 48) if kind == 0x91 else (32, 32)
                    if not d[base - 2]:
                        continue
                    for i in range(3):
                        pos = base + i * stride
                        applied = struct.unpack_from(
                            "<I", d, pos + stride - (24 if kind == 0x91 else 12)
                        )[0]
                        center[i].setdefault(applied, set()).add(
                            struct.unpack_from("<i", d, pos + stride - 4)[0]
                        )
                elif kind == 0x92:
                    rx, ident, n = struct.unpack_from("<QHB", d)
                    if n != len(d) - 11:
                        raise ValueError("bad frame length")
                    if ident >> 4 in (0x5E, 0x5F) and 1 <= ident % 16 <= 3:
                        streams[ident % 16 - 1].accept(ident >= 0x5F0, d[11:], rx)
                    if 0x5A1 <= ident <= 0x5A3 and n == 64 and d[71] & 1:
                        diag[ident - 0x5A1][struct.unpack_from("<I", d, 11)[0]] = (
                            struct.unpack_from("<hh", d, 35)
                        )
    if decoder.drops or not all(s.result()["continuous"] for s in streams):
        raise ValueError("incomplete trace")
    for i, stream in enumerate(streams):
        a = np.loadtxt(
            folder / f"motor_{i + 1}.csv", delimiter=",", skiprows=1, dtype=np.int64
        )
        if not np.array_equal(a, stream.rows):
            raise ValueError("CSV != MCAP")
        yield i + 1, a, diag[i], center[i]


def inspect(unit, a, diag, center):
    counts = Counter(csv_mcap_equal_rows=len(a))
    events = []
    for j in (0, 1):
        prev, cur, nxt = np.lib.stride_tricks.sliding_window_view(a[:, 11 + j], 3).T
        fresh = np.lib.stride_tricks.sliding_window_view(a[:, 5 + j], 3).all(1)
        near = fresh & (abs(prev) < 20) & (abs(nxt) < 20)
        initial = near & (abs(cur) > 200)
        wide = (
            fresh
            & (abs(cur - prev) > 175)
            & (abs(cur - nxt) > 175)
            & (abs(nxt - prev) < 60)
        )
        changed = (prev // 256) != (nxt // 256)
        for label, keep in [
            ("fresh", fresh),
            ("near", near),
            ("near_cross", near & changed),
            ("initial", initial),
            ("initial_cross", initial & changed),
            ("wide", wide),
            ("wide_cross", wide & changed),
        ]:
            counts[label] += int(keep.sum())
        for k in np.flatnonzero(wide) + 1:
            ms, seq, index = map(int, a[k, :3])
            triplet = a[k - 1 : k + 2, 11 + j].tolist()
            p, y, q = triplet
            # Signed high byte from preceding value and low byte from following value.
            splice = (p & ~255) + (q & 255)
            close = bool(initial[k - 1])
            counts["initial_exact"] += int(close and y == splice)
            counts["wide_exact"] += int(y == splice)
            counts["absolute_first"] += int(index == 0)
            counts["high_byte_same_as_previous"] += int(y // 256 == p // 256)
            shifted = y - 256 * int(np.sign(y - p))
            counts["shift_256_within_6_of_next"] += int(abs(shifted - q) <= 6)
            delta = int(a[k + 1, 7 + j] - a[k, 7 + j])
            counts["opposite_command_next_ms"] += int((y - p) * delta < 0)
            counts["near_angle_delta_le_5"] += int(
                close
                and abs((int(a[k + 1, 13 + j] - a[k - 1, 13 + j]) + 4096) % 8192 - 4096)
                <= 5
            )
            # STATE and this stream can sample either side of a tick boundary.
            projected = round((int(a[k, 11]) - int(a[k, 12])) * 32000 / 418)
            match = [
                n
                for n in range(seq - 1, seq + 3)
                if any(abs(value - projected) <= 1 for value in center.get(n, ()))
            ]
            counts["central_match"] += bool(match)
            events.append(
                {
                    "unit": unit,
                    "motor": j + 1,
                    "ms": ms,
                    "initial": close,
                    "index": index,
                    "block_applied16": seq,
                    "rotor_rpm": triplet,
                    "angles": a[k - 1 : k + 2, 13 + j].tolist(),
                    "feedback": a[k - 1 : k + 2, 9 + j].tolist(),
                    "command": a[k - 1 : k + 3, 7 + j].tolist(),
                    "fresh": a[k - 1 : k + 2, 5 + j].tolist(),
                    "spliced": splice,
                    "shift_256": shifted,
                    "command_step_next_ms": delta,
                    "state_mrpm": projected,
                    "central_match_sequence": match,
                    "trace_rpm_ms": [
                        [t, diag[t][j]] for t in (ms, ms + 1) if t in diag
                    ],
                }
            )
    return counts, events


def main(root):
    summary = Counter()
    trials = {}
    for trial in TRIALS:
        events = []
        counts = Counter()
        for unit, arr, diag, center in frames(root / ("cross-cycle-20261220-" + trial)):
            result, items = inspect(unit, arr, diag, center)
            events.extend(items)
            counts.update(result)
        summary.update(counts)
        trials[trial] = {"counts": counts, "events": events}
    return {"summary": summary, "trials": trials}


if __name__ == "__main__":
    print(json.dumps(main(Path(sys.argv[1])), indent=2))
