#!/usr/bin/env python3
"""Append per-step metrics of converted floated runs to a JSONL ledger for sim fitting.

    python3 tools/linux/float_dataset.py RUN_DIR... [--out .local/firmware/datasets/float_runs.jsonl]

RUN_DIR needs manual.jsonl and converted/ (tools/linux/runlog.py convert).
Already recorded runs are skipped. Wheel speed comes from STATE (~70 Hz), current
commands from DIAG (~10 Hz), so short launch pulses are usually missed there.
"""
import argparse
import csv
import gzip
import json
from pathlib import Path
from statistics import mean


def load(path, column):
    with gzip.open(path, 'rt') as f:
        return [(float(r['t_host']), float(r[column])) for r in csv.DictReader(f) if r[column]]


def window(samples, start, a, b):
    return [(t - start, v) for t, v in samples if a <= t - start < b]


def drive_step(run, unit, step):
    start, rpm, seconds = step['t'], step['rpm'], step['seconds']
    sig = run / 'converted/signals'
    speed = window(load(sig / f'u{unit}_state.csv.gz', 'wheel_body_rpm'), start, 0, seconds)
    raw = window(load(sig / f'u{unit}_diag.csv.gz', 'drive_mode_cmd_raw'), start, 1, seconds)
    s = 1 if rpm > 0 else -1
    peak_t, peak = max(((t, s * v) for t, v in speed), key=lambda p: p[1])
    tail = [s * v for t, v in speed if t >= seconds - 1]
    return dict(rise_5rpm_s=round(next((t for t, v in speed if s * v >= 5), -1), 3),
                peak_rpm=round(peak, 2), peak_at_s=round(peak_t, 3),
                mean_0p5_1p5_rpm=round(mean(s * v for t, v in speed if .5 <= t <= 1.5), 2),
                last_1s_rpm=round(mean(tail), 2), cmd_raw_abs_after_1s=round(mean(abs(v) for _, v in raw), 1))


def steer_step(run, unit, step):
    start, seconds = step['t'], step['seconds']
    sig = run / 'converted/signals'
    angle = window(load(sig / f'u{unit}_state.csv.gz', 'steer_deg'), start, 0, seconds)
    wheel = window(load(sig / f'u{unit}_state.csv.gz', 'wheel_body_rpm'), start, 0, seconds)
    final = mean(v for _, v in angle[-10:])
    sign = 1 if final >= angle[0][1] else -1
    return dict(settle_1deg_s=round(max((t for t, v in angle if abs(v - final) > 1), default=0), 3),
                overshoot_deg=round(max(sign * (v - final) for _, v in angle), 2),
                step_deg=round(final - angle[0][1], 1), coupling_rpm=round(max(abs(v) for _, v in wheel), 2))


def rows(run):
    # run_config.json (optional, beside manual.jsonl): body configuration such as
    # "上半身なし", contact, polarity. A run marked invalid is refused.
    config = json.loads((run / 'run_config.json').read_text()) if (run / 'run_config.json').exists() else {}
    if config.get('valid_for_identification') is False:
        raise ValueError(f'{run.name}: run_config marks it invalid ({config.get("reason")})')
    tags = {k: config[k] for k in ('configuration', 'contact', 'drive_polarity') if k in config}
    events = [json.loads(line) for line in (run / 'converted/events.jsonl').open()]
    waiting = next(e for e in events if e.get('event') == 'manual_waiting_for_options')
    steps = [e for e in events if e.get('event') == 'float_step' and e['kind'] in ('drive', 'steer')]
    for n, step in enumerate(steps):
        for unit in (1, 2, 3):
            metric = (drive_step if step['kind'] == 'drive' else steer_step)(run, unit, step)
            yield dict(run=run.name, drive_tag=waiting.get('drive_tag'), step=n, unit=unit, kind=step['kind'],
                       target=step['rpm'] if step['kind'] == 'drive' else step['deg'], **metric, **tags)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('runs', nargs='+', type=Path)
    p.add_argument('--out', type=Path, default=Path('.local/firmware/datasets/float_runs.jsonl'))
    a = p.parse_args()
    a.out.parent.mkdir(parents=True, exist_ok=True)
    known = {json.loads(line)['run'] for line in a.out.open()} if a.out.exists() else set()
    with a.out.open('a') as f:
        for run in a.runs:
            if run.name in known:
                print(f'{run.name}: already recorded')
                continue
            data = list(rows(run))
            f.writelines(json.dumps(r, ensure_ascii=False) + '\n' for r in data)
            print(f'{run.name}: {len(data)} rows')


if __name__ == '__main__':
    main()
