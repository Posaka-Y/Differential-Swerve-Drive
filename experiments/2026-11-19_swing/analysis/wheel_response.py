"""Diagnostic rolling-response windows during gyro-observed swing motion.

Assumed geometry and nominal encoder scale are used, not fitted. Gyro bias comes
from an independent stationary capture. Low response is not proof of a roller
transition, slip, wheel lift or encoder failure. No motor/MCU clock fit is needed:
encoder_us and imu_us share the MCU clock. Linear gyro interpolation and 100ms
window boundaries affect reported events. Thresholds are diagnostic, not an
acceptance criterion. Time/angle are relative to each sensor recording start.
"""
import argparse
import csv
import json
import math
from pathlib import Path
import numpy as np

BASE = Path(__file__).resolve().parents[1]


def read(directory):
    with (directory/'samples.csv').open() as handle:
        return list(csv.DictReader(handle))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--tags', nargs='+', required=True)
    p.add_argument('--static', default='r400a-S0-01')
    p.add_argument('--static-skip-seconds', type=float, default=0)
    p.add_argument('--output', type=Path, required=True)
    a = p.parse_args()
    s0 = read(BASE/'raw'/('sensor-'+a.static))
    if not math.isfinite(a.static_skip_seconds) or a.static_skip_seconds < 0:
        p.error('Invalid stationary skip')
    start = int(s0[0]['encoder_us'])
    s0 = [r for r in s0 if (int(r['encoder_us'])-start)/1e6 >= a.static_skip_seconds]
    if not s0:
        raise ValueError('No stationary samples remain')
    bias = float(np.mean([int(r['gz_raw'])*2000/32768 for r in s0]))
    results = []
    for tag in a.tags:
        batch = BASE/'raw'/('batch-'+tag)
        geometry = json.loads((batch/'geometry.json').read_text())
        mm_count = geometry['wheel_diameter_design_mm']*math.pi/geometry['counts_per_wheel_revolution_design']
        for directory in sorted((BASE/'raw').glob('sensor-'+tag+'-*')):
            label = directory.name.removeprefix('sensor-')
            motor = BASE/'raw'/('motor-'+label)/'motor.jsonl'
            if not motor.exists() or not (directory/'samples.csv').exists():
                continue
            rows = read(directory)
            if len(rows) < 6:
                continue
            t = np.array([int(r['encoder_us']) for r in rows], dtype=float)/1e6
            imu_t, indices = np.unique([int(r['imu_us']) for r in rows], return_index=True)
            gz = np.array([int(rows[i]['gz_raw'])*2000/32768 for i in indices])
            rate = np.interp(t, imu_t/1e6, -(gz-bias)*math.pi/180)
            angle = np.r_[0., np.cumsum(np.diff(t)*(rate[:-1]+rate[1:])/2)]
            flags = np.array([int(r['flags']) for r in rows])
            events = [json.loads(line) for line in motor.read_text().splitlines()]
            result = dict(label=label, sequence_complete=any(e.get('result')=='sequence_complete' for e in events), wheels={})
            for j in ('J4', 'J5', 'J6'):
                counts = np.array([int(r['count_'+j]) for r in rows], dtype=np.int64)
                lever = geometry['projected_rotation_lever_arm_magnitude_mm'][j]
                windows = []
                # Non-overlapping five-interval (~100ms) windows at nominal 50Hz.
                for i in range(0, len(rows)-5, 5):
                    end = i+5
                    dt = t[end]-t[i]
                    if not .09 <= dt <= .11 or np.any(flags[i:end+1] != 1):
                        continue
                    r = rate[i:end+1]
                    if not (np.all(r > .03) or np.all(r < -.03)):
                        continue
                    expected = abs(angle[end]-angle[i])*lever/mm_count
                    observed = int(np.abs(np.diff(counts[i:end+1])).sum())
                    windows.append(dict(start_s=float(t[i]-t[0]), end_s=float(t[end]-t[0]),
                                        gyro_angle_deg=float(np.degrees(angle[i])), direction=int(np.sign(r.mean())),
                                        gyro_expected_counts=float(expected), observed_count_travel=observed,
                                        response_ratio=float(observed/expected)))
                low = [w for w in windows if w['response_ratio'] < .25]
                near_zero = [w for w in windows if w['observed_count_travel'] <= 2]
                ratios = [w['response_ratio'] for w in windows]
                result['wheels'][j] = dict(active_windows=len(windows), low_response_windows=len(low),
                                          near_zero_windows=len(near_zero),
                                          response_ratio_p10_p50_p90=np.percentile(ratios, [10,50,90]).tolist() if ratios else None,
                                          low_response_events=low)
            results.append(result)
    report = dict(method=__doc__, stationary_bias_sensor_z_degps=bias, static_bias_skip_seconds=a.static_skip_seconds,
                  thresholds=dict(window_intervals=5, minimum_abs_gyro_radps=.03, low_response_ratio=.25, near_zero_count_travel=2),
                  trials=results)
    with a.output.open('x', encoding='utf-8') as handle:
        json.dump(report, handle, ensure_ascii=False, indent=2)
    for r in results:
        print(r['label'], 'complete', r['sequence_complete'], {j: (v['low_response_windows'], v['active_windows']) for j,v in r['wheels'].items()})


if __name__ == '__main__':
    main()
