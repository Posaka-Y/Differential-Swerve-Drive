"""Causal wheel/gyro replay; train on fixed B only, assess unchanged on E/sweeps.

No hardware access. Motor encoder is a comparison reference, not certified truth.
Shared time offset is gyro-to-motor signal alignment constrained by the start
bracket, not hardware sync. Sensitivity includes bracket endpoints and +/-10ms.
Gyro interpolation never uses future samples in the estimators. Pose comparison
assumes 400mm pivot-to-J4, 200mm body-to-J4 and unchanged aligned mounting.
One-dimensional fixture data cannot identify independent wheel scale/placement
parameters or establish general planar accuracy. Calibration candidates are not
written to firmware. The 'gyro heading' pose still uses wheel translation.
"""
import argparse
import csv
import hashlib
import json
import math
from pathlib import Path
import numpy as np
from scipy.signal import savgol_filter
from compare_actual_motion import fit_offset

BASE=Path(__file__).resolve().parents[1]
TAGS=('r400fixed1','r400acc1','r400fast1','r400hs05q','r400hs10q','r400hsrep1','r400actual1')
WEIGHTS=(0.,.05,.1,.25,.5,.75,1.)
TAUS=(.1,.25,.5,1.,2.,5.,10.,30.,100.)


def read(path):
    with path.open() as f:return list(csv.DictReader(f))


def causal_gyro_angle(times,rates,query):
    integral=np.r_[0.,np.cumsum(np.diff(times)*(rates[:-1]+rates[1:])/2)]
    index=np.searchsorted(times,query,side='right')-1
    if np.any(index<0):raise ValueError('No causal IMU sample')
    angle=integral[index]+(query-times[index])*rates[index]
    return angle-angle[0]


def fixture_offset(radius=.4,mount_angle=0.,body_to_j4=.2):
    return np.array([radius*math.cos(mount_angle)-body_to_j4,-radius*math.sin(mount_angle)])


def reference_pose(angle,offset):
    c,s=np.cos(angle),np.sin(angle)
    return np.column_stack(((c-1)*offset[0]-s*offset[1],s*offset[0]+(c-1)*offset[1],angle))


def integrate_pose(left,right,transverse,dtheta,body_to_j4=.2):
    pose=np.zeros((len(dtheta)+1,3))
    for i,a in enumerate(dtheta):
        dx=(left[i]+right[i])/2
        dy=transverse[i]-body_to_j4*a
        sinc=np.sinc(a/math.pi)
        cosc=(1-math.cos(a))/a if abs(a)>1e-7 else a/2
        lx=sinc*dx-cosc*dy;ly=cosc*dx+sinc*dy
        c,s=math.cos(pose[i,2]),math.sin(pose[i,2])
        pose[i+1]=pose[i]+[c*lx-s*ly,s*lx+c*ly,a]
    return pose


def increments(t,wheel,gyro,method,parameter=0.,scale=1.):
    wd=np.diff(wheel)*scale;gd=np.diff(gyro);dt=np.diff(t)
    if method=='wheel':return wd
    if method=='gyro':return gd
    if method in ('blend','gated'):
        weight=np.full(len(wd),parameter)
        if method=='gated':
            wr,gr=wd/dt,gd/dt
            weight[np.abs(wr-gr)>.04+.35*np.maximum(np.abs(wr),np.abs(gr))]=0
        return weight*wd+(1-weight)*gd
    if method=='complementary':
        result=np.zeros(len(wd));angle=0.;wheel_angle=0.
        for i in range(len(wd)):
            wheel_angle+=wd[i];pred=angle+gd[i]
            updated=pred+dt[i]/(parameter+dt[i])*(wheel_angle-pred)
            result[i]=updated-angle;angle=updated
        return result
    raise ValueError(method)


def relative_pose(pose,mask):
    p=pose[mask].copy();theta=p[0,2];p-=p[0]
    c,s=math.cos(theta),math.sin(theta)
    x,y=p[:,0].copy(),p[:,1].copy()
    p[:,0]=c*x+s*y;p[:,1]=-s*x+c*y
    return p


