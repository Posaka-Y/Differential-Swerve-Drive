"""Replay actual C estimator; recorded wheel counts interpolated at ~1ms.
The record phase is approximate, not bit-exact live execution. Static bias is
acquired by the deployed C quality algorithm. Reference uses measured motor
angle and the existing constrained signal alignment, not commanded tracking.
"""
import argparse,csv,hashlib,json,subprocess
from pathlib import Path
import numpy as np
from fusion_replay import BASE,load_trials,relative_pose,reference_pose

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',type=Path,required=True);a=p.parse_args()
    a.output=a.output.resolve();a.output.mkdir(exist_ok=False)
    root=BASE.parents[1]
    trials=load_trials(['r90d'],2);results=[]
    for t in trials:
        label=t['label'];static=t['input_paths'][3];motion=BASE/'raw'/('sensor-'+label)/'samples.csv';out=a.output/(label+'.csv')
        args=['wsl.exe','-d','Ubuntu','--','firmware/build/host/test_odom_gyro',
              static.relative_to(root).as_posix(),motion.relative_to(root).as_posix(),out.relative_to(root).as_posix()]
        run=subprocess.run(args,cwd=root,capture_output=True,text=True)
        (a.output/(label+'.log')).write_text(run.stdout+run.stderr,encoding='utf-8')
        if run.returncode:raise RuntimeError(label+' native replay failed '+str(run.returncode))
        with out.open() as f:r=list(csv.DictReader(f))
        if len(r)!=len(t['t']) or any(int(x['faults']) for x in r):raise ValueError('Invalid replay '+label)
        pose=np.array([[float(x[k]) for k in ('x_mm','y_mm','yaw_rad')] for x in r]);pose[:,:2]/=1000
        relative=relative_pose(pose,t['mask']);refs=t['refs']
        if label.startswith('r90d-'):
            refs={k:reference_pose(v[:,2],np.array([-.1,-.3])) for k,v in refs.items()}
        metrics={}
        for case,ref in refs.items():
            error=relative-ref
            metrics[case]={'yaw_rms_deg':float(np.degrees(np.sqrt(np.mean(error[:,2]**2)))),
                           'position_rms_mm':float(np.sqrt(np.mean(np.sum(error[:,:2]**2,axis=1)))*1000)}
        results.append({'label':label,'training':t['training'],'metrics':metrics,'native':json.loads(run.stdout.splitlines()[-1]),
                        'input_sha256':{str(x.relative_to(root)):hashlib.sha256(x.read_bytes()).hexdigest() for x in (static,motion)}})
    groups={'original_validation':[r for r in results if not r['training'] and not r['label'].startswith('r90d-')],
            'angle90_B_conditional_frame':[r for r in results if r['label'].startswith('r90d-B-')]}
    summary={group:{case:{k:float(np.mean([r['metrics'][case][k] for r in rows])) for k in ('yaw_rms_deg','position_rms_mm')}
                    for case in rows[0]['metrics']} for group,rows in groups.items()}
    report={'method':__doc__,'trials':results,'summary':summary,'native_selftests':'PASS','all_replay_faults':0,
            'sources_sha256':{n:hashlib.sha256((root/n).read_bytes()).hexdigest() for n in ('firmware/src/odometry.c','firmware/src/odom_gyro.c','firmware/src/odom_quality.c','firmware/tests/test_odom_gyro.c')}}
    (a.output/'results.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(summary,indent=2))

if __name__=='__main__':main()
