import sys, math, heapq, functools, itertools
from pathlib import Path
import numpy as np
from scipy.spatial import ConvexHull
sys.path.insert(0,str(Path(__file__).resolve().parents[1] / "URDF/v2-agent-model"))
import agent_model as a
import robot_coordinates as rc
M=a.AgentModel(rc.DEFAULT_URDF)
floor=33.807
camp=np.array([1787,3462])
balls=np.array([(x,y) for y in (2862,4062) for x in (188,488,788,1088)]+[(1088,2862+150*i) for i in range(1,8)])
QSTART=(0,0,125,0)
QCARRY=(-110,195,250,0)
P1=(1089.5,2447)
DROP=(1644,3018)
CORNER=(1644,2447)
joints=('theta','z','r','pusher')
sign=np.array(list(itertools.product((-1,1),repeat=3)))
def rot(yaw):
 c,s=np.cos(np.deg2rad(yaw)),np.sin(np.deg2rad(yaw))
 return np.array([[c,-s,0],[s,c,0],[0,0,1]])
@functools.lru_cache(maxsize=2500)
def geo(q,yaw):
 frames=M.frames(M.state(zip(joints,q)))
 yawR=rot(yaw).T
 boxes=[]
 for obb,frame in M.geometry(frames):
  xyz=(np.array(frame.xyz)*1000) @ yawR + [0,0,floor]
  basis=np.array(frame.axes) @ yawR
  sizes=np.array(obb.half_size)*1000
  corners=xyz + (sign * sizes)@basis
  lo,hi=corners.min(axis=0),corners.max(axis=0)
  xy=corners[:,:2]
  hull=xy[ConvexHull(xy).vertices]
  boxes.append((obb.link,xyz,basis,sizes,lo,hi,hull))
 cup=frames['suction'].compose(rc.Frame((0,0,.065))).xyz
 return boxes,np.array(cup)*1000 @ yawR+[0,0,floor]
def dist_to_polygon(pts,poly):
 inside=np.ones(len(pts),dtype=bool)
 distance2=np.full(len(pts),np.inf)
 for a,b in zip(poly,np.roll(poly,-1,axis=0)):
  v=b-a; d=pts-a
  inside &= v[0]*d[:,1]-v[1]*d[:,0] >= -1e-7
  f=np.clip(np.sum(d*v,axis=1)/np.dot(v,v),0,1)
  distance2=np.minimum(distance2,np.sum((d-f[:,None]*v)**2,axis=1))
 return np.where(inside,0,np.sqrt(distance2))
def valid(p,q,yaw,removed=(),pad=0,which=False):
 p=np.atleast_2d(p)
 out,sp=geo(q,yaw)
 free=np.ones(len(p),dtype=bool)
 for name,center,axes,hsize,lo,hi,poly in out:
  if lo[2] <= 89+pad:
   free &= p[:,0]+lo[0] >= 38+pad
   for wy in (3000,3924):
    free &= ((p[:,0]+hi[0] < 1962-pad)
           | (p[:,1]+lo[1] > wy+19+pad)
           | (p[:,1]+hi[1] < wy-19-pad))
  if lo[2] <= 350+pad:
   free &= dist_to_polygon(camp-p,poly)>147.5+pad
  if lo[2] <= 65+pad:
   for i,b in enumerate(balls):
    if i in removed: continue
    ok=((b[0]-p[:,0]>=lo[0]-32.5-pad)&(b[0]-p[:,0]<=hi[0]+32.5+pad)&
        (b[1]-p[:,1]>=lo[1]-32.5-pad)&(b[1]-p[:,1]<=hi[1]+32.5+pad))
    near=np.flatnonzero(ok & free)
    if near.size:
     v=(np.column_stack((b-p[near],np.full(len(near),32.5)))-center) @ axes.T
     free[near] &= np.sum(np.maximum(0,np.abs(v)-hsize)**2,axis=1)>(32.5+pad)**2
 return free
def chain(path,q,yaw,removed,pad=0):
 for x,y in zip(path,path[1:]):
  if not np.all(valid(np.linspace(x,y,max(2,math.ceil(math.dist(x,y)/8))),q,yaw,removed,pad)):return False
 return True
