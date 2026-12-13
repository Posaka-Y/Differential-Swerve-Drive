#!/usr/bin/env python3
"""One-time ODOM F405RG loader install or sector-0 recovery. Default is backup only."""
import argparse
from dataclasses import dataclass
import json
import os
from pathlib import Path
import struct
import subprocess
import tempfile

from odom_can_update import ROOT, digest, load_release


@dataclass(frozen=True)
class Layout:
    node: str
    target: str
    size: int
    boot_size: int
    uid_addr: int
    checks: tuple
    legacy_size: int
    legacy_sha: str
    blank_end: int
    preserved: tuple

    def guard(self, uid):
        result = list(self.checks)
        if uid is not None:
            for i,word in enumerate(struct.unpack('<III',uid)):
                result.append(f'if {{[mrw {self.uid_addr+4*i:#x}] != {word:#x}}} {{error "wrong UID"}}')
        return result

    def check_legacy(self, data):
        if (len(data)!=self.size or digest(data[:self.legacy_size])!=self.legacy_sha or
                data[self.legacy_size:self.blank_end]!=b'\xff'*(self.blank_end-self.legacy_size)):
            raise ValueError(f'{self.node} legacy application or empty region mismatch')


ODOM = Layout('odom', 'stm32f4x', 1024*1024, 16384, 0x1fff7a10, (
    'if {([mrw 0xe0042000] & 0xfff) != 0x413 || [mrh 0x1fff7a22] != 1024} {error "wrong chip"}',
    'if {([mrw 0x40023c14] & 0x19ff20) != 0x19aa20} {error "wrong Flash options"}'),
    15848, 'fdcef2126769ca8b16ca585a64d300e6b69ac4c8d6a0f2784baf7aa22f175646',
    0x20000, ((0x4000,0xc000), (0x20000,0xe0000)))


def ocd(root, run, name, commands, layout):
    tools = root.resolve()/'.local/toolchains/openocd/usr'
    env = os.environ.copy()
    cmd = ['openocd']
    if (tools/'bin/openocd').exists():
        cmd = [str(tools/'bin/openocd'),'-s',str(tools/'share/openocd/scripts')]
        env['LD_LIBRARY_PATH'] = str(tools/'lib/x86_64-linux-gnu')
    cmd += ['-f','interface/stlink.cfg','-c','transport select hla_swd','-f',f'target/{layout.target}.cfg']
    for line in ['adapter speed 1000','gdb_port disabled; tcl_port disabled; telnet_port disabled',
                 'init',*commands,'shutdown']:
        cmd += ['-c',line]
    with (run/(name+'.log')).open('x') as log:
        subprocess.run(cmd,cwd=run,env=env,stdout=log,stderr=subprocess.STDOUT,timeout=150,check=True)


def recovery_image(folder, uid, loader, layout=ODOM):
    record = json.loads((folder/'record.json').read_text())
    data = (folder/'before.bin').read_bytes()
    layout.check_legacy(data)
    if (len(uid)!=12 or uid in (bytes(12), b'\xff'*12) or
            record['uid']!=uid.hex() or (folder/'uid.bin').read_bytes()!=uid or
            record['before_sha256']!=digest(data) or record['loader_sha256']!=digest(loader)
            or record['phase'] not in ('install_started','install_verified')):
        raise ValueError('recovery backup identity or digest mismatch')
    return data[:layout.boot_size]


def swd_cli(description, layout, read_release):
    p = argparse.ArgumentParser(description=description)
    p.add_argument('release',type=Path)
    p.add_argument('--robot-root',type=Path,default=ROOT)
    p.add_argument('--motor-power-off',action='store_true',required=True)
    mode = p.add_mutually_exclusive_group()
    mode.add_argument('--install-uid')
    mode.add_argument('--restore-uid')
    p.add_argument('--restore-from',type=Path,help='check backup offline unless --restore-uid is supplied')
    a = p.parse_args()
    if a.restore_uid is not None and a.restore_from is None:
        p.error('recovery needs --restore-from')
    if a.restore_from is not None and a.install_uid is not None:
        p.error('do not mix installation and recovery')
    loader,_,_ = read_release(a.release)
    if a.restore_from is not None and a.restore_uid is None:
        uid = (a.restore_from/'uid.bin').read_bytes()
        recovery_image(a.restore_from,uid,loader,layout)
        print(f'Offline recovery check passed for {layout.node}. No connection or write.')
        return
    value = a.install_uid if a.restore_from is None else a.restore_uid
    uid = bytes.fromhex(value) if value is not None else None
    if uid is not None and (len(uid)!=12 or uid in (bytes(12),b'\xff'*12)):
        p.error('expected UID in memory order, 24 hex digits')
    restoring = a.restore_from is not None
    region = recovery_image(a.restore_from,uid,loader,layout) if restoring else loader.ljust(layout.boot_size,b'\xff')
    parent = a.robot_root/'.local/firmware/deployments'
    parent.mkdir(parents=True,exist_ok=True)
    run = Path(tempfile.mkdtemp(prefix=layout.node+'-swd-',dir=parent))
    print(run,flush=True)
    # Do not resume an unknown recovery target.
    ocd(a.robot_root,run,'backup',[*layout.guard(uid),'reset halt' if restoring else 'halt',
        f'dump_image uid.bin {layout.uid_addr:#x} 12',
        f'dump_image before.bin 0x08000000 {layout.size:#x}',*([] if restoring else ['resume'])],layout)
    actual = (run/'uid.bin').read_bytes()
    data = (run/'before.bin').read_bytes()
    if len(data)!=layout.size or len(actual)!=12 or actual in (bytes(12), b'\xff'*12) or (uid is not None and actual!=uid):
        raise ValueError('backup or UID mismatch')
    if not restoring:
        layout.check_legacy(data)
    else:
        original = (a.restore_from/'before.bin').read_bytes()
        if any(data[a:b]!=original[a:b] for a,b in layout.preserved):
            raise ValueError('unexpected changes outside update sectors; leave halted')
    record = dict(uid=actual.hex(),before_sha256=digest(data),loader_sha256=digest(loader))
    def save(phase):
        record['phase']=phase
        (run/'record.json').write_text(json.dumps(record,indent=2)+'\n')
    save('backup')
    if uid is None:
        print('Backup only. UID in memory order:',actual.hex())
        return
    action = 'restore' if restoring else 'install'
    (run/'sector0.bin').write_bytes(region)
    save(action+'_started')
    ocd(a.robot_root,run,action,[*layout.guard(uid),'reset halt',*layout.guard(uid),'verify_image before.bin 0x08000000 bin',
        'flash write_image erase sector0.bin 0x08000000 bin','verify_image sector0.bin 0x08000000 bin',
        f'dump_image after.bin 0x08000000 {layout.size:#x}'],layout)
    after = (run/'after.bin').read_bytes()
    if after != region+data[layout.boot_size:]:
        raise RuntimeError('full Flash mismatch; leave halted')
    record['after_sha256']=digest(after)
    save(action+'_verified')
    if not restoring:
        ocd(a.robot_root,run,'start',['halt',*layout.guard(uid),'reset run'],layout)
    print(action+' verified', 'halted' if restoring else 'loader started')


if __name__=='__main__':
    swd_cli(__doc__, ODOM, load_release)
