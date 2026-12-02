"""Independent endpoint scan registration and launch-window wheel-speed validation."""
import base64
import csv
import gzip
import json
import sys
from pathlib import Path

import numpy as np

from ground_sweep_sync import ROOT, blob, filtered, signal

REV = "c186470"
BASE = Path(__file__).resolve().parents[2]/"output/sim-review"
MODEL = json.loads((BASE/"ground-sweep-20261203/r8-r9-model.json").read_text())
RUNS = ("001441","001642","001800")
DT = .02


def plane(ranges, angles, bearing, aperture):
    mask=(abs(angles-np.deg2rad(bearing))<=np.deg2rad(aperture)) & (ranges>.35) & (ranges<12)
    pts=np.column_stack((ranges[mask]*np.cos(angles[mask]),ranges[mask]*np.sin(angles[mask])))
    original=pts.copy()
    for threshold in (.04,.018,.012):
        if len(pts)<12:
            raise ValueError("Too few wall returns")
        center=np.median(pts,axis=0)
        _,_,vh=np.linalg.svd(pts-center,full_matrices=False)
        normal=vh[-1]
        offset=np.median(pts@normal)
        pts=original[np.abs(original@normal-offset)<threshold]
    residual=pts@normal-offset
    if offset<0:
        normal,offset=-normal,-offset
    return normal,offset,float(np.sqrt(np.mean(residual**2)))


def displacement(frames, clock, meta, endpoints, aperture):
    walls=[]
    worst=0.
    for at in endpoints:
        ids=np.where(abs(clock-at)<.075)[0]
        if len(ids)<2:
            raise ValueError("Endpoint scans missing")
        normals=[]
        distances=[]
        for bearing in (0,-90):
            fits=[]
            for i in ids:
                ranges=np.frombuffer(base64.b64decode(frames[i]["ranges_mm"]),dtype="<u2")*.001
                angles=meta["angle_min"]+np.arange(len(ranges))*meta["angle_increment"]
                fits.append(plane(ranges,angles,bearing,aperture))
            normals.append(np.median([v[0] for v in fits],axis=0))
            distances.append(np.median([v[1] for v in fits]))
            worst=max(worst,max(v[2] for v in fits))
        walls.append((np.array(normals),np.array(distances)))
    n,d=walls[0]
    # For each static plane, n_start dot delta = distance_start - distance_end.
    return np.linalg.solve(n,d-walls[1][1])*1000,worst*1000


def write_csv(path, rows):
    with path.open("w") as f:
        w=csv.DictWriter(f,fieldnames=rows[0],lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def main(out):
    import subprocess
    names=subprocess.check_output(["git","ls-tree","--name-only",REV+":"+ROOT],text=True).splitlines()
    previous=list(csv.DictReader((BASE/"ground-ramp-100/intervals.csv").open()))
    peaks=[]
    scans=[]
    for rep,stamp in enumerate(RUNS,1):
        folder,=[ROOT+"/"+n+"/converted" for n in names if n.split("-")[1]==stamp]
        ev=[json.loads(s) for s in blob(folder+"/events.jsonl",REV).splitlines()]
        steps=[e for e in ev if e.get("event")=="float_step" and e["kind"]=="drive"]
        raw=[json.loads(s) for s in gzip.decompress(blob(folder+"/lidar_raw.jsonl.gz",REV)).splitlines()]
        meta=raw[0]
        assert meta["ranges_frame"]=="level_laser" and meta["mount_yaw_deg"]==0
        frames=[r for r in raw if r.get("ranges_mm")]
        clock=np.array([r["t"] for r in frames])
        for i,e in enumerate(steps):
            ends=(e["t"],e["t"]+e["seconds"]+.5)
            results=[displacement(frames,clock,meta,ends,w) for w in (5,7,9)]
            p,rms=results[1]
            spread=np.ptp([v[0] for v in results],axis=0)
            row=previous[(rep-1)*8+i]
            assert float(row["rpm"])==e["rpm"]
            scans.append(dict(rep=rep,rpm=e["rpm"],ramp=e["ramp_rpm_s"],lidar_x=p[0],lidar_y=p[1],
                              odom_x=row["x"],odom_y=row["y"],matched_x=row["matched_x"],matched_y=row["matched_y"],
                              aperture_spread_x=spread[0],aperture_spread_y=spread[1],plane_rms_max_mm=rms))
        for u in (1,2,3):
            cmd=signal(folder,f"u{u}_cmd","wheel_body_rpm",rev=REV)
            obs=signal(folder,f"u{u}_state","wheel_body_rpm",rev=REV)
            times=np.arange(steps[0]["t"]-.5,steps[-1]["t"]+steps[-1]["seconds"]+.5,DT)
            cmd_grid=cmd[np.maximum(0,np.searchsorted(cmd[:,0],times,side="right")-1),1]
            pred=filtered(cmd_grid,MODEL["parameters"][2*(u-1)])
            for e in steps:
                start=e["t"]
                end=start+min(e["seconds"],(100/e["ramp_rpm_s"] if e["ramp_rpm_s"] else 0)+.5)
                cut=obs[(obs[:,0]>=start)&(obs[:,0]<end)]
                sign=np.sign(e["rpm"])
                sim=sign*np.interp(cut[:,0],times,pred)
                real=sign*cut[:,1]
                peaks.append(dict(rep=rep,unit=u,ramp=e["ramp_rpm_s"],rpm=e["rpm"],real=max(real),sim=max(sim),
                                  rmse=np.sqrt(np.mean((real-sim)**2))))
    out.mkdir(parents=True,exist_ok=True)
    write_csv(out/"peaks.csv",peaks)
    write_csv(out/"scan-matches.csv",scans)


if __name__=="__main__":
    main(Path(sys.argv[1]))
