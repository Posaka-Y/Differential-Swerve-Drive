import json,math,sys,runpy
from pathlib import Path
import numpy as np
from numpy.polynomial.polynomial import Polynomial
folder=Path(__file__).resolve().parent
infile=Path(sys.argv[1])
source=(folder/'harurobo-four-ball-timing.py').read_text(encoding='utf-8')
ns={'__name__':'__main__','__file__':str(folder/'harurobo-four-ball-timing.py')}
exec(compile(source.split('ops=make_ops()')[0],'<timing>','exec'),ns)
actual=(folder/'harurobo-four-ball-plan.py').read_text(encoding='utf-8')
actual=actual.replace('def geo(q,yaw):','def geo(q,yaw,steering=()):').replace('M.state(zip(joints,q))','M.state([*zip(joints,q),*zip(("steering_link_1","steering_link_2","steering_link_3"),steering)])')
actual=actual.replace('pad=0,which=False','pad=0,which=False,steering=()').replace('out,sp=geo(q,yaw)','out,sp=geo(q,yaw,steering)')
real={'__name__':'verification','__file__':str(folder/'harurobo-four-ball-plan.py')};exec(compile(actual,'<steering>','exec'),real)
plan=ns['plan']; ops_init=ns['make_ops']()
C=2*math.pi*ns['RADIUS']; DRIVE=ns['DRIVE']; STEER=ns['STEER']; CAP=ns['MOTOR']
valid0=ns['check']; valid_s=real['valid']; arm_profile=ns['profile']
qcarry=(-110,195,250,0); start_angles=np.array([-76.56,141.59,-135.])
rad=np.pi/180; A=ns['TIRE_ACCEL']; MAX_STEER_ACC=3600*rad
def norm(v):return np.linalg.norm(v,axis=-1)
def make_curve(A0,B0,D0,L):
 p,b,d=map(lambda x:np.array(x[:2]),(A0,B0,D0))
 incoming=(b-p)/norm(b-p); outgoing=(d-b)/norm(d-b)
 trim=min(L,.68*norm(b-p),.68*norm(d-b))
 begin=b-trim*incoming; end=b+trim*outgoing
 control=np.array([begin,begin+trim*.4*incoming,begin+trim*.8*incoming,end-trim*.8*outgoing,end-trim*.4*outgoing,end])
 def line(a,b):
  n=max(2,int(np.ceil(norm(b-a)/5))+1)
  return np.linspace(a,b,n),np.tile(b-a,(n,1)),np.zeros(n)
 def bezier(ctrl,t):
  order=len(ctrl)-1
  return sum(math.comb(order,i)*t[:,None]**i*(1-t[:,None])**(order-i)*p for i,p in enumerate(ctrl))
 t=np.linspace(0,1,max(121,math.ceil(trim/1.6)))
 points=bezier(control,t)
 deriv=bezier(5*np.diff(control,axis=0),t); second=bezier(20*np.diff(control,n=2,axis=0),t)
 k=(deriv[:,0]*second[:,1]-deriv[:,1]*second[:,0])/norm(deriv)**3
 a,da,ka=line(p,begin); c,dc,kc=line(end,d)
 pts=np.r_[a[:-1],points,c[1:]]; v=np.r_[da[:-1],deriv,dc[1:]]; k=np.r_[ka[:-1],k,kc[1:]]
 angle=np.unwrap(np.arctan2(v[:,1],v[:,0]))
 s=np.r_[0,np.cumsum(norm(np.diff(pts,axis=0)))]; ds=np.diff(s)
 dk=np.gradient(k,s)
 # Joint velocity and steering acceleration use the same path speed.
 motor_per_mm=(60/C/DRIVE + np.abs(k)*60/(math.tau*STEER))
 speedmax=np.minimum.reduce((CAP/motor_per_mm,np.minimum(ns['STEER_SPEED']*rad/np.maximum(np.abs(k),1e-12),1e6),
  np.sqrt(A*.86/np.maximum(np.abs(k),1e-12)),np.sqrt(MAX_STEER_ACC*.5/np.maximum(np.abs(dk),1e-12))))
 tangent_a=np.minimum(A*.517,np.maximum(1,MAX_STEER_ACC*.49/np.maximum(np.abs(k),1e-12)))
 tangent_a[np.abs(k)<1e-10]=A
 lim=np.r_[0,speedmax[1:-1],0]
 dist_a=2*np.minimum(tangent_a[:-1],tangent_a[1:])*ds
 for i in range(1,len(s)):lim[i]=min(lim[i],math.sqrt(lim[i-1]**2+dist_a[i-1]))
 for i in range(len(s)-2,-1,-1):lim[i]=min(lim[i],math.sqrt(lim[i+1]**2+dist_a[i]))
 T=np.r_[0,np.cumsum(2*ds/(lim[:-1]+lim[1:]))]
 return dict(pts=pts,t=T,angle=angle/rad,s=s,k=k,v=lim,rpm=lim*motor_per_mm,trim=trim)
