"""Rolling-response and sampled vertical-acceleration diagnostics.
Not a proof of wheel lift.50Hz IMU cannot resolve >25Hz contact vibration;
rigid-body acceleration, tilt, aliasing and mounting geometry remain confounded.
Nominal wheel geometry is fixed; raw data are read only.
"""
import argparse,csv,json,math
from pathlib import Path
import numpy as np
from scipy.signal import savgol_filter
from compare_actual_motion import BASE

def read(p):
    with p.open() as f:return list(csv.DictReader(f))

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--tag',required=True);p.add_argument('--output',type=Path,required=True)
    p.add_argument('--speed-fraction',type=float,default=0,help='Restrict active windows to gyro speed above this fraction of requested speed')
    a=p.parse_args()
    if not 0<=a.speed_fraction<=1:p.error('speed-fraction must be0..1')
    if a.output.exists():raise FileExistsError(a.output)
    g=json.loads((BASE/'raw'/('batch-'+a.tag)/'geometry.json').read_text())
    static=read(BASE/'raw'/('sensor-'+a.tag+'-S0-01')/'samples.csv');bias=np.mean([int(x['gz_raw'])*2000/32768 for x in static])
    static_az=np.array([int(x['az_raw'])*9.80665/2048 for x in static]);trials=[];plots=[]
    for sd in sorted((BASE/'raw').glob('sensor-'+a.tag+'-*')):
        label=sd.name.removeprefix('sensor-');motor=BASE/'raw'/('motor-'+label)/'motor.jsonl'
        if not motor.exists() or not (sd/'samples.csv').exists():continue
        ev=[json.loads(x) for x in motor.read_text().splitlines()]
        if not any(x.get('result')=='sequence_complete' for x in ev):continue
        settings=json.loads((motor.parent/'settings.json').read_text())
        threshold=max(.15,a.speed_fraction*settings['vmax'])
        rows=read(sd/'samples.csv');h=json.loads((sd/'header.json').read_text());m=[x for x in ev if 'segment' in x]
        if h['missed'] or any(int(x['flags'])!=1 for x in rows):raise ValueError('Invalid RAM capture '+label)
        mt=np.array([x['host_perf_counter_ns'] for x in m])/1e9;ma=np.array([x['actual_rad'] for x in m]);grid=np.arange(mt[0],mt[-1],.02)
        speed=savgol_filter(np.interp(grid,mt,ma),7,3,deriv=1,delta=.02)
        t=np.array([int(x['encoder_us']) for x in rows])/1e6;it,idx=np.unique([int(x['imu_us']) for x in rows],return_index=True);it=it/1e6
        gyro=-(np.array([int(rows[i]['gz_raw'])*2000/32768 for i in idx])-bias)*math.pi/180
        az=np.array([int(rows[i]['az_raw'])*9.80665/2048 for i in idx]);active=np.abs(gyro)>threshold
        # 11-sample SG baseline: labelled as sampled fast variation, not force.
        az_fast=az-savgol_filter(az,11,2);rate=np.interp(t,it,gyro)
        angle=np.r_[0,np.cumsum(np.diff(t)*(rate[:-1]+rate[1:])/2)]
        wheels={};trace={}
        for j in ('J4','J5','J6'):
            counts=np.array([int(x['count_'+j]) for x in rows]);ratios=[];times=[];positions=[]
            lever=g['projected_rotation_lever_arm_magnitude_mm'][j]
            for i in range(0,len(rows)-5,5):
                end=i+5;r=rate[i:end+1]
                if not .09<=t[end]-t[i]<=.11 or not (np.all(r>threshold) or np.all(r<-threshold)):continue
                expected=abs(angle[end]-angle[i])*lever/(58*math.pi/8192)
                observed=abs(int(counts[end])-int(counts[i]));ratios.append(observed/expected);times.append(t[i]-t[0]);positions.append(i)
            ratios=np.array(ratios);trace[j]=(times,ratios)
            wheels[j]={'active_100ms_windows':len(ratios),'ratio_p10_p50_p90':np.percentile(ratios,[10,50,90]).tolist() if len(ratios) else [],'below25pct':int(np.sum(ratios<.25)),'below75pct':int(np.sum(ratios<.75)),
                       'below75pct_intervals_s':[[float(times[k]),float(times[k]+.1)] for k in np.flatnonzero(ratios<.75)]}
        result={'label':label,'requested_radps':settings['vmax'],'measured_speed_p95_radps':float(np.percentile(np.abs(speed),95)),'measured_peak_radps':float(max(abs(speed))),'peak_current_A':max(abs(x['current_a']) for x in m),'vertical_fast_rms_active_mps2':float(np.sqrt(np.mean(az_fast[active]**2))) if np.any(active) else None,'vertical_fast_peak_active_mps2':float(np.max(np.abs(az_fast[active]))) if np.any(active) else None,'wheels':wheels}
        result['active_speed_threshold_radps']=threshold
        trials.append(result);plots.append((label,trace,it-it[0],az_fast))
    a.output.mkdir(parents=True);(a.output/'results.json').write_text(json.dumps({'method':__doc__,'static_az_sd_mps2':float(np.std(static_az)),'threshold_note':'25% and75% rolling response are diagnostics, not calibrated pass/fail; speed from SG7 at50Hz','trials':trials},indent=2),encoding='utf-8')
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    fig,axs=plt.subplots(len(plots),2,figsize=(13,2.5*len(plots)),squeeze=False)
    for row,(label,trace,t,az) in zip(axs,plots):
        for j,(time,ratio) in trace.items():row[0].plot(time,ratio,'.-',label=j,ms=2)
        row[0].axhline(1,color='k',lw=.7);row[0].axhline(.75,color='r',ls='--',lw=.7);row[0].set(title=label,ylabel='rolling response ratio',xlabel='s');row[0].legend(fontsize=7)
        row[1].plot(t,az,lw=.8);row[1].set(ylabel='sampled fast az (m/s2)',xlabel='s')
        for ax in row:ax.grid(alpha=.25)
    fig.tight_layout();fig.savefig(a.output/'contact-diagnostics.png',dpi=130);plt.close(fig)
    for r in trials:print(r['label'],round(r['measured_speed_p95_radps'],3),round(r['peak_current_A'],3),round(r['vertical_fast_rms_active_mps2'],3),{j:(x['below75pct'],x['active_100ms_windows']) for j,x in r['wheels'].items()})

if __name__=='__main__':main()
