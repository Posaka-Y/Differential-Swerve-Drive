"""Measure finite bench trials from node timestamps, excluding stop ramp from cruise."""
import argparse,json,math,statistics,struct
from pathlib import Path

def analyse(path):
    summary=json.loads(Path(str(path)+'.summary.json').read_text())
    states=[];commands=[];temperatures=[]
    for line in path.read_text().splitlines():
        row=json.loads(line);d=bytes.fromhex(row['hex']);ident=int(row['id'],16)
        if 0x2b1<=ident<=0x2b3:
            q=struct.unpack('<QQQIIIiiiiiHHI',d)
            states.append(dict(us=q[5],angle=q[6]/1000,rate=q[7]/1000,
                               wheel=q[8]/1000,active=bool(q[11]&1),rpm=[q[9]/1000,q[10]/1000]))
        elif 0x2d1<=ident<=0x2d3:
            a,b=struct.unpack_from('<hh',d,32);commands.extend([a+b,a-b]);temperatures.append(d[46])
    active=[i for i,s in enumerate(states) if s['active']]
    if not active:raise ValueError('No active state')
    first=active[0];origin=states[first]['us'];start=states[max(0,first-1)]['angle']
    for s in states:s['t']=(((s['us']-origin+0x80000000)&0xffffffff)-0x80000000)/1e6
    duration=summary['duration_ms']/1000
    request=summary['wheel_request'];delta=summary['angle_request'];goal=start+delta
    motion=[s for s in states if 0<=s['t']<duration]
    settled=None;candidate=None
    for s in motion:
        if abs(s['angle']-goal)<=.5 and abs(s['rate'])<=6:
            if candidate is None:candidate=s['t']
            if s['t']-candidate>=.1 and settled is None:settled=candidate
        else:candidate=None
    strict_settled=candidate if candidate is not None and motion[-1]['t']-candidate>=.1 else None
    wheel_t=max(.2,1.875*abs(request)/300,math.sqrt(5.773503*abs(request)/1500))
    stop_window=max(1,math.ceil(wheel_t*1000)/1000) if summary.get('profile',0) else 1
    cruise_start=2
    cruise=[s for s in states if cruise_start<=s['t']<duration-stop_window-.1]
    if not cruise:
        cruise_start=1
        cruise=[s for s in states if cruise_start<=s['t']<duration-stop_window-.1]
    speeds=[s['wheel'] for s in cruise]
    onset=next((s['t'] for s in motion if request and s['wheel']*math.copysign(1,request)>=abs(request)*.8),None)
    overshoot=max(0,max((s['angle']-goal)*math.copysign(1,delta) for s in motion)) if delta else None
    return dict(trial=path.stem,build_tag=summary['info']['tag'],profile=summary.get('profile',0),wheel_request=request,angle_request=delta,
        duration_s=duration,steer_start_deg=start,steer_goal_deg=goal,
        steer_final_error_deg=states[-1]['angle']-goal,steer_overshoot_deg=overshoot,
        steer_first_dwell_0p5deg_100ms_s=settled,
        steer_settled_0p5deg_100ms_s=strict_settled,
        steer_max_hold_error_deg=max(abs(s['angle']-start) for s in motion) if not delta else None,
        steer_wheel_coupling_rms_rpm=math.sqrt(statistics.mean(s['wheel']**2 for s in motion if s['t']<1.5)) if delta and not request else None,
        wheel_onset80_s=onset,cruise_start_s=cruise_start,cruise_samples=len(cruise),stop_window_s=stop_window,
        steer_cruise_rms_error_deg=math.sqrt(statistics.mean((s['angle']-goal)**2 for s in cruise)),
        steer_cruise_max_error_deg=max(abs(s['angle']-goal) for s in cruise),
        wheel_mean_rpm=statistics.mean(speeds),wheel_rms_error_rpm=math.sqrt(statistics.mean((v-request)**2 for v in speeds)),
        wheel_std_rpm=statistics.pstdev(speeds),wheel_min_rpm=min(speeds),wheel_max_rpm=max(speeds),
        wheel_stuck_fraction=sum(abs(v)<max(1,abs(request)*.2) for v in speeds)/len(speeds) if request else None,
        observed_command_peak_raw_50Hz=max(abs(v) for v in commands),max_temperature_c=max(temperatures),
        states=summary['states'],sequence_gaps=summary['sequence_gaps'],can_error_frames=summary['error_frames'],
        final_rotor_rpm=states[-1]['rpm'],final_active=states[-1]['active'],stop_reason=summary['last_result']['reason'])

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--logs',required=True);p.add_argument('--output',required=True);a=p.parse_args()
    values=[analyse(p) for p in sorted(Path(a.logs).rglob('*.jsonl')) if Path(str(p)+'.summary.json').exists()]
    dest=Path(a.output);dest.parent.mkdir(parents=True,exist_ok=True);dest.write_text(json.dumps(values,indent=2)+'\n',encoding='utf-8')
    for v in values:
        print(json.dumps({k:v[k] for k in ('trial','profile','steer_overshoot_deg','steer_settled_0p5deg_100ms_s','steer_final_error_deg','wheel_rms_error_rpm','wheel_stuck_fraction','observed_command_peak_raw_50Hz','sequence_gaps')},ensure_ascii=False))
if __name__=='__main__':main()
