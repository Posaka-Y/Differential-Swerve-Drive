"""Validate grounded speed/ramp/spin repeats using the recorded wire commands, on one CPU."""
import argparse
import csv
import gzip
import io
import json
import subprocess
from pathlib import Path

import numpy as np

REV = "87b4e80"
ROOT = "logs/2026-12-02-ground/runs"
GROUPS = {
    "short": ("233432", "233604", "233735"),
    "ramp": ("234014", "234151", "234311"),
    "long": ("234427", "234607", "234748"),
    "50-60": ("235312", "235429", "235529"),
    "70-80": ("235658", "235759", "235857"),
    "90-100": ("000105", "000205", "000258"),
    "spin": ("000730", "000838", "000931"),
}
DT = .02


def blob(path, rev=REV):
    return subprocess.check_output(["git", "show", f"{rev}:{path}"])


def signal(folder, name, *cols, rev=REV):
    data = gzip.decompress(blob(f"{folder}/signals/{name}.csv.gz", rev)).decode()
    return np.array([[float(r[k]) for k in ("t_host", *cols)]
                     for r in csv.DictReader(io.StringIO(data)) if all(r[k] for k in cols)])


def filtered(x, params):
    freq, damping, delay = params
    t = np.maximum(0, np.arange(200)*DT-delay)
    phase = np.sqrt(1-damping**2)
    step = 1-np.exp(-damping*freq*t)*(np.cos(freq*phase*t)+damping/phase*np.sin(freq*phase*t))
    return x[0]+np.convolve(x-x[0], np.diff(step, prepend=0))[:len(x)]


def legs(folder, group, repeat, model, rev=REV):
    folder += "/converted"
    events = [json.loads(s) for s in blob(folder+"/events.jsonl", rev).splitlines()]
    steps = [e for e in events if e.get("event")=="float_step"]
    od = signal(folder,"odom_pose","x_mm","y_mm","yaw_deg",rev=rev)
    t = np.arange(steps[0]["t"],steps[-1]["t"]+steps[-1]["seconds"],DT)
    predicted = []
    for unit in range(1,4):
        c = signal(folder,f"u{unit}_cmd","wheel_body_rpm",rev=rev)
        x = c[np.maximum(0,np.searchsorted(c[:,0],t,side="right")-1),1]
        predicted.append(filtered(x,model["parameters"][2*(unit-1)]))
    # The recorded spin posture commands ID2 in the opposite direction to ID1/3.
    w = np.mean(np.array(predicted)*np.array([1,-1 if group=="spin" else 1,1])[:,None],axis=0)
    wall = signal(folder,"lidar_walls","wall0_normal_deg",rev=rev) if group=="spin" else None
    for e in steps:
        if e["kind"] not in ("drive","spin"):
            continue
        start=e["t"]
        end=start+e["seconds"]+.5
        times=np.r_[start,t[(t>start)&(t<end)],end]
        area=float(np.trapezoid(np.interp(times,t,w),times))
        xy=[np.interp([start,end],od[:,0],od[:,i]) for i in (1,2)]
        heading=np.interp([start,end],od[:,0],np.unwrap(np.deg2rad(od[:,3])))
        dx,dy=np.diff(xy,axis=1).ravel()
        h=heading[0]
        wall_yaw=None
        if wall is not None:
            angles=[]
            for at in (start,end):
                a=wall[np.abs(wall[:,0]-at)<.1,1]
                if len(a)>=3:
                    angles.append(np.rad2deg(np.angle(np.mean(np.exp(1j*np.deg2rad(a))))))
            if len(angles)==2:
                wall_yaw=(angles[0]-angles[1]+180)%360-180
        yield dict(group=group,repeat=repeat,rpm=e["rpm"],ramp=e.get("ramp_rpm_s"),seconds=e["seconds"],area=area,
                   x=dx*np.cos(h)+dy*np.sin(h),y=-dx*np.sin(h)+dy*np.cos(h),
                   yaw=np.rad2deg(heading[1]-h),wall_yaw=wall_yaw)


