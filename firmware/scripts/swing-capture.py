"""ST-Link SRAM logger control. Never sends motor commands or writes Flash."""
import argparse
import csv
import hashlib
import json
import re
import shutil
import struct
import subprocess
import tempfile
import time
from pathlib import Path

CONTROL = 0x20000100
FIELDS = 'magic version command state count capacity period_us limit missed build_tag record_bytes r0 r1 r2 r3 r4'.split()
RECORD = struct.Struct('<QQ3q7hHII')


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('action', choices=['info', 'start', 'stop', 'fetch'])
    ap.add_argument('--serial', required=True, help='ST-Link serial, not COM port')
    ap.add_argument('--programmer', default=shutil.which('STM32_Programmer_CLI'))
    ap.add_argument('--elf', type=Path, default=Path('firmware/build/debug/odom_swing_f405.elf'))
    ap.add_argument('--hz', type=int, choices=[25, 50], default=50)
    ap.add_argument('--seconds', type=float, default=30)
    ap.add_argument('--output', type=Path)
    ap.add_argument('--event-json', type=Path, help='Save host timing bracket for start/stop')
    a = ap.parse_args()
    if not a.programmer:
        ap.error('STM32_Programmer_CLI unavailable; use swing-capture.ps1')

    def call(*args):
        result = subprocess.run([a.programmer, '-c', 'port=SWD', 'mode=HOTPLUG', 'freq=1000',
                                 f'sn={a.serial}', *map(str, args)], capture_output=True, timeout=60)
        text = result.stdout.decode(errors='replace') + result.stderr.decode(errors='replace')
        if result.returncode or 'Error:' in text or 'Device ID   : 0x413' not in text:
            raise RuntimeError(text)
        return text

    def header():
        text = call('-r32', hex(CONTROL), '64')
        words = []
        for line in text.splitlines():
            match = re.match(r'^0x200001[0-3]0\s*:\s*(.*)', line)
            if match:
                words.extend(int(x, 16) for x in match[1].split())
        if len(words) != 16 or words[0] != 0x31475753 or words[1] != 1 or words[10] != 64:
            raise RuntimeError('Swing logger v1 not detected; refusing SRAM writes')
        h = dict(zip(FIELDS, words))
        if h['count'] > h['capacity'] or h['capacity'] != 1700:
            raise RuntimeError('Invalid logger header')
        return h

    h = header()
    if a.event_json and a.event_json.exists():
        raise RuntimeError('Event file already exists; choose a new filename')
    if a.action == 'start':
        count = round(a.seconds*a.hz)
        if not 1 <= count <= h['capacity']:
            ap.error(f'Capture must fit 1..{h["capacity"]} records')
        if h['state'] == 1:
            raise RuntimeError('Already recording; stop/fetch first')
        call('-w32', hex(CONTROL+24), hex(1000000//a.hz), hex(count))
        call('-w32', hex(CONTROL+8), '0x0')
        before_perf = time.perf_counter_ns()
        before_unix = time.time_ns()
        call('-w32', hex(CONTROL+8), '0x1')
        after_perf = time.perf_counter_ns()
        after_unix = time.time_ns()
        time.sleep(.05)
        h = header()
        if h['state'] != 1:
            raise RuntimeError(f'Capture did not start: {h}')
        h.update(host_start_before_perf_ns=before_perf, host_start_after_perf_ns=after_perf,
                 host_start_before_unix_ns=before_unix, host_start_after_unix_ns=after_unix,
                 timing_note='Command consumption lies within this host bracket; not exact clock synchronization')
    elif a.action == 'stop':
        call('-w32', hex(CONTROL+8), '0x2')
        time.sleep(.05)
        h = header()
    elif a.action == 'fetch':
        if h['state'] != 2 or not h['count']:
            raise RuntimeError('Capture must be completed/stopped before fetch')
        if not a.output:
            ap.error('--output directory required')
        # Resolve symbol from the exact ELF and guard embedded build tag.
        nm = shutil.which('arm-none-eabi-nm')
        if not nm:
            raise RuntimeError('arm-none-eabi-nm required')
        elf = a.elf.resolve()
        symbols = subprocess.check_output([nm, '-n', elf.name], cwd=elf.parent, text=True)
        found = re.search(r'^([0-9a-fA-F]+) [Bb] swing_records$', symbols, re.M)
        tag_path = elf.parent/'odom_swing_build_id.txt'
        if not found or int(tag_path.read_text().strip()[:8], 16) != h['build_tag']:
            raise RuntimeError('ELF/build tag mismatch')
        address = int(found[1], 16)
        if address < CONTROL+64 or address+h['count']*64 > 0x20020000:
            raise RuntimeError('Invalid record address')
        a.output.mkdir(parents=True, exist_ok=False)
        # ASCII temporary path avoids vendor CLI Unicode filename handling.
        with tempfile.TemporaryDirectory(prefix='swing-') as tmp:
            binary = Path(tmp)/'capture.bin'
            call('-u', hex(address), h['count']*64, binary)
            raw = binary.read_bytes()
        after = header()
        for key in ['state', 'count', 'build_tag']:
            if after[key] != h[key]:
                raise RuntimeError('Capture changed while downloading')
        if len(raw) != h['count']*64:
            raise RuntimeError('Truncated download')
        (a.output/'records.bin').write_bytes(raw)
        h.update(record_address=hex(address), stlink_serial=a.serial,
                 host_fetch_unix_ns=time.time_ns(), sha256=hashlib.sha256(raw).hexdigest(),
                 note='Host fetch time is NOT capture time; motor clock synchronization pending')
        (a.output/'header.json').write_text(json.dumps(h, indent=2)+'\n')
        with (a.output/'samples.csv').open('w', newline='') as f:
            writer = csv.writer(f)
            writer.writerow(['encoder_us', 'imu_us', 'count_J4', 'count_J5', 'count_J6',
                             'temperature_raw', 'ax_raw', 'ay_raw', 'az_raw',
                             'gx_raw', 'gy_raw', 'gz_raw', 'flags', 'imu_sequence', 'reserved'])
            writer.writerows(RECORD.iter_unpack(raw))
    if a.event_json:
        a.event_json.parent.mkdir(parents=True, exist_ok=True)
        with a.event_json.open('x') as f:
            json.dump(h, f, indent=2)
    print(json.dumps(h, indent=2))


if __name__ == '__main__':
    main()
