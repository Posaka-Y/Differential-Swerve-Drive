"""Request/reply client for upper_rzs_drive_f405 6e8ee084 over the J301 maintenance link.

Taken from SysIdClient in the 12/17 runner (tools/linux/upper_rzs_sysid.py, can-maintenance),
limited to what manual operation needs: PING, ZPAR/RPAR/SPAR, ZENA/RENA/SENA, RZS0/RZS1, STOP.
"""

import secrets
import struct
import time
from queue import Empty

from .link import REQUEST

TAG = 0x6E8EE084
IDLE_DEADLINE_S = 0.060
Z_PARAMS = {
    "mode": 0, "max_torque": 1, "max_speed": 2, "max_vel": 3, "ff_up": 4,
    "kp_vel": 5, "ki_vel": 6, "kp_pos": 7, "kd": 8, "min_pos": 9, "max_pos": 10,
    "watchdog": 11, "limit_policy": 12, "slew": 13, "coulomb": 14,
    "accel": 15, "coulomb_band": 16, "ka": 17, "coulomb_min": 18,
    "deadband_mm": 19, "deadband_vel": 20, "deadband_decay": 21,
}
R_PARAMS = {
    "mode": 0, "imax": 1, "max_rpm": 2, "vmax": 3, "ff": 4,
    "kp_vel": 5, "ki_vel": 6, "kp_pos": 7, "min_pos": 8, "max_pos": 9,
    "watchdog": 10, "limit_policy": 11, "slew": 12, "dir_sign": 13, "limit_swap": 14, "coulomb": 15,
    "accel": 16, "coulomb_band": 17, "ka": 18, "coulomb_min": 19,
    "deadband_mm": 20, "deadband_vel": 21, "deadband_decay": 22,
}
S_PARAMS = {"slew": 0, "min_us": 1, "max_us": 2, "watchdog_ms": 3, "open_us": 4, "close_us": 5}
# Axis watchdog: the node refreshes every 20 ms; a lost USB link or a dead node stops Z/R
# within 250 ms instead of the runner's 1.5 s (firmware range 50-2000 ms).
WATCHDOG_MS = 250
# 12/17 session values (runner defaults: Z 2200 torque, R 3000 mA, 350 mm/s caps -> trimmed below).
BASE_Z = {
    "mode": 2, "max_torque": 2200, "max_speed": 28000, "max_vel": 2500, "ff_up": 340,
    "kp_vel": 18, "ki_vel": 60, "kp_pos": 40, "kd": 200, "min_pos": -4000, "max_pos": 4000,
    "watchdog": WATCHDOG_MS, "limit_policy": 1, "slew": 14000, "coulomb": 200,
    "accel": 1400, "coulomb_band": 0, "ka": 0, "coulomb_min": 20,
    "deadband_mm": 25, "deadband_vel": 50, "deadband_decay": 980,
}
BASE_R = {
    "mode": 2, "imax": 3000, "max_rpm": 11000, "vmax": 2500, "ff": 0,
    "kp_vel": 100, "ki_vel": 25, "kp_pos": 50, "min_pos": -4000, "max_pos": 4000,
    "watchdog": WATCHDOG_MS, "limit_policy": 1, "slew": 22000, "dir_sign": -1, "limit_swap": 0, "coulomb": 380,
    "accel": 1500, "coulomb_band": 0, "ka": 0, "coulomb_min": 20,
    "deadband_mm": 25, "deadband_vel": 60, "deadband_decay": 950,
}
# J601 measured 12/17: 500 us closed, 1600 us open. RZS1 = servo "close" command slot.
SERVO = {"min_us": 500, "max_us": 1600, "open_us": 1600, "close_us": 500, "slew": 25, "watchdog_ms": 500}
ACTIVE, DONE, STOP_UNKNOWN = 2, 3, 5  # axis states


def limit_flags(z, r):
    """PC2/3, PC4/5 (min, max) to the V3 Zmax/Rmin/Zmin/Rmax wire order."""
    if not (0 <= z <= 3 and 0 <= r <= 3):
        raise ValueError("invalid limit bits")
    return ((z & 2) >> 1) | ((r & 1) << 1) | ((z & 1) << 2) | ((r & 2) << 2)


def s16(u):
    return u - 0x10000 if u & 0x8000 else u


def s32(u):
    return u - 0x100000000 if u & 0x80000000 else u


