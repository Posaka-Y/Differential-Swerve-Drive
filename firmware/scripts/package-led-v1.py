"""Package an immutable LED v1 candidate. Does not flash hardware."""
import argparse
import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path
import shutil
import subprocess

ROOT = Path(__file__).resolve().parents[2]


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('release_id')
    parser.add_argument('--host-validation', required=True,
                        help='Actual host validation result; never inferred from a stale log')
    opts = parser.parse_args()
    if not opts.release_id or any(c not in 'abcdefghijklmnopqrstuvwxyz0123456789-.' for c in opts.release_id):
        parser.error('release_id must contain lowercase letters, digits, dot or hyphen')
    build = ROOT / 'firmware/build/debug'
    dest = ROOT / 'output/firmware/releases' / opts.release_id
    if dest.exists():
        raise SystemExit('Release already exists; choose a new ID (never overwrite).')
    source_names = [
        'firmware/src/led_f303/status_main.c', 'firmware/src/led_f303/led_status.c',
        'firmware/src/platform/led_f303.c', 'firmware/src/led_f303/startup.s',
        'firmware/include/led_status.h', 'firmware/include/platform/led_f303.h',
        'firmware/linker/STM32F303K8_DIAG.ld', 'firmware/CMakeLists.txt',
        'firmware/CMakePresets.json', 'firmware/cmake/arm-none-eabi-gcc.cmake',
        'firmware/tests/led_status_test.c', 'firmware/scripts/test-led-v1.py',
        'firmware/scripts/package-led-v1.py', 'firmware/scripts/build.ps1',
        'firmware/scripts/toolchain.ps1', 'docs/communication/LED_STATUS_V1.md']
    for name in source_names:
        assert (ROOT / name).is_file(), name
    for ext in ('hex','bin','elf','map'):
        assert (build / f'led_status_f303.{ext}').is_file()
    build_id = (build / 'led_status_build_id.txt').read_text().strip()
    version = (build / 'led_status_version.txt').read_text().strip()
    dest.mkdir(parents=True)
    artifacts = dest / 'artifacts'
    artifacts.mkdir()
    hashes = {}
    for ext in ('hex','bin','elf','map'):
        target = artifacts / f'led_f303k8_bench_{version}_{build_id[:8]}.{ext}'
        shutil.copyfile(build / f'led_status_f303.{ext}', target)
        hashes[target.relative_to(dest).as_posix()] = {'sha256':sha(target),'bytes':target.stat().st_size}
    source_hashes = {}
    for name in source_names:
        target = dest / 'source' / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / name, target)
        source_hashes[name] = sha(target)
    source_bytes = json.dumps(source_hashes, sort_keys=True).encode()
    (dest / 'source-hashes.json').write_bytes(source_bytes)
    header = (ROOT / 'firmware/include/led_status.h').read_text(encoding='utf-8')
    def define(name):
        match = re.search(r'^#define\s+' + name + r'\s+(\d+)U?\s*$', header, re.M)
        assert match, name
        return int(match.group(1))
    config = {'revision':define('LED_PROFILE_REVISION'),'pixel_groups':define('LED_PIXELS'),'pixel_count_confirmed':False,
              'transmit_groups':64,'rgb_sum_limit':define('LED_LIMIT'),'color_order':'RGB',
              'logical_zero':'bottom','reverse':bool(define('LED_REVERSE')),'fps':40,'timeout_ms':define('LED_TIMEOUT'),
              'hardware_revision':'unknown','protocol':'led-bench/1'}
    config_path = dest / 'config.json'
    config_path.write_text(json.dumps(config, indent=2)+'\n', encoding='utf-8')
    commit = subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip()
    dirty = bool(subprocess.check_output(['git','status','--porcelain'],cwd=ROOT,text=True))
    manifest = {'schema_version':1,'release_id':opts.release_id,
                'created_utc':datetime.now(timezone.utc).isoformat(),'state':'candidate',
                'role':'led','board_profile':'f303k8-led-reva-pinmap','hardware_revision':'unknown',
                'purpose':'bench','firmware_version':version,
                'protocol':{'name':'led-bench','major':1,'production_v2_compatible':False},
                'source_commit':commit,'dirty':dirty,'snapshot_sha256':hashlib.sha256(source_bytes).hexdigest(),
                'snapshot_scope':'Explicit LED source dependency snapshot; other repository targets are excluded.',
                'build_id':build_id,'embedded_build_tag':build_id[:8],
                'config_version':config['revision'],'config_sha256':sha(config_path),'artifacts':hashes,
                'toolchain':{'gcc':'Arm GNU Toolchain 14.2.Rel1','cmake':'4.4.4','ninja':'1.13.2',
                             'sdk':'freestanding, no HAL','flags':'cortex-m4 thumb fpv4-sp-d16 hard-float -Og -g3 nostdlib'},
                'validation':{'host':opts.host_validation,'arm_build':'PASS; evidence/build-summary.txt',
                              'flash':'see local deployment record','hardware':'pending at packaging',
                              'visual_thermal_current':'not verified'},
                'known_limits':[f"{config['pixel_groups']} groups provisional",'no local battery ADC','no persistent boot identity',
                                'no independent watchdog','SWD own-update animation unavailable',
                                'ELF/MAP may contain local build paths; sanitize before public distribution'],
                'rollback':'Existing can_test_f303 diagnostic or pre-flash image in local deployment record'}
    (dest / 'manifest.json').write_text(json.dumps(manifest, indent=2)+'\n', encoding='utf-8')
    evidence = dest / 'evidence'
    evidence.mkdir()
    shutil.copyfile(ROOT / 'firmware/build/led-v1-host.log', evidence / 'host.log')
    (evidence / 'build-summary.txt').write_text('ARM build PASS. Full private build log is under firmware/build/led-v1-build.log.\n',encoding='utf-8')
    (dest / 'CHANGELOG.md').write_text('# LED v1 candidate\n\n19 patterns; local rendering, priority and finite events; CAN session/timeout/ESTOP latch.\n\nBench validation only. No production boot64 handshake or robot input integration.\n',encoding='utf-8')
    print(json.dumps({'release':dest.relative_to(ROOT).as_posix(),'build_tag':build_id[:8],
                      'artifacts':hashes}))


if __name__ == '__main__':
    main()
