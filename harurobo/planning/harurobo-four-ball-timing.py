import itertools,json,math,re,runpy,sys
from pathlib import Path
import numpy as np
scratch=Path(__file__).resolve().parent
model=runpy.run_path(str(scratch/'harurobo-four-ball-plan.py'))
source=Path(sys.argv[1]).read_text(encoding='utf-8')
plan=json.loads(source)
raw=plan['commands']
raw=raw[next(i for i,c in enumerate(raw) if c[0]=='resume'):]
end_index=max(i for i,c in enumerate(raw) if c[0]=='release')
ref_pose=raw[0][2]; raw=raw[1:end_index+1]
RADIUS=34.0; DRIVE=32/11; STEER=8/11; MOTOR=469.0
WHEEL_SPEED=RADIUS*math.tau/60*MOTOR*DRIVE
STEER_SPEED=min(60,MOTOR*STEER)*6
VELOCITY=(395*32/90*6,395*96/60,416*math.pi*36/60)
ACCEL=(math.degrees(3),1200,1800)
TIRE_ACCEL=1500
check=model['valid']
M=model['M']; joints=model['joints']
initial=M.collisions(M.frames(M.state([])))
arms_checked=set()
field_balls=model['balls']
i_ball=[next(i for i,b in enumerate(field_balls) if list(b)==xy) for xy,_ in plan['balls']]
def profile(distance,speed,acc):
 distance=abs(distance)
 if distance<1e-9:return 0.0,lambda t:(1.0,0.0)
 v=min(speed,math.sqrt(acc*distance)); ramp=v/acc
 cruise=max(0,(distance-v*ramp)/v); length=2*ramp+cruise
 def sample(t):
  if t<=0:return 0.,0.
  if t>=length:return 1.,0.
  if t<ramp:return .5*acc*t*t/distance,acc*t
  if t<ramp+cruise:return (.5*v*ramp+v*(t-ramp))/distance,v
  left=length-t
  return 1-.5*acc*left*left/distance,acc*left
 return length,sample
def nearest(old,target):return old+(target-old+90)%180-90
def make_ops():
 pose=list(ref_pose); angles=[-76.56,141.59,-135.]; ops=[]; balls=[0]*4
 for typ,label,args in raw:
  if typ=='arm':
   new=pose[:3]+args[:3]
   fitted=[profile(v-u,sp,a) for u,v,sp,a in zip(pose[3:],new[3:],VELOCITY,ACCEL)]
   duration=max(t for t,_ in fitted)
   if duration>0:ops.append(dict(typ=typ,label=label,t=duration,pose=pose,new=new,angles=angles,balls=balls,profiles=fitted))
   pose=new
  elif typ=='move':
   new=args+pose[3:]; travel=math.dist(pose[:2],new[:2])
   if travel<.001:continue
   direction=math.degrees(math.atan2(new[1]-pose[1],new[0]-pose[0]))
   wanted=[nearest(angle,direction) for angle in angles]
   fitted=[profile(v-u,STEER_SPEED,3600) for u,v in zip(angles,wanted)]
   duration=max(t for t,_ in fitted)
   if duration>0:ops.append(dict(typ='steer',label='停止・操舵',t=duration,pose=pose,new=pose,angles=angles,wanted=wanted,balls=balls,profiles=fitted))
   angles=wanted
   duration,prof=profile(travel,WHEEL_SPEED,TIRE_ACCEL)
   ops.append(dict(typ=typ,label=label,t=duration,pose=pose,new=new,angles=angles,balls=balls,prof=prof,dir=direction));pose=new
  else:
   if typ in ('hold','release'):
    balls=balls.copy();balls[args]=1 if typ=='hold' else 2
   ops.append(dict(typ='wait',label=label if typ!='release' else '解放・収納確認',t=.42 if typ=='hold' else .84,pose=pose,new=pose,angles=angles,balls=balls,drop=typ=='release'))
   if typ=='release':
    balls=balls.copy();balls[args]=3
 ops.append(dict(typ='wait',label='4球収納完了',t=0,pose=pose,new=pose,angles=angles,balls=balls))
 return ops
def arm_at(arm,t):
 T=arm['t']
 return [p+(q-p)*f(t*axisT/T)[0] for p,q,(axisT,f) in zip(arm['pose'][3:],arm['new'][3:],arm['profiles'])]
def drive_at(move,t):
 if move['typ']=='steer':
  T=move['t']; f=[x[1](t*x[0]/T) for x in move['profiles']]
  signs=[1 if y>x else -1 for x,y in zip(move['angles'],move['wanted'])]
  a=[x+(y-x)*p[0] for x,y,p in zip(move['angles'],move['wanted'],f)]
  n=[sg*p[1]*x[0]/T/6/STEER for sg,p,x in zip(signs,f,move['profiles'])]
  return move['pose'][:3],a,int(round(max(map(abs,n),default=0))),None
 progress,speed=move['prof'](t)
 xy=[x+(y-x)*progress for x,y in zip(move['pose'][:3],move['new'][:3])]
 n=speed/(RADIUS*math.tau)*60/DRIVE
 return xy,move['angles'],int(round(n)),move['dir'] if speed>1 else None
