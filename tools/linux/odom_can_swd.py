#!/usr/bin/env python3
"""One-time ODOM F405RG loader install or sector-0 recovery. Default is backup only."""
import argparse
import json
import os
from pathlib import Path
import struct
import subprocess
import tempfile

from odom_can_update import ROOT, digest, load_release

SIZE = 1024*1024
SECTOR0 = 16384
UID = 0x1fff7a10
LEGACY = 'fdcef2126769ca8b16ca585a64d300e6b69ac4c8d6a0f2784baf7aa22f175646'


def guard(uid):
    result = ['if {([mrw 0xe0042000] & 0xfff) != 0x413 || [mrh 0x1fff7a22] != 1024} {error "wrong chip"}',
              'if {([mrw 0x40023c14] & 0x19ff20) != 0x19aa20} {error "wrong Flash options"}']
    for i,word in enumerate(struct.unpack('<III',uid)):
        result.append(f'if {{[mrw {UID+4*i:#x}] != {word:#x}}} {{error "wrong UID"}}')
    return result


def ocd(root, run, name, commands):
    tools = root.resolve()/'.local/toolchains/openocd/usr'
    env = os.environ.copy()
    cmd = ['openocd']
    if (tools/'bin/openocd').exists():
        cmd = [str(tools/'bin/openocd'),'-s',str(tools/'share/openocd/scripts')]
        env['LD_LIBRARY_PATH'] = str(tools/'lib/x86_64-linux-gnu')
    cmd += ['-f','interface/stlink.cfg','-c','transport select hla_swd','-f','target/stm32f4x.cfg']
    for line in ['adapter speed 1000','gdb_port disabled; tcl_port disabled; telnet_port disabled',
                 'init',*commands,'shutdown']:
        cmd += ['-c',line]
    with (run/(name+'.log')).open('x') as log:
        subprocess.run(cmd,cwd=run,env=env,stdout=log,stderr=subprocess.STDOUT,timeout=150,check=True)


def check_legacy(data):
    if (len(data)!=SIZE or digest(data[:15848])!=LEGACY or
            data[15848:0x20000]!=b'\xff'*(0x20000-15848)):
        raise ValueError('expected deployed dev9 and unused sectors 1 through 4')


def recovery_image(folder, uid, loader):
    record = json.loads((folder/'record.json').read_text())
    data = (folder/'before.bin').read_bytes()
    check_legacy(data)
    if (record['uid']!=uid.hex() or (folder/'uid.bin').read_bytes()!=uid or
            record['before_sha256']!=digest(data) or record['loader_sha256']!=digest(loader)
            or record['phase'] not in ('install_started','install_verified')):
        raise ValueError('recovery backup identity or digest mismatch')
    return data[:SECTOR0]


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('release',type=Path)
    p.add_argument('--robot-root',type=Path,default=ROOT)
    p.add_argument('--motor-power-off',action='store_true',required=True)
    mode = p.add_mutually_exclusive_group()
    mode.add_argument('--install-uid')
    mode.add_argument('--restore-uid')
    p.add_argument('--restore-from',type=Path)
    a = p.parse_args()
    if (a.restore_from is None)!=(a.restore_uid is None):
        p.error('recovery needs both --restore-from and --restore-uid')
    loader,_,_ = load_release(a.release)
    value = a.install_uid if a.restore_from is None else a.restore_uid
    uid = bytes.fromhex(value) if value is not None else None
    if uid is not None and len(uid)!=12:
        p.error('expected UID in memory order, 24 hex digits')
    restoring = a.restore_from is not None
    region = recovery_image(a.restore_from,uid,loader) if restoring else loader.ljust(SECTOR0,b'\xff')
    parent = a.robot_root/'.local/firmware/deployments'
    parent.mkdir(parents=True,exist_ok=True)
    run = Path(tempfile.mkdtemp(prefix='odom-swd-',dir=parent))
    print(run,flush=True)
    # Do not resume an unknown recovery target.
    ocd(a.robot_root,run,'backup',['reset halt' if restoring else 'halt',
        *(guard(uid) if uid is not None else []),'dump_image uid.bin 0x1fff7a10 12',
        'dump_image before.bin 0x08000000 0x100000',*([] if restoring else ['resume'])])
    actual = (run/'uid.bin').read_bytes()
    data = (run/'before.bin').read_bytes()
    if len(data)!=SIZE or len(actual)!=12 or (uid is not None and actual!=uid):
        raise ValueError('backup or UID mismatch')
    if not restoring:
        check_legacy(data)
    else:
        original = (a.restore_from/'before.bin').read_bytes()
        if data[SECTOR0:0xc000]!=original[SECTOR0:0xc000] or data[0x20000:0xe0000]!=original[0x20000:0xe0000]:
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
    ocd(a.robot_root,run,action,['reset halt',*guard(uid),'verify_image before.bin 0x08000000 bin',
        'flash write_image erase sector0.bin 0x08000000 bin','verify_image sector0.bin 0x08000000 bin',
        'dump_image after.bin 0x08000000 0x100000'])
    after = (run/'after.bin').read_bytes()
    if after != region+data[SECTOR0:]:
        raise RuntimeError('full Flash mismatch; leave halted')
    record['after_sha256']=digest(after)
    save(action+'_verified')
    if not restoring:
        ocd(a.robot_root,run,'start',['halt',*guard(uid),'reset run'])
    print(action+' verified', 'halted' if restoring else 'loader started')


if __name__=='__main__':
    main()
