#!/usr/bin/env python3
"""J601 free-horn check. Default status only. No contactor, motor data or auto-run."""

import argparse
import hashlib
import select
import struct
import time
from contextlib import ExitStack
from pathlib import Path

import serial
from drive_can_update import REQUEST
from upper_can_update import (
    Direct,
    Idle,
    Upper,
    event,
    installed_uid,
    load_release,
    token,
)

TAG = 0x70695BEA
SHA256 = "43568776c1df5434fac5d8cef0fee79f6721017c2e2e1a052fc716284ef8a123"
MODES = {"center": (1, 45), "sweep": (2, 240)}
STATES = ("idle", "armed", "running", "done", "stopped", "expired", "fault")


class Interlock(Idle):
    def check(self):
        super().check()
        if self.last_state.get("estop_n") != 0 or time.monotonic() - self.last > 0.75:
            raise RuntimeError("central stop or stale input")


def send(tool, op, seq, arg):
    if op not in (b"SARM", b"SGO!", b"SKEY", b"SOBS", b"SOFF"):
        raise ValueError("unknown servo request")
    if op != b"SOFF":
        tool.guard.check()
    tool.bus.send(REQUEST.pack(op, seq, arg, tool.uid + b"SV01", b"UPD1"))


def query(tool, op, seq, arg):
    if op not in (b"SARM", b"SOBS"):
        raise ValueError("not a query")
    send(tool, op, seq, arg)
    until = time.monotonic() + 0.45
    while time.monotonic() < until:
        p = tool.receive()
        if p and p[:12] == struct.pack("<4sI4s", b"UMN1", seq, op):
            return struct.unpack_from("<5I", p, 12)
    raise TimeoutError(f"no {op!r} reply")


def observe(tool):
    state, count, pins, gap, flags = query(tool, b"SOBS", token(), 0)
    result = {
        "state": STATES[state],
        "count": count,
        "high": pins & 65535,
        "low": pins >> 16,
        "max_interval_us": gap,
        "keepalives": flags & 65535,
        "profile": (flags >> 16) & 255,
        "pin": flags >> 24,
    }
    event("servo", **result)
    return result


def interlocks(tool):
    ms, rx, esr, lost, masks = tool.query(b"STAT")
    esr1, lost1, failed1, ignored, read_failed = tool.query(b"DIAG")
    if rx or esr or lost or esr1 or lost1 or failed1 or ignored or read_failed:
        raise RuntimeError("motor traffic or CAN issue on bench")
    # Physical inputs, with the two R ends as found on the vehicle.
    levels = {
        name: bool(masks & (1 << (16 + pin)))
        for pin, name in [(2, "z_lower"), (3, "z_upper"), (5, "r_retract"), (4, "r_extend")]
    }
    event("inputs", ms=ms, motor_frames=rx, **levels)


class Pad:
    def __init__(self):
        from dualsense_control import find_dualsense
        from evdev import ecodes

        self.device = find_dualsense()
        self.codes = ecodes
        self.previous = time.monotonic()
        if self.device is None:
            raise RuntimeError("no DualSense")

    def sample(self):
        dev, c = self.device, self.codes
        cancel = False
        if select.select([dev.fd], [], [], 0)[0]:
            for e in dev.read():
                if e.type == c.EV_KEY and e.code == c.BTN_EAST and e.value:
                    cancel = True
                if e.type == c.EV_SYN and e.code == c.SYN_DROPPED:
                    raise RuntimeError("input overflow")
        keys = set(dev.active_keys())
        neutral = c.BTN_TR not in keys
        for code in (c.ABS_X, c.ABS_Y, c.ABS_RX, c.ABS_RY):
            info = dev.absinfo(code)
            if info is None or info.max <= info.min:
                raise RuntimeError("missing input axis")
            neutral &= abs(2 * info.value - info.max - info.min) <= 0.10 * (info.max - info.min)
        now = time.monotonic()
        if cancel or c.BTN_EAST in keys or now - self.previous >= 0.15:
            raise RuntimeError("stop input or controller sample age")
        self.previous = now
        return neutral, c.BTN_START in keys

    def close(self):
        self.device.close()


