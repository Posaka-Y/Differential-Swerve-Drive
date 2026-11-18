"""Compare wheel/gyro angles against measured motor angle, never commanded angle.

Estimate one time offset inside the saved MCU-start host bracket by matching
measured motor angular velocity to bias-corrected gyro. No scale fit. This is
signal alignment, not hardware clock sync; sensor/USB latency is confounded.
It cannot independently validate gyro latency. Fixture elasticity/backlash and
motor encoder accuracy remain limitations. Both traces are zeroed at the first
overlapping sample. Angular acceleration is derived, not directly measured.
"""
import argparse
import csv
import hashlib
import json
import math
from pathlib import Path
import numpy as np
from scipy.signal import savgol_filter
from scipy.optimize import minimize_scalar

BASE = Path(__file__).resolve().parents[1]


def read(path):
    with path.open() as handle:
        return list(csv.DictReader(handle))


def fit_offset(motor_t, motor_rate, imu_t, imu_rate, low, high):
    def cost(offset):
        mask = (motor_t >= imu_t[0]+offset) & (motor_t <= imu_t[-1]+offset)
        if mask.sum() < 20:
            return float('inf')
        predicted = np.interp(motor_t[mask]-offset, imu_t, imu_rate)
        return float(np.mean((motor_rate[mask]-predicted)**2))
    grid = np.linspace(low, high, max(3, int(math.ceil((high-low)/.001))+1))
    best = int(np.argmin([cost(x) for x in grid]))
    lo, hi = grid[max(0,best-1)], grid[min(len(grid)-1,best+1)]
    result = minimize_scalar(cost,bounds=(lo,hi),method='bounded',options={'xatol':1e-7})
    candidates = [low,high,float(result.x)]
    offset = min(candidates,key=cost)
    return offset,math.sqrt(cost(offset))


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--tag',required=True)
    p.add_argument('--condition',required=True)
    p.add_argument('--repeat',type=int,default=1)
    p.add_argument('--static',required=True,help='Independent stationary capture label')
    p.add_argument('--static-skip-seconds',type=float,default=0)
    p.add_argument('--static-count-range-limit',type=int,choices=(0,1,2),default=0,
                   help='Explicit stationary count tolerance; 2 matches deployed bias acquisition')
    p.add_argument('--motor-yaw-sign',type=int,choices=(-1,1),default=-1)
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--plot',type=Path)
    a=p.parse_args()
    if a.output.exists() or (a.plot and a.plot.exists()):raise FileExistsError('Choose new outputs')
    if not math.isfinite(a.static_skip_seconds) or a.static_skip_seconds<0:p.error('Invalid stationary skip')
    label=f'{a.tag}-{a.condition}-{a.repeat:02}'
    raw=BASE/'raw';batch=raw/('batch-'+a.tag)
    g=json.loads((batch/'geometry.json').read_text())
    sensor=raw/('sensor-'+label)
    rows=read(sensor/'samples.csv');header=json.loads((sensor/'header.json').read_text())
    if header['missed'] or any(int(r['flags'])!=1 for r in rows):raise ValueError('Sensor invalid or missed')
    start=json.loads((BASE/'config'/('start-'+label+'.json')).read_text())
    events=[json.loads(line) for line in (raw/('motor-'+label)/'motor.jsonl').read_text().splitlines()]
    motor=[r for r in events if 'segment' in r]
    mt=np.array([r['host_perf_counter_ns'] for r in motor],dtype=float)/1e9
    mq=np.array([r['actual_rad'] for r in motor])*a.motor_yaw_sign
    grid=np.arange(mt[0],mt[-1],.02)
    motor_rate=savgol_filter(np.interp(grid,mt,mq),7,3,deriv=1,delta=.02)
    st=np.array([int(r['encoder_us']) for r in rows],dtype=float)/1e6
    it,idx=np.unique([int(r['imu_us']) for r in rows],return_index=True);it=it/1e6
    static=read(raw/('sensor-'+a.static)/'samples.csv');s0=int(static[0]['encoder_us'])
    static=[r for r in static if (int(r['encoder_us'])-s0)/1e6>=a.static_skip_seconds]
    if len(static)<100:raise ValueError('Stationary bias window too short')
    static_ranges={j:max(int(r['count_'+j]) for r in static)-min(int(r['count_'+j]) for r in static) for j in ('J4','J5','J6')}
    if any(v>a.static_count_range_limit for v in static_ranges.values()):raise ValueError('Stationary bias window has wheel movement')
    bias=np.mean([int(r['gz_raw'])*2000/32768 for r in static])
    gyro_rate=-(np.array([int(rows[i]['gz_raw'])*2000/32768 for i in idx])-bias)*math.pi/180
    command_mcu=st[0]-header['period_us']/1e6
    low=start['host_start_before_perf_ns']/1e9-command_mcu
    high=start['host_start_after_perf_ns']/1e9-command_mcu
    offset,rate_rmse=fit_offset(grid,motor_rate,it,gyro_rate,low,high)
    mask=(st+offset>=mt[0])&(st+offset<=mt[-1]);ids=np.flatnonzero(mask)
    if len(ids)<20:raise ValueError('Insufficient overlap')
    integrated=np.r_[0.,np.cumsum(np.diff(it)*(gyro_rate[:-1]+gyro_rate[1:])/2)]
    ga=np.interp(st,it,integrated)[mask];ga-=ga[0]
    ma=np.interp(st[mask]+offset,mt,mq);ma-=ma[0]
    counts=np.array([[int(r['count_'+j]) for j in ('J4','J5','J6')] for r in rows],dtype=np.int64)[mask]
    counts=counts-counts[0]
    mm=math.pi*g['wheel_diameter_design_mm']/g['counts_per_wheel_revolution_design']
    signed=g.get('projected_rotation_lever_arm_signed_mm',{'J4':g['projected_rotation_lever_arm_magnitude_mm']['J4'],'J5':80.,'J6':-80.})
    signs=g.get('raw_count_to_positive_rolling_sign',{'J4':-1,'J5':-1,'J6':1})
    wheel=counts*mm*np.array([signs[j]/signed[j] for j in ('J4','J5','J6')])
    pair=-(counts[:,1]+counts[:,2])*mm/g['left_right_wheel_spacing_mm']
    angles={'gyro':ga,'J4':wheel[:,0],'J5':wheel[:,1],'J6':wheel[:,2],'pair':pair}
    metrics={name:dict(rms_error_deg=float(np.degrees(np.sqrt(np.mean((v-ma)**2)))),max_abs_error_deg=float(np.degrees(np.max(np.abs(v-ma)))),end_error_deg=float(np.degrees(v[-1]-ma[-1]))) for name,v in angles.items()}
    report=dict(method=__doc__,label=label,sequence_complete=any(r.get('result')=='sequence_complete' for r in events),bias_source=a.static,static_skip_seconds=a.static_skip_seconds,
                motor_yaw_sign=a.motor_yaw_sign,alignment=dict(offset_s=offset,allowed_offset_s=[low,high],bracket_width_ms=(high-low)*1000,boundary_distance_ms=min(offset-low,high-offset)*1000,rate_match_rmse_radps=rate_rmse,hardware_synchronized=False),metrics=metrics,
                inputs_sha256={p.relative_to(BASE).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in [sensor/'records.bin',raw/('motor-'+label)/'motor.jsonl',BASE/'config'/('start-'+label+'.json')]})
    report['static_count_range_limit']=a.static_count_range_limit
    report['static_count_ranges']=static_ranges
    with a.output.open('x',encoding='utf-8') as handle:json.dump(report,handle,ensure_ascii=False,indent=2)
    if a.plot:
        import matplotlib
        matplotlib.use('Agg')
        import matplotlib.pyplot as plt
        t=st[mask]-st[mask][0]
        fig,axs=plt.subplots(2,1,figsize=(11,8),sharex=True)
        axs[0].plot(t,np.degrees(ma),color='black',lw=2,label='MEASURED motor angle')
        for name,v in angles.items():
            axs[0].plot(t,np.degrees(v),label=name,alpha=.8)
            axs[1].plot(t,np.degrees(v-ma),label=name+' - measured motor')
        axs[0].set_ylabel('Relative angle (deg)');axs[1].set_ylabel('Difference (deg)');axs[1].set_xlabel('MCU elapsed time in overlap (s)')
        for ax in axs:ax.grid(alpha=.25);ax.legend(fontsize=8,ncol=3)
        fig.suptitle(label+' | estimated signal alignment; no scale fit / no hardware sync',fontsize=11)
        fig.tight_layout();fig.savefig(a.plot,dpi=150);plt.close(fig)
    print(label,'alignment boundary distance ms',round(report['alignment']['boundary_distance_ms'],2),{k:round(v['rms_error_deg'],3) for k,v in metrics.items()})


if __name__=='__main__':main()
