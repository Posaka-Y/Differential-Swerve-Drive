"""Segment continuous bench capture using accepted goals and node timestamps."""
import argparse,csv,json,math,statistics,struct
from pathlib import Path

def duration(delta,v,a):
    return max(.2,1.875*abs(delta)/v,math.sqrt(5.773503*abs(delta)/a))

def analyse(path,program):
    states=[];diag=[];events=[];boots=set()
    for line in path.read_text().splitlines():
        try:r=json.loads(line)
        except json.JSONDecodeError:continue  # last line may be in-flight during monitoring
        d=bytes.fromhex(r['hex']);ident=int(r['id'],16)
        if 'program_update_accepted' in r:events.append(r['program_update_accepted'])
        if 0x2b1<=ident<=0x2b3:
            q=struct.unpack('<QQQIIIiiiiiHHI',d);boots.add(q[2])
            states.append(dict(us=q[5],seq=q[3],angle=q[6]/1000,rate=q[7]/1000,wheel=q[8]/1000,
                rpm=[q[9]/1000,q[10]/1000],active=bool(q[11]&1),errors=q[13]))
        elif 0x2d1<=ident<=0x2d3:
            a,b=struct.unpack_from('<hh',d,32)
            diag.append(dict(us=struct.unpack_from('<I',d,28)[0],current=[a+b,a-b],temperature=d[46],period=struct.unpack_from('<H',d,56)[0]))
    active=[i for i,s in enumerate(states) if s['active']]
    if not active:raise ValueError('No active state')
    first=active[0];origin_us=states[first]['us'];origin_angle=states[max(0,first-1)]['angle']
    def seconds(us):return (((us-origin_us+0x80000000)&0xffffffff)-0x80000000)/1e6
    for s in states:s['t']=seconds(s['us'])
    boundaries=[(0,program[0])]+[(seconds(e['node_us']),e['goal']) for e in events]
    rows=[];old_wheel=old_angle=0
    for i,(t,g) in enumerate(boundaries):
        end=boundaries[i+1][0] if i+1<len(boundaries) else min(90,states[-1]['t'])
        transition=max(duration(g['wheel_rpm']-old_wheel,300,1500),duration(g['steer_offset_deg']-old_angle,360,2250))
        begin=t+max(2,transition+1)
        ss=[s for s in states if begin<=s['t']<end-.2]
        old_wheel=g['wheel_rpm'];old_angle=g['steer_offset_deg']
        if not ss:continue
        goal_angle=origin_angle+g['steer_offset_deg'];speeds=[s['wheel'] for s in ss]
        rows.append(dict(goal_index=i,at_s=g['at_s'],wheel_goal=g['wheel_rpm'],steer_offset=g['steer_offset_deg'],samples=len(ss),
            steady_from_s=begin,steady_until_s=end-.2,wheel_mean=statistics.mean(speeds),
            wheel_rms_error=math.sqrt(statistics.mean((v-g['wheel_rpm'])**2 for v in speeds)),
            wheel_min=min(speeds),wheel_max=max(speeds),
            steer_rms_error=math.sqrt(statistics.mean((s['angle']-goal_angle)**2 for s in ss)),
            steer_max_abs_error=max(abs(s['angle']-goal_angle) for s in ss)))
    return dict(states=len(states),active_duration_s=states[active[-1]]['t'],boot_count=len(boots),accepted_updates=len(events),
        sequence_gaps=sum(b['seq']-a['seq']-1 for a,b in zip(states,states[1:])),
        state_error_samples=sum(bool(s['errors']) for s in states),
        max_observed_current_raw_50Hz=max(abs(v) for d in diag for v in d['current']),
        max_temperature_c=max(d['temperature'] for d in diag),
        max_control_period_us=max(d['period'] for d in diag if d['period']!=65535),
        rotor_peak_rpm=max(abs(v) for s in states for v in s['rpm']),final_state=states[-1],segments=rows)

def main():
    a=argparse.ArgumentParser(description=__doc__);a.add_argument('--log',required=True);a.add_argument('--program',required=True);a.add_argument('--output',required=True);p=a.parse_args()
    result=analyse(Path(p.log),json.loads(Path(p.program).read_text(encoding='utf-8-sig')))
    out=Path(p.output);out.parent.mkdir(parents=True,exist_ok=True);out.write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
    for s in result['segments']:print(json.dumps({k:s[k] for k in ('wheel_goal','steer_offset','wheel_mean','wheel_rms_error','steer_max_abs_error')},ensure_ascii=False))
    print(json.dumps({k:v for k,v in result.items() if k!='segments'},ensure_ascii=False))
if __name__=='__main__':main()
