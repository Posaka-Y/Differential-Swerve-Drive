#!/usr/bin/env python3
"""Single low-brightness J801 test. No contactor, J401 data, PWM servo or fan."""

import argparse
import hashlib
import struct
import time
from contextlib import ExitStack
from pathlib import Path

import serial
from drive_can_update import REQUEST
from upper_can_update import Direct, Upper, event, installed_uid, load_release, token
from upper_servo import STATES, Interlock, Pad, interlocks

TAG = 0xF1F7A9C3
SHA256 = "dc800d2ff19e56122310255866b5de66b1d820a3852a9568f80d152da1ff5c99"


def send(tool, op, seq, arg):
    if op not in (b"LARM", b"LGO!", b"LKEY", b"LOBS", b"LOFF"):
        raise ValueError("unknown tape request")
    if op != b"LOFF":
        tool.guard.check()
    tool.bus.send(REQUEST.pack(op, seq, arg, tool.uid + b"LT01", b"UPD1"))


def query(tool, op, seq, arg):
    if op not in (b"LARM", b"LOBS"):
        raise ValueError("unknown query")
    send(tool, op, seq, arg)
    until = time.monotonic() + 0.5
    while time.monotonic() < until:
        p = tool.receive()
        if p and p[:12] == struct.pack("<4sI4s", b"UMN1", seq, op):
            return struct.unpack_from("<5I", p, 12)
    raise TimeoutError("no tape reply")


def inspect(tool):
    state, frames, lit, flags, pins = query(tool, b"LOBS", token(), 0)
    event(
        "tape",
        state=STATES[state],
        pairs=frames,
        lit=lit,
        seen=flags & 15,
        dma_errors=flags >> 16,
        keepalives=pins & 65535,
        pa6=(pins >> 16) & 1,
        pa7=(pins >> 17) & 1,
    )
    return state, frames, lit, flags, pins >> 16


def show(tool, pad):
    if inspect(tool) != (0, 0, 0, 0, 0):
        raise RuntimeError("not an unused bench boot")
    interlocks(tool)
    pad.previous = time.monotonic()
    if not pad.sample()[0]:
        raise RuntimeError("controller not neutral")
    seq = token()
    try:
        key, state, *_ = query(tool, b"LARM", seq, 1)
        if not key or state != 1 or not pad.sample()[0]:
            raise RuntimeError("arm refused")
        start = time.monotonic()
        send(tool, b"LGO!", seq, key)
        event("requested", pattern="pixel 1 RGB, green chase 1..12, black")
        n = 0
        renew = start + 0.025
        while time.monotonic() - start < 5.6:
            tool.guard.check()
            if not pad.sample()[0]:
                raise RuntimeError("non-neutral controller")
            now = time.monotonic()
            if now >= renew:
                if now - renew > 0.07:
                    raise RuntimeError("missed tape keepalive")
                n += 1
                send(tool, b"LKEY", key, n)
                renew = now + 0.04
            time.sleep(0.008)
    finally:
        send(tool, b"LOFF", seq, 0)
    time.sleep(0.05)
    if inspect(tool) != (3, 250, 216, 13, 0):
        raise RuntimeError("incomplete tape readback. Check strip power. No retry.")
    interlocks(tool)
    event("completed", ms=tool.identify(TAG))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("release", type=Path)
    p.add_argument("enrollment", type=Path)
    p.add_argument("--sdk", type=Path, required=True)
    p.add_argument("--motor-power-off", action="store_true")
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--stage-with-strip-off", type=Path)
    mode.add_argument("--show-on-isolated-strip", action="store_true")
    args = p.parse_args()
    if (args.stage_with_strip_off or args.show_on_isolated_strip) and not args.motor_power_off:
        p.error("requires all actuator supplies off")
    loader, _, monitor = load_release(args.release)
    uid = installed_uid(args.enrollment, loader)
    (port,) = Path("/dev/serial/by-id").glob("*Central_V2*")
    with ExitStack() as stack:
        guard = Interlock(
            stack.enter_context(serial.Serial(str(port), 115200, timeout=0.02, exclusive=True))
        )
        tool = Upper(stack.enter_context(Direct(args.sdk)), uid, guard)
        if args.stage_with_strip_off:
            image = args.stage_with_strip_off.read_bytes()
            if hashlib.sha256(image).hexdigest() != SHA256:
                raise ValueError("unexpected tape image")
            tool.identify(monitor)
            first = tool.status()
            time.sleep(0.3)
            if first != tool.status() or first[2] & 7 or first[3]:
                raise RuntimeError("motor traffic or CAN error")
            tool.install(5, uid, image, TAG, event)
        event("identity", tag=f"{TAG:08x}", ms=tool.identify(TAG))
        if args.show_on_isolated_strip:
            pad = Pad()
            stack.callback(pad.close)
            show(tool, pad)
        else:
            inspect(tool)
            interlocks(tool)


if __name__ == "__main__":
    main()
