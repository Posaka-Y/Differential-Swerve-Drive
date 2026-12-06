"""Compare signed F405 yaw excursions to motor feedback between stationary holds."""
import argparse
import csv
import io
from itertools import groupby
import json
from pathlib import Path
from zipfile import ZipFile

import numpy as np


def sensor_rows(archive, label):
    with archive.open(f'raw/sensor-{label}/samples.csv') as stream:
        return list(csv.DictReader(io.TextIOWrapper(stream)))


def excursions(archive, label, bias):
    with archive.open(f'raw/motor-{label}/motor.jsonl') as stream:
        motor = list(map(json.loads, stream))
    if not any(row.get('result') == 'sequence_complete' for row in motor):
        return []
    rows = sensor_rows(archive, label)
    if any(int(row['flags']) & 1 == 0 for row in rows):
        raise ValueError(f'Invalid IMU data in {label}')
    enc = np.array([int(row['encoder_us']) for row in rows])*1e-6
    imu, idx = np.unique([int(row['imu_us']) for row in rows], return_index=True)
    imu = imu*1e-6
    gyro = np.array([-int(rows[i]['gz_raw'])*2000/32768 for i in idx])-bias
    angle = np.r_[0., np.cumsum(.5*(gyro[1:]+gyro[:-1])*np.diff(imu))]
    wheel = -np.array([int(r['count_J5'])+int(r['count_J6']) for r in rows])*58*180/(8192*160)
    start = json.loads(archive.read(f'config/start-{label}.json'))
    header = json.loads(archive.read(f'raw/sensor-{label}/header.json'))
    command = enc[0]-header['period_us']*1e-6
    limits = np.array([start[f'host_start_{k}_perf_ns'] for k in ('before','after')])*1e-9-command
    offsets = [limits.mean(), *limits]
    holds = []
    for name, records in groupby((r for r in motor if 'segment' in r), key=lambda r:r['segment']):
        group = list(records)
        if not (name.endswith('_hold') or name.startswith('sweep_')):
            continue
        t = np.array([r['host_perf_counter_ns'] for r in group])*1e-9
        measured = -np.rad2deg([r['actual_rad'] for r in group])
        if name.endswith('_hold'):
            mask = abs(t-.5*(t[0]+t[-1])) <= (t[-1]-t[0])/6
            t = t[mask]
            m = np.median(measured[mask])
        else:
            # Continuous sweeps have no pause at reversal. Sample both sensors at
            # the measured motor extremum, then repeat at the host bracket limits.
            extreme = np.argmax(measured) if measured[-1]>measured[0] else np.argmin(measured)
            m = measured[extreme]
            t = t[extreme:extreme+1]
        if t[0]-max(offsets) < max(imu[0],enc[0]) or t[-1]-min(offsets) > min(imu[-1],enc[-1]):
            raise ValueError(f'Hold outside capture in {label}')
        holds.append([t.mean(), m, *[np.median(np.interp(t-off, ts, values))
                      for ts, values in ((imu, angle),(enc, wheel)) for off in offsets]])
    legs = []
    for dt, motor_angle, gyro_angle, gl, gh, wheel_angle, wl, wh in np.diff(holds, axis=0):
        legs.append(dict(label=label, dt=dt, motor=motor_angle, gyro=gyro_angle, wheel=wheel_angle,
                         gyro_bracket=max(abs(gl-gyro_angle),abs(gh-gyro_angle)),
                         wheel_bracket=max(abs(wl-wheel_angle),abs(wh-wheel_angle))))
    return legs


def held_out_errors(legs):
    profiles = np.array([r['label'].split('-')[-2] for r in legs])
    motor, wheel, gyro = (np.array([r[key] for r in legs]) for key in ('motor','wheel','gyro'))
    calibrated = np.empty_like(wheel)
    gains = {}
    for profile in np.unique(profiles):
        test = profiles == profile
        train = ~test
        if not train.any():
            raise ValueError('Need more than one motion profile')
        # All repetitions of the tested profile are excluded from calibration.
        gain = (motor[train] @ wheel[train])/(wheel[train] @ wheel[train])
        gains[str(profile)] = float(gain)
        calibrated[test] = gain*wheel[test]
    predictions = dict(wheel=wheel, calibrated_wheel=calibrated, gyro=gyro,
                       equal_mix=.5*(calibrated+gyro))
    errors = {k:dict(rms_deg=float(np.mean((v-motor)**2)**.5),
                     max_deg=float(np.max(abs(v-motor)))) for k,v in predictions.items()}
    return dict(wheel_gains=gains, errors=errors)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive', type=Path)
    parser.add_argument('--tag', default='r90g4')
    parser.add_argument('--wheel-gain', type=float, help='Report scores using a fixed independently trained gain')
    parser.add_argument('--gyro-gain', type=float, help='Apply an independently trained gyro gain to angle differences')
    args = parser.parse_args()
    if args.gyro_gain is not None and not (np.isfinite(args.gyro_gain) and args.gyro_gain > 0):
        parser.error('Expected a finite positive gyro gain')
    with ZipFile(args.archive) as z:
        static = sensor_rows(z, args.tag+'-S0-01')
        # Select the longest continuous count-stable stretch of the static log.
        static = max((list(group) for _, group in groupby(static,
                      key=lambda r: tuple(r['count_'+j] for j in ('J4','J5','J6')))), key=len)
        if len(static) < 100 or any(not int(r['flags']) & 1 for r in static):
            parser.error('Insufficient continuous stationary IMU data')
        bias = np.mean([-int(r['gz_raw'])*2000/32768 for r in static])
        result = []
        for name in sorted(z.namelist()):
            if name.startswith('raw/motor-'+args.tag+'-') and name.endswith('/motor.jsonl'):
                result.extend(excursions(z, name.split('/')[1][6:], bias))
    report = dict(static_bias_degps=bias, static_samples=len(static), legs=result, held_out=held_out_errors(result))
    wheel = np.array([r['wheel'] for r in result])
    motor = np.array([r['motor'] for r in result])
    report['training_wheel_gain'] = float((wheel @ motor)/(wheel @ wheel))
    gyro = np.array([r['gyro'] for r in result])
    # Motor angle is the independent reference for the gyro response scale.
    report['gyro_response_scale'] = float((motor @ gyro)/(motor @ motor))
    if args.gyro_gain is not None:
        err = gyro*args.gyro_gain-motor
        report['fixed_gyro_gain'] = dict(gain=args.gyro_gain, rms_deg=float(np.mean(err**2)**.5),
                                         max_deg=float(np.max(abs(err))))
    if args.wheel_gain is not None:
        err = wheel*args.wheel_gain-motor
        report['fixed_gain'] = dict(gain=args.wheel_gain, rms_deg=float(np.mean(err**2)**.5),
                                    max_deg=float(np.max(abs(err))))
    print(json.dumps(report, allow_nan=False))
