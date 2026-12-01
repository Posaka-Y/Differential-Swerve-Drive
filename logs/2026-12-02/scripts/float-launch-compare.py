import csv
import gzip
import json
from pathlib import Path
from statistics import mean
import sys

for directory in sys.argv[1:]:
    run = Path(directory)
    print(run.name)
    with (run / 'converted/events.jsonl').open() as stream:
        events = [json.loads(line) for line in stream]
    power = next(event['t'] for event in events if event.get('event') == 'manual_power_requested')
    for step in (event for event in events if event.get('event') == 'float_step' and event['kind'] == 'drive'):
        start = step['t']
        print(f"{step['rpm']:+g} rpm, Options to step {start - power:.3f} s")
        for unit in (1, 2, 3):
            values = []
            for series, field in (
                ('cmd', 'wheel_body_rpm'), ('state', 'wheel_body_rpm'), ('diag', 'drive_mode_cmd_raw')
            ):
                with gzip.open(run / 'converted/signals' / f'u{unit}_{series}.csv.gz', 'rt') as stream:
                    samples = [(float(row['t_host']) - start, abs(float(row[field])))
                               for row in csv.DictReader(stream) if row[field]]
                window = [value for elapsed, value in samples if .5 <= elapsed <= 1.5]
                peak = max((value for elapsed, value in samples if 0 <= elapsed < step['seconds']), default=None)
                values.append((round(mean(window), 2) if window else None, round(peak, 2) if peak is not None else None))
            print(f'ID{unit}: (avg 0.5–1.5 s, peak) cmd, rpm, raw = {values}')