def evaluate(rows,model):
    for spin in (False,True):
        part=[r for r in rows if (r["group"]=="spin")==spin]
        for sign in (-1,1):
            sub=[r for r in part if np.sign(r["rpm"])==sign]
            train=[r for r in sub if r["repeat"]<3]
            # Each axis uses one effective gain per direction and a fixed travel per start/stop.
            coeff={}
            for key in (("yaw",) if spin else ("x","y")):
                coeff[key]=np.linalg.lstsq([[r["area"]] if spin else [r["area"],1] for r in train],
                                            [r[key] for r in train],rcond=None)[0]
                for r in sub:
                    r["sim_"+key]=float(np.dot([r["area"]] if spin else [r["area"],1],coeff[key]))
                    if not spin:
                        r["old_"+key]=r["area"]*model["xy_gain"][0 if key=="x" else 1]
                    if r["repeat"]==3:
                        matches=[v for v in train if all(v[c]==r[c] for c in ("group","rpm","seconds","ramp"))]
                        if matches:
                            # Scale by the actual command integral for this exact repeated condition.
                            r["repeat_"+key]=r["area"]*float(np.mean([v[key]/v["area"] for v in matches]))
            yield ("spin" if spin else "drive")+str(sign),{k:v.tolist() for k,v in coeff.items()}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("previous_metrics",type=Path)
    parser.add_argument("output",type=Path)
    args=parser.parse_args()
    previous=json.loads(args.previous_metrics.read_text())
    folders=subprocess.check_output(["git","ls-tree","--name-only",REV+":"+ROOT],text=True).splitlines()
    rows=[]
    for group,ids in GROUPS.items():
        for repeat,stamp in enumerate(ids,1):
            name,=[f for f in folders if f.split("-")[1]==stamp]
            rows.extend(legs(ROOT+"/"+name,group,repeat,previous))
    coefficients=dict(evaluate(rows,previous))
    # Persist repeated-condition factors so the comparisons can be applied to another run.
    lookup={}
    for r in rows:
        if r["repeat"]<3:
            name=json.dumps([r[k] for k in ("group","rpm","seconds","ramp")])
            lookup.setdefault(name,[]).append(r)
    coefficients["repeat_gains"]={name:{k:float(np.mean([r[k]/r["area"] for r in matches]))
                                         for k in (("yaw",) if matches[0]["group"]=="spin" else ("x","y"))}
                                   for name,matches in lookup.items()}
    steer=[]
    for stamp in ("001017","001202","001308"):
        name,=[f for f in folders if f.split("-")[1]==stamp]
        folder=ROOT+"/"+name+"/converted"
        steps=[json.loads(s) for s in blob(folder+"/events.jsonl").splitlines()]
        steps=[e for e in steps if e.get("event")=="float_step" and e["kind"]=="steer"]
        for u in range(1,4):
            cmd=signal(folder,f"u{u}_cmd","steer_body_deg")
            obs=signal(folder,f"u{u}_state","steer_body_deg")
            time=np.arange(steps[0]["t"]-.2,steps[-1]["t"]+steps[-1]["seconds"],DT)
            # Interpolate over the 360-degree reporting boundary before computing errors.
            target=np.rad2deg(np.unwrap(np.deg2rad(cmd[:,1])))
            x=target[np.maximum(0,np.searchsorted(cmd[:,0],time,side="right")-1)]
            sim=filtered(x,previous["parameters"][2*u-1])
            y=np.interp(time,obs[:,0],np.rad2deg(np.unwrap(np.deg2rad(obs[:,1]))))
            err=(sim-y+180)%360-180
            for e in steps:
                if e["deg"]:
                    cut=(time>=e["t"]) & (time<e["t"]+e["seconds"])
                    steer.append(dict(run=stamp,unit=u,deg=e["deg"],rmse=float(np.sqrt(np.mean(err[cut]**2))),
                                      peak=float(np.max(abs(err[cut])))))

    args.output.mkdir(exist_ok=True,parents=True)
    (args.output/"steer.json").write_text(json.dumps(steer,indent=2))
    with (args.output/"segments.csv").open("w") as f:
        writer=csv.DictWriter(f,lineterminator="\n",fieldnames=list(dict.fromkeys(k for r in rows for k in r)))
        writer.writeheader();writer.writerows(rows)
    (args.output/"coefficients.json").write_text(json.dumps(coefficients,indent=2))
    for group in GROUPS:
        valid=[r for r in rows if r["group"]==group and r["repeat"]==3]
        keys=("yaw",) if group=="spin" else ("x","y")
        print(group,len(valid),{k:[round(float(np.mean([abs(r[m+k]-r[k]) for r in valid])),2)
                                for m in (("sim_","repeat_") if group=="spin" else ("old_","sim_","repeat_"))] for k in keys})
    print("total",len(rows))


if __name__=="__main__":
    main()