def wait_press(guard, pad):
    released = False
    deadline = time.monotonic() + 180
    while time.monotonic() < deadline:
        guard.check()
        neutral, pressed = pad.sample()
        if pressed and released and neutral:
            return
        released = neutral and not pressed
        time.sleep(0.01)
    raise TimeoutError("no fresh neutral Options")


def run(tool, pad, mode):
    profile, frames = MODES[mode]
    interlocks(tool)
    if observe(tool)["state"] != "idle":
        raise RuntimeError("bench requires an unused boot")
    # Keep the initial Options gate local. No servo arming packet while waiting.
    pad.previous = time.monotonic()
    event("waiting_for_options", mode=mode)
    wait_press(tool.guard, pad)
    session = token()
    try:
        key, state, actual, _, _ = query(tool, b"SARM", session, profile)
        if not key or (state, actual) != (1, profile):
            raise RuntimeError("arm rejected")
        if not pad.sample()[0]:
            raise RuntimeError("not neutral at start")
        start = time.monotonic()
        send(tool, b"SGO!", session, key)
        event("requested", mode=mode)
        renew = start + 0.03
        seq = 0
        while time.monotonic() - start < frames * 0.010 + 0.16:
            tool.guard.check()
            if not pad.sample()[0]:
                raise RuntimeError("non-neutral or R1")
            now = time.monotonic()
            if now >= renew:
                if now - renew > 0.065:
                    raise RuntimeError("missed keepalive deadline")
                seq += 1
                send(tool, b"SKEY", key, seq)
                renew = now + 0.035
            time.sleep(0.006)
    finally:
        send(tool, b"SOFF", session, 0)
    result = observe(tool)
    if (
        result["state"] != "done"
        or result["pin"] != 0
        or result["profile"] != profile
        or not all(result[n] == frames for n in ("count", "high", "low"))
        or not 9900 <= result["max_interval_us"] <= 11000
    ):
        raise RuntimeError("waveform incomplete; no automatic restart")
    interlocks(tool)
    event("completed", mode=mode, ms=tool.identify(TAG))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("release", type=Path)
    p.add_argument("enrollment", type=Path)
    p.add_argument("--sdk", type=Path, required=True)
    p.add_argument("--motor-power-off", action="store_true")
    p.add_argument("--free-horn", action="store_true")
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--stage", type=Path)
    mode.add_argument("--run", choices=MODES)
    mode.add_argument("--check-pad", action="store_true")
    args = p.parse_args()
    if (args.stage or args.run) and not args.motor_power_off:
        p.error("isolate motor and fan supplies first")
    if args.run and not args.free_horn:
        p.error("free the horn and remove the load first")
    loader, _, monitor = load_release(args.release)
    uid = installed_uid(args.enrollment, loader)
    (port,) = Path("/dev/serial/by-id").glob("*Central_V2*")
    with ExitStack() as stack:
        guard = Interlock(
            stack.enter_context(serial.Serial(str(port), 115200, timeout=0.02, exclusive=True))
        )
        tool = Upper(stack.enter_context(Direct(args.sdk)), uid, guard)
        if args.stage:
            image = args.stage.read_bytes()
            if hashlib.sha256(image).hexdigest() != SHA256:
                raise ValueError("unverified servo image")
            tool.identify(monitor)
            first = tool.status()
            time.sleep(0.3)
            if first != tool.status() or first[2] & 7 or first[3]:
                raise RuntimeError("motor side active or faulted")
            tool.install(5, uid, image, TAG, event)
        event("identity", tag=f"{TAG:08x}", ms=tool.identify(TAG))
        if args.run or args.check_pad:
            pad = Pad()
            stack.callback(pad.close)
            if args.run:
                run(tool, pad, args.run)
                return
            neutral, pressed = pad.sample()
            event("input", neutral=neutral, options=pressed)
        observe(tool)
        interlocks(tool)


if __name__ == "__main__":
    main()
