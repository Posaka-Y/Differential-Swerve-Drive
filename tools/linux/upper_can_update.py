#!/usr/bin/env python3
"""Upper F405 J301. By default query status. Installation requires SWD enrollment and motor power off."""

import argparse
import json
import secrets
import struct
import time
from contextlib import ExitStack
from pathlib import Path

import serial
from drive_can_update import REPLY, REQUEST, STATUS, Maintenance
from odom_can_update import installed_uid, load_classic_release
from upper_dm_bus import Direct


def load_release(folder):
    result = load_classic_release(
        folder,
        "upper-f405rg-r01-sector4",
        "upper",
        "upper_boot_f405.bin",
        "upper_monitor_f405.bin",
        0x08010000,
        16384,
        65536,
        0x20020000,
        b"DSD-F405-UPPR-V1",
    )
    if b"DSD-F405-UPPR-V1" not in result[0] or b"DSDUPR01" not in result[0]:
        raise ValueError("wrong F405 resident loader")
    return result


def token():
    return secrets.randbelow(0xFFFFFFFF) + 1


def event(phase, **fields):
    fields.pop("uid", None)
    print(json.dumps(dict(phase=phase, utc=time.time(), **fields)), flush=True)


class Idle:
    """Read fresh Central status. This transport never sends a central command."""

    def __init__(self, link):
        self.link = link
        self.last = None
        self.buffer = bytearray()
        link.reset_input_buffer()
        until = time.monotonic() + 2
        while self.last is None and time.monotonic() < until:
            self.read()
        self.check()

    def read(self):
        self.buffer.extend(self.link.read(max(1, self.link.in_waiting)))
        while b"\n" in self.buffer:
            line, _, self.buffer = self.buffer.partition(b"\n")
            try:
                state = json.loads(line)
            except ValueError:
                if self.last is not None:
                    raise RuntimeError("unexpected central traffic")
                continue
            if state.get("monitor") == 2:
                if (
                    state.get("port") != "idle"
                    or state.get("motor_en") != 0
                    or state.get("usb_fault_n") != 1
                ):
                    raise RuntimeError("central no longer idle with motor power off")
                self.last_state = state
                self.last = time.monotonic()
        if len(self.buffer) > 4096:
            raise RuntimeError("invalid central stream")

    def check(self):
        if self.link.in_waiting:
            self.read()
        if self.last is None or time.monotonic() - self.last > 1.3:
            raise RuntimeError("no current idle status")


