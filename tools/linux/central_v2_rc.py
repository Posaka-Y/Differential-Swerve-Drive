"""One USB connection for Central V2 drive CAN and ODOM telemetry."""

from collections import deque
import struct
import time

import can
import serial

from odom_feedback import central_records, Decoder, POSE_ID, pose_from_record, STALE_S

DRIVE_HEADER = struct.Struct("<BIHB")
STATUS_TIMEOUT_S = 0.8


class CentralV2Error(RuntimeError):
    """Central V2 transport, command, or monitor verification failure."""


def monitor_status(record):
    if not isinstance(record, dict) or 'monitor' not in record:
        return False
    if (type(record['monitor']) is not int or record['monitor'] != 2 or
            record.get('port') not in ('idle', 'both', 'J301', 'J401') or
            any(type(record.get(key)) is not int or record[key] not in (0, 1)
                for key in ('motor_en', 'can_ready', 'estop_n', 'usb_fault_n'))):
        raise CentralV2Error('Invalid Central V2 monitor status')
    return True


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
            data = bytes(buffer[DRIVE_HEADER.size:end])
            del buffer[:end]
            yield can.Message(arbitration_id=flags_id & 0x7FF, is_extended_id=False,
                              is_fd=True, bitrate_switch=bool(flags_id & 0x8000),
                              data=data, check=True)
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


class CentralV2Bus:
    def __init__(self, port, sequence, *, odom_counts=False):
        self.link = serial.Serial(port, 115200, timeout=0.001, write_timeout=0.02, exclusive=True)
        self.rx = bytearray()
        self.frames = deque()
        self.decoder = Decoder()
        self.pose = None
        self.status = None
        self.status_at = 0.0
        self.last_rx_at = None
        self.frame_at = None
        self.on_record = None
        self.on_status = None
        try:
            self.link.reset_input_buffer()
            self.stop_and_wait_idle()
            mode = "both-raw" if odom_counts else "both"
            self.command(f"{mode} {sequence}")
        except BaseException:
            self.link.close()
            raise
        self.keep_at = time.monotonic() + 0.25

    def command(self, command):
        packet = (command + "\n").encode("ascii")
        if self.link.write(packet) != len(packet):
            raise CentralV2Error("Central V2 USB short write")

    def pending_bytes(self):
        try:
            return self.link.in_waiting
        except OSError as error:
            raise CentralV2Error(f'Central V2 USB receive unavailable: {error}') from error

    def read_records(self, available):
        data = self.link.read(max(1, min(available, 4096)))
        if data:
            self.last_rx_at = time.monotonic()
            self.rx.extend(data)
        return self.parse_records()

    def parse_records(self):
        try:
            yield from records(self.rx)
        except ValueError as error:
            raise CentralV2Error(f'Invalid Central V2 USB data: {error}') from error

    def stop_and_wait_idle(self):
        self.command('stop')
        deadline = time.monotonic() + 1.2
        # The monitor publishes periodically without a STOP acknowledgement.
        # Consume bytes already pending just after STOP, even if that discards
        # one early response. Keep any incomplete record for framing only.
        pending = self.pending_bytes()
        for _ in self.parse_records():
            pass
        while pending and time.monotonic() < deadline:
            data = self.link.read(min(pending, 4096))
            pending -= len(data)
            self.rx.extend(data)
            for _ in self.parse_records():
                pass
        skip_partial = bool(self.rx)
        while time.monotonic() < deadline:
            status = None
            for record in self.read_records(self.pending_bytes()):
                if skip_partial:
                    skip_partial = False
                    continue
                if monitor_status(record):
                    status = record
            if status and status['port'] == 'idle' and status['motor_en'] == 0:
                return status
        raise CentralV2Error("Central V2 idle and motor_en=0 not confirmed")

    def send(self, message, timeout=None):
        self.command(f"tx {message.arbitration_id:03x} {bytes(message.data).hex()}")

    def cycle(self, packets):
        if [ident for ident, _ in packets] != [0x231, 0x232, 0x233, 0x021]:
            raise ValueError("Central V2 cycle requires the three staged units and COMMIT")
        data = b"\x01" + b"".join(payload for _, payload in packets)
        if len(data) != 169 or self.link.write(data) != len(data):
            raise CentralV2Error("Central V2 USB cycle write failed")

    def recv(self, timeout):
        deadline = time.monotonic() + timeout
        # Service USB even when CAN frames are already queued.
        while True:
            now = time.monotonic()
            if now >= self.keep_at:
                self.command("keep")
                self.keep_at = now + 0.25
            available = self.pending_bytes()
            if available or not self.frames:
                for record in self.read_records(available):
                    received_at = self.last_rx_at
                    if isinstance(record, can.Message):
                        self.frames.append((received_at, record))
                    elif isinstance(record, dict):
                        if "error" in record:
                            raise CentralV2Error(f"Central V2 rejected command: {record['error']}")
                        if monitor_status(record):
                            self.status, self.status_at = record, received_at
                            if self.on_status is not None:
                                self.on_status(record, self.status_at)
                    else:
                        tick, ident, payload = record
                        decoded = self.decoder.feed(ident, payload, tick / 1000)
                        if decoded and self.on_record is not None:
                            self.on_record(dict(decoded, received_monotonic_s=received_at))
                        if decoded and decoded['id'] == hex(POSE_ID):
                            self.pose = pose_from_record(decoded, received_at)
            if self.frames:
                self.frame_at, frame = self.frames.popleft()
                return frame
            if time.monotonic() >= deadline:
                return None

    def latest(self, now):
        return self.pose if self.pose and 0 <= now - self.pose.received_s <= STALE_S else None

    def safe(self, now):
        return self.safety_issue(now) is None

    def safety_issue(self, now):
        if not self.status or now - self.status_at >= STATUS_TIMEOUT_S:
            return "central_status_stale"
        if self.status.get("port") != "both" or self.status.get("can_ready") != 1:
            return "central_relay_unavailable"
        if self.status.get("estop_n") != 0:
            return "central_estop"
        if self.status.get("usb_fault_n") != 1:
            return "central_usb_fault"
        return None

    def shutdown(self, *, confirm=False):
        try:
            if confirm:
                # STOP and the subsequent powered-off monitor readback both use
                # bounded timeouts. Do not renew the powered monitor lease here.
                return self.stop_and_wait_idle()
            self.command("stop")
            self.link.flush()
        finally:
            self.link.close()
