#!/usr/bin/env python3
"""Deliver one verified drive candidate to selected G474RE boards over Central V2 USB."""
import argparse
import json
from pathlib import Path
import secrets
import struct
import sys
import tempfile
import time
import zlib

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'firmware/scripts'))
from drive_can_package import load, digest

REQUEST = struct.Struct('<4sII16s4s')
REPLY = struct.Struct('<4sI4sII12s')
STATUS = {1:'hardware', 2:'UID', 3:'size', 4:'session', 5:'offset/data',
          6:'CRC', 7:'image', 8:'flash'}


def parse_target(value):
    try:
        unit, uid = value.split('=')
        uid = bytes.fromhex(uid)
        if unit not in ('1', '2', '3') or len(uid) != 12:
            raise ValueError()
    except ValueError:
        raise argparse.ArgumentTypeError('use DIP=24_HEX_UID_IN_MEMORY_ORDER') from None
    return int(unit), uid


# Let the only drive on a bench bus rejoin before asking Central to transmit.
# Keep consuming USB status / servicing its lease throughout both reset windows.
BOOT_QUIET_S = 0.25
RUN_RETRY_S = 1.5
# dev16 uses one-shot loader replies (DAR). Avoid repeatedly hitting the
# same periodic traffic after arbitration loss. Keep the total near 0.8 s.
DATA_WAITS_S = (.031, .043, .059, .073, .083, .097, .113, .137, .163)


