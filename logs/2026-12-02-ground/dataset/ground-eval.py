import csv,gzip,json,sys,bisect,math
from statistics import mean,pstdev
from pathlib import Path
def L(p,cols):
    with gzip.open(p,'rt') as f:
        return [(float(r['t_host']),*[float(r[c]) if r[c] else math.nan for c in cols]) for r in csv.DictReader(f)]
def win(rows,t0,a,b): return [r for r in rows if a<=r[0]-t0<b]
def evaluate(run):
    run=Path(run); sig=run/'converted/signals'
    ev=[json.loads(l) for l in open(run/'converted/events.jsonl')]
    steps=[e for e in ev if e.get('event')=='float_step']
    od=L(sig/'odom_pose.csv.gz',['x_mm','y_mm','yaw_deg'])
    out=[]
    for st in steps:
        if st['kind'] not in('drive','steer'):continue
        t0,T=st['t'],st['seconds']
        o=win(od,t0,0,T+0.5)
        body=dict(dx=o[-1][1]-o[0][1],dy=o[-1][2]-o[0][2],dyaw=o[-1][3]-o[0][3]) if o else {}
        for u in (1,2,3):
            s=L(sig/f'u{u}_state.csv.gz',['wheel_body_rpm','steer_deg'])
            c=L(sig/f'u{u}_cmd.csv.gz',['steer_deg','wheel_body_rpm'])
            d=L(sig/f'u{u}_diag.csv.gz',['drive_mode_cmd_raw','steer_mode_cmd_raw','m1_current_raw','m2_current_raw','temp_c'])
            ct=[r[0] for r in c]
            def cmd_at(t): return c[max(bisect.bisect(ct,t)-1,0)]
            r=dict(kind=st['kind'],target=st['rpm'] if st['kind']=='drive' else st['deg'],unit=u,**body)
            if st['kind']=='drive':
                sg=1 if st['rpm']>0 else -1
                ss=win(s,t0,1.5,T); dd=win(d,t0,1,T)
                r.update(ripple_sd=pstdev(sg*x[1] for x in ss), mean_rpm=mean(sg*x[1] for x in ss),
                         steer_err_p95=sorted(abs(x[2]-cmd_at(x[0])[1]) for x in ss)[int(.95*len(ss))-1],
                         drive_raw=mean(abs(x[1]) for x in dd), m_cur=mean((abs(x[3])+abs(x[4]))/2 for x in dd),
                         steer_raw_abs=mean(abs(x[2]) for x in dd))
            else:
                dd=win(d,t0,0,T)
                r.update(steer_raw_peak=max(abs(x[2]) for x in dd), m_cur_peak=max(max(abs(x[3]),abs(x[4])) for x in dd))
            r['temp']=max(x[5] for x in win(d,t0,0,T))
            out.append(r)
    return out
if __name__=='__main__':
    print(json.dumps({r:evaluate(r) for r in sys.argv[1:]}))
