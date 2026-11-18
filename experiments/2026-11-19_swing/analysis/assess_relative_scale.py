"""Fit wheel/gyro relative scale on B only, assess unchanged scale on held-out E.

Gyro is a comparison channel, not independently calibrated truth. Diameter/PPR,
projected lever, mounting and slip remain confounded. Ratios are not firmware
calibration factors. No fitted time shift, smoothing or E coefficient estimation.
Each recording starts at zero wheel displacement and zero integrated gyro angle.
All valid samples (including dwells) are used. Bias uses independent S0 only.
"""
import argparse
import csv
import json
import math
from pathlib import Path
import numpy as np

BASE = Path(__file__).resolve().parents[1]


def read(path):
    with path.open() as handle:
        return list(csv.DictReader(handle))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--tag', required=True)
    p.add_argument('--static-skip-seconds', type=float, default=0)
    p.add_argument('--output', type=Path, required=True)
    a = p.parse_args()
    if not math.isfinite(a.static_skip_seconds) or a.static_skip_seconds < 0:
        p.error('Invalid stationary skip')
    raw = BASE/'raw'
    g = json.loads((raw/('batch-'+a.tag)/'geometry.json').read_text())
    static = read(raw/('sensor-'+a.tag+'-S0-01')/'samples.csv')
    start = int(static[0]['encoder_us'])
    static = [r for r in static if (int(r['encoder_us'])-start)/1e6 >= a.static_skip_seconds]
    if len(static) < 100:
        raise ValueError('Too few independent stationary samples')
    if any(max(int(r['count_'+j]) for r in static) != min(int(r['count_'+j]) for r in static) for j in ('J4','J5','J6')):
        raise ValueError('Selected stationary window has wheel movement')
    bias = np.mean([int(r['gz_raw'])*2000/32768 for r in static])
    groups = {'B': [], 'E': []}
    names = ('J4','J5','J6','pair')
    mm_count = math.pi*g['wheel_diameter_design_mm']/g['counts_per_wheel_revolution_design']
    for group in groups:
        for directory in sorted(raw.glob('sensor-'+a.tag+'-'+group+'-*')):
            label = directory.name.removeprefix('sensor-')
            events = [json.loads(line) for line in (raw/('motor-'+label)/'motor.jsonl').read_text().splitlines()]
            if not any(e.get('result') == 'sequence_complete' for e in events):
                continue
            rows = read(directory/'samples.csv')
            if any(int(r['flags']) != 1 for r in rows):
                raise ValueError('Sensor validity failed: '+label)
            t = np.array([int(r['encoder_us']) for r in rows], dtype=float)/1e6
            imu_t, idx = np.unique([int(r['imu_us']) for r in rows], return_index=True)
            gyro = -(np.array([int(rows[i]['gz_raw'])*2000/32768 for i in idx])-bias)
            rate = np.interp(t, imu_t/1e6, gyro)
            angle = np.r_[0., np.cumsum(np.diff(t)*(rate[:-1]+rate[1:])/2)]
            c = np.array([[int(r['count_'+j]) for j in names[:3]] for r in rows], dtype=np.int64)
            c = c-c[0]
            wheels = np.degrees(-c*mm_count/np.array([g['projected_rotation_lever_arm_magnitude_mm'][j] for j in names[:3]]))
            pair = np.degrees(-(c[:,1]+c[:,2])*mm_count/g['left_right_wheel_spacing_mm'])
            groups[group].append((label, angle, np.column_stack((wheels,pair))))
    if any(len(v) < 2 for v in groups.values()):
        raise ValueError('At least two complete B and E trials required')
    slopes = sum(np.sum(x[:,None]*y,axis=0) for _,x,y in groups['B']) / sum(np.sum(x*x) for _,x,_ in groups['B'])
    output = dict(method=__doc__, tag=a.tag, stationary_sensor_z_bias_degps=float(bias), static_skip_seconds=a.static_skip_seconds,
                  B_labels=[r[0] for r in groups['B']], E_labels=[r[0] for r in groups['E']], B_relative_slopes=dict(zip(names,slopes.tolist())), heldout_E=[])
    for label,x,y in groups['E']:
        before = y-x[:,None]
        after = y-slopes*x[:,None]
        output['heldout_E'].append(dict(label=label, metrics={name: dict(
            unscaled_wheel_minus_gyro_rms_deg=float(np.sqrt(np.mean(before[:,i]**2))),
            B_scale_model_residual_rms_deg=float(np.sqrt(np.mean(after[:,i]**2))),
            B_scale_model_residual_max_abs_deg=float(np.max(np.abs(after[:,i]))),
            closure_wheel_minus_gyro_deg=float(before[-1,i])) for i,name in enumerate(names)}))
    with a.output.open('x',encoding='utf-8') as handle:
        json.dump(output,handle,ensure_ascii=False,indent=2)
    print(json.dumps(output,ensure_ascii=False,indent=2))


if __name__ == '__main__':
    main()
