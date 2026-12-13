#!/usr/bin/env python3
"""Create a deterministic public ODOM/LED kit. Private SWD enrollments stay on the robot."""
import argparse
from pathlib import Path
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED
import json

from drive_can_package import digest

ROOT = Path(__file__).resolve().parents[2]
FILES = (
    'firmware/docs/CLASSIC_CAN_MAINTENANCE.md',
    'firmware/scripts/drive_can_package.py',
    'tools/linux/central_v2_rc.py',
    'tools/linux/drive_can_update.py',
    'tools/linux/odom_feedback.py',
    'tools/linux/odom_can_update.py',
    'tools/linux/odom_can_swd.py',
    'tools/linux/led_can_update.py',
    'tools/linux/led_can_swd.py',
    'tools/odom/sensor_v2.py',
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    files = {name: (ROOT/name).read_bytes() for name in FILES}
    for folder, names in [('led-can-dev5', ('led_boot_f303.bin','led_can_f303.bin')),
                          ('odom-can-dev10', ('odom_boot_f405.bin','odom_can_f405.bin'))]:
        base = f'firmware/releases/{folder}/'
        for name in ('manifest.json','SHA256SUMS'):
            files[base+name] = (ROOT/base/name).read_bytes()
        meta = json.loads(files[base+'manifest.json'])
        for name in names:
            key = 'artifacts/'+name
            data = (ROOT/base/key).read_bytes()
            if meta['artifacts'][key] != dict(bytes=len(data),sha256=digest(data)):
                raise ValueError(f'invalid {name}')
            files[base+key] = data
    files['SHA256SUMS'] = ''.join(f'{digest(data)}  {name}\n' for name,data in files.items()).encode()
    args.output.parent.mkdir(exist_ok=True,parents=True)
    with ZipFile(args.output,'x') as archive:
        for name,data in files.items():
            info = ZipInfo('classic-can-kit/'+name)
            info.external_attr = 0o100644 << 16
            archive.writestr(info,data,compress_type=ZIP_DEFLATED)
    print(digest(args.output.read_bytes()), args.output)


if __name__ == '__main__':
    main()
