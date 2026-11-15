"""Immutable release of the shared closed-loop drive target; no hardware operations."""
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
    version=(build/'drive_closed_version.txt').read_text().strip()
    dest=root/'output/firmware/releases'/f'drive-closed-{version}'
    if dest.exists():
        raise SystemExit('Release exists; never overwrite')
    cmake = (root/'firmware/CMakeLists.txt').read_text(encoding='utf-8-sig')
    names = re.search(r'set\(CLOSED_SOURCES ([^)]+)\)', cmake).group(1).split()
    sources = {'firmware/'+n for n in names}
    sources.update(p.relative_to(root).as_posix() for p in (root/'firmware/include').rglob('*.h'))
    sources.update(('firmware/CMakeLists.txt', 'firmware/CMakePresets.json',
        'firmware/cmake/arm-none-eabi-gcc.cmake', 'firmware/linker/STM32G474RE_JIG.ld',
        'firmware/scripts/build.ps1', 'firmware/scripts/toolchain.ps1',
        'firmware/scripts/package-drive-closed.py', 'firmware/scripts/test-drive-closed.py',
        'firmware/scripts/analyze-drive-closed.py', 'firmware/scripts/analyze-drive-program.py', 'firmware/scripts/drive_dataset.py', 'firmware/scripts/export-drive-dataset.py',
        'docs/communication/DRIVE_IDENT_DATASET_V1.md', 'docs/communication/DRIVE_CLOSED_BENCH_V1.md', 'docs/communication/DATA_MODEL_V2.md',
        'docs/communication/schemas/protocol-v2.json'))
    tag = (build/'drive_closed_build_id.txt').read_text().strip()
    dest.mkdir(parents=True)
    (dest/'artifacts').mkdir()
    artifacts, snapshot = {}, {}
    for ext in ('elf', 'hex', 'bin', 'map'):
        p = dest/'artifacts'/f'drive_g474re_closed_{version}_{tag[:8]}.{ext}'
        shutil.copyfile(build/f'drive_closed_g474.{ext}', p)
        artifacts[p.relative_to(dest).as_posix()] = dict(sha256=sha(p), bytes=p.stat().st_size)
    for name in sorted(sources):
        p = dest/'source'/name
        p.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(root/name, p)
        snapshot[name] = sha(p)
    sb = json.dumps(snapshot, sort_keys=True).encode()
    (dest/'source-hashes.json').write_bytes(sb)
    defaults = (root/'firmware/src/config/unit_control_defaults.c').read_text()
    values = {k: float(v) for k,v in re.findall(r'\.(\w+)\s*=\s*([-\d.]+)f', defaults)}
    assert len(values)==30 and values['current_limit']==4000
    config = dict(revision=2, role='drive', board_profile='g474re-carrier-closed-bench',
        hardware_revision='unknown', shared_defaults=values, can_nominal=1000000,
        can_data=2000000, BRS=True, central_auto_retransmit=True, c620_auto_retransmit=False,
        info_retry_ms=1, one_shot_per_boot=True, max_duration_ms=90000,
        identification_hz=200, timestamp_resolution_us=1000, default_profile=11, position_friction_gain=0, mechanical_condition="user repaired periodic snag", profiles={'0':'legacy step + shared defaults','1':'quintic FF + shared defaults','2':'profile1 + brakeKp2/decelFF2.5','3':'profile2 + driveKi100','4':'profile2 + driveKi50/floor0','5':'profile1 + driveKi100','6':'profile5 + decelFF1.0','7':'profile6 + brakeKp1.5','8':'quintic/decelFF1/driveP60Ki50/floor0','9':'profile8 + driveKi100','10':'profile9 + driveP90','11':'scheduledP90..60/Ki100..50 versus reference0..30rpm; quintic/decelFF1/floor0'},
        steer_profile={'velocity_deg_s':360,'acceleration_deg_s2':2250}, wheel_profile={'velocity_rpm_s':300,'acceleration_rpm_s2':1500},
        wheel_limit_rpm=600, steer_delta_limit_deg=90, lease_ms=150,
        rotor_speed_guard=6000, motor_feedback_ms=20, amt_fresh_ms=10,
        watchdog='LSI/4 reload799 nominal100ms',
        boot_journal='0x0807F000 2KiB', calibration='0x0807F800 2KiB; boot-bound JG1 ARM/COMMIT, 200ms stable window; 1 save/boot; motion locked until reset')
    cp = dest/'config.json'
    cp.write_text(json.dumps(config, indent=2)+'\n', encoding='utf-8')
    manifest = dict(schema_version=1, release_id=dest.name, role='drive', purpose='bench',
        firmware_version=version, hardware_profile=config['board_profile'],
        hardware_revision='unknown', state='candidate', created_utc=datetime.now(timezone.utc).isoformat(),
        source_commit=subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=root, text=True).strip(),
        dirty=True, snapshot_sha256=hashlib.sha256(sb).hexdigest(), build_id=tag,
        embedded_build_tag=tag[:8], config_version=config['revision'], config_sha256=sha(cp),
        protocol=dict(state='drive-can/2 layout', bench='drive-closed/1; no production epoch', identification='drive-ident/1 FD64byte200Hz'),
        artifacts=artifacts, toolchain=dict(gcc=subprocess.check_output(['arm-none-eabi-gcc', '--version'], text=True).splitlines()[0],
        cmake=subprocess.check_output(['cmake', '--version'], text=True).splitlines()[0],
        ninja=subprocess.check_output(['ninja', '--version'], text=True).strip(),
        flags='cortex-m4 thumb fpv4-sp-d16 hard-float -Og -g3 nostdlib'),
        validation=dict(build='PASS; GNU-stack linker warning', selftest='pending',
                        write_verify='pending', motion='pending', review='pending'),
        limits=['Finite bench with quintic profiles/FF, tunable controller candidates; no production epoch handshake',
                'No physical stop-time or watchdog timing measurement',
                'No power/contactor control', 'ELF/MAP may contain local paths; sanitize before public release'])
    (dest/'manifest.json').write_text(json.dumps(manifest, indent=2)+'\n', encoding='utf-8')
    (dest/'CHANGELOG.md').write_text('# Continuous drive bench\n\nQuintic profiles, continuous gain schedule, bounded live target updates within a fixed90s deadline, FD carrier adapter and IWDG. Existing monitor and saved zero preserved. Boot-bound jig zero ARM/COMMIT supported; calibration locks motion until MCU reset. Not production firmware.\n', encoding='utf-8')
    print(json.dumps(dict(release=dest.relative_to(root).as_posix(), tag=tag[:8], artifacts=artifacts)))


if __name__ == '__main__':
    main()