class Maintenance:
    def __init__(self, bus, wave=False):
        self.bus = bus
        self.wave = wave
        self.boots = {}
        self.retries = {}

    def check_power(self):
        s = self.bus.status or {}
        if (time.monotonic() - self.bus.status_at > 0.9 or s.get('port') != 'both'
                or s.get('motor_en') != 0 or not s.get('can_ready') or s.get('usb_fault_n') != 1):
            raise RuntimeError('missing fresh Central V2 both/ready/motor_en=0 status')

    def monitor_stats(self):
        # Central reports totals since "both", including unrelated bus traffic.
        status = self.bus.status or {}
        return {key: status.get(key) for key in ('frames', 'dropped', 'overrun_events')}

    def receive(self):
        msg = self.bus.recv(.003)
        self.check_power()
        if (msg is None or not msg.is_fd or not msg.bitrate_switch or msg.is_extended_id
                or msg.is_remote_frame or msg.is_error_frame or len(msg.data) != 32):
            return None
        unit = msg.arbitration_id - 0x400
        if unit in (1, 2, 3):
            boot, tag, version, caps = struct.unpack_from('<QIII', msg.data)
            if (boot and version == 2 and caps == 1 and msg.data[20] == unit
                    and not any(msg.data[21:])):
                self.boots[unit] = boot, tag
        return msg

    def send(self, unit, op, session, arg=0, payload=b''):
        from can import Message
        self.check_power()
        packet = REQUEST.pack(op, session, arg, payload, b'UPD1')
        self.bus.send(Message(arbitration_id=0x410+unit, is_extended_id=False, is_fd=True,
                              bitrate_switch=True, data=packet, check=True))

    def receive_reply(self, unit):
        msg = self.receive()
        return msg.data if msg is not None and msg.arbitration_id == 0x5D0 + unit else None

    def exchange(self, unit, uid, session, op, arg=0, payload=b'', expected=None,
                 timeout=.2, retries=4):
        waits = DATA_WAITS_S if op == b'DATA' else (timeout,) * retries
        for attempt, wait in enumerate(waits):
            if attempt:
                name = op.decode('ascii')
                self.retries[name] = self.retries.get(name, 0) + 1
            self.send(unit, op, session, arg, payload)
            until = time.monotonic() + wait
            while time.monotonic() < until:
                reply = self.receive_reply(unit)
                if reply is None:
                    continue
                marker, token, echoed, status, detail, identity = REPLY.unpack(reply)
                if (marker, token, echoed) != (b'UPA1', session, op):
                    continue
                if identity != uid:
                    raise RuntimeError(f'ID{unit} UID mismatch')
                if status:
                    raise RuntimeError(f'ID{unit} {op.decode()} rejected: {STATUS.get(status, status)}')
                if expected is None or expected == detail:
                    return detail
                if op != b'DATA' or detail > expected:
                    raise RuntimeError(f'ID{unit} {op.decode()} unexpected reply {detail}')
        raise TimeoutError(f'ID{unit} {op.decode()} did not answer (arg={arg}, attempts={len(waits)})')

    def install(self, unit, uid, image, tag, event):
        self.retries.clear()
        session = secrets.randbelow(0xFFFFFFFF) + 1
        deadline = time.monotonic() + 8
        while True:
            try:
                self.exchange(unit, uid, session, b'INFO', expected=2 if self.wave else 1,
                              retries=1, timeout=.12)
                break
            except TimeoutError:
                if time.monotonic() >= deadline:
                    raise
                if self.wave:
                    self.send(unit, b'WAVE', session, payload=uid+b'WAV1')
                else:
                    self.send(unit, b'BOOT', session, payload=uid)
                quiet_until = time.monotonic() + BOOT_QUIET_S
                while time.monotonic() < quiet_until:
                    self.receive()
        event('identified', unit=unit, uid=uid.hex())
        if self.wave:
            event('wave_worker', unit=unit, info=2)
        old_boot = self.boots.pop(unit, (0, 0))[0]
        crc = zlib.crc32(image)
        self.exchange(unit, uid, session, b'BEGN', len(image), uid + struct.pack('<I', crc), expected=0)
        for offset in range(0, len(image), 16):
            chunk = image[offset:offset+16]
            self.exchange(unit, uid, session, b'DATA', offset, chunk.ljust(16, b'\xff'),
                          expected=offset+len(chunk))
        event('transferred', unit=unit, bytes=len(image))
        self.exchange(unit, uid, session, b'DONE', len(image), expected=crc, timeout=6)
        event('flash_verified', unit=unit, crc32=f'{crc:08x}')
        if self.wave:
            try:
                pins = self.exchange(unit, uid, session, b'INFO', arg=1)
                event('wave_pins', unit=unit, high=pins&7, low=(pins>>3)&7,
                      busy_high=(pins>>6)&7, busy_low=(pins>>9)&7, busy_changes=pins>>16)
            except TimeoutError:
                pins = 0
                event('wave_pins_missing', unit=unit)
            if unit == 6 and (pins >> 12) & 15 == 10:
                try:
                    tape = self.exchange(unit, uid, session, b'INFO', arg=2)
                    event('wave_tape', unit=unit, completed=tape & 65535,
                          bar_lengths=[n for n in range(1, 13) if tape & (1 << (15 + n))],
                          flow=bool(tape & (1 << 28)), busy=bool(tape & (1 << 29)),
                          dma_error=bool(tape & (1 << 30)))
                except TimeoutError:
                    event('wave_tape_missing', unit=unit)
        self.run_application(unit, uid, session, len(image), tag, old_boot, event)

    def run_application(self, unit, uid, session, size, tag, old_boot, event):
        self.boots.pop(unit, None)
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            self.send(unit, b'RUN!', session, size, uid)
            end = min(deadline, time.monotonic() + RUN_RETRY_S)
            while time.monotonic() < end:
                self.receive()
                boot, actual_tag = self.boots.get(unit, (0, 0))
                if actual_tag == tag and boot > old_boot:
                    event('application_hello', unit=unit, boot=boot, tag=f'{tag:08x}',
                          retries=dict(self.retries), **self.monitor_stats())
                    return
        raise TimeoutError(f'ID{unit} flash verified, expected application HELLO missing')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('release', type=Path)
    parser.add_argument('--target', action='append', type=parse_target, required=True)
    parser.add_argument('--port', type=Path)
    parser.add_argument('--wave', action='store_true', help='require an already installed WAV1 application')
    parser.add_argument('--robot-root', type=Path, default=ROOT, help='robot checkout containing .local/firmware')
    parser.add_argument('--motor-power-off', required=True, action='store_true',
                        help='confirm the motor 24 V supply is physically disabled')
    a = parser.parse_args()
    _, image, tag = load(a.release)
    units, uids = zip(*a.target)
    if len(set(units)) != len(units) or len(set(uids)) != len(uids):
        parser.error('duplicate target ID or UID')
    from central_v2_rc import CentralV2Bus, reserve_subscription_counter
    ports = [a.port] if a.port else list(Path('/dev/serial/by-id').glob('*Central_V2*'))
    if len(ports) != 1:
        parser.error('select one Central V2 USB CDC port with --port')
    dest = a.robot_root / '.local/firmware/deployments'
    dest.mkdir(parents=True, exist_ok=True)
    run = Path(tempfile.mkdtemp(prefix='drive-can-', dir=dest))
    print(run, flush=True)
    with (run / 'events.jsonl').open('x', buffering=1) as log:
        def event(phase, **fields):
            row = json.dumps(dict(phase=phase, utc=time.time(), **fields))
            if 'uid' not in fields:
                print(row, flush=True)
            print(row, file=log)
        event('requested', sha256=digest(image), tag=f'{tag:08x}', targets=list(units), wave=a.wave)
        bus = CentralV2Bus(str(ports[0]), reserve_subscription_counter(a.robot_root)[0])
        try:
            updater = Maintenance(bus, wave=a.wave)
            end = time.monotonic() + 2
            while time.monotonic() < end:
                bus.recv(.005)
                if bus.status and (bus.status.get('motor_en') != 0 or bus.status.get('port') == 'both'):
                    break
            updater.check_power()
            for unit, uid in a.target:
                updater.install(unit, uid, image, tag, event)
        except BaseException as exc:
            event('stopped', error=str(exc), retries=updater.retries, **updater.monitor_stats())
            raise
        finally:
            bus.shutdown()


if __name__ == '__main__':
    main()
