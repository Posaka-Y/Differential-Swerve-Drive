"""Conditional angle90 evaluation with frozen models and an explicit frame hypothesis.

Q1 identifies discrete inner/outer correspondence only. B remains held out.
Dimensions are nominal, not fitted. Position differences are conditional on
the frame hypothesis, not independently measured planar accuracy.
"""
import argparse
import hashlib
import json
from pathlib import Path
import numpy as np
from fusion_replay import BASE, load_trials, reference_pose, evaluate


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--tag',required=True)
    p.add_argument('--geometry',type=Path,required=True)
    p.add_argument('--frozen',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    a=p.parse_args()
    if a.output.exists():raise FileExistsError(a.output)
    g=json.loads(a.geometry.read_text(encoding='utf-8'))
    frozen=json.loads(a.frozen.read_text(encoding='utf-8'))
    trials=[t for t in load_trials([a.tag],2) if t['label'].startswith(a.tag+'-')]
    if len(trials)!=4 or sum('-B-' in t['label'] for t in trials)!=3:
        raise ValueError('Require completed Q1 plus three B trials')
    candidates=[('wheel_only','wheel',0.,1.),('gyro_heading_wheel_translation','gyro',0.,1.),
                ('B_scaled_wheel_yaw','wheel',0.,frozen['fixture_yaw_scale_B_only'])]+list(frozen['choices'].values())
    q=np.array(g['body_origin_pivot_vector_module_mm'])/1000
    results=[];curves=[]
    for t in trials:
        # Preserve motor angles and every alignment-sensitivity case; only the
        # explicit conditional reference-frame hypothesis changes.
        t['refs']={k:reference_pose(v[:,2],q) for k,v in t['refs'].items()}
        methods={c[0]:evaluate(t,c)[0] for c in candidates}
        m=t['mask'];ref=t['refs']['fit'][:,2]
        angles={}
        for j,key in [('J4','trans'),('J5','right'),('J6','left')]:
            angle=np.r_[0.,np.cumsum(t[key])]/(g['projected_rotation_lever_arm_signed_mm'][j]/1000)
            angle=angle[m];angle-=angle[0]
            angles[j]=angle
        angles['pair']=t['wheel'][m]-t['wheel'][m][0]
        angles['gyro']=t['gyro'][m]-t['gyro'][m][0]
        wheel_metrics={j:{'rms_deg':float(np.degrees(np.sqrt(np.mean((v-ref)**2)))),
                          'span_ratio':float(np.ptp(v)/np.ptp(ref))} for j,v in angles.items()}
        results.append(dict(label=t['label'],scope='B_held_out' if '-B-' in t['label'] else 'Q1_frame_identification',
                            alignment=t['alignment'],individual_angles=wheel_metrics,methods=methods))
        curves.append((t,angles))
    held=[r for r in results if r['scope']=='B_held_out']
    summary={c[0]:{s:{k:float(np.mean([r['methods'][c[0]][s][k] for r in held]))
                      for k in ('yaw_rms_deg','position_rms_mm','position_end_mm')}
                   for s in ('fit','fit_minus_10ms','fit_plus_10ms','mid','low','high')} for c in candidates}
    paths={p for t in trials for p in t['input_paths']}|{a.geometry,a.frozen,Path(__file__)}
    report=dict(status='conditional_frame_evaluation',method=__doc__,tag=a.tag,
                geometry=g,static_count_range_limit=2,frozen_source=str(a.frozen),
                frozen_choices=frozen['choices'],B_mean_of_trial_metrics=summary,trials=results,
                input_sha256={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths})
    a.output.mkdir(parents=True)
    (a.output/'results.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    fig,axs=plt.subplots(2,3,figsize=(15,8))
    for col,(t,angles) in enumerate((c for c in curves if '-B-' in c[0]['label'])):
        time=t['t'][t['mask']];time-=time[0];ref=t['refs']['fit']
        for j,v in angles.items():axs[0,col].plot(time,np.degrees(v-ref[:,2]),label=j)
        axs[0,col].set(title=t['label'],xlabel='Time (s)',ylabel='Angle difference (deg)')
        axs[1,col].plot(ref[:,0]*1000,ref[:,1]*1000,'k--',label='conditional motor reference')
        for c in candidates[:2]:
            pose=evaluate(t,c)[1];axs[1,col].plot(pose[:,0]*1000,pose[:,1]*1000,label=c[0])
        axs[1,col].set(xlabel='Module initial x (mm)',ylabel='Module initial y (mm)');axs[1,col].axis('equal')
        for ax in axs[:,col]:ax.grid(alpha=.25);ax.legend(fontsize=7)
    fig.suptitle('Q1 identifies frame only; B uses frozen models | nominal dimensions, no physical metrology')
    fig.tight_layout();fig.savefig(a.output/'B-comparison.png',dpi=150);plt.close(fig)
    for r in held:print(r['label'],{j:round(v['rms_deg'],3) for j,v in r['individual_angles'].items()})
    for name in ('wheel_only','gyro_heading_wheel_translation'):
        print(name,summary[name]['fit'])


if __name__=='__main__':main()