def wheel_axes(path,initial):
 a=np.array([ns['nearest'](old,path['angle'][0]) for old in initial])
 return a,path['angle']-path['angle'][0]
def swept(path,angle0,missing,actual=False):
 a,da=wheel_axes(path,angle0)
 for i in range(0,len(path['pts']),2):
  pos=path['pts'][i]
  if not valid0(pos,qcarry,0,missing,6)[0]:return False
  if actual:
   wheel=tuple(start_angles-(a+da[i]))
   if not valid_s(pos,qcarry,0,missing,0,steering=wheel)[0]:return False
 return True
# Replace moves joined by an in-place steering operation. Compare fair acceleration limits and keep the same stops for handling.
def choose():
 ops=[]; wa=start_angles.copy(); i=0; reports=[]
 while i<len(ops_init):
  before=ops_init[i]
  if before['typ']=='steer':
   i+=1;continue
  if before['typ']!='move':
   ops.append({**before,'angles':wa.tolist()});i+=1;continue
  later=i+1
  while later<len(ops_init) and ops_init[later]['typ']=='steer':later+=1
  after=ops_init[later] if later<len(ops_init) else {}
  missing=tuple(ns['i_ball'][j] for j,v in enumerate(before['balls']) if v)
  candidates=[]
  if after.get('typ')=='move':
   for width in (40,70,100,135,170,215,260,320):
    path=make_curve(before['pose'],before['new'],after['new'],width)
    if candidates and abs(path['trim']-candidates[-1][0]['trim'])<.001:continue
    if swept(path,wa,missing): candidates.append((path,False))
   if candidates:
    arr=[]
    for path,_ in sorted(candidates,key=lambda c:c[0]['t'][-1]):
     if swept(path,wa,missing,actual=True):
      arr.append((path,True));break
    if not arr:
     print('steer-envelope warning at',before['new'][:2],flush=True)
    path,real_ok=(arr or sorted(candidates,key=lambda c:c[0]['t'][-1]))[0]
    start,offset=wheel_axes(path,wa)
    target=list((start+offset[-1]))
    direction=path['angle'][0]
    new={**before,'new':after['new'],'t':float(path['t'][-1]),'curve':path,'angles':start.tolist(),'exit_angles':target,'dir':direction}
    reports.append(dict(position=before['new'][:2], trim=round(path['trim'],1), duration=round(new['t'],3), measured_steer_geometry=real_ok, min_curve_speed=round(float(path['v'][np.argmax(np.abs(path['k']))]),1)))
   else:new=None
  else:new=None
  if new is None:
   start=np.array([ns['nearest'](old,before['dir']) for old in wa])
   target=start.tolist()
   new={**before,'angles':target}
  fitted=[arm_profile(y-x,ns['STEER_SPEED'],3600) for x,y in zip(wa,start)]
  dur=max(t for t,_ in fitted)
  if dur>1e-7:
   ops.append(dict(typ='steer',label='停止・操舵',t=dur,pose=before['pose'],new=before['pose'],angles=wa.tolist(), wanted=start.tolist(),balls=before['balls'],profiles=fitted))
  ops.append(new)
  wa=np.array(target)
  i=later+1 if 'curve' in new else i+1
 return ops,reports
old_drive=ns['drive_at']
def drive_at(move,t):
 if 'curve' not in move:return old_drive(move,t)
 curve=move['curve']; times=curve['t']; angle=float(np.interp(t,times,curve['angle']))
 pos=[float(np.interp(t,times,curve['pts'][:,j])) for j in range(2)]+[0.]
 wa=[float(val+angle-curve['angle'][0]) for val in move['angles']]
 rpm=int(round(np.interp(t,times,curve['rpm'])))
 return pos,wa,rpm,angle if times[0]<t<times[-1] else None
ns['drive_at']=drive_at
old_clear=ns['clearance_test']
# Keep the prior collision policy for all pairings. Screen steered wheel geometry on complete moving curves separately.
ops,reports=choose()
stages,pairs=ns['schedule'](ops,True)
curve=ns['export'](stages)
base=json.loads((folder/'harurobo-four-ball-timed-data.json').read_text(encoding='utf-8'))
base['timelines']={'coordinated':base['timelines']['coordinated'],'curved':curve}
base['curvedRoutes']=[(o['curve']['pts'][::4].round(1).tolist()+[o['new'][:2]]) if 'curve' in o else [o['pose'][:2],o['new'][:2]] for o in ops if o['typ']=='move']
base['details']=reports
(folder/'harurobo-four-ball-curve-data.json').write_text(json.dumps(base,ensure_ascii=False,separators=(',',':')),encoding='utf-8')
print('curves',reports,flush=True)
print('timing',curve['seconds'],curve['confirm'],curve['peak'], 'delta',round(base['timelines']['coordinated']['seconds']-curve['seconds'],3),flush=True)
