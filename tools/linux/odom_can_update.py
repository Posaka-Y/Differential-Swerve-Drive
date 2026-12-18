#!/usr/bin/env python3
"""F405RG ODOM on J401 only. Default: monitor identity. Use --install-from or --install-uid for transfer."""
import argparse
from collections import deque
import json
from pathlib import Path
import struct
import tempfile
import time
import zlib

import serial
from central_v2_rc import records, wait_for_idle, Decoder
from drive_can_update import Maintenance, REQUEST, ROOT, digest

MARKER = b'DSD-F405-ODOM-V1'
PROFILE = 'odom-f405rg-v2-sector4'
BASE = 0x08010000
LOADER = 'odom_boot_f405.bin'
APP = 'odom_can_f405.bin'


def load_release(folder):
    return load_classic_release(folder, PROFILE, 'odometry', LOADER, APP, BASE, 16384, 65536,
                                0x20020000, MARKER)


def load_classic_release(folder, profile, role, loader, app, address, boot_size, app_size, ram_top, marker):
    meta = json.loads((folder/'manifest.json').read_text())
    if meta['hardware_profile'] != profile or meta['role'] != role:
        raise ValueError(f'wrong {role} hardware profile')
    images = []
    for name, base, limit in ((loader,0x08000000,boot_size), (app,address,app_size)):
        path = 'artifacts/' + name
        data = (folder/path).read_bytes()
        info = meta['artifacts'][path]
        if not 8 <= len(data) <= limit or len(data) != info['bytes'] or digest(data) != info['sha256']:
            raise ValueError(f'{name} length or SHA-256 mismatch')
        stack, reset = struct.unpack_from('<II', data)
        if stack != ram_top or not reset & 1 or not base <= (reset & ~1) < base+len(data):
            raise ValueError('wrong reset vector or RAM layout')
        images.append(data)
    if len(data) < 0x212 or data[512:528] != marker or reset < address + 0x211:
        raise ValueError(f'wrong {role} marker or entry')
    text = meta['embedded_build_tag']
    if len(text) != 8 or any(c not in '0123456789abcdef' for c in text):
        raise ValueError('expected eight hex characters for build tag')
    tag = int(text,16)
    if not tag or text != meta['build_id'][:8]:
        raise ValueError(f'wrong {role} build tag')
    return *images, tag


def wrap(packet):
    return packet + struct.pack('<I',zlib.crc32(packet))[:3]


class Fragments:
    def __init__(self):
        self.pending = bytearray()
        self.start = 0

    def feed(self, data, now):
        if len(data) != 8 or not 0xe0 <= data[0] <= 0xe4:
            return
        part = data[0] - 0xe0
        if not part:
            self.start = now
            self.pending.clear()
        if len(self.pending) != 7*part or now-self.start > .1:
            self.pending.clear()
            return
        self.pending.extend(data[1:])
        if part == 4:
            packet = bytes(self.pending)
            self.pending.clear()
            if wrap(packet[:32]) == packet:
                return packet[:32]


class OdomBus:
    mode = 'odom-update'
    ack_id = 0x6d4
    decoder_type = Decoder

    def __init__(self, port):
        self.link = serial.Serial(str(port),115200,timeout=.002,write_timeout=.1,exclusive=True)
        self.status = None
        self.status_at = 0
        self.rx = bytearray()
        self.frames = deque()
        self.decoder = self.decoder_type()
        self.fragment = Fragments()
        try:
            self.link.reset_input_buffer()
            self.command('stop')
            wait_for_idle(self.link)
            self.command(self.mode)
            self.keep_at = time.monotonic()+.25
            end = time.monotonic()+1.1
            while not self.status or self.status.get('port') != self.mode:
                if time.monotonic() >= end:
                    raise TimeoutError(f'no {self.mode} relay')
                self.poll()
            self.check()
        except BaseException:
            self.close()
            raise

    def command(self, line):
        data = (line+'\n').encode('ascii')
        if self.link.write(data) != len(data):
            raise IOError('short CDC write')

    def close(self):
        try:
            self.command('stop')
            self.link.flush()
        finally:
            self.link.close()

    def check(self):
        s = self.status or {}
        if (s.get('port')!=self.mode or s.get('motor_en')!=0 or s.get('can_ready')!=1
                or s.get('usb_fault_n')!=1 or s.get('estop_n')!=0
                or time.monotonic()-self.status_at > .9):
            raise RuntimeError(f'{self.mode} relay not ready or no fresh motor-off status')

    def poll(self):
        now = time.monotonic()
        if now >= self.keep_at:
            self.command('ou-keep')
            self.keep_at = now+.25
        if self.link.in_waiting or not self.frames:
            self.rx.extend(self.link.read(max(1,min(4096,self.link.in_waiting))))
            for record in records(self.rx):
                if isinstance(record,dict):
                    if 'error' in record:
                        raise RuntimeError(record['error'])
                    if record.get('monitor') == 2:
                        self.status, self.status_at = record, now
                elif isinstance(record,tuple):
                    self.frames.append(record)
        if self.frames:
            tick, ident, data = self.frames.popleft()
            if ident == self.ack_id:
                return self.fragment.feed(data,now)
            self.decoder.feed(ident,data,tick/1000)


