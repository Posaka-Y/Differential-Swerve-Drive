"""Passive CAN3 FD trace for r10. USB DRIVE_STATE only reports feedback at 50 Hz."""

import json
import math
import socket
import struct
import subprocess
import time

from tools.constants.robot_constants import DRIVE

STATE = struct.Struct("<3Q3I5i2HI")
TARGET = struct.Struct("<2Q2I5iI")
COMMIT = struct.Struct("<2Q2I")
IDS = (0x21, 0x231, 0x232, 0x233, 0x2B1, 0x2B2, 0x2B3)


def listen(stack, interface):
    # Never configure a bus or send even an ACK from this tool.
    result = subprocess.run(
        ["ip", "-details", "link", "show", "dev", interface],
        capture_output=True,
        text=True,
        timeout=2,
        check=False,
    )
    if result.returncode or "LISTEN-ONLY" not in result.stdout or "FD" not in result.stdout:
        raise RuntimeError("CAN3 FDの受信専用設定が未確認")
    bus = stack.enter_context(socket.socket(socket.AF_CAN, socket.SOCK_RAW, socket.CAN_RAW))
    bus.setsockopt(socket.SOL_CAN_RAW, socket.CAN_RAW_FD_FRAMES, 1)
    bus.setsockopt(
        socket.SOL_CAN_RAW,
        socket.CAN_RAW_FILTER,
        b"".join(struct.pack("=II", i, 0xE00007FF) for i in IDS),
    )
    bus.bind((interface,))
    bus.setblocking(False)
    return bus


