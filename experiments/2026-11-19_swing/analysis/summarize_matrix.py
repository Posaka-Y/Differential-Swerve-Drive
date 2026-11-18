"""Summarize preserved matrix records; angle excursions need no clock alignment.

Gyro bias comes from a separate S0 capture, not a motor-angle fit. E records
remain held out; this report does not estimate calibration coefficients.
"""
import argparse
import csv
import json
import math
from pathlib import Path
import numpy as np
from scipy.signal import savgol_filter

BASE=Path(__file__).resolve().parents[1]


def sensor(directory):
    rows=list(csv.DictReader((directory/'samples.csv').open()))
    counts=np.array([[int(r['count_'+j]) for j in ('J4','J5','J6')] for r in rows])
    t,index=np.unique([int(r['imu_us']) for r in rows],return_index=True)
    t=(t-t[0])/1e6
    gz=np.array([int(rows[i]['gz_raw']) for i in index])*2000/32768
    header=json.loads((directory/'header.json').read_text())
    return rows,counts,t,gz,header


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--tag',required=True)
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--static-skip-seconds',type=float,default=0,help='Exclude initial handling interval from independent stationary bias only')
    a=p.parse_args()
    if not math.isfinite(a.static_skip_seconds) or a.static_skip_seconds<0:p.error('Invalid stationary skip')
    batch=BASE/'raw'/('batch-'+a.tag)
    geometry=json.loads((batch/'geometry.json').read_text())
    radius=geometry['projected_rotation_lever_arm_magnitude_mm']['J4']
    s0=BASE/'raw'/('sensor-'+a.tag+'-S0-01')
    if not s0.exists() and (batch/'reused-static.json').exists():
        s0=Path(json.loads((batch/'reused-static.json').read_text())['sensor_directory'])
    bias=None
    if s0.exists():
        static_rows,static_counts,static_t,static_gz,_=sensor(s0)
        selection=static_t>=a.static_skip_seconds
        if not selection.any():raise ValueError('No stationary samples remain')
        bias=float(np.mean(static_gz[selection]))
    result={'tag':a.tag,'limitations':__doc__,'geometry':geometry,
            'independent_S0_gyro_bias_degps':bias,'static_bias_skip_seconds':a.static_skip_seconds,'static':[],'motion':[]}
    for directory in sorted((BASE/'raw').glob('sensor-'+a.tag+'-*')):
        if not (directory/'samples.csv').exists():continue
        label=directory.name.removeprefix('sensor-')
        rows,counts,t,gz,header=sensor(directory)
        mdir=directory.with_name('motor-'+label)
        common={'label':label,'count':header['count'],'missed':header['missed'],
                'flags':sorted(set(int(r['flags']) for r in rows)),
                'wheel_count_spans_J4_J5_J6':np.ptp(counts,axis=0).tolist()}
        if not (mdir/'motor.jsonl').exists():
            common.update(gyro_mean_degps=float(np.mean(gz)),gyro_sd_degps=float(np.std(gz)),
                          temperature_raw_mean=float(np.mean([int(r['temperature_raw']) for r in rows])))
            result['static'].append(common);continue
        events=[json.loads(line) for line in (mdir/'motor.jsonl').read_text().splitlines()]
        samples=[r for r in events if 'segment' in r]
        if not samples:continue
        actual=np.array([r['actual_rad'] for r in samples])
        host=np.array([r['host_perf_counter_ns'] for r in samples],dtype=float)/1e9;host-=host[0]
        grid=np.arange(0,host[-1],.02)
        uniform=np.interp(grid,host,actual)
        derivatives={}
        for window in (7,11,21):
            if len(grid)>=window:
                derivatives[str(window)]={
                    'velocity_abs_peak_radps':float(np.max(np.abs(savgol_filter(uniform,window,3,deriv=1,delta=.02)))),
                    'acceleration_abs_peak_radps2':float(np.max(np.abs(savgol_filter(uniform,window,3,deriv=2,delta=.02))))}
        mm_count=geometry['wheel_diameter_design_mm']*math.pi/geometry['counts_per_wheel_revolution_design']
        common.update(sequence_complete=any(r.get('result')=='sequence_complete' for r in events),
                      derivative_peaks_by_SavGol_window=derivatives,
                      motor_angle_span_deg=float(np.degrees(np.ptp(actual))),
                      J4_angle_span_deg=float(np.degrees(np.ptp(counts[:,0]*mm_count/radius))),
                      wheel_pair_angle_span_deg=float(np.degrees(np.ptp(-(counts[:,1]+counts[:,2])*mm_count/geometry['left_right_wheel_spacing_mm']))))
        if bias is not None:
            g=-(gz-bias)
            angle=np.r_[0.,np.cumsum(np.diff(t)*(g[:-1]+g[1:])/2)]
            common['gyro_S0_corrected_angle_span_deg']=float(np.ptp(angle))
        quality=mdir/'quality.json'
        if quality.exists():common['quality']=json.loads(quality.read_text())
        ripple=BASE/'processed'/('ripple-'+label+'.json')
        if ripple.exists():common['derived']=json.loads(ripple.read_text())
        result['motion'].append(common)
    with a.output.open('x') as f:json.dump(result,f,indent=2)
    for r in result['motion']:
        q=r.get('quality',{})
        print(r['label'],'max/RMSdeg',round(q.get('max_abs_error_deg',float('nan')),3),
              round(q.get('rms_error_deg',float('nan')),3),'accepted',q.get('acceptance_targets_met'),
              'motor/J4/wheels/gyro spans',*[round(r.get(k,float('nan')),3) for k in
                ('motor_angle_span_deg','J4_angle_span_deg','wheel_pair_angle_span_deg','gyro_S0_corrected_angle_span_deg')])
    print('static',result['static'])


if __name__=='__main__':main()
