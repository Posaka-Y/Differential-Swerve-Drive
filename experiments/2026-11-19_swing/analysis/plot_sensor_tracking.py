"""Plot real MCU wheel/IMU data with assumed geometry; no scale or lag fitting.

Angles use nominal diameter/PPR and wheel lever arms. Bias comes from a separate
stationary recording. Gyro is interpolated on encoder MCU timestamps. Gyro is a
comparison channel, not ground truth. No motor/MCU clock alignment is claimed.
"""
import argparse
import csv
import json
import math
from pathlib import Path
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt


def read(directory):
    with (directory/'samples.csv').open() as f:
        return list(csv.DictReader(f))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('sensor', type=Path)
    p.add_argument('--static', type=Path, required=True)
    p.add_argument('--geometry', type=Path, required=True)
    p.add_argument('--static-skip-seconds', type=float, default=0)
    p.add_argument('--output', type=Path, required=True)
    a = p.parse_args()
    if a.output.exists():
        raise FileExistsError(a.output)
    rows, static = read(a.sensor), read(a.static)
    if not math.isfinite(a.static_skip_seconds) or a.static_skip_seconds < 0:
        p.error('Invalid stationary skip')
    static_start = int(static[0]['encoder_us'])
    static = [r for r in static if (int(r['encoder_us'])-static_start)/1e6 >= a.static_skip_seconds]
    if not static:
        raise ValueError('No stationary samples remain')
    geometry = json.loads(a.geometry.read_text(encoding='utf-8'))
    t = np.array([int(r['encoder_us']) for r in rows], dtype=float)/1e6
    imu_t, indices = np.unique([int(r['imu_us']) for r in rows], return_index=True)
    imu_t = imu_t/1e6
    bias = np.mean([int(r['gz_raw'])*2000/32768 for r in static])
    gyro_raw = np.array([[int(rows[i][k])*2000/32768 for k in ('gx_raw','gy_raw','gz_raw')] for i in indices])
    rate = np.interp(t, imu_t, -(gyro_raw[:,2]-bias))
    gyro_angle = np.r_[0, np.cumsum(np.diff(t)*(rate[1:]+rate[:-1])/2)]
    counts = np.array([[int(r['count_'+j]) for j in ('J4','J5','J6')] for r in rows], dtype=np.int64)
    delta = counts-counts[0]
    mm = geometry['wheel_diameter_design_mm']*math.pi/geometry['counts_per_wheel_revolution_design']
    signed=geometry.get('projected_rotation_lever_arm_signed_mm',{'J4':geometry['projected_rotation_lever_arm_magnitude_mm']['J4'],'J5':80.,'J6':-80.})
    signs=geometry.get('raw_count_to_positive_rolling_sign',{'J4':-1,'J5':-1,'J6':1})
    wheel_angles = np.degrees(delta*mm*np.array([signs[j]/signed[j] for j in ('J4','J5','J6')]))
    pair = np.degrees(-(delta[:,1]+delta[:,2])*mm/geometry['left_right_wheel_spacing_mm'])
    valid = np.array([int(r['flags']) == 1 for r in rows])
    wheel_angles[~valid] = np.nan
    pair[~valid] = np.nan
    gyro_angle[~valid] = np.nan
    fig, axs = plt.subplots(2, 2, figsize=(13, 8), sharex=True)
    elapsed = t-t[0]
    colors = ['C0','C1','C2']
    for i,j in enumerate(('J4','J5','J6')):
        axs[0,0].plot(elapsed, wheel_angles[:,i], label=j, color=colors[i], alpha=.8)
        axs[0,1].plot(elapsed, wheel_angles[:,i]-gyro_angle, label=j+' - gyro', color=colors[i])
    axs[0,0].plot(elapsed, pair, label='wheel pair', color='C4', lw=1)
    axs[0,0].plot(elapsed, gyro_angle, label='bias-corrected gyro', color='black', ls='--')
    axs[0,0].set_title('Angular excursion (nominal geometry, no fitted scale)')
    axs[0,0].set_ylabel('Relative angle (deg)')
    axs[0,1].set_title('Wheel angle minus gyro angle (gyro is not ground truth)')
    axs[0,1].set_ylabel('Difference (deg)')
    for i,j in enumerate(('X','Y','Z')):
        axs[1,0].plot(imu_t-t[0], gyro_raw[:,i], label=j)
        accel = [int(rows[k][('ax_raw','ay_raw','az_raw')[i]])*9.80665/2048 for k in indices]
        axs[1,1].plot(imu_t-t[0], accel, label=j)
    axs[1,0].set_title('Raw sensor gyro axes')
    axs[1,0].set_ylabel('deg/s')
    axs[1,1].set_title('Raw sensor accel axes (gravity included)')
    axs[1,1].set_ylabel('m/s2')
    for ax in axs.ravel():
        ax.grid(alpha=.25); ax.legend(fontsize=8); ax.set_xlabel('MCU elapsed time (s)')
    fig.suptitle(a.sensor.name+f' | independent bias (skip {a.static_skip_seconds:g}s) | no motor clock fit', fontsize=11)
    fig.tight_layout()
    fig.savefig(a.output, dpi=150)
    plt.close(fig)


if __name__ == '__main__':
    main()
