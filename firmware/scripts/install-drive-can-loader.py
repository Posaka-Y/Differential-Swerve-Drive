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

from drive_can_package import APP, BASE, FLASH_BYTES, META, PAGE, LOADER, check_vectors, digest, load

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


def legacy_image(folder):
    """Only roll back to the verified, non-relocated drive release on this board."""
    manifest = json.loads((folder / 'manifest.json').read_text())
    name = 'artifacts/drive_rc_g474.bin'
    image = (folder / name).read_bytes()
    info = manifest['artifacts'][name]
    if (manifest['role'] != 'drive' or manifest['hardware_profile'] != 'g474re-custom-carrier'
            or not 8 <= len(image) <= APP - BASE or info['bytes'] != len(image)
            or info['sha256'] != digest(image)):
        raise ValueError('invalid previous drive release')
    check_vectors(image, BASE)
    return image


def restore(args, loader, previous):
    src = args.restore_from
    record = json.loads((src / 'record.json').read_text())
    uid = (src / 'uid.bin').read_bytes()
    backup = (src / 'before.bin').read_bytes()
    if (len(uid) != 12 or record['uid'] != uid.hex() or record['dip'] != args.unit
            or record.get('status') not in ('installation_started', 'loader_verified')
            or record['loader_sha256'] != digest(loader)
            or len(backup) != FLASH_BYTES or record['before_sha256'] != digest(backup)
            or not backup.startswith(previous)):
        raise ValueError('not a matching installation backup, UID, DIP or previous release')
    end = (len(loader) + PAGE - 1) // PAGE * PAGE
    print(f'ID{args.unit} backup verified. Restore only {end} bytes from {BASE:#x}.')
    if args.restore_uid is None:
        print('Offline check only. No connection or write.')
        return
    if bytes.fromhex(args.restore_uid) != uid:
        raise ValueError('restore UID mismatch')

    parent = args.robot_root / '.local/firmware/deployments'
    parent.mkdir(parents=True, exist_ok=True)
    out = Path(tempfile.mkdtemp(prefix=f'restore-id{args.unit}-', dir=parent))
    print(f'Private recovery log: {out}', flush=True)
    guard = ['init', 'reset halt', *identity_guard(uid)]
    ocd([*guard, f'dump_image current.bin {BASE:#x} {FLASH_BYTES}'], out, 'inspect', args.robot_root)
    current = (out / 'current.bin').read_bytes()
    if len(current) != FLASH_BYTES or current[end:APP-BASE] != backup[end:APP-BASE]:
        raise ValueError('unexpected bank 1 contents outside loader pages; leave halted')
    # Keep bank 2 in its current state, including the latest journal and calibration.
    expected = backup[:end] + current[end:]
    (out / 'restore.bin').write_bytes(backup[:end])
    result = dict(uid=uid.hex(), dip=args.unit, status='restore_started',
                  backup_sha256=digest(backup), current_sha256=digest(current),
                  expected_sha256=digest(expected), restore_bytes=end)
    path = out / 'record.json'
    path.write_text(json.dumps(result, indent=2) + '\n')
    commands = [*guard, f'verify_image current.bin {BASE:#x} bin']
    if current != expected:
        commands += [f'flash write_image erase restore.bin {BASE:#x} bin']
    commands += [f'verify_image restore.bin {BASE:#x} bin',
                 f'dump_image restored.bin {BASE:#x} {FLASH_BYTES}']
    ocd(commands, out, 'restore', args.robot_root)
    if (out / 'restored.bin').read_bytes() != expected:
        raise RuntimeError('restore readback mismatch; leave halted')
    result.update(status='restore_verified', written=current != expected)
    path.write_text(json.dumps(result, indent=2) + '\n')
    print('Previous application verified. Target left halted; no automatic restart.')


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('release', type=Path)
    p.add_argument('--robot-root', type=Path, default=ROOT, help='permanent robot checkout for private backups')
    p.add_argument('--unit', type=int, choices=(1,2,3), required=True)
    p.add_argument('--motor-power-off', action='store_true', required=True)
    p.add_argument('--install-uid', help='24 hex chars printed by the initial backup-only run')
    p.add_argument('--previous', type=Path, default=ROOT/'firmware/releases/drive-rc-steer-ff-20261210',
                   help='previous drive release for pre-install and rollback verification')
    p.add_argument('--restore-from', type=Path, help='check an installation backup offline')
    p.add_argument('--restore-uid', help='perform the checked restore via ST-Link, leave halted')
    a = p.parse_args()
    if (a.restore_from and a.install_uid is not None) or (a.restore_uid is not None and not a.restore_from):
        p.error('use --restore-from [--restore-uid UID] separately from --install-uid')
    loader, _, _ = load(a.release)
    if a.restore_from:
        return restore(a, loader, legacy_image(a.previous))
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
    if not before.startswith(legacy_image(a.previous)):
        raise SystemExit('previous application mismatch; no erase')
    # Wait for bank-1 loader commit until the manifest has been invalidated.
    (out/LOADER).write_bytes(loader)
    guard = identity_guard(uid)
    record['status'] = 'installation_started'
    save()
    ocd(['init','reset halt',*guard, f'dump_image pre-erase.bin {BASE:#x} {FLASH_BYTES}',
         f'verify_image before.bin {BASE:#x} bin', f'flash erase_address {META:#x} {PAGE}',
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