GRID=20
gx=np.arange(300,2350,GRID); gy=np.arange(2000,4301,GRID)
X,Y=np.meshgrid(gx,gy)
grid=np.c_[X.ravel(),Y.ravel()]
def gridmap(q,yaw,removed,pad):
 return valid(grid,q,yaw,removed,pad).reshape(X.shape)
def pathfind(start,end,q,yaw,removed,pad=0,g=None):
 if chain([start,end],q,yaw,removed,pad): return [tuple(start),tuple(end)]
 if g is None:g=gridmap(q,yaw,removed,pad)
 H,W=g.shape
 def nearby(xy):
  si=np.argsort(np.linalg.norm(grid-xy,axis=1))[:35]
  pts=grid[si]
  return [(int(i//W),int(i%W)) for i,pt in zip(si,pts) if g[i//W,i%W] and chain([xy,pt],q,yaw,removed,pad)]
 aa=nearby(start); bb=set(nearby(end))
 if not aa or not bb:return None
 k=lambda ij:math.hypot(gx[ij[1]]-end[0],gy[ij[0]]-end[1])
 xy=lambda ij:(gx[ij[1]],gy[ij[0]])
 pq=[(k(ij)+math.dist(start,xy(ij)),math.dist(start,xy(ij)),ij) for ij in aa]
 heapq.heapify(pq); costs={ij:math.dist(start,xy(ij)) for ij in aa}; prev={ij:None for ij in aa}
 while pq:
  _,cost,here=heapq.heappop(pq)
  if cost>costs[here]:continue
  if here in bb:
   path=[tuple(end)]
   while here is not None:
    path.append(xy(here));here=prev[here]
   path.append(tuple(start)); path.reverse()
   smooth=[path[0]]
   index=0
   while index<len(path)-1:
    for j in range(len(path)-1,index,-1):
     if chain([path[index],path[j]],q,yaw,removed,pad):break
    smooth.append(path[j]);index=j
   return smooth
  i,j=here
  for di,dj in ((1,0),(-1,0),(0,1),(0,-1),(1,1),(-1,1),(1,-1),(-1,-1)):
   ni,nj=i+di,j+dj
   if not(0<=ni<H and 0<=nj<W and g[ni,nj] and g[i,nj] and g[ni,j]):continue
   other=(ni,nj);nz=cost+GRID*math.hypot(di,dj)
   if nz<costs.get(other,math.inf):
    costs[other]=nz;prev[other]=here;heapq.heappush(pq,(nz+k(other),nz,other))
 return None
def home(yaw):
 out,_=geo(QSTART,yaw)
 low=np.array([b[4] for b in out]).min(axis=0)
 hi=np.array([b[5] for b in out]).max(axis=0)
 return np.array([388,3462])-(low+hi)[:2]/2,hi-low
def yaw_sweep(p,start,end,removed,pad=0):
 return all(valid(p,QSTART,yaw,removed,pad)[0] for yaw in np.linspace(start,end,max(2,int(abs(end-start))*2)))
def segments_ok(p,q0,q1,yaw,removed,pad=0):
 return all(valid(p,tuple(q),yaw,removed,pad)[0] for q in np.linspace(q0,q1,13))
if __name__=='__main__':
 for yaw in range(-180,180,5):
  p,size=home(yaw)
  if max(size)<700:
   print('start fit',yaw,p.round(1),size.round(1),'valid',valid(p,QSTART,yaw)[0])
   g=gridmap(QSTART,yaw,(),0)
   # Search reachable yaw-zero transition after leaving the start box.
   exits=grid[g.ravel() & ((Y.ravel()<2750)|(X.ravel()>1200))]
   nearby=exits[np.argsort(np.linalg.norm(exits-p,axis=1))[:12]]
   for e in nearby:
    path=pathfind(p,e,QSTART,yaw,(),g=g)
    if path:print('EXIT',yaw,e,path,'ROT',yaw_sweep(e,yaw,0,()));break