class ClassicUpdater(Maintenance):
    unit = None

    def send(self, unit, op, session, arg=0, payload=b''):
        if unit != self.unit:
            raise ValueError('wrong node for selected update relay')
        self.bus.check()
        packet = REQUEST.pack(op,session,arg,payload,b'UPD1')
        self.bus.command('ou '+wrap(packet).hex())

    def receive_reply(self, unit):
        return self.receive()

    def receive(self):
        packet = self.bus.poll()
        self.bus.check()
        return packet


# config5: 50Hz gyro point samples; config6: every 1kHz gyro sample, 20ms-mean SI IMU.
ODOM_CONFIGS = (5, 6)


class OdomUpdater(ClassicUpdater):
    unit = 4

    def receive(self):
        packet = super().receive()
        decoder = self.bus.decoder
        ident = decoder.ident
        if ident and 0x304 in decoder.last and 0x314 in decoder.last:
            generation = decoder.last[0x304][0]
            if (generation == decoder.last[0x314][0] and generation[2] in ODOM_CONFIGS
                    and ident['schema']==2 and ident['config']==generation[2] and ident['selftest']==0
                    and ident['who_am_i']==0x47):
                self.boots[4] = (generation[0],int(ident['build'],16))
        return packet

    def install(self, unit, uid, image, tag, event):
        def log(phase, **kwargs):
            if phase == 'flash_verified':
                # A previous ident / pose must not certify the new application.
                self.bus.decoder = Decoder()
                self.bus.frames.clear()
            event(phase, **kwargs)
        super().install(unit, uid, image, tag, log)

    def identity(self, event):
        end = time.monotonic()+4
        while time.monotonic()<end and 4 not in self.boots:
            self.receive()
        if 4 not in self.boots:
            raise TimeoutError(f'no healthy ODOM ident/pose/IMU: {self.bus.decoder.ident}')
        event('identity',boot=self.boots[4][0],**self.bus.decoder.ident)


def installed_uid(folder, loader):
    """Use the matching verified SWD enrollment without putting the UID in a command line."""
    record = json.loads((folder/'record.json').read_text())
    uid = (folder/'uid.bin').read_bytes()
    after = (folder/'after.bin').read_bytes()
    if (len(uid)!=12 or uid in (bytes(12),b'\xff'*12) or record['uid']!=uid.hex()
            or record['phase']!='install_verified' or record['loader_sha256']!=digest(loader)
            or not after.startswith(loader) or record['after_sha256']!=digest(after)):
        raise ValueError('wrong installation record, UID or installed loader')
    return uid


def classic_cli(description, read_release, bus_type, updater_type):
    p = argparse.ArgumentParser(description=description)
    p.add_argument('release', type=Path)
    p.add_argument('--robot-root', type=Path, default=ROOT)
    p.add_argument('--motor-power-off', action='store_true', required=True)
    mode = p.add_mutually_exclusive_group()
    mode.add_argument('--wave', action='store_true', help='require an already installed WAV1 application')
    if updater_type.unit == 6:
        mode.add_argument('--resident', action='store_true', help='use the original LED loader for recovery')
    write = p.add_mutually_exclusive_group()
    write.add_argument('--install-uid', help='12 byte SWD UID in memory order, hex')
    write.add_argument('--install-from', type=Path, help='install to the board in this verified SWD record')
    a = p.parse_args()
    loader, image, tag = read_release(a.release)
    uid = bytes.fromhex(a.install_uid) if a.install_uid is not None else None
    if a.install_from is not None:
        uid = installed_uid(a.install_from, loader)
    if uid is not None and (len(uid)!=12 or uid in (bytes(12),b'\xff'*12)):
        p.error('expected 24 hex UID digits')
    resident = getattr(a, 'resident', False)
    if (a.wave or resident) and uid is None:
        p.error('select an update mode only with --install-from or --install-uid')
    auto = updater_type.unit == 6 and uid is not None and not a.wave and not resident
    port, = Path('/dev/serial/by-id').glob('*Central_V2*')
    parent = a.robot_root/'.local/firmware/deployments'
    parent.mkdir(exist_ok=True,parents=True)
    run = Path(tempfile.mkdtemp(prefix=bus_type.mode+'-',dir=parent))
    print(run,flush=True)
    with (run/'events.jsonl').open('x',buffering=1) as log:
        def event(phase, **fields):
            line = json.dumps(dict(phase=phase,utc=time.time(),**fields))
            print(line,file=log)
            if 'uid' not in fields:
                print(line,flush=True)
        event('requested',write=uid is not None,wave='auto' if auto else a.wave,tag=f'{tag:08x}',sha256=digest(image))
        bus = bus_type(port)
        updater = updater_type(bus, wave=a.wave)
        try:
            if auto:
                updater.select_mode(a.release, event)
            if uid is not None:
                updater.install(updater.unit, uid, image, tag, event)
            else:
                updater.identity(event)
        except BaseException as exc:
            event('stopped',error=str(exc),retries=updater.retries,**updater.monitor_stats())
            raise
        finally:
            bus.close()


if __name__ == '__main__':
    classic_cli(__doc__, load_release, OdomBus, OdomUpdater)
