#!/usr/bin/env python3
"""R/Z contact observation on the assembled upper r0.1. No motion or J401 requests."""

import argparse
import time
from pathlib import Path

from upper_can_update import Direct, Upper, event, installed_uid, load_release
from upper_servo import TAG as SERVO_TAG
from upper_z_position import contact_info, decode_position

# Assembly 2026-12-15: R ends are physically opposite the drawing.
CONTACTS = {"z_lower": 2, "z_upper": 3, "r_retract": 5, "r_extend": 4}


def levels(mask):
    return {name: bool(mask & (1 << pin)) for name, pin in CONTACTS.items()}


def snapshot(tool):
    ms, rx, esr, lost, masks = tool.query(b"STAT")
    return {
        "ms": ms,
        **contact_info(masks >> 8, masks >> 16),
        "raw": levels(masks >> 8),
        "stable": levels(masks >> 16),
        "j401_frames": rx,
        "esr": hex(esr),
        "overruns": lost,
    }


def counters(tool):
    result = {}
    for name, i in CONTACTS.items():
        _raw, _stable, rises, falls, idx = tool.query(b"LIMT", i)
        if idx != i:
            raise ValueError("wrong input index")
        result[name] = {"connector": 501 + i, "gpio": f"PC{i}", "rise": rises, "fall": falls}
    return result


def diff(before, after):
    result = {}
    for name in CONTACTS:
        a, b = before[name], after[name]
        up = b["rise"] - a["rise"]
        down = b["fall"] - a["fall"]
        if min(up, down) < 0:
            raise RuntimeError("contact counter reset")
        result[name] = {"rise": up, "fall": down, "both_edges": bool(up and down)}
    return result


def observe(tool, seconds, *, z_position=False):
    begin = counters(tool)
    event("rz_baseline", inputs=begin)
    previous = None
    until = time.monotonic() + seconds
    while True:
        row = snapshot(tool)
        if z_position:
            event("z_position", **decode_position(tool.query(b"ZPOS")))
        if previous is not None and row["ms"] <= previous["ms"]:
            raise RuntimeError("MCU time not advancing")
        if previous is None or row["stable"] != previous["stable"]:
            stable = row["stable"]
            both = [
                axis
                for axis, pair in (("z", ("z_lower", "z_upper")), ("r", ("r_retract", "r_extend")))
                if all(stable[name] for name in pair)
            ]
            event("rz_inputs", opposite_pair_high=both, **row)
        previous = row
        if time.monotonic() >= until:
            break
        time.sleep(0.04)
    end = counters(tool)
    last = snapshot(tool)
    if last["ms"] <= previous["ms"]:
        raise RuntimeError("MCU reset during read")
    event("rz_end", delta=diff(begin, end), **last)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("release", type=Path)
    p.add_argument("enrollment", type=Path)
    p.add_argument("--sdk", type=Path, required=True)
    p.add_argument("--seconds", type=float, default=2)
    p.add_argument("--z-position", action="store_true",
                   help="stream passive ZPOS diagnostics on a compatible F405 monitor")
    args = p.parse_args()
    if not 0 <= args.seconds <= 300:
        p.error("seconds must be in [0,300]")
    loader, _, monitor = load_release(args.release)
    uid = installed_uid(args.enrollment, loader)
    with Direct(args.sdk) as bus:
        tool = Upper(bus, uid)
        tag, ms, *_ = tool.query(b"PING")
        if tag not in (monitor, SERVO_TAG, 0x6621f1d0):
            raise RuntimeError("unexpected application")
        if args.z_position and tag != 0x6621f1d0:
            p.error("ZPOS requires monitor 6621f1d0. Omit --z-position for contact-only output.")
        event("identity", tag=f"{tag:08x}", ms=ms)
        observe(tool, args.seconds, z_position=args.z_position)
        tool.identify(tag)


if __name__ == "__main__":
    main()
