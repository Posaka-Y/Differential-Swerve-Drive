"""Immutable release of the finite drive jog target; no hardware operations."""
from pathlib import Path
from datetime import datetime, timezone
import hashlib
import json
import re
import shutil
import subprocess

root = Path(__file__).resolve().parents[2]


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def main():
    build = root/'firmware/build/debug'
    dest = root/'output/firmware/releases/drive-jog-0.1.0-dev.1'
    if dest.exists():
        raise SystemExit('Release exists; never overwrite')
    cmake = (root/'firmware/CMakeLists.txt').read_text(encoding='utf-8-sig')
    names = re.search(r'set\(JOG_SOURCES ([^)]+)\)', cmake).group(1).split()
    sources = {'firmware/'+n for n in names}
    sources.update(p.relative_to(root).as_posix() for p in (root/'firmware/include').rglob('*.h'))
    sources.update(('firmware/CMakeLists.txt', 'firmware/CMakePresets.json',
        'firmware/cmake/arm-none-eabi-gcc.cmake', 'firmware/linker/STM32G474RE_JIG.ld',
        'firmware/scripts/build.ps1', 'firmware/scripts/toolchain.ps1',
        'firmware/scripts/package-drive-jog.py', 'firmware/scripts/test-drive-jog.py',
        'docs/communication/DRIVE_JOG_V1.md', 'docs/communication/DATA_MODEL_V2.md',
        'docs/communication/schemas/protocol-v2.json'))
    tag = (build/'drive_jog_build_id.txt').read_text().strip()
    dest.mkdir(parents=True)
    (dest/'artifacts').mkdir()
    artifacts, snapshot = {}, {}
    for ext in ('elf', 'hex', 'bin', 'map'):
        p = dest/'artifacts'/f'drive_g474re_jog_0.1.0-dev.1_{tag[:8]}.{ext}'
        shutil.copyfile(build/f'drive_jog_g474.{ext}', p)
        artifacts[p.relative_to(dest).as_posix()] = dict(sha256=sha(p), bytes=p.stat().st_size)
    for name in sorted(sources):
        p = dest/'source'/name
        p.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(root/name, p)
        snapshot[name] = sha(p)
    sb = json.dumps(snapshot, sort_keys=True).encode()
    (dest/'source-hashes.json').write_bytes(sb)
    header = (root/'firmware/include/control/drive_jog.h').read_text()
    constants = {name: int(re.search(name+r'\s*=\s*(\d+)', header).group(1))
                 for name in ('JOG_MAX_CURRENT', 'JOG_MAX_MS', 'JOG_LEASE_MS')}
    config = dict(revision=1, role='drive', board_profile='g474re-carrier-jog',
        hardware_revision='unknown', constants=constants,
        can_nominal=1000000, can_data=2000000, BRS=True, one_shot_per_boot=True,
        rotor_speed_guard=760, angle_guard_counts=114, motor_feedback_ms=20,
        amt_fresh_ms=10, max_temperature_c=60, watchdog='LSI/4 reload799 nominal100ms',
        boot_journal='0x0807F000 2KiB', calibration='0x0807F800 2KiB preserved, no save RPC')
    cp = dest/'config.json'
    cp.write_text(json.dumps(config, indent=2)+'\n', encoding='utf-8')
    manifest = dict(schema_version=1, release_id=dest.name, role='drive', purpose='bench',
        firmware_version='0.1.0-dev.1', hardware_profile=config['board_profile'],
        hardware_revision='unknown', state='candidate', created_utc=datetime.now(timezone.utc).isoformat(),
        source_commit=subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=root, text=True).strip(),
        dirty=True, snapshot_sha256=hashlib.sha256(sb).hexdigest(), build_id=tag,
        embedded_build_tag=tag[:8], config_version=1, config_sha256=sha(cp),
        protocol=dict(state='drive-can/2 layout', bench='drive-jog/1; no production epoch'),
        artifacts=artifacts, toolchain=dict(gcc='14.2.Rel1', cmake='4.4.4', ninja='1.13.2',
        flags='cortex-m4 thumb fpv4-sp-d16 hard-float -Og -g3 nostdlib'),
        validation=dict(build='PASS; GNU-stack linker warning', selftest='pending',
                        write_verify='pending', motion='pending', review='pending'),
        limits=['Finite current jog only; no closed-loop trajectory/production handshake',
                'No physical stop-time or watchdog timing measurement',
                'No power/contactor control', 'ELF/MAP may contain local paths; sanitize before public release'])
    (dest/'manifest.json').write_text(json.dumps(manifest, indent=2)+'\n', encoding='utf-8')
    (dest/'CHANGELOG.md').write_text('# Finite drive jog\n\nOne-shot wheel/steer current pulses with current/time/freshness/speed/angle guards and IWDG. Existing monitor and saved zero preserved. Not production firmware.\n', encoding='utf-8')
    print(json.dumps(dict(release=dest.relative_to(root).as_posix(), tag=tag[:8], artifacts=artifacts)))


if __name__ == '__main__':
    main()
