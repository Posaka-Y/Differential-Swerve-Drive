"""List drive-side CAN error counters and Central pose age from saved V3 captures."""
import argparse
from bisect import bisect_right
from pathlib import Path
import struct

from tools.current_size import records
from tools.fullrate.usb_mcap import indexed
from tools.link import dsd_link as link

TRACE = struct.Struct("<II2f2h2h2h2H2B2B2B2B6h4H2BH")  # v3_drive_trace_t


def drive(us, unit, data):
    v = TRACE.unpack(data)
    return dict(us=us, unit=unit, ms=v[0], target_rpm=v[3], demand=v[4:6], feedback=v[6:8],
                rotor_rpm=v[8:10], age=v[14:16], tec=v[16:18], rec=v[18:20],
                tx_fail=v[28], missed=v[29], flags=v[30], bus=v[31] & 15, errors=v[32])


def bursts(rows, gap_us=500000):
    """Group nonzero counters per unit; diagnostics are ~20 ms samples, not every error."""
    out = []
    last = {}
    for r in rows:
        if not (any(r["tec"]) or any(r["rec"]) or r["bus"] or r["errors"]):
            continue
        b = last.get(r["unit"])
        if b is None or r["us"]-b["end"] > gap_us:
            b = last[r["unit"]] = dict(unit=r["unit"], start=r["us"], end=r["us"], n=0, tec=[0, 0],
                                      rec=[0, 0], bus=0, errors=0, first=r)
            out.append(b)
        b["end"] = r["us"]
        b["n"] += 1
        for key in ("tec", "rec"):
            b[key] = [max(p) for p in zip(b[key], r[key])]
        b["bus"] |= r["bus"]
        b["errors"] |= r["errors"]
    return out


def pose_age(states, raw):
    """Milliseconds since the wheel sample last received, excluding sensor and CAN latency."""
    return sorted((s-raw[i-1])/1000 for s in states if (i := bisect_right(raw, s)))


def load(folder):
    decoder = link.Decoder()
    rows, states, raw = [], [], []
    for _, data in indexed(folder):
        for packet in decoder.feed(data):
            for kind, d in records(packet):
                if kind == link.IMU_ODOM_RAW:
                    raw.append(link.LAYOUT[kind].unpack(d)[0])
                elif kind == link.STATE_FAST:
                    s = link.LAYOUT[kind].unpack(d)
                    if s[7] == 3:
                        states.append(s[0])
                elif kind == link.TRACE_CAN:
                    us, ident, n = struct.unpack_from("<QHB", d)
                    if 0x5a1 <= ident <= 0x5a3 and n == 64:
                        rows.append(drive(us, ident-0x5a0, d[11:]))
    if decoder.drops:
        raise ValueError("USB decode drops")
    if not states:
        raise ValueError("no RUN state")
    return rows, states, raw


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, nargs="+", help="fullrate capture directory")
    for folder in parser.parse_args().folder:
        try:
            rows, states, raw = load(folder)
        except (ValueError, FileNotFoundError) as e:
            print(folder, "skipped:", e)
            continue
        age = pose_age(states, raw)
        print(folder.parent.name, f"RUN {(states[-1]-states[0])/1e6:.2f} s")
        print(f"  pose age ms: median {age[len(age)//2]:.2f} max {age[-1]:.2f}")
        for unit in (1, 2, 3):
            print(f"  drive {unit}: {sum(r['unit'] == unit for r in rows)} diagnostics")
        for b in bursts(rows):
            f = b["first"]
            print(f"  drive {b['unit']} {(b['start']-states[0])/1e6:.3f} s +{(b['end']-b['start'])/1000:.0f} ms n={b['n']} "
                  f"TEC central/C620 {b['tec']} REC {b['rec']} bus {b['bus']} errors {b['errors']} "
                  f"rpm {f['rotor_rpm']} current {f['feedback']} age {f['age']} tx_fail {f['tx_fail']}")
