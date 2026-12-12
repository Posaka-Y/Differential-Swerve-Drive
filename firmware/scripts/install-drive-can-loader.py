#!/usr/bin/env python3
"""Back up one enrolled G474RE; optional first installation by ST-Link (OpenOCD)."""
import argparse
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile

from drive_can_package import BASE, FLASH_BYTES, META, PAGE, LOADER, digest, load

ROOT = Path(__file__).resolve().parents[2]
CHIP = 0xE0042000
SIZE = 0x1FFF75E0
UID = 0x1FFF7590
OPTR = 0x40022020
GPIO_IDR = 0x48000810


def ocd(commands, out, name, robot_root):
    bundle = robot_root.resolve() / '.local/toolchains/openocd/usr'
    env = os.environ.copy()
    if (bundle/'bin/openocd').is_file():
        args = [str(bundle/'bin/openocd'), '-s', str(bundle/'share/openocd/scripts')]
        env['LD_LIBRARY_PATH'] = str(bundle/'lib/x86_64-linux-gnu')
    else:
        args = [shutil.which('openocd') or 'openocd']
    args += ['-f', 'interface/stlink.cfg', '-c', 'transport select hla_swd',
             '-f', 'target/stm32g4x.cfg', '-c', 'adapter speed 1000']
    for cmd in commands:
        args += ['-c', cmd]
    with (out / (name+'.log')).open('x') as log:
        subprocess.run(args + ['-c', 'shutdown'], cwd=out, env=env,
                       stdout=log, stderr=subprocess.STDOUT, timeout=120, check=True)


def identity_guard(uid):
    commands = ['if {([mrw 0xe0042000] & 0xfff) != 0x469 || [mrh 0x1fff75e0] != 512} {error "wrong MCU"}',
                'if {([mrw 0x40022020] & 0x5100ff) != 0x4100aa} {error "requires DBANK, normal bank boot, software IWDG, RDP0"}']
    for i, word in enumerate(struct.unpack('<III', uid)):
        commands.append(f'if {{[mrw {UID+4*i:#x}] != {word:#x}}} {{error "wrong UID"}}')
    return commands


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('release', type=Path)
    p.add_argument('--robot-root', type=Path, default=ROOT, help='permanent robot checkout for private backups')
    p.add_argument('--unit', type=int, choices=(1,2,3), required=True)
    p.add_argument('--motor-power-off', action='store_true', required=True)
    p.add_argument('--install-uid', help='24 hex chars printed by the initial backup-only run')
    a = p.parse_args()
    loader, _, _ = load(a.release)
    expected_uid = bytes.fromhex(a.install_uid) if a.install_uid is not None else None
    if expected_uid is not None and len(expected_uid) != 12:
        p.error('--install-uid needs 24 hex characters')
    parent = a.robot_root/'.local/firmware/deployments'
    parent.mkdir(parents=True, exist_ok=True)
    out = Path(tempfile.mkdtemp(prefix=f'swd-can-id{a.unit}-', dir=parent))
    print(f'Private backup and log: {out}', flush=True)
    commands = ['init','halt',f'dump_image uid.bin {UID:#x} 12',
                f'dump_image chip.bin {CHIP:#x} 4',f'dump_image size.bin {SIZE:#x} 2',
                f'dump_image options.bin {OPTR:#x} 4',f'dump_image dip.bin {GPIO_IDR:#x} 4',
                f'dump_image before.bin {BASE:#x} {FLASH_BYTES}', 'resume']
    ocd(commands, out, 'backup', a.robot_root)
    def value(name):
        return int.from_bytes((out/(name+'.bin')).read_bytes(),'little')
    uid = (out/'uid.bin').read_bytes()
    dip = (~value('dip') >> 6) & 7
    before = (out/'before.bin').read_bytes()
    if (len(before) != FLASH_BYTES or len(uid) != 12 or dip != a.unit or value('size') != 512
            or value('chip') & 0xfff != 0x469 or value('options') & 0x5100ff != 0x4100aa):
        raise SystemExit('unexpected image size, running DIP, chip, DBANK/BFB2 or protection')
    record = dict(uid=uid.hex(), dip=dip, release=a.release.name, before_sha256=digest(before),
                  loader_sha256=digest(loader), written=False)
    def save():
        (out/'record.json').write_text(json.dumps(record, indent=2)+'\n')
    save()
    print(f'DIP {dip}, UID in memory order {uid.hex()}', flush=True)
    if expected_uid is None:
        return
    if uid != expected_uid:
        raise SystemExit('UID mismatch')
    # Wait for bank-1 loader commit until the manifest has been invalidated.
    (out/LOADER).write_bytes(loader)
    guard = identity_guard(uid)
    record['status'] = 'installation_started'
    save()
    ocd(['init','reset halt',*guard, f'dump_image pre-erase.bin {BASE:#x} {FLASH_BYTES}',
         f'verify_image pre-erase.bin {BASE:#x} bin', f'flash erase_address {META:#x} {PAGE}',
         f'flash write_image erase {LOADER} {BASE:#x} bin',
         f'verify_image {LOADER} {BASE:#x} bin',
         f'dump_image after.bin {BASE:#x} {FLASH_BYTES}'], out, 'install', a.robot_root)
    expected = bytearray((out/'pre-erase.bin').read_bytes())
    if len(expected) != FLASH_BYTES:
        raise SystemExit('incomplete pre-erase dump')
    end = (len(loader)+PAGE-1)//PAGE*PAGE
    expected[:end] = loader.ljust(end,b'\xff')
    expected[META-BASE:META-BASE+PAGE] = b'\xff'*PAGE
    after = (out/'after.bin').read_bytes()
    if after != expected:
        raise SystemExit('full flash readback mismatch; inspect before.bin and keep target halted')
    record.update(status='loader_verified', written=True, after_sha256=digest(after))
    save()
    ocd(['init','halt',*guard,'reset run'], out, 'start', a.robot_root)
    print('Loader verified. Use drive_can_update.py to deliver the application.')


if __name__ == '__main__':
    main()
