"""Offline stop-hold snapshots for SIL. Measured event labels are scoring only."""

import json
import struct
from tools.fullrate.decode import batches
import sys
from bisect import bisect_right
from pathlib import Path

import numpy as np

from tools.fullrate.rpm_spikes import TRIALS
from tools.fullrate.steady_ab import Decoder, commands, reads, records
from tools.fullrate.stop_hold import holds, late_runs

RUNS = (*TRIALS, "075512-2f4c38d4")


def _traces(folder, starts):
    decoder = Decoder()
    state = [[] for _ in starts]
    diag = [[] for _ in starts]
    for _, packet in batches(folder):
        for outer in decoder.feed(packet):
            for kind, d in records(outer):
                if kind == 0x91 and d[54]:
                    for i, origin in enumerate(starts):
                        # STATE.time_us is a 32-bit drive stamp, not host time.
                        us, errors, angle = struct.unpack_from(
                            "<IIi", d, 56 + 48 * i + 28
                        )
                        delta = (us - origin * 1000) & 0xFFFFFFFF
                        if not errors and delta < 2**31 and delta % 1000 == 0:
                            state[i].append((origin + delta // 1000, angle))
                elif kind == 0x92 and len(d) == 75 and d[71] == 7:
                    unit = struct.unpack_from("<H", d, 8)[0] - 0x5A1
                    if (
                        0 <= unit < 3
                        and d[10] == 64
                        and not any(d[73:])
                        and max(d[45:47]) <= 1
                    ):
                        diag[unit].append(struct.unpack_from("<IIff6h2H8B6h", d, 11))
    if decoder.drops or not all(diag) or not all(state):
        raise ValueError("missing or corrupt drive records")
    return diag, [sorted(set(a)) for a in state]


def _snapshot(b, diag, state, refs, unit):
    start = int(b[0, 0])
    end = start + len(b)
    for row in diag:
        ms, seq, target, wheel = row[:4]
        if not start + 600 <= ms < end or wheel != 0 or any(refs[seq][unit][1:]):
            continue
        # Do not use the nearest sample if it is in the future.
        pos = bisect_right(state, (ms, 2**31)) - 1
        if pos < 0 or ms - state[pos][0] > 25:
            continue
        stamp, angle = state[pos]
        if not np.array_equal(b[ms - start, 7:9], row[4:6]):
            raise ValueError("misaligned command trace")
        target = (target + 180) % 360 - 180
        if abs(target - refs[seq][unit][0] / 1000) > 0.001:
            raise ValueError("target mismatch")
        sp, si, sa, dp, di, da = row[-6:]
        return {
            "start_ms": start,
            "ms": ms,
            "remaining_ms": end - ms,
            "target_deg": target,
            "steer_deg": round(angle * 4096 / 360000) * 360 / 4096,
            "steer_age_ms": ms - stamp,
            "steer_p": sp,
            "steer_i": si,
            "drive_p": dp,
            "drive_i": di,
            "steer_accel_ff": sa,
            "drive_accel_ff": da,
            "cmd": list(row[4:6]),
            "feedback": list(row[6:8]),
            "rpm": list(row[8:10]),
            "angle": list(row[10:12]),
            "motor_age_ms": list(row[14:16]),
        }
    raise ValueError(f"no initialization sample for unit {unit + 1} hold {start}")


def _trial(folder):
    info = json.loads((folder / "fullrate.json").read_text())
    if (
        info["decoder_errors"]
        or len(info["units"]) != 3
        or not all(u["continuous"] and not u["not_enqueued"] for u in info["units"])
    ):
        raise ValueError("invalid full-rate stream")
    refs = commands(folder, None)
    diag, state = _traces(folder, [u["first_ms"] for u in info["units"]])
    for unit, meta in enumerate(info["units"]):
        a = np.loadtxt(
            folder / f"motor_{unit + 1}.csv", delimiter=",", skiprows=1, dtype=np.int64
        )
        if (
            len(a) != meta["records"]
            or a[0, 0] != meta["first_ms"]
            or not np.all(np.diff(a[:, 0]) == 1)
        ):
            raise ValueError("bad CSV time base")
        for n, b in holds(a, refs, unit):
            init = _snapshot(b, diag[unit], state[unit], refs, unit)
            h = next(late_runs(b), None)
            delay = None if h is None else int(b[h[0], 0]) - init["ms"]
            if delay is not None and delay <= 0:
                raise ValueError("event precedes initialization")
            yield {
                "trial": folder.name,
                "unit": unit + 1,
                "hold": n,
                **init,
                "event_ms": delay,
                "peak_rpm": 0.0
                if h is None
                else float(abs(b[h, 11] - b[h, 12]).max() * 32 / 11 / 38),
            }


def extract(root):
    return [
        case
        for name in RUNS
        for case in _trial(Path(root) / ("cross-cycle-20261220-" + name))
    ]


if __name__ == "__main__":
    print(json.dumps(extract(Path(sys.argv[1])), allow_nan=False, indent=2))
