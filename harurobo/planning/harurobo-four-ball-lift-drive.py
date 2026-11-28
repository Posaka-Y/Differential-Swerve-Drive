import json,math,sys
from pathlib import Path
import numpy as np
folder=Path(__file__).resolve().parent
src=(folder/'harurobo-four-ball-curves.py').read_text(encoding='utf-8')
ns={'__name__':'lift','__file__':str(folder/'harurobo-four-ball-curves.py')}
exec(compile(src.split('ops,reports=choose()')[0],'<curve>','exec'),ns)
T=ns['ns']; valid=ns['valid_s']; arms=ns['start_angles']; idx=T['i_ball']; camp=T['model']['camp']
arm_at=T['arm_at']; drive_at=ns['drive_at']; stage=T['stage']; ops,reports=ns['choose']()
raw=json.loads((folder/'harurobo-four-ball-curve-data.json').read_text(encoding='utf-8'))
base=T['export'](T['schedule'](ops,True)[0])
assert abs(base['seconds']-raw['timelines']['curved']['seconds'])<.001,(base['seconds'],raw['timelines']['curved']['seconds'])
def defined(s):
 hold,lift,carry,steer,move,aim=s
 assert hold['typ']=='wait' and lift['typ']==carry['typ']==aim['typ']=='arm' and move['typ']=='move'
 assert lift['new'][4]==carry['new'][4]==195 and lift['pose'][4]<0
 assert hold['balls'].count(1)==1 and lift['balls']==hold['balls']
def lower_clearance_time(lift,floor_clear):
 low=0.; high=lift['t']
 for _ in range(28):
  mid=(low+high)/2
  if arm_at(lift,mid)[1]+162.149<floor_clear:low=mid
  else:high=mid
 return high
def test_group(s,clear,extra_wait=0.):
 hold,lift,carry,steer,move,aim=s
 hold_t=hold['t']; lift_finish=hold_t+lift['t']; carry_finish=lift_finish+carry['t']
 st=steer['t'] if steer else 0.
 drive_start=max(hold_t+lower_clearance_time(lift,clear)+extra_wait,st)
 aim_start=max(carry_finish,drive_start+move['t']-aim['t'])
 duration=max(drive_start+move['t'],aim_start+aim['t'])
 old_angles=hold['angles']; removed=tuple(idx[i] for i,v in enumerate(hold['balls']) if v)
 other_balls=[(*point,32.5) for i,point in enumerate(T['field_balls']) if i not in removed]
 def full(t):
  if t<drive_start:
   if steer: xyz,angles,rpm,direction=drive_at(steer,t)
   else: xyz,angles,rpm,direction=move['pose'][:3],old_angles,0,None
  else: xyz,angles,rpm,direction=drive_at(move,t-drive_start)
  if t<lift_finish: potential=arm_at(lift,t-hold_t)
  elif t<aim_start: potential=arm_at(carry,t-lift_finish)
  else: potential=arm_at(aim,t-aim_start)
  return xyz+list(potential),angles,rpm,direction
 details={'minRim':None,'launchHeight':float(arm_at(lift,drive_start-hold_t)[1]+162.149)}
 checks=sorted(set(np.linspace(0,duration,max(161,math.ceil(duration/.018))) .tolist()+[hold_t,st,drive_start,lift_finish,carry_finish,aim_start,duration]))
 first_rim=None; before=math.inf; minimum=math.inf
 for t in checks:
  pose,angles,rpm,_=full(t)
  q=(*pose[3:6],0); wood=tuple(float(a-b) for a,b in zip(arms,angles))
  if not valid(pose[:2],q,pose[2],removed,1,steering=wood)[0]:return None,('obstacle',round(t,3))
  if not T['check'](pose[:2],q,pose[2],removed,6)[0]:return None,('existing margin',round(t,3))
  sphere=T['model']['geo'](q,pose[2])[1]+[*pose[:2],0]
  margin=sphere[2]-382.5
  if any(math.dist(sphere,b)<66 for b in other_balls):return None,('carried ball',round(t,3))
  rim=math.dist(sphere[:2],camp)<180
  if rim:
   if margin<6.99:return None,('rim',round(t,3),round(margin,3))
   if first_rim is None:first_rim=t
   minimum=min(minimum,margin)
  if drive_start-1e-7<=t<lift_finish:before=min(before,sphere[2]-32.5)
  key=tuple(round(n,3) for n in q)
  if key not in T['arms_checked']:
   for p,depth in T['M'].collisions(T['M'].frames(T['M'].state(zip(T['joints'],q)))).items():
    if frozenset(p) not in T['M'].touching_links and depth>T['initial'].get(p,0)+.0005:
     return None,('self',round(t,3),str(p))
   T['arms_checked'].add(key)
  if rpm>T['MOTOR']:return None,('rpm',round(t,3))
 if not first_rim:return None,('no rim entry',)
 details.update(minRim=round(float(minimum),3), launch=round(float(drive_start),3),
                liftInMotion=round(float(max(lift_finish-drive_start,0)),3),
                topToRim=round(float(first_rim-lift_finish),3))
 bounds=[(0.,'吸着保持を確認・発進方向へ操舵'),(hold_t,'球を床から離す'),
         (drive_start,'発進しながらZを上げる'),(lift_finish,'Z上限・カゴへ搬送'),
         (aim_start,'カゴ上の解放点へ位置合わせ'),(duration,'')]
 result=[]
 bounds=sorted(bounds,key=lambda pair:pair[0])
 for (a,label),(b,_) in zip(bounds,bounds[1:]):
  if b-a<1e-7:continue
  result.append((b-a,lambda t,start=a:full(start+t),hold,label,True))
 return (result,details),None
