#!/usr/bin/env python3
"""Guarded SWD write of a packaged drive release to ONE unit (Linux, OpenOCD).

One command replaces the hand-typed OpenOCD sequence used up to dev5:
  1. verify the release artifact against its manifest SHA256
  2. halt the RUNNING firmware and read DIP id (GPIOC IDR), DBGMCU IDCODE
     (0x469 = G474) and flash size (512KiB); abort unless DIP == --unit
  3. dump the full 512KiB flash (before.bin) BEFORE any erase
  4. reset init, write the image with verify, dump full flash again (after.bin)
  5. compare: image bytes exact, bytes after the image page untouched
     (BOOT 0x0807F000 / CALIB 0x0807F800 explicitly), then reset run
  6. write record.json next to the logs under .local/firmware/deployments/

Nothing is written when any guard fails. Motor power state is the operator's
responsibility; the script refuses to run without --motor-power-off.
"""
import argparse, hashlib, json, os, subprocess, sys, time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OCD = ROOT / '.local/toolchains/openocd'
FLASH_BASE, FLASH_SIZE = 0x08000000, 512 * 1024
BOOT_OFF, CALIB_END = 0x7F000, 0x80000
PAGE_GUARD = 4096  # covers both 2KiB (dual bank) and 4KiB (single bank) pages


def openocd(commands, log):
    env = dict(os.environ, LD_LIBRARY_PATH=str(OCD / 'usr/lib/x86_64-linux-gnu'))
    args = [str(OCD / 'usr/bin/openocd'), '-s', str(OCD / 'usr/share/openocd/scripts'),
            '-f', 'interface/stlink.cfg', '-c', 'transport select hla_swd',
            '-f', 'target/stm32g4x.cfg', '-c', 'adapter speed 1000']
    for c in commands:
        args += ['-c', c]
    r = subprocess.run(args, env=env, capture_output=True, text=True, timeout=120)
    log.write_text(r.stdout + r.stderr)
    if r.returncode:
        raise SystemExit(f'OpenOCD failed (see {log})')
    return r.stdout + r.stderr


def word(text, address):
    for line in text.splitlines():
        if line.lower().startswith(f'0x{address:08x}:'):
            return int(line.split(':')[1].split()[0], 16)
    raise SystemExit(f'Could not read 0x{address:08x}')


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--unit', type=int, choices=(1, 2, 3), required=True)
    p.add_argument('--release', required=True, help='e.g. output/firmware/releases/drive-rc-0.1.0-dev.6')
    p.add_argument('--motor-power-off', action='store_true', required=True,
                   help='operator confirms 24V motor power is off / wheels free')
    p.add_argument('--dry-run', action='store_true', help='identity + backup only, no erase/write')
    a = p.parse_args()

    release = (ROOT / a.release).resolve()
    manifest = json.loads((release / 'manifest.json').read_text())
    bins = [k for k in manifest['artifacts'] if k.endswith('.bin')]
    if len(bins) != 1:
        raise SystemExit('Release must contain exactly one .bin')
    image_path = release / bins[0]
    image = image_path.read_bytes()
    if hashlib.sha256(image).hexdigest() != manifest['artifacts'][bins[0]]['sha256']:
        raise SystemExit('Artifact SHA256 does not match manifest')
    if len(image) > BOOT_OFF - PAGE_GUARD:
        raise SystemExit('Image would reach the BOOT/CALIB pages')

    out = ROOT / '.local/firmware/deployments' / f"{datetime.now():%Y-%m-%d}_canable-rc-id{a.unit}" / f"{datetime.now():%H%M%S}"
    out.mkdir(parents=True)
    before, after = out / 'before.bin', out / 'after.bin'

    # Halt (not reset) so the running firmware's GPIO pull-up config is valid for DIP.
    text = openocd(['init', 'halt', 'mdw 0x48000810', 'mdw 0xe0042000', 'mdh 0x1fff75e0',
                    f'dump_image {before} 0x{FLASH_BASE:08x} {FLASH_SIZE}', 'resume', 'shutdown'],
                   out / 'identity-backup.log')
    dip = (~(word(text, 0x48000810) >> 6)) & 7
    idcode = word(text, 0xe0042000) & 0xfff
    size_kib = word(text, 0x1fff75e0) & 0xffff
    identity = dict(dip_unit=dip, idcode=hex(idcode), flash_kib=size_kib)
    print(json.dumps(identity))
    if idcode != 0x469 or size_kib != 512:
        raise SystemExit('Not an STM32G474 with 512KiB flash; nothing written')
    if dip != a.unit:
        raise SystemExit(f'DIP reads ID{dip}, expected ID{a.unit}; nothing written (check ST-Link cable)')
    if before.stat().st_size != FLASH_SIZE:
        raise SystemExit('Incomplete backup; nothing written')
    record = dict(unit=a.unit, release=release.name, tag=manifest['embedded_build_tag'],
                  image_sha256=manifest['artifacts'][bins[0]]['sha256'], identity=identity,
                  before_sha256=hashlib.sha256(before.read_bytes()).hexdigest(), backup=str(out.relative_to(ROOT)))
    if a.dry_run:
        record['written'] = False
        (out / 'record.json').write_text(json.dumps(record, indent=2) + '\n')
        print(f'dry run: backup only -> {out.relative_to(ROOT)}')
        return

    openocd(['init', 'reset init', f'flash write_image erase {image_path} 0x{FLASH_BASE:08x} bin',
             f'verify_image {image_path} 0x{FLASH_BASE:08x} bin',
             f'dump_image {after} 0x{FLASH_BASE:08x} {FLASH_SIZE}', 'reset run', 'shutdown'],
            out / 'write.log')
    old, new = before.read_bytes(), after.read_bytes()
    n = len(image)
    page_end = (n + PAGE_GUARD - 1) // PAGE_GUARD * PAGE_GUARD
    checks = dict(
        image_equal=new[:n] == image,
        page_tail_erased_or_unchanged=all(x == 0xFF or x == y for x, y in zip(new[n:page_end], old[n:page_end])),
        outside_image_unchanged=new[page_end:] == old[page_end:],
        boot_calib_unchanged=new[BOOT_OFF:CALIB_END] == old[BOOT_OFF:CALIB_END])
    record.update(written=True, checks=checks, after_sha256=hashlib.sha256(new).hexdigest(),
                  execution='reset run; confirm HELLO tag/boot over CAN')
    (out / 'record.json').write_text(json.dumps(record, indent=2) + '\n')
    print(json.dumps(checks))
    if not all(checks.values()):
        raise SystemExit(f'READBACK MISMATCH - restore from {before} before running motors')
    print(f'ID{a.unit} <- {release.name} ({record["tag"]}) OK; record {out.relative_to(ROOT)}/record.json')


if __name__ == '__main__':
    main()
