"""Compile one experiment unchanged against two source trees and host builds."""
from pathlib import Path
import argparse
import csv
import subprocess
import tempfile


def run(tree, build, *args):
    with tempfile.TemporaryDirectory() as d:
        exe = Path(d) / 'study'
        subprocess.run(['c++', '-std=c++17', '-O2', '-I', tree/'central_firmware/include',
                        '-I', tree/'firmware/include', '-I', tree/'firmware/canonical',
                        Path(__file__).with_suffix('.cpp'), tree/'firmware/canonical/central_v3_app.cpp',
                        build/'libdifferential_swerve_central_core.a', build/'libcanonical_drive.a',
                        '-o', exe], check=True)
        return list(csv.DictReader(subprocess.check_output([exe, *args], text=True).splitlines()))


def alternatives(data):
    for speed in ('0.3', '0.8', '2.0'):
        for path, label in (('1', '終端保持と協調減速'), ('10', '局所外挿')):
            for braking in (False, True):
                rows = [r for r in data if r['speed'] == speed and r['path'] == path
                        and (int(r['seed']) >= 75) == braking]
                assert len(rows) == 20 and all(r['stop'] == '0' for r in rows)
                yield [speed, label, '減速解除' if braking else '定速', len(rows),
                       *(round(max(float(r[k]) for r in rows), 3) for k in ('error', 'skew'))]


def report(data):
    for speed in ('0.3', '0.8', '2.0'):
        groups = {}
        for row in data:
            if row['speed'] != speed:
                continue
            path, width = int(row['path']), int(row['width'])
            if path == 0:
                label = f"{100*float(row['p']):g}%"
            elif path in (5, 6, 7):
                label = {5: '重複', 6: '逆順', 7: '送信失敗'}[path]
            else:
                label = ('片輪' if path == 1 else '4系') + ('5–40' if width <= 40 else
                    '50–100' if width <= 100 else '150–200')
            groups.setdefault(label, []).append(row)
        for name, rows in groups.items():
            yield [speed, name, len(rows), sum(int(row['stop']) for row in rows),
                   *(round(max(float(row[k]) for row in rows), 2) for k in ('error', 'steer', 'wheel', 'distance'))]


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    for name in ('before', 'before_build', 'after', 'after_build'):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    old, new = run(args.before, args.before_build), run(args.after, args.after_build)
    for a, b in zip(report(old), report(new), strict=True):
        assert a[:3] == b[:3]
        print('', *a[:3], *(f'{x}→{y}' for x, y in zip(a[3:], b[3:])), '', sep='|')
    comparison = run(args.after, args.after_build, '--extrapolate')
    print("\n|速度|片輪対策|直前|n|最大位置差 mm|最大輪速差 rpm|\n|---|---|---|---:|---:|---:|")
    for row in alternatives(comparison):
        print('', *row, '', sep='|')
    for r in new:
        if r['p'] == '0.01':
            assert int(r['stop']) == 0
        assert float(r['steer']) <= 2.71 and float(r['wheel']) <= 10.01, r
