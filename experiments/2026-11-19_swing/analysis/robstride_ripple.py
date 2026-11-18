"""Offline ripple metrics for RobStride swing logs. Reads raw/, never modifies it.

Method (derived estimates, NOT ground truth; no MCU-motor clock sync assumed):
- motor: actual_rad interpolated to a uniform grid (50 Hz default) on host
  perf_counter time; velocity = Savitzky-Golay(7, poly2) derivative; slow trend =
  SavGol(51, poly3) derivative; ripple = velocity - trend.
- "cruise" = samples where |trend| > 60 % of its maximum (constant-speed parts).
- Lomb-Scargle peak of ripple vs TIME (Hz) and vs ANGLE (cycles/rad). A source that
  is periodic in angle (cogging, gear mesh, encoder error) keeps its cycles/rad
  across speeds; a loop/resonance keeps its Hz. Compare runs at different speeds.
- sensor (optional): gyro_z raw * 2000/32768 deg/s -> rad/s on unique imu_us, same
  processing at the capture rate. Amplitudes are comparable; phase is not.
Requires numpy + scipy.
Usage: python robstride_ripple.py raw/motor-X [--sensor raw/sensor-X] [--output processed/x.json]
"""
import argparse
import csv
import json
import math
from pathlib import Path

import numpy as np
from scipy.signal import lombscargle, savgol_filter

METHOD = __doc__.split('Requires')[0].strip()


def ripple_metrics(t, angle, fs=50., cruise_fraction=.6):
    t = np.asarray(t, float)
    angle = np.asarray(angle, float)
    grid = np.arange(t[0], t[-1], 1/fs)
    position = np.interp(grid, t, angle)
    velocity = savgol_filter(position, 7, 2, deriv=1, delta=1/fs)
    trend = savgol_filter(position, 51, 3, deriv=1, delta=1/fs)
    ripple = velocity-trend
    cruise = np.abs(trend) > cruise_fraction*np.abs(trend).max()
    x = ripple[cruise]-ripple[cruise].mean()
    hz = np.linspace(.5, min(12., fs/2-.5), 400)
    pt = lombscargle(grid[cruise], x, 2*np.pi*hz, normalize=True)
    cyc = np.linspace(2, 200, 800)
    pa = lombscargle(position[cruise], x, 2*np.pi*cyc, normalize=True)
    return {'cruise_samples': int(cruise.sum()),
            'cruise_speed_radps': float(np.abs(trend[cruise]).mean()),
            'ripple_rms_radps': float(x.std()),
            'time_peak_hz': float(hz[np.argmax(pt)]), 'time_peak_power': float(pt.max()),
            'angle_peak_cyc_per_rad': float(cyc[np.argmax(pa)]),
            'angle_peak_power': float(pa.max()),
            'hold_ripple_rms_radps': float(ripple[np.abs(trend) < 1e-3].std())
            if (np.abs(trend) < 1e-3).any() else None}


def motor_metrics(directory):
    rows = [json.loads(line) for line in open(Path(directory)/'motor.jsonl')]
    rows = [r for r in rows if 'segment' in r]
    key = 'host_perf_counter_ns' if 'host_perf_counter_ns' in rows[0] else 'host_unix_ns'
    t = np.array([r[key] for r in rows])/1e9
    actual = np.array([r['actual_rad'] for r in rows])
    error = actual-np.array([r['command_rad'] for r in rows])
    current = np.array([r['current_a'] for r in rows])
    result = ripple_metrics(t-t[0], actual)
    dt = np.diff(t)
    result.update(time_key=key, samples=len(rows),
                  cycle_ms_p50=float(np.median(dt)*1e3), cycle_ms_p95=float(np.percentile(dt, 95)*1e3),
                  max_abs_error_deg=float(np.degrees(np.abs(error).max())),
                  rms_error_deg=float(np.degrees(np.sqrt(np.mean(error**2)))),
                  peak_abs_current_a=float(np.abs(current).max()))
    return result


def sensor_metrics(directory):
    rows = list(csv.DictReader(open(Path(directory)/'samples.csv')))
    t = np.array([int(r['imu_us']) for r in rows])/1e6
    gyro = np.array([int(r['gz_raw']) for r in rows])*2000/32768*math.pi/180
    t, index = np.unique(t, return_index=True)
    header = json.loads((Path(directory)/'header.json').read_text())
    fs = 1e6/header['period_us']
    angle = np.concatenate([[0.], np.cumsum(np.diff(t)*(gyro[index][1:]+gyro[index][:-1])/2)])
    result = ripple_metrics(t-t[0], angle, fs=fs)
    result['note'] = 'gyro_z integrated to angle then same pipeline; sign/scale per raw register'
    return result


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('motor', type=Path)
    ap.add_argument('--sensor', type=Path)
    ap.add_argument('--output', type=Path)
    a = ap.parse_args()
    out = {'method': METHOD, 'motor_run': str(a.motor), 'motor': motor_metrics(a.motor)}
    if a.sensor:
        out['sensor_run'] = str(a.sensor)
        out['sensor'] = sensor_metrics(a.sensor)
    text = json.dumps(out, indent=2)+'\n'
    if a.output:
        with a.output.open('x') as f:  # never overwrite processed results
            f.write(text)
    print(text)


if __name__ == '__main__':
    main()
