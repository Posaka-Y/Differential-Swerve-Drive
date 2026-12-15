#!/usr/bin/env python3
"""Commission one isolated Z driver. Central motor relay stays open throughout."""

import argparse
import hashlib
import struct
import time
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

TAG = 0xE8991D1A
HASH = "5dade38b7fa1de95783e44752a879d8501cfdbfab7c93fd3f7d107ca46717791"


def instruction(tool, op, arg):
    seq = token()
    tool.guard.check()
    tool.bus.send(REQUEST.pack(op, seq, arg, tool.uid + b"Z012", b"UPD1"))
    until = time.monotonic() + 1.2
    while time.monotonic() < until:
        p = tool.receive()
        if p and p[:12] == struct.pack("<4sI4s", b"UMN1", seq, op):
            answer, step, tx, flags, esr = struct.unpack_from("<5I", p, 12)
            event(op.decode(), accepted=bool(answer), stage=step, tx=tx, flags=flags, esr=hex(esr))
            return answer, step, tx, flags, esr
    raise TimeoutError("no setup reply; inspect ZREP without resending the request")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("release", type=Path)
    parser.add_argument("enrollment", type=Path)
    parser.add_argument("--sdk", type=Path, required=True)
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--stage", type=Path)
    action.add_argument("--isolated-disabled-z-1-to-2-reply-18", dest="set_id", action="store_true")
    parser.add_argument("--motor-power-off", action="store_true")
    args = parser.parse_args()
    if args.stage and not args.motor_power_off:
        parser.error("stage only with motor power physically off")
    if args.set_id and args.motor_power_off:
        parser.error("the isolated drive must be on its separate supply")
    loader, _, monitor = load_release(args.release)
    uid = installed_uid(args.enrollment, loader)
    (port,) = Path("/dev/serial/by-id").glob("*Central_V2*")
    with serial.Serial(str(port), 115200, timeout=0.02, exclusive=True) as link:
        guard = Idle(link)
        with Direct(args.sdk) as bus:
            tool = Upper(bus, uid, guard)
            if args.stage:
                data = args.stage.read_bytes()
                if hashlib.sha256(data).hexdigest() != HASH:
                    raise ValueError("unexpected setup image")
                tool.identify(monitor)
                tool.install(5, uid, data, TAG, event)
            event("identity", ms=tool.identify(TAG), tag=f"{TAG:08x}")
            tool.status()
            if args.set_id:
                challenge, stage, tx, flags, esr = instruction(tool, b"ZCHK", 0x120002)
                if not challenge or (stage, tx, flags) != (3, 3, 0) or esr & 7:
                    raise RuntimeError("wrong original addresses or bus not isolated")
                result = instruction(tool, b"ZSET", challenge)
                if result[:3] != (1, 12, 14) or not result[3] & 4 or result[4] & 7:
                    raise RuntimeError("incomplete setup; do not retry automatically")
            report = instruction(tool, b"ZREP", 0)
            if args.set_id and report != result:
                raise RuntimeError("setup confirmation mismatch")
            guard.check()
            tool.status()


if __name__ == "__main__":
    main()