def load_trials(extra_tags=(),static_count_range_limit=0):
    trials=[];static_cache={}
    for tag in (*TAGS,*extra_tags):
        batch=BASE/'raw'/('batch-'+tag)
        status_file=batch/'evaluation-status.json'
        if status_file.exists() and json.loads(status_file.read_text(encoding='utf-8')).get('exclude_from_nominal_validation'):
            raise ValueError('Diagnostic-only batch excluded from nominal validation: '+tag)
        geometry=json.loads((batch/'geometry.json').read_text())
        static=BASE/'raw'/('sensor-'+tag+'-S0-01');skip=10. if tag=='r400fixed1' else 0.
        if not static.exists():static=Path(json.loads((batch/'reused-static.json').read_text())['sensor_directory'])
        if (str(static),skip) not in static_cache:
            rows=read(static/'samples.csv');start=int(rows[0]['encoder_us'])
            rows=[r for r in rows if (int(r['encoder_us'])-start)/1e6>=skip]
            if len(rows)<100 or any(max(int(r['count_'+j]) for r in rows)-min(int(r['count_'+j]) for r in rows)>static_count_range_limit for j in ('J4','J5','J6')):raise ValueError('Nonstationary bias window')
            static_cache[str(static),skip]=float(np.mean([int(r['gz_raw'])*2000/32768 for r in rows]))
        bias=static_cache[str(static),skip]
        for directory in sorted((BASE/'raw').glob('sensor-'+tag+'-*')):
            label=directory.name.removeprefix('sensor-');motor=BASE/'raw'/('motor-'+label)/'motor.jsonl'
            if not motor.exists():continue
            events=[json.loads(line) for line in motor.read_text().splitlines()]
            if not any(r.get('result')=='sequence_complete' for r in events):continue
            header=json.loads((directory/'header.json').read_text());rows=read(directory/'samples.csv')
            if header['missed'] or any(int(r['flags'])!=1 for r in rows):raise ValueError('Invalid sensor '+label)
            m=[r for r in events if 'segment' in r]
            mt=np.array([r['host_perf_counter_ns'] for r in m],float)/1e9
            mq=-np.array([r['actual_rad'] for r in m])
            grid=np.arange(mt[0],mt[-1],.02);mr=savgol_filter(np.interp(grid,mt,mq),7,3,deriv=1,delta=.02)
            t=np.array([int(r['encoder_us']) for r in rows],float)/1e6
            it,idx=np.unique([int(r['imu_us']) for r in rows],return_index=True);it=it/1e6
            rate=-(np.array([int(rows[i]['gz_raw'])*2000/32768 for i in idx])-bias)*math.pi/180
            if np.max(t-np.maximum.accumulate(np.array([int(r['imu_us']) for r in rows],float)/1e6))>.040001:raise ValueError('Stale IMU')
            ga=causal_gyro_angle(it,rate,t)
            counts=np.array([[int(r['count_'+j]) for j in ('J4','J5','J6')] for r in rows],np.int64)
            delta=counts-counts[0];mm=geometry['wheel_diameter_design_mm']*math.pi/geometry['counts_per_wheel_revolution_design']/1000
            left=delta[:,2]*mm;right=-delta[:,1]*mm;trans=-delta[:,0]*mm
            wa=(right-left)/(geometry['left_right_wheel_spacing_mm']/1000)
            start=json.loads((BASE/'config'/('start-'+label+'.json')).read_text())
            command=t[0]-header['period_us']/1e6
            low=start['host_start_before_perf_ns']/1e9-command;high=start['host_start_after_perf_ns']/1e9-command
            offset,fit_error=fit_offset(grid,mr,it,rate,low,high)
            offsets={'fit':offset,'fit_minus_10ms':max(low,offset-.01),'fit_plus_10ms':min(high,offset+.01),'mid':(low+high)/2,'low':low,'high':high}
            mask=(t>=mt[0]-low)&(t<=mt[-1]-high)
            if mask.sum()<100:raise ValueError('Insufficient common overlap')
            refs={}
            q=(np.array(geometry['body_origin_pivot_vector_module_mm'])/1000 if 'body_origin_pivot_vector_module_mm' in geometry else fixture_offset(geometry['rotation_center_to_transverse_wheel_center_mm']/1000))
            for key,value in offsets.items():
                angle=np.interp(t[mask]+value,mt,mq);angle-=angle[0]
                refs[key]=reference_pose(angle,q)
            settings=json.loads((motor.parent/'settings.json').read_text())
            trials.append(dict(label=label,training=label.startswith('r400fixed1-B-'),t=t,gyro=ga,wheel=wa,left=np.diff(left),right=np.diff(right),trans=np.diff(trans),mask=mask,refs=refs,
                               speed=settings['vmax'],acceleration=settings['amax'],alignment=dict(offset_s=offset,bracket_ms=(high-low)*1000,boundary_ms=min(offset-low,high-offset)*1000,rate_rms=fit_error),
                               input_paths=[motor,directory/'records.bin',directory/'header.json',static/'samples.csv',batch/'geometry.json',BASE/'config'/('start-'+label+'.json')]))
    if (not extra_tags and len(trials)!=24) or sum(r['training'] for r in trials)!=3:raise ValueError('Unexpected trial split')
    return trials