class Upper(Maintenance):
    def __init__(self, bus, uid, guard=None):
        super().__init__(bus)
        self.uid = uid
        self.guard = guard

    def send(self, unit, op, session, arg=0, payload=b""):
        if (
            unit != 5
            or op not in (b"INFO", b"BOOT", b"BEGN", b"DATA", b"DONE", b"RUN!")
            or not self.guard
        ):
            raise ValueError("invalid update mode")
        self.guard.check()
        self.bus.send(REQUEST.pack(op, session, arg, payload, b"UPD1"))

    def receive(self):
        self.guard.check()
        return self.bus.poll()

    def monitor_stats(self):
        return {}

    def exchange(
        self, unit, uid, session, op, arg=0, payload=b"", expected=None, timeout=0.4, retries=3
    ):
        # Direct DM SDK batches callbacks, so do not use drive CAN FD timing.
        for attempt in range(retries):
            if attempt:
                name = op.decode()
                self.retries[name] = self.retries.get(name, 0) + 1
            self.send(unit, op, session, arg, payload)
            until = time.monotonic() + max(0.35, timeout)
            while time.monotonic() < until:
                packet = self.receive()
                if packet is None:
                    continue
                marker, seq, echoed, status, detail, identity = REPLY.unpack(packet)
                if (marker, seq, echoed) != (b"UPA1", session, op):
                    continue
                if identity != uid:
                    raise RuntimeError("upper UID mismatch")
                if status:
                    raise RuntimeError(f"{op!r}: {STATUS.get(status, status)}")
                if expected is None or detail == expected:
                    return detail
                if op != b"DATA" or detail > expected:
                    raise RuntimeError("unexpected loader reply")
        raise TimeoutError(f"{op!r} timeout, arg={arg}")

    def query(self, op, arg=0, timeout=0.5):
        if op not in (b"PING", b"STAT", b"DIAG", b"SLOT", b"LIMT", b"DMRD", b"ZPOS"):
            raise ValueError("unexpected monitor operation")
        seq = token()
        if self.guard:
            self.guard.check()
        self.bus.send(REQUEST.pack(op, seq, arg, self.uid, b"UPD1"))
        until = time.monotonic() + timeout
        while time.monotonic() < until:
            packet = self.bus.poll()
            if packet and packet[:12] == struct.pack("<4sI4s", b"UMN1", seq, op):
                if op == b"PING" and packet[20:] != self.uid:
                    raise RuntimeError("monitor UID mismatch")
                return struct.unpack_from("<5I", packet, 12)
        raise TimeoutError(f"no {op!r} reply from upper monitor")

    def identify(self, tag):
        actual, ms, *_ = self.query(b"PING")
        if tag != actual:
            raise RuntimeError(f"unexpected upper app tag {actual:08x}")
        return ms

    def run_application(self, unit, uid, session, size, tag, old_boot, event):
        self.send(unit, b"RUN!", session, size, uid)
        # A reset leaves this two-node bus without an ACK peer. Do not
        # transmit during the reboot and 1.2 s maintenance window.
        quiet = time.monotonic() + 1.5
        while time.monotonic() < quiet:
            self.receive()
        until = time.monotonic() + 6
        while time.monotonic() < until:
            try:
                first = self.identify(tag)
            except TimeoutError:
                continue
            second = self.identify(tag)
            if second <= first:
                raise RuntimeError("upper uptime not advancing")
            event("application_hello", tag=f"{tag:08x}", ms=second, retries=self.retries)
            return
        raise TimeoutError("no new upper application HELLO")

    def status(self):
        ms, rx, esr, overrun, masks = self.query(b"STAT")
        event(
            "status",
            ms=ms,
            rx=rx,
            esr=hex(esr),
            overrun=overrun,
            raw=(masks >> 8) & 63,
            stable=(masks >> 16) & 63,
            slots=masks & 255,
        )
        if (masks & 255) > 24:
            raise RuntimeError("bad slot count")
        frames = []
        for i in range(masks & 255):
            header, count, last, lo, hi = self.query(b"SLOT", i)
            payload = struct.pack("<II", lo, hi)[: header >> 16]
            frames.append((header & 2047, count, last, payload))
            event(
                "frame",
                id=hex(header & 2047),
                dlc=header >> 16,
                count=count,
                last_ms=last,
                data=payload.hex(),
            )
        motor_esr, motor_lost = esr, overrun
        esr, overrun, failed, ignored, read_failed = self.query(b"DIAG")
        event(
            "diag",
            uplink_esr=hex(esr),
            uplink_overrun=overrun,
            uplink_failed=failed,
            ignored=ignored,
            motor_read_failed=read_failed,
        )
        return frames, read_failed, motor_esr, motor_lost

    def watch(self, seconds, tag):
        """Compare counter and MCU time across snapshots. No J401 data requests."""
        if not 1 <= seconds <= 300:
            raise ValueError("expected a monitoring duration of 1..300 seconds")
        start = previous_ms = self.identify(tag)
        until = time.monotonic() + seconds
        previous = {}
        observed = set()
        while time.monotonic() < until:
            frames, _, esr, overrun = self.status()
            ms = self.identify(tag)
            if ms <= previous_ms or esr & 7 or overrun:
                raise RuntimeError("monitor restart, stale sample or motor CAN error")
            previous_ms = ms
            for ident, count, stamp, data in frames:
                old = previous.get(ident)
                previous[ident] = (count, stamp)
                if not old or count <= old[0] or stamp <= old[1]:
                    continue
                if stamp < start or stamp > ms:
                    raise RuntimeError("unexpected slot timestamp")
                observed.add(ident)
                details = {}
                if 0x201 <= ident <= 0x208 and len(data) == 8:
                    angle, rpm, current = struct.unpack_from(">Hhh", data)
                    if angle < 8192:
                        details.update(
                            c610_candidate=ident - 0x200, angle=angle, rpm=rpm, current_raw=current
                        )
                event(
                    "progress",
                    id=hex(ident),
                    added=count - old[0],
                    last_ms=stamp,
                    mean_hz=round(1000 * (count - old[0]) / (stamp - old[1]), 1)
                    if old[1] >= start
                    else None,
                    **details,
                )
            time.sleep(0.05)
        event("observed", ids=[hex(i) for i in sorted(observed)], elapsed_ms=previous_ms - start)
        return observed

    def read_dm(self, node, reg):
        if node not in range(1, 16) or reg not in (7, 8):
            raise ValueError("expected a single DM node and ID register")
        previous, failures, esr, lost = self.status()
        if esr & 7 or lost:
            raise RuntimeError("motor bus warning or RX overrun")
        counts = {ident: n for ident, n, _, _ in previous}
        arg = node | (reg << 16)
        ok, n, failed, sent, echo = self.query(b"DMRD", arg)
        event("read_request", accepted=ok, count=n, failed=failed, ms=sent, arg=echo)
        if echo != arg or not ok or failed != failures:
            raise RuntimeError("read request refused or error count changed")
        time.sleep(0.28)
        frames, failed, esr, lost = self.status()
        if failed != failures or esr & 7 or lost:
            raise RuntimeError("motor read failed or RX overrun")
        fresh = [
            (ident, int.from_bytes(data[4:], "little"))
            for ident, count, last, data in frames
            if count > counts.get(ident, 0)
            and (last - sent) & 0xFFFFFFFF < 500
            and len(data) == 8
            and data[:4] == bytes((node, 0, 0x33, reg))
        ]
        if len(fresh) != 1:
            raise RuntimeError("missing or ambiguous DM parameter reply")
        ident, value = fresh[0]
        if value != (ident if reg == 7 else node):
            raise RuntimeError("DM reply disagrees with its CAN ID")
        event("dm_reply", node=node, reg=reg, reply_id=ident, value=value)
        return ident, value


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("release", type=Path)
    p.add_argument("enrollment", type=Path)
    p.add_argument("--sdk", type=Path, required=True)
    p.add_argument("--motor-power-off", action="store_true")
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--install", action="store_true")
    mode.add_argument("--dm-read", type=int, choices=range(1, 16))
    mode.add_argument("--limits", action="store_true")
    mode.add_argument(
        "--watch", type=int, metavar="SECONDS", help="observe J401 changes without sending on J401"
    )
    args = p.parse_args()
    if args.install and not args.motor_power_off:
        p.error("confirm 24 V physically disabled before --install")
    loader, app, tag = load_release(args.release)
    uid = installed_uid(args.enrollment, loader)
    with ExitStack() as stack:
        guard = None
        if args.install:
            (port,) = Path("/dev/serial/by-id").glob("*Central_V2*")
            guard = Idle(
                stack.enter_context(serial.Serial(str(port), 115200, timeout=0.02, exclusive=True))
            )
        bus = stack.enter_context(Direct(args.sdk))
        tool = Upper(bus, uid, guard)
        if args.install:
            tool.install(5, uid, app, tag, event)
        event("identity", tag=f"{tag:08x}", ms=tool.identify(tag))
        if args.watch is not None:
            tool.watch(args.watch, tag)
        elif args.dm_read:
            tool.read_dm(args.dm_read, 7)
            tool.read_dm(args.dm_read, 8)
        elif args.limits:
            for i in range(6):
                raw, stable, rise, fall, index = tool.query(b"LIMT", i)
                event(
                    "limit",
                    connector=501 + index,
                    raw=(raw >> i) & 1,
                    stable=(stable >> i) & 1,
                    rise=rise,
                    fall=fall,
                )
        else:
            tool.status()
        if guard:
            guard.check()


if __name__ == "__main__":
    main()
