"""Replay real F405 and levelled LiDAR with the existing localizer in a start-relative grid."""
import base64
from collections import Counter
import csv
import gzip
import io
import json
from pathlib import Path
import sys

import numpy as np
from ground_sweep_sync import ROOT, blob
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from tools.localization.core import GridMatcher, Localizer, Odom, Pose, Scan

REV="c186470"
MOUNT=Pose(.275,0.,0.)
CELL=.025


def grid(ranges, angles):
    origin=np.array([-11.,-11.])
    free=np.zeros((880,880),bool)
    occupied=np.zeros_like(free)
    for dist,a in zip(ranges,angles):
        if not .35<dist<10 or abs(a)>np.deg2rad(95):
            continue
        direction=np.array([np.cos(a),np.sin(a)])
        points=np.arange(0,dist,CELL*.6)[:,None]*direction+[MOUNT.x,MOUNT.y]
        ix,iy=np.floor((points-origin)/CELL).astype(int).T
        free[iy,ix]=True
        ix,iy=np.floor((dist*direction+[MOUNT.x,MOUNT.y]-origin)/CELL).astype(int)
        occupied[iy,ix]=True
    # Robot and sensor occupy the unobstructed start footprint.
    free[435:445,435:455]=True
    return GridMatcher(occupied,free & ~occupied,origin,CELL)


def replay(name,out):
    cv=ROOT+"/"+name+"/converted"
    od=list(csv.DictReader(io.StringIO(gzip.decompress(blob(cv+"/signals/odom_pose.csv.gz",REV)).decode())))
    data=[json.loads(s) for s in gzip.decompress(blob(cv+"/lidar_raw.jsonl.gz",REV)).splitlines()]
    meta=data[0]
    assert meta["ranges_frame"]=="level_laser" and meta["mount_yaw_deg"]==0
    frames=[r for r in data if r.get("ranges_mm")]
    def decode(r):
        return np.frombuffer(base64.b64decode(r["ranges_mm"]),dtype="<u2")*.001
    angles=meta["angle_min"]+np.arange(meta["n_ranges"])*meta["angle_increment"]
    events=[json.loads(s) for s in blob(cv+"/events.jsonl",REV).splitlines()]
    steps=[e for e in events if e.get("event")=="float_step" and e["kind"]=="drive"]
    # Build a static map from one second before the first drive; never reuse those scans for matching.
    t0=steps[0]["t"]-1.5
    warm=[r for r in frames if t0<=r["t"]<t0+1.]
    assert len(warm)>=10
    localizer=Localizer(grid(np.median([decode(r) for r in warm],axis=0),angles),MOUNT)
    selected=[]
    for f in frames:
        if f["t"]>=t0+1 and (not selected or f["t"]-selected[-1]["t"]>=.095):
            selected.append(f)
    counts=Counter()
    trace=[]
    idx=0
    for r in od:
        t=float(r["t_host"])
        if t<t0: continue
        valid=int(r["validity"])&7==7
        pose=Pose(float(r["x_mm"])*.001,float(r["y_mm"])*.001,np.deg2rad(float(r["yaw_deg"]))) if valid else None
        o=Odom(t,tuple(int(r[k]) for k in ("boot","epoch","config")),pose)
        if localizer.generation is None:
            if not valid: continue
            start=pose
            localizer.initialize(o,Pose(0,0,0))
        else:
            localizer.add_odom(o)
        while idx<len(selected) and selected[idx]["t"]<=t:
            f=selected[idx];idx+=1
            values=decode(f);values[abs(angles)>np.deg2rad(95)]=np.nan
            scan=Scan(f["t"],meta["angle_min"],meta["angle_increment"],0.,.35,10.,values)
            counts[localizer.match_scan(scan,t).reason]+=1
        estimate=localizer.estimate(t)
        if estimate.map_T_base and valid:
            fused=estimate.map_T_base
            raw=start.inverse().compose(pose)
            trace.append((t,raw.x,raw.y,raw.yaw,fused.x,fused.y,fused.yaw,estimate.status))
    out.mkdir(parents=True,exist_ok=True)
    with gzip.open(out/(name+".csv.gz"),"wt") as f:
        writer=csv.writer(f,lineterminator="\n")
        writer.writerow(("t_host","odom_x_m","odom_y_m","odom_yaw_rad","fused_x_m","fused_y_m","fused_yaw_rad","status"))
        writer.writerows(trace)
    return dict(run=name,init_scans=len(warm),matches=dict(counts),poses=len(trace),status=dict(Counter(r[-1] for r in trace)))


if __name__=="__main__":
    import subprocess
    names=subprocess.check_output(["git","ls-tree","--name-only",REV+":"+ROOT],text=True).splitlines()
    out=Path(sys.argv[1])
    result=[replay(n,out) for n in names if n.split("-")[1] in ("001441","001642","001800")]
    (out/"summary.json").write_text(json.dumps(result,indent=2))
    print(result)
