import csv, math, ctypes as ct
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor
from unittest.mock import patch
import numpy as np
import upper_explore as e
from trench_lidar import TIMBER_BOXES
from dsd_ros2.trajectory import TrenchFourSmooth, FieldBrakeFour

D=Path(__file__).resolve().parent
e.v3_field_lab.LIB=D/'build/probe.so'
cases=[('slow',1,1.05,.78,.85,.8),('field',2,.95,.65,.95,1),('raw',2,1.3,.95,.95,1)]
for label,a,b,l in [('A',.5,.5,.5),('B',.75,.55,.7),('C',.95,.65,.95),('D',1.05,.78,.85),('E',1.3,.95,.95),('F',1.3,1.3,1.3)]:
    cases.extend((label+str(int(cap*10)),3,a,b,l,cap) for cap in (1,1.5,2))

def route(case):
    name,v,a,b,l,cap=case
    if v<3:
        return (FieldBrakeFour if name=='field' else TrenchFourSmooth)(v,field_margin=True)
    class Leg(TrenchFourSmooth.leg_type):
        high_speed_tan_max=a
        high_speed_brake_max=b
        high_speed_trench_cap=cap
        def __init__(self,points,speed,entering,exiting):
            # Use the existing corridor option for lateral limit only.
            # Nonstandard lateral settings also use the built-in .74 m home slowdown.
            self.corridor=(v,a,b,l,1) if l!=.95 else None
            super().__init__(points,v,entering,exiting)
    class Plan(TrenchFourSmooth):
        leg_type=Leg
    return Plan(2,field_margin=True)

class Bench(e.Plant):
    def __init__(self):
        super().__init__(2,1,'base',(90,90,270))
        self.lib.allocated_scale.restype=self.lib.allocated_budget.restype=ct.c_double
        self.stats=[]
    def tick(self,plant,ctx,us,u,y):
        angle=y[2]
        ok=super().tick(plant,ctx,us,u,y)
        if us>=40000:
            self.stats.append((angle,self.lib.allocated_scale(),self.lib.allocated_budget(),y[11]))
        return ok
    def summarize(self,z,stops):
        self.z=z

def run(case):
    p=route(case)
    b=Bench()
    try:
        with patch('trench_night_plan.route',return_value=p):
            r=e.tr.trial(('standard','both40',0,False,5),b,tuning='kp6')
        z=b.z
        yaw,scale,budget,ref=np.array(b.stats).T
        assert len(scale)==len(z) and max(budget)>0 and r['updates']
        a=b.y[40:b.count]
        track=p.home-z[:,1]-1j*z[:,2]
        ideal=p.home+np.array([p.sample(t).position for t in z[:,0]])
        out=dict(zip(('name','cap','acc','brake','lat','inner'),case))
        j=z[:,7].argmax()
        out.update(seconds=p.duration,peak=z[j,7],peak_s=z[j,0],leg=p.reference(z[j,0])[1]+1,
                   rpm=z[j,7]*30/(math.pi*.0325),sil_peak=max(abs(np.gradient(track,.005))),
                   cmd_rpm=abs(a[:,:,0]).max(),wheel_rpm=abs(a[:,:,2]).max(),
                   true_mm=max(z[:,3])*1000,applied_mm=max(b.position_samples)*1000,
                   yaw_deg=np.degrees(abs(yaw).max()),applied_deg=np.degrees(abs(z[:,17]).max()),
                   steer_deg=abs(a[:,:,3]).max(),sat_ticks=sum(scale<.999999),min_scale=min(scale),
                   budget=max(budget),torque_ms=int(a[:,:,11].any(axis=1).sum()),home_mm=r['home'],updates=r['updates'])
        return out,track,ideal
    finally:
        b.lib.load_destroy(b.plant)

def gaps(p,d=0j,allwalls=False):
    # Segment vs AABB: endpoint-to-box, corner-to-segment, and slab intersection.
    gap=np.full(len(p),np.inf)
    for name,(l,b,r,t) in TIMBER_BOXES.items():
        if not allwalls and name in ('East','West'):
            continue
        for x in (p,p+d):
            g=np.hypot(np.maximum(0,np.maximum(l-x.real,x.real-r)),
                       np.maximum(0,np.maximum(b-x.imag,x.imag-t)))
            gap=np.minimum(gap,g)
        if np.ndim(d):
            for c in (l+b*1j,l+t*1j,r+b*1j,r+t*1j):
                u=np.clip(((c-p)*d.conjugate()).real/np.maximum(abs(d)**2,1e-30),0,1)
                gap=np.minimum(gap,abs(c-p-u*d))
            lo,hi=0,1
            for x,v,m,n in ((p.real,d.real,l,r),(p.imag,d.imag,b,t)):
                v=np.where(v==0,1e-30,v)
                a,h=(m-x)/v,(n-x)/v
                lo=np.maximum(lo,np.minimum(a,h))
                hi=np.minimum(hi,np.maximum(a,h))
            gap[lo<=hi]=0
    return (gap-.4)*1000

def evaluate(case):
    out,p,ideal=run(case)
    v=np.gradient(p,.005)
    decel=2*(.275-.79*.31)/.31**2
    d=v*abs(v)/(2*decel)
    g=gaps(p,d,True)
    i=g.argmin()
    out.update(ideal_mm=min(gaps(ideal)),sil_mm=min(gaps(p)),all_mm=min(gaps(p,allwalls=True)),
               cut_mm=g[i],cut_s=i*.005,cut_x=p[i].real,cut_y=p[i].imag,cut_v=abs(v[i]),
               coast_m=max(abs(d)),cut_hits=int(sum(g<=0)),weak_mm=min(gaps(p,d/.8,True)))
    return {k:round(float(v),6) if isinstance(v,(float,np.floating)) else v for k,v in out.items()}

if __name__=='__main__':
    with ProcessPoolExecutor(7) as pool, (D/'results.csv').open('w') as f:
        for i,row in enumerate(pool.map(evaluate,cases)):
            if not i:
                writer=csv.DictWriter(f,row,lineterminator='\n')
                writer.writeheader()
            writer.writerow(row)
            f.flush()
            print(row['name'],row['peak'],row['cut_mm'],flush=True)