class UpperClient:
    def __init__(self, bus, uid, clock=time.monotonic, sleep=time.sleep):
        if len(uid) != 12:
            raise ValueError("12-byte UID required")
        self.bus, self.uid, self.clock, self.sleep = bus, uid, clock, sleep
        self.cache = {"z": {}, "r": {}}
        self.idle_polls = 0
        self.idle_worst_ms = 0.0

    def _recv(self, deadline):
        while self.clock() < deadline:
            try:
                data = self.bus.frames.get_nowait()
            except Empty:
                return None
            if data is None:
                raise RuntimeError("J301 adapter error")
            msg = self.bus.fragments.feed(data, self.clock())
            if msg is not None:
                return msg
        return None

    def ask(self, op, arg=0, timeout=0.25, retries=2, *, deadline=None):
        for _ in range(retries):
            nonce = secrets.randbelow(0xFFFFFFFF) + 1
            if deadline is not None and self.clock() >= deadline:
                break
            # Never complete a partially received reply with a later request.
            self.bus.fragments.reset()
            self.bus.send(REQUEST.pack(op, nonce, arg & 0xFFFFFFFF, self.uid + b"RZ01", b"UPD1"))
            header = struct.pack("<4sI4s", b"UMN1", nonce, op)
            end = self.clock() + timeout if deadline is None else deadline
            while self.clock() < end:
                msg = self._recv(end)
                remaining = end - self.clock()
                if remaining <= 0:
                    break
                if msg is not None and len(msg) >= 32 and msg[:12] == header:
                    return struct.unpack_from("<5I", msg, 12)
                if msg is None:
                    self.sleep(min(remaining, 0.0005))
                else:
                    self.bus.fragments.reject = "wrong request"
        rx = self.bus.fragments
        detail = rx.reject or f"parts={list(rx.parts)}"
        raise TimeoutError(f"timeout waiting for {op.decode()} ({detail})")

    def set_param(self, op, table, name, value):
        w = self.ask(op, ((table[name] & 0xFFFF) << 16) | (int(value) & 0xFFFF), timeout=0.3)
        if w[0] != 1:
            raise RuntimeError(f"{op.decode()} {name}={value} rejected")

    def apply(self, axis, values):
        """Delta-only parameter writes; mode last, after limits and gains."""
        op, table = (b"ZPAR", Z_PARAMS) if axis == "z" else (b"RPAR", R_PARAMS)
        cache = self.cache[axis]
        for name, value in sorted(values.items(), key=lambda kv: kv[0] == "mode"):
            if cache.get(name) != int(value):
                self.set_param(op, table, name, int(value))
                cache[name] = int(value)

    def _ping_tag(self, reply):
        tag, _, *words = reply
        if struct.pack("<3I", *words) != self.uid:
            raise RuntimeError("upper UID mismatch")
        return tag

    def ping(self):
        return self._ping_tag(self.ask(b"PING", timeout=0.4))

    def inspect_idle(self):
        """No parameter changes, enable, servo, motion, or STOP commands."""
        start = self.clock()

        # One budget for all four reads. A missing PING must not block the ROS
        # executor for the separate setup handshake's two 400 ms attempts.
        def read(op):
            return self.ask(op, retries=1, deadline=start + IDLE_DEADLINE_S)

        if self._ping_tag(read(b"PING")) != TAG:
            raise RuntimeError("upper firmware mismatch")
        ms, motor_rx, esr, overrun, switches = read(b"STAT")
        z = read(b"ZSTA")[0]
        r = read(b"RSTA")[0]
        elapsed = self.clock() - start
        if elapsed >= IDLE_DEADLINE_S:
            raise RuntimeError("upper status deadline exceeded")
        if (z & 255) not in (0, DONE) or (r & 255) not in (0, DONE):
            raise RuntimeError("upper axes not idle")
        if overrun or esr & 7:
            raise RuntimeError("upper motor CAN error")
        z_lim, r_lim = (z >> 16) & 3, (r >> 16) & 3
        contacts = ((switches >> 8) | (switches >> 16)) >> 2
        if z_lim == 3 or r_lim == 3 or (contacts & 15) != (z_lim | (r_lim << 2)):
            raise RuntimeError("conflicting or changing Z/R contacts")
        self.idle_polls += 1
        self.idle_worst_ms = max(self.idle_worst_ms, elapsed * 1000)
        return dict(tag=f"{TAG:08x}", uid_ok=True, ms=ms, motor_rx=motor_rx,
                    limits=limit_flags(z_lim,r_lim), latency_ms=round(elapsed * 1000, 3),
                    idle_polls=self.idle_polls, idle_worst_ms=round(self.idle_worst_ms, 3),
                    reordered=self.bus.fragments.reordered)

    def setup_steps(self):
        """Yield after each parameter reply so the bridge can handle STOP during setup."""
        self.cache = {"z": {}, "r": {}}
        for axis, values in (("z", BASE_Z), ("r", BASE_R)):
            for name, value in sorted(values.items(),key=lambda item:item[0]=="mode"):
                self.apply(axis,{name:value})
                yield
        for name, value in SERVO.items():
            self.set_param(b"SPAR", S_PARAMS, name, value)
            yield

    def enable(self):
        """Enable Z/R/servo only after setup and another fresh Ready/standstill check."""
        for op in (b"ZENA", b"RENA"):
            w = self.ask(op, 0, timeout=0.6, retries=1)
            if w[0] != ACTIVE:
                raise RuntimeError(f"{op.decode()} failed: state {w[0]} reason {w[1]}")
        if self.ask(b"SENA", 1, timeout=0.4, retries=1)[0] != ACTIVE:
            raise RuntimeError("SENA failed")

    def rzs(self, z, r, close):
        """One RZS step. z/r in the active mode's units (vel: 0.1 mm/s, pos: 0.1 mm absolute)."""
        z16 = max(-32767, min(32767, round(z))) & 0xFFFF
        r16 = max(-32767, min(32767, round(r))) & 0xFFFF
        # No resend: a late retry would refresh the watchdog with a stale motion command.
        w = self.ask(b"RZS1" if close else b"RZS0", z16 | (r16 << 16), timeout=0.018, retries=1)
        w0 = w[0]
        return {
            "z_state": w0 & 0xF, "r_state": (w0 >> 4) & 0xF, "s_state": (w0 >> 8) & 0xF,
            "z_lim": (w0 >> 12) & 3, "r_lim": (w0 >> 14) & 3, "s_us": (w0 >> 16) & 0xFFFF,
            "z_pos": s32(w[1]) * 0.01, "r_pos": s32(w[2]) * 0.01,
            "z_vel": s16(w[3] & 0xFFFF) * 0.1, "r_vel": s16((w[3] >> 16) & 0xFFFF) * 0.1,
        }

    def stop(self):
        """STOP disables Z, zeroes R current and releases the servo PWM (no holding torque)."""
        w = self.ask(b"STOP", 0, timeout=0.5, retries=3)
        if STOP_UNKNOWN in w[:3]:
            raise RuntimeError(f"STOP not confirmed: z{w[0]} r{w[1]} s{w[2]}")
        return w
