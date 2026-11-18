"""Compare actually transmitted F405 pose against measured motor angle.
Time alignment is constrained by MCU start bracket, using raw gyro, not the
published fused estimate. No scale fitting. Position reference remains conditional
on nominal fixture geometry; CAN gaps are reported, not hidden as accuracy proof.
"""
import argparse,csv,json,math
from pathlib import Path
import numpy as np
from scipy.signal import savgol_filter
from compare_actual_motion import BASE,fit_offset
from fusion_replay import reference_pose,relative_pose

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--tag',required=True)
    p.add_argument('--can-log',type=Path,required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args()
    if a.output.exists():raise FileExistsError(a.output)
    streams={k:[] for k in ('0x304','0x344','0x354')};invalid=0
    with a.can_log.open() as f:
        for line in f:
            try:r=json.loads(line)
            except ValueError:continue
            if r['id'] in streams:streams[r['id']].append(r)
    batch=BASE/'raw'/('batch-'+a.tag);g=json.loads((batch/'geometry.json').read_text())
    q=np.array(g['body_origin_pivot_vector_module_mm'])/1000;reports=[];curves=[];statics=[]
    for directory in sorted((BASE/'raw').glob('sensor-'+a.tag+'-*')):
        label=directory.name.removeprefix('sensor-')
        if not (directory/'samples.csv').exists():continue
        with (directory/'samples.csv').open() as f:rows=list(csv.DictReader(f))
        h=json.loads((directory/'header.json').read_text());st=np.array([int(x['encoder_us']) for x in rows])/1e6
        pr=[x for x in streams['0x304'] if st[0]<=x['capture_us']/1e6<=st[-1]]
        if len(pr)<50:continue
        if len({(x['boot'],x['config_revision'],x['frame_epoch']) for x in pr})!=1:raise ValueError('Generation change')
        if any(x['value']['validity']!=63 for x in pr):raise ValueError('Invalid live pose '+label)
        pt=np.array([x['capture_us'] for x in pr])/1e6;v=np.array([[x['value'][k] for k in ('x_mm','y_mm','yaw_deg')] for x in pr]);v[:,:2]/=1000;v[:,2]=np.radians(v[:,2])
        meta={'label':label,'ram_samples':len(rows),'ram_missed':h['missed'],'can_pose_samples':len(pr),'can_pose_max_gap_ms':float(np.max(np.diff(pt))*1000),'can_pose_seq_gaps':sum(max(0,y['sequence']-x['sequence']-1) for x,y in zip(pr,pr[1:]))}
        if '-S0-' in label or '-S1-' in label:
            meta.update(duration_s=float(pt[-1]-pt[0]),yaw_drift_deg=float(np.degrees(v[-1,2]-v[0,2])),position_drift_mm=((v[-1,:2]-v[0,:2])*1000).tolist(),count_ranges={j:max(int(x['count_'+j]) for x in rows)-min(int(x['count_'+j]) for x in rows) for j in ('J4','J5','J6')});statics.append(meta);continue
        motor=BASE/'raw'/('motor-'+label)/'motor.jsonl'
        if not motor.exists():continue
        events=[json.loads(x) for x in motor.read_text().splitlines()]
        if not any(x.get('result')=='sequence_complete' for x in events):continue
        m=[x for x in events if 'segment' in x];mt=np.array([x['host_perf_counter_ns'] for x in m])/1e9;ma=-np.array([x['actual_rad'] for x in m]);grid=np.arange(mt[0],mt[-1],.02)
        mr=savgol_filter(np.interp(grid,mt,ma),7,3,deriv=1,delta=.02)
        it,idx=np.unique([int(x['imu_us']) for x in rows],return_index=True);it=it/1e6
        qualities=[x for x in streams['0x354'] if st[0]<=x['capture_us']/1e6<=st[-1] and x['value']['bias_degps'] is not None]
        if not qualities:raise ValueError('No bias metadata')
        bias=np.interp(it,[x['capture_us']/1e6 for x in qualities],[x['value']['bias_degps'] for x in qualities])
        gr=-np.array([int(rows[i]['gz_raw'])*2000/32768 for i in idx])*math.pi/180-np.radians(bias)
        start=json.loads((BASE/'config'/('start-'+label+'.json')).read_text());command=st[0]-h['period_us']/1e6
        low=start['host_start_before_perf_ns']/1e9-command;high=start['host_start_after_perf_ns']/1e9-command
        offset,err=fit_offset(grid,mr,it,gr,low,high);mask=(pt>=mt[0]-low)&(pt<=mt[-1]-high)
        pose=relative_pose(v,mask);t=pt[mask]
        if len(t)<100:raise ValueError('Too few common samples')
        cnt=np.array([[int(x['count_'+j]) for j in ('J4','J5','J6')] for x in rows]);wa=-(cnt[:,1]+cnt[:,2])*(58*math.pi/8192)/160
        wheel=np.interp(t,st,wa);wheel-=wheel[0];metrics={}
        for name,off in {'fit':offset,'minus10ms':max(low,offset-.01),'plus10ms':min(high,offset+.01),'low':low,'high':high}.items():
            angle=np.interp(t+off,mt,ma);angle-=angle[0];ref=reference_pose(angle,q);e=pose-ref
            metrics[name]={'fused_yaw_rms_deg':float(np.degrees(np.sqrt(np.mean(e[:,2]**2)))),'wheel_yaw_rms_deg':float(np.degrees(np.sqrt(np.mean((wheel-angle)**2)))),'conditional_position_rms_mm':float(np.sqrt(np.mean(np.sum(e[:,:2]**2,axis=1)))*1000),'yaw_end_error_deg':float(np.degrees(e[-1,2]))}
            if name=='fit':curves.append((label,t-t[0],np.degrees(e[:,2]),np.degrees(wheel-angle)))
        meta.update(alignment_bracket_ms=(high-low)*1000,alignment_boundary_ms=min(offset-low,high-offset)*1000,metrics=metrics);reports.append(meta)
    a.output.mkdir(parents=True)
    report={'method':__doc__,'tag':a.tag,'can_log':str(a.can_log),'statics':statics,'trials':reports,'geometry':g}
    (a.output/'results.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    n=len(curves);fig,axs=plt.subplots(max(1,math.ceil(n/4)),4,figsize=(16,3*max(1,math.ceil(n/4))),squeeze=False)
    for ax,(label,t,fused,wheel) in zip(axs.ravel(),curves):
        ax.plot(t,wheel,label='wheel only');ax.plot(t,fused,label='F405 transmitted fusion');ax.set(title=label,xlabel='s',ylabel='difference from motor (deg)');ax.grid(alpha=.25);ax.legend(fontsize=7)
    for ax in axs.ravel()[n:]:ax.set_visible(False)
    fig.tight_layout();fig.savefig(a.output/'yaw-comparison.png',dpi=140);plt.close(fig)
    print(json.dumps({'statics':statics,'trials':[{'label':r['label'],**r['metrics']['fit'],'can_gaps':r['can_pose_seq_gaps']} for r in reports]},indent=2))

if __name__=='__main__':main()