def evaluate(trial,candidate):
    _,method,param,scale=candidate
    dtheta=increments(trial['t'],trial['wheel'],trial['gyro'],method,param,scale)
    pose=integrate_pose(trial['left'],trial['right'],trial['trans'],dtheta)
    relative=relative_pose(pose,trial['mask']);metrics={}
    for key,ref in trial['refs'].items():
        error=relative-ref;angle=np.degrees(error[:,2]);position=np.linalg.norm(error[:,:2],axis=1)*1000
        metrics[key]=dict(yaw_rms_deg=float(np.sqrt(np.mean(angle**2))),yaw_max_deg=float(np.max(np.abs(angle))),yaw_end_deg=float(angle[-1]),position_rms_mm=float(np.sqrt(np.mean(position**2))),position_max_mm=float(position.max()),position_end_mm=float(position[-1]))
    return metrics,relative


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',type=Path,required=True)
    p.add_argument('--additional-tags',nargs='*',default=[])
    p.add_argument('--static-count-range-limit',type=int,choices=(0,1,2),default=0,
                   help='Explicit stationary count tolerance; 2 matches deployed bias acquisition')
    p.add_argument('--parameters-from',type=Path,help='Freeze model choices/scale from an earlier result; no refitting on new mounting condition')
    a=p.parse_args()
    if a.output.exists():raise FileExistsError(a.output)
    trials=load_trials(a.additional_tags,a.static_count_range_limit);train=[r for r in trials if r['training']]
    numerator=denominator=0.
    for r in train:
        w=r['wheel'][r['mask']].copy();w-=w[0];ref=r['refs']['fit'][:,2]
        numerator+=float(w@ref);denominator+=float(w@w)
    scale=numerator/denominator
    if not .8<scale<1.3:raise ValueError('Unexpected fixture-specific yaw scale')
    families={
        'nominal_blend':[(f'blend_w{w:g}','blend',w,1.) for w in WEIGHTS],
        'scaled_blend':[(f'scaled_blend_w{w:g}','blend',w,scale) for w in WEIGHTS],
        'nominal_complementary':[(f'complementary_tau{tau:g}','complementary',tau,1.) for tau in TAUS],
        'scaled_complementary':[(f'scaled_complementary_tau{tau:g}','complementary',tau,scale) for tau in TAUS],
        'scaled_gated_blend':[(f'scaled_gated_w{w:g}','gated',w,scale) for w in WEIGHTS]}
    choices={};scores={}
    for family,candidates in families.items():
        values=[float(np.mean([evaluate(r,c)[0]['fit']['yaw_rms_deg'] for r in train])) for c in candidates]
        best=int(np.argmin(values));choices[family]=candidates[best];scores[family]=dict(zip([c[0] for c in candidates],values))
    if a.parameters_from:
        frozen=json.loads(a.parameters_from.read_text(encoding='utf-8'))
        if frozen['training_labels']!=[r['label'] for r in train]:raise ValueError('Frozen training split changed')
        scale=frozen['fixture_yaw_scale_B_only'];choices=frozen['choices'];scores=frozen['training_scores']
    candidates=[('wheel_only','wheel',0.,1.),('gyro_heading_wheel_translation','gyro',0.,1.),('B_scaled_wheel_yaw','wheel',0.,scale)]+list(choices.values())
    results=[]
    for r in trials:
        methods={c[0]:evaluate(r,c)[0] for c in candidates}
        results.append(dict(label=r['label'],split='training_B' if r['training'] else 'validation',speed=r['speed'],acceleration=r['acceleration'],alignment=r['alignment'],methods=methods))
    validation=[r for r in results if r['split']=='validation'];summary={}
    for c in candidates:
        summary[c[0]]={offset:{metric:float(np.mean([r['methods'][c[0]][offset][metric] for r in validation])) for metric in ('yaw_rms_deg','position_rms_mm','position_end_mm')} for offset in ('fit','fit_minus_10ms','fit_plus_10ms','mid','low','high')}
    a.output.mkdir(parents=True)
    hashes={str(p.relative_to(BASE)).replace('\\','/'):hashlib.sha256(p.read_bytes()).hexdigest() for r in trials for p in r['input_paths']}
    report=dict(method=__doc__,script_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),training_labels=[r['label'] for r in train],validation_labels=[r['label'] for r in validation],fixture_yaw_scale_B_only=scale,scale_scope='Yaw-only fixture candidate, not independent wheel scale or body calibration; not activated',choices=choices,training_scores=scores,validation_mean_of_trial_metrics=summary,trials=results,input_sha256=hashes)
    report['static_count_range_limit']=a.static_count_range_limit
    if a.parameters_from:report['frozen_parameters_source']=dict(path=str(a.parameters_from),sha256=hashlib.sha256(a.parameters_from.read_bytes()).hexdigest())
    (a.output/'results.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    best=min(choices.values(),key=lambda c:np.mean([evaluate(r,c)[0]['fit']['yaw_rms_deg'] for r in train]))
    selected=[candidates[0],candidates[1],best]
    fig,axs=plt.subplots(2,1,figsize=(12,8),sharex=True)
    positions=np.arange(len(validation));width=.25
    for i,c in enumerate(selected):
        axs[0].bar(positions+(i-1)*width,[r['methods'][c[0]]['fit']['yaw_rms_deg'] for r in validation],width,label=c[0])
        axs[1].bar(positions+(i-1)*width,[r['methods'][c[0]]['fit']['position_rms_mm'] for r in validation],width,label=c[0])
    axs[0].set_ylabel('Yaw difference RMS (deg)');axs[1].set_ylabel('Position difference RMS (mm)')
    axs[1].set_xticks(positions,[r['label'].replace('r400','') for r in validation],rotation=75,ha='right',fontsize=7)
    for ax in axs:ax.legend(fontsize=8);ax.grid(axis='y',alpha=.25)
    fig.suptitle('Held-out / sweep replay | motor signal alignment estimated | position assumes fixture geometry',fontsize=10)
    fig.tight_layout();fig.savefig(a.output/'validation.png',dpi=150);plt.close(fig)
    print('Training B:',len(train),'validation:',len(validation),'fixture-only yaw scale:',round(scale,6),'B-selected model:',best)
    for c in candidates:
        m=summary[c[0]]['fit'];print(c[0],{k:round(v,4) for k,v in m.items()})


if __name__=='__main__':main()
