"""One USB connection for Central V2 drive CAN and ODOM telemetry."""

from collections import deque
from pathlib import Path
import json
import struct
import time

import can
import serial

from odom_feedback import central_records, Decoder, pose_from_record, STALE_S

DRIVE_HEADER = struct.Struct("<BIHB")


def reserve_subscription_counter(root=None):
    import fcntl, os
    root = Path(__file__).resolve().parents[2] if root is None else Path(root)
    path=root/'.local/firmware/config/canable-rc-subscription-counter';path.parent.mkdir(parents=True,exist_ok=True)
    with path.open('a+') as f:
        fcntl.flock(f,fcntl.LOCK_EX);f.seek(0);old=int(f.read() or 0)
        start=max(old+1,int(time.time())+100000);limit=start+100000
        if limit>=0xffffffff:raise RuntimeError('Diagnostic counter exhausted; explicit node reset required')
        f.seek(0);f.truncate();f.write(str(limit));f.flush();os.fsync(f.fileno())
    return start,limit

def records(buffer):
    while buffer:
        if buffer[0] == 1:
            if len(buffer) < DRIVE_HEADER.size:
                return
            _, _, flags_id, length = DRIVE_HEADER.unpack_from(buffer)
            if length > 64 or flags_id & 0x7800:
                raise ValueError("Invalid Central V2 FD record")
            end = DRIVE_HEADER.size + length
            if len(buffer) < end:
                return
            yield can.Message(arbitration_id=flags_id & 0x7FF, is_extended_id=False,
                              is_fd=True, bitrate_switch=bool(flags_id & 0x8000),
                              data=bytes(buffer[DRIVE_HEADER.size:end]), check=True)
            del buffer[:end]
        else:
            # Pull one record at a time so the ODOM decoder does not see an FD marker.
            if buffer[0] == 0:
                end = 16
                if len(buffer) < end:
                    return
            else:
                newline = buffer.find(b"\n")
                if newline < 0:
                    if len(buffer) > 4096:
                        raise ValueError("Invalid Central V2 record")
                    return
                end = newline + 1
            record = bytearray(buffer[:end])
            del buffer[:end]
            yield from central_records(record)


def wait_for_idle(link):
    """After stop, discard any partial binary tail until a complete idle line."""
    deadline = time.monotonic() + 1.2
    pending = bytearray()
    while time.monotonic() < deadline:
        pending.extend(link.read(max(1, min(link.in_waiting, 4096))))
        while b"\n" in pending:
            line, _, pending = pending.partition(b"\n")
            if not line.startswith(b"{"):
                continue
            try:
                status = json.loads(line)
            except ValueError:
                continue
            if (isinstance(status, dict) and status.get("monitor") == 2
                    and status.get("port") == "idle" and status.get("motor_en") == 0):
                return
        if len(pending) > 4096:
            raise ValueError("Invalid Central V2 startup record")
    raise RuntimeError("Central V2 idle state not confirmed")


class CentralV2Bus:
    def __init__(self, port, sequence, *, odom_counts=False):
        self.link = serial.Serial(port, 115200, timeout=0.001, write_timeout=0.02, exclusive=True)
        self.rx = bytearray()
        self.frames = deque()
        self.decoder = Decoder()
        self.pose = None
        self.status = None
        self.status_at = 0.0
        self.on_record = None
        self.link.reset_input_buffer()
        try:
            self.command("stop")
            wait_for_idle(self.link)
            mode = "both-raw" if odom_counts else "both"
            self.command(f"{mode} {sequence}")
        except BaseException:
            self.link.close()
            raise
        self.keep_at = time.monotonic() + 0.25

    def command(self, command):
        packet = (command + "\n").encode("ascii")
        if self.link.write(packet) != len(packet):
            raise RuntimeError("Central V2 USB short write")

    def send(self, message, timeout=None):
        self.command(f"tx {message.arbitration_id:03x} {bytes(message.data).hex()}")

    def cycle(self, packets):
        if [ident for ident, _ in packets] != [0x231, 0x232, 0x233, 0x021]:
            raise ValueError("Central V2 cycle requires the three staged units and COMMIT")
        data = b"\x01" + b"".join(payload for _, payload in packets)
        if len(data) != 169 or self.link.write(data) != len(data):
            raise RuntimeError("Central V2 USB cycle write failed")

    def recv(self, timeout):
        deadline = time.monotonic() + timeout
        # Service USB even when CAN frames are already queued.
        while True:
            now = time.monotonic()
            if now >= self.keep_at:
                self.command("keep")
                self.keep_at = now + 0.25
            available = self.link.in_waiting
            if available or not self.frames:
                self.rx.extend(self.link.read(max(1, min(available, 4096))))
                for record in records(self.rx):
                    if isinstance(record, can.Message):
                        self.frames.append(record)
                    elif isinstance(record, dict):
                        if "error" in record:
                            raise RuntimeError(f"Central V2 rejected command: {record['error']}")
                        if "monitor" in record:
                            self.status, self.status_at = record, now
                    else:
                        tick, ident, payload = record
                        decoded = self.decoder.feed(ident, payload, tick / 1000)
                        if decoded and self.on_record is not None:
                            self.on_record(dict(decoded, received_monotonic_s=now))
                        sample = pose_from_record(decoded, now)
                        if sample is not None:
                            self.pose = sample
            if self.frames:
                return self.frames.popleft()
            if time.monotonic() >= deadline:
                return None

    def latest(self, now):
        return self.pose if self.pose and 0 <= now - self.pose.received_s <= STALE_S else None

    def safe(self, now):
        return bool(self.status and now - self.status_at < 0.8 and
                    self.status["port"] == "both" and self.status["can_ready"] and
                    self.status["estop_n"] == 0 and self.status["usb_fault_n"] == 1)

    def shutdown(self):
        try:
            self.command("stop")
            self.link.flush()
        finally:
            self.link.close()
