#!/usr/bin/env python3
"""Build a reproducible dev16 mini PC kit from an explicit public file list."""
import argparse
import json
from pathlib import Path
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

from drive_can_package import digest, load

ROOT = Path(__file__).resolve().parents[2]
RELEASE = 'firmware/releases/drive-can-maintenance-dev16'
PREVIOUS = 'firmware/releases/drive-rc-steer-ff-20261210'
FILES = (
    'firmware/docs/DRIVE_CAN_MAINTENANCE.md',
    'firmware/scripts/drive_can_package.py',
    'firmware/scripts/install-drive-can-loader.py',
    'tools/linux/central_v2_rc.py',
    'tools/linux/drive_can_update.py',
    'tools/linux/odom_feedback.py',
    'tools/odom/sensor_v2.py',
    f'{RELEASE}/manifest.json',
    f'{RELEASE}/CHANGELOG.md',
    f'{RELEASE}/SHA256SUMS',
    f'{RELEASE}/evidence/RESULTS.md',
    f'{RELEASE}/artifacts/drive_boot_g474.bin',
    f'{RELEASE}/artifacts/drive_rc_g474.bin',
    f'{PREVIOUS}/manifest.json',
    f'{PREVIOUS}/artifacts/drive_rc_g474.bin',
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    load(ROOT/RELEASE)
    old = json.loads((ROOT/PREVIOUS/'manifest.json').read_text())
    name = 'artifacts/drive_rc_g474.bin'
    if digest((ROOT/PREVIOUS/name).read_bytes()) != old['artifacts'][name]['sha256']:
        raise ValueError('previous release does not match')
    files = {name: (ROOT/name).read_bytes() for name in FILES}
    files['SHA256SUMS'] = ''.join(f'{digest(data)}  {name}\n' for name, data in files.items()).encode()
    args.output.parent.mkdir(exist_ok=True, parents=True)
    with ZipFile(args.output, 'x') as archive:
        for name, data in files.items():
            info = ZipInfo('drive-can-kit/' + name)
            info.external_attr = 0o100644 << 16
            archive.writestr(info, data, compress_type=ZIP_DEFLATED)
    print(digest(args.output.read_bytes()), args.output)


if __name__ == '__main__':
    main()
