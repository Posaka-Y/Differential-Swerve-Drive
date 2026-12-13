#!/usr/bin/env python3
"""F405RG ODOM on J401 only. Default: monitor identity; --install-uid enables transfer."""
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
    meta = json.loads((folder/'manifest.json').read_text())
    if meta['hardware_profile'] != PROFILE or meta['role'] != 'odometry':
        raise ValueError('wrong ODOM hardware profile')
    images = []
    for name, base, limit in ((LOADER,0x08000000,16384), (APP,BASE,65536)):
        path = 'artifacts/' + name
        data = (folder/path).read_bytes()
        info = meta['artifacts'][path]
        if not 8 <= len(data) <= limit or len(data) != info['bytes'] or digest(data) != info['sha256']:
            raise ValueError(f'{name} length or SHA-256 mismatch')
        stack, reset = struct.unpack_from('<II', data)
        if stack != 0x20020000 or not reset & 1 or not base <= (reset & ~1) < base+len(data):
            raise ValueError('wrong reset vector or RAM layout')
        images.append(data)
    if data[512:528] != MARKER or reset < BASE + 0x211:
        raise ValueError('wrong ODOM marker or entry')
    tag = int(meta['embedded_build_tag'],16)
    if not tag or tag != int(meta['build_id'][:8],16):
        raise ValueError('wrong ODOM build tag')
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
    def __init__(self, port):
        self.link = serial.Serial(str(port),115200,timeout=.002,write_timeout=.1,exclusive=True)
        self.status = None
        self.status_at = 0
        self.rx = bytearray()
        self.frames = deque()
        self.decoder = Decoder()
        self.fragment = Fragments()
        try:
            self.link.reset_input_buffer()
            self.command('stop')
            wait_for_idle(self.link)
            self.command('odom-update')
            self.keep_at = time.monotonic()+.25
            end = time.monotonic()+1.1
            while not self.status or self.status.get('port') != 'odom-update':
                if time.monotonic() >= end:
                    raise TimeoutError('no ODOM update relay')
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
        if (s.get('port')!='odom-update' or s.get('motor_en')!=0 or s.get('can_ready')!=1
                or s.get('usb_fault_n')!=1 or s.get('estop_n')!=0
                or time.monotonic()-self.status_at > .9):
            raise RuntimeError('ODOM relay not ready or no fresh motor-off status')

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
            if ident == 0x6d4:
                return self.fragment.feed(data,now)
            self.decoder.feed(ident,data,tick/1000)


class OdomUpdater(Maintenance):
    def send(self, unit, op, session, arg=0, payload=b''):
        if unit != 4:
            raise ValueError('ODOM unit required')
        self.bus.check()
        packet = REQUEST.pack(op,session,arg,payload,b'UPD1')
        self.bus.command('ou '+wrap(packet).hex())

    def receive_reply(self, unit):
        return self.receive()

    def receive(self):
        packet = self.bus.poll()
        self.bus.check()
        decoder = self.bus.decoder
        ident = decoder.ident
        if ident and 0x304 in decoder.last and 0x314 in decoder.last:
            generation = decoder.last[0x304][0]
            if (generation == decoder.last[0x314][0] and generation[2]==5
                    and ident['schema']==2 and ident['config']==5 and ident['selftest']==0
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


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('release', type=Path)
    p.add_argument('--robot-root', type=Path, default=ROOT)
    p.add_argument('--motor-power-off', action='store_true', required=True)
    p.add_argument('--install-uid', help='12 byte SWD UID in memory order, hex')
    a = p.parse_args()
    _, image, tag = load_release(a.release)
    uid = bytes.fromhex(a.install_uid) if a.install_uid is not None else None
    if uid is not None and len(uid)!=12:
        p.error('expected 24 hex UID digits')
    port, = Path('/dev/serial/by-id').glob('*Central_V2*')
    parent = a.robot_root/'.local/firmware/deployments'
    parent.mkdir(exist_ok=True,parents=True)
    run = Path(tempfile.mkdtemp(prefix='odom-update-',dir=parent))
    print(run,flush=True)
    with (run/'events.jsonl').open('x',buffering=1) as log:
        def event(phase, **fields):
            line = json.dumps(dict(phase=phase,utc=time.time(),**fields))
            print(line,file=log)
            if 'uid' not in fields:
                print(line,flush=True)
        event('requested',write=uid is not None,tag=f'{tag:08x}',sha256=digest(image))
        bus = OdomBus(port)
        updater = OdomUpdater(bus)
        try:
            if uid is not None:
                updater.install(4, uid, image, tag, event)
            else:
                end = time.monotonic()+4
                while time.monotonic()<end and 4 not in updater.boots:
                    updater.receive()
                if 4 not in updater.boots:
                    raise TimeoutError(f'no healthy ODOM ident/pose/IMU: {bus.decoder.ident}')
                event('identity',boot=updater.boots[4][0],**bus.decoder.ident)
        except BaseException as exc:
            event('stopped',error=str(exc),retries=updater.retries,**updater.monitor_stats())
            raise
        finally:
            bus.close()


if __name__ == '__main__':
    main()