class Reversal:
    """Join a complete set of targets and the latest preceding feedback at each COMMIT.

    For a straight reversal the signed RPM encodes the chosen branch. Internal
    ramp flags aren't on CAN. Require a sustained zero target with blocked flip,
    then check the whole re-entry until the requested direction is established.
    """

    def __init__(self, bus, log):
        self.bus, self.log = bus, log
        self.states = {}
        self.pending = {}
        self.at = {}
        self.sequence = 0
        self.last = None
        self.forward = set()
        self.reverse = set()
        self.flips = set()
        self.forward_sign = {}
        self.waited = set()
        self.rejoined = set()
        self.zero = [0] * 3
        self.sign = [0] * 3
        self.peak = {"steer_mdeg": 0, "flip_millirpm": 0, "rejoin_millirpm": 0}
        self.vx = 0.0
        self.yaw_used = False

    def drain(self):
        for _ in range(512):
            try:
                packet = self.bus.recv(72)
            except BlockingIOError:
                return
            ident, size, flags = struct.unpack_from("=IBB", packet)
            if len(packet) != 72 or not flags & 1:
                raise RuntimeError("CAN3 FD/BRS形式不一致")
            self.feed(ident, packet[8 : 8 + size])
        raise RuntimeError("CAN3受信滞留")

    def feed(self, ident, payload):
        now = time.monotonic()
        if 0x2B1 <= ident <= 0x2B3:
            i = ident - 0x2B1
            s = STATE.unpack(payload)
            old = self.states.get(i)
            if (
                s[2] != self.peers[i]
                or s[-1]
                or s[-3] & 0xC0
                or not s[-2] & 1
                or s[6] == -(2**31)
                or old
                and (s[3] - old[3]) % 2**32 != 1
            ):
                raise RuntimeError("CAN3駆動状態の異常・欠落")
            print(json.dumps({"unit": i + 1, "feedback": s, "monotonic": now}), file=self.log)
            self.states[i], self.at[i] = s, now
            return
        if ident == 0x21:
            boot, epoch, seq, us = COMMIT.unpack(payload)
            if (
                (boot, epoch) != self.session
                or seq != self.sequence + 1
                or len(self.pending) != 3
                or self.last
                and not 0 < (us - self.us) % 2**32 <= 10000
            ):
                raise RuntimeError("CAN3 COMMITの不一致・欠落")
            targets, states = zip(*(self.pending[i] for i in range(3)))
            print(
                json.dumps(
                    {
                        "central_us32": us,
                        "sequence": seq,
                        "target": targets,
                        "feedback": states,
                        "host_vx": self.vx,
                    }
                ),
                file=self.log,
            )
            for i, (t, s) in enumerate(zip(targets, states)):
                self.evaluate(i, t, s)
            self.sequence, self.last, self.us = seq, targets, us
            self.pending.clear()
            self.commit_at = now
            return
        i = ident - 0x231
        t = TARGET.unpack(payload)
        s = self.states.get(i)
        if (
            t[:2] != self.session
            or t[2:4] != (self.sequence + 1, 5000)
            or t[-1]
            or i in self.pending
            or not s
            or s[:2] != self.session
            or s[-2] & 31 != 31
            or s[8] == -(2**31)
            or now - self.at[i] >= 0.030
        ):
            raise RuntimeError("CAN3指令または対応する実測が不正")
        self.pending[i] = t, s

    def evaluate(self, i, t, s):
        angle, rpm, actual = t[4], t[7], s[8]
        if self.last:
            prev = self.last[i]
            self.peak["steer_mdeg"] = max(self.peak["steer_mdeg"], abs(angle - prev[4]))
            if self.peak["steer_mdeg"] > 2700:
                raise RuntimeError("舵指令差が2.7°を超過")
            if i in self.waited and i not in self.rejoined:
                self.peak["rejoin_millirpm"] = max(self.peak["rejoin_millirpm"], abs(rpm - prev[7]))
                if self.peak["rejoin_millirpm"] > 10000:
                    raise RuntimeError("待機後の輪速指令差が10 rpmを超過")
                if rpm and abs(t[8]) < 2000000:
                    self.rejoined.add(i)
        # At zero crossing a single zero tick can occur even without an interlock.
        blocked = (
            i in self.forward
            and self.vx < 0
            and not rpm
            and not t[8]
            and abs(actual) > 1000 * DRIVE["flip_max_wheel_rpm"]
        )
        self.zero[i] = self.zero[i] + 1 if blocked else 0
        if self.zero[i] >= 2:
            self.waited.add(i)
        if rpm:
            sign = 1 if rpm > 0 else -1
            if self.sign[i] and sign != self.sign[i]:
                if i in self.flips and not self.yaw_used:
                    raise RuntimeError("複数回の分岐反転")
                self.flips.add(i)
                self.peak["flip_millirpm"] = max(self.peak["flip_millirpm"], abs(actual))
                if self.peak["flip_millirpm"] > 1000 * DRIVE["flip_max_wheel_rpm"]:
                    raise RuntimeError("実輪速30 rpm超で反転")
            self.sign[i] = sign
        along = actual * math.cos(math.radians(s[6] * 0.001))
        if rpm * actual > 0 and self.vx > 0 and along > 3000:
            self.forward.add(i)
            self.forward_sign[i] = self.sign[i]
        if (
            rpm * actual > 0
            and self.vx < 0
            and along < -3000
            and i in self.flips
            and self.forward_sign.get(i) == -self.sign[i]
        ):
            self.reverse.add(i)

    def check(self, now, enabled):
        self.drain()
        if len(self.at) != 3 or any(now - t >= 0.030 for t in self.at.values()):
            raise RuntimeError("CAN3の3輪実測が未確認")
        if enabled and (not self.sequence or now - self.commit_at >= 0.030):
            raise RuntimeError("CAN3の指令が未確認")

    def report(self):
        verdict, reason = "PASS", "3輪反転と待機後の復帰を確認"
        if self.pending:
            verdict, reason = "FAIL", "未確定の指令あり"
        elif self.yaw_used:
            verdict, reason = "HOLD", "旋回入力あり。直進反転の評価対象外"
        elif len(self.reverse) != 3:
            verdict, reason = "FAIL", "3輪の正逆方向を確認できず"
        elif not self.waited:
            verdict, reason = "HOLD", "待機を確認できず復帰は未評価"
        elif self.waited != self.rejoined:
            verdict, reason = "HOLD", "待機後の復帰を確認できず"
        return {
            "cycles": self.sequence,
            "peak": self.peak,
            "reversed_units": sorted(i + 1 for i in self.reverse),
            "waited_units": sorted(i + 1 for i in self.waited),
            "rejoined_units": sorted(i + 1 for i in self.rejoined),
            "verdict": verdict,
            "reason": reason,
        }