def stage(arm=None, drive=None, wait=None, align='start', overlap=None):
 if wait:
  return (wait['t'],lambda t:(wait['pose'],wait['angles'],0,None),wait,wait['label'],False)
 arm_t=arm['t'] if arm else 0; drive_t=drive['t'] if drive else 0
 duration=arm_t+drive_t-(overlap if overlap is not None else min(arm_t,drive_t))
 t_arm=0 if align=='start' else duration-arm_t
 t_drive=0 if align=='end' else duration-drive_t
 op=arm or drive
 ball=op['balls']
 def sample(t):
  q=arm_at(arm,t-t_arm) if arm else drive['pose'][3:]
  xyz,angles,rpm,direction=drive_at(drive,t-t_drive) if drive else (arm['pose'][:3],arm['angles'],0,None)
  return xyz+list(q),angles,rpm,direction
 return duration,sample,op,('走行とアームを同時に動かす' if arm and drive else op['label']),arm is not None and drive is not None
def clearance_test(s):
 duration,sample,op,_,_=s
 removed=tuple(i_ball[i] for i,v in enumerate(op['balls']) if v)
 holding=1 in op['balls']
 for t in np.linspace(0,duration,61):
  pos,*_=sample(t)
  q=(*pos[3:],0)
  if not check(pos[:2],q,pos[2],removed,6)[0]:return False
  if holding:
   sphere=model['geo'](q,pos[2])[1]
   center=np.array([pos[0],pos[1],0])+sphere
   if math.dist(center[:2],model['camp'])<180 and center[2]-32.5<356:return False
  key=tuple(round(v,2) for v in q)
  if key not in arms_checked:
   for p,d in M.collisions(M.frames(M.state(zip(joints,q)))).items():
    if frozenset(p) not in M.touching_links and d>initial.get(p,0)+.0005:return False
   arms_checked.add(key)
 return True
def schedule(ops,cooperate):
 statuses=[]; i=0;pairs=[]
 while i<len(ops):
  op=ops[i]; j=i+1
  # Arrival aiming uses the end of a translation. Departure can start once Z is fully raised.
  eligible=lambda x:x['typ']=='arm' and x['pose'][4]==195 and x['new'][4]==195
  s=None
  if cooperate and j<len(ops):
   other=ops[j]
   if eligible(op) and other['typ'] in ('move','steer'): arm,drive,align=op,other,'start'
   elif op['typ']=='move' and eligible(other):arm,drive,align=other,op,'end'
   else:arm=None
   if arm:
    for ratio in (1,.75,.5,.25):
     val=min(arm['t'],drive['t'])*ratio
     attempt=stage(arm=arm,drive=drive,align=align,overlap=val)
     if clearance_test(attempt):
      s=attempt;pairs.append((arm['label'],drive['typ'],round(val,3)));i+=1;break
  if s is None:
   typ=op['typ']
   s=stage(arm=op) if typ=='arm' else stage(drive=op) if typ in ('move','steer') else stage(wait=op)
  statuses.append(s);i+=1
 return statuses,pairs
def export(statuses):
 t=0.;result=[];stamps=[]; labels=[];peak=0
 for duration,sample,op,label,overlap in statuses:
  if label not in labels:labels.append(label)
  for k,relative in enumerate(np.linspace(0,duration,max(2,1+math.ceil(duration*30)))):
   if duration>0 and relative>=duration:continue
   pose,angles,rpm,direction=sample(relative);peak=max(peak,rpm)
   balls=op['balls']
   mask=sum(v*4**i for i,v in enumerate(balls))
   bottom=max(0,pose[4]+162.149) if 1 in balls else max(0,357.149-4905*relative**2) if 2 in balls else -1
   result.append([round(t+relative,4),*[round(x,2) for x in pose],*[round(x,2) for x in angles],rpm,None if direction is None else round(direction,2),mask,round(bottom,1),labels.index(label)])
   if not duration:break
  t+=duration
  if op.get('drop'):stamps.append(round(t,3))
 return dict(seconds=round(t,4),frames=result,labels=labels,confirm=stamps,peak=peak)
ops=make_ops()
timelines={}
for name,cooperate in [('sequential',False),('coordinated',True)]:
 stages,pairs=schedule(ops,cooperate); timelines[name]=export(stages)
 print(name,{k:v for k,v in timelines[name].items() if k not in ('frames','labels')},pairs,flush=True)
print('limits',WHEEL_SPEED,STEER_SPEED,VELOCITY,ACCEL,flush=True)
(scratch/'harurobo-four-ball-timed-data.json').write_text(json.dumps({'timelines':timelines,'balls':plan['balls'],'marks':plan['marks'][2:],'routes':[[o['pose'][:2],o['new'][:2]] for o in ops if o['typ']=='move']},ensure_ascii=False,separators=(',',':')),encoding='utf-8')