statuses=[]; notes=[]; last=0
for i,o in enumerate(ops):
 if o['typ']!='wait' or not o.get('drop'):continue
 indices=[j for j in range(last,i) if ops[j]['typ']=='wait' and 1 in ops[j]['balls']]
 assert len(indices)==1
 h=indices[0]
 statuses.extend(T['schedule'](ops[last:h],True)[0])
 hold=ops[h]; lift=ops[h+1]; carry=ops[h+2]
 tail=ops[h+3:i]
 steer=tail[0] if tail[0]['typ']=='steer' else None
 rest=tail[1:] if steer else tail
 assert len(rest)==2,[(x['typ'],x['label']) for x in tail]
 move,aim=rest
 sequence=hold,lift,carry,steer,move,aim
 defined(sequence)
 details=None
 for gate in (1,3,6,10,16,24,36,50,75,110,155,210,280,350):
  result,reason=test_group(sequence,gate)
  if result:
   generated,details=result; details['gate']=gate
   statuses+=generated; break
  print('retry ball',len(notes)+1,'gate',gate,reason,flush=True)
 if details is None:
  statuses.extend(T['schedule'](ops[h:i],True)[0])
  details={'gate':None,'minRim':7.149,'launchHeight':357.149,'topToRim':None,'liftInMotion':0}
 durations=T['schedule'](ops[h:i],True)[0]
 details['priorFlight']=round(sum(s[0] for s in durations),3)
 details['newFlight']=round(sum(s[0] for s in generated),3) if details['gate'] is not None else details['priorFlight']
 notes.append(details);print('ball',len(notes),details,flush=True)
 statuses.append(stage(wait=o)); last=i+1
statuses.extend(T['schedule'](ops[last:],True)[0])
fresh=T['export'](statuses)
raw['timelines']={'curved':raw['timelines']['curved'],'liftDrive':fresh}
raw['liftNotes']=notes
(folder/'harurobo-four-ball-lift-drive.json').write_text(json.dumps(raw,ensure_ascii=False,separators=(',',':')),encoding='utf-8')
print('total',fresh['seconds'],fresh['confirm'],fresh['peak'],'saved',round(base['seconds']-fresh['seconds'],4),flush=True)
