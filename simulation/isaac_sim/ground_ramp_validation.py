"""Score new 100 rpm ramps against the frozen sweep model and two matched repeats."""
import csv
import gzip
import json
import subprocess
import sys
from pathlib import Path

import numpy as np
from ground_sweep_sync import ROOT, blob, legs, signal

REV = "c186470"
baseline = Path(__file__).resolve().parents[2] / "output/sim-review/ground-sweep-20261203"
model = json.loads((baseline / "r8-r9-model.json").read_text())
coeff = json.loads((baseline / "coefficients.json").read_text())
names = subprocess.check_output(["git","ls-tree","--name-only",REV+":"+ROOT],text=True).splitlines()
rows = []
for rep, stamp in enumerate(("001441","001642","001800"),1):
    folder, = [ROOT+"/"+n for n in names if n.split("-")[1]==stamp]
    cv = folder+"/converted"
    events = [json.loads(s) for s in blob(cv+"/events.jsonl",REV).splitlines()]
    steps = [e for e in events if e.get("event")=="float_step" and e["kind"]=="drive"]
    states = [signal(cv,f"u{u}_state","wheel_body_rpm",rev=REV) for u in (1,2,3)]
    scans = [json.loads(s) for s in gzip.decompress(blob(cv+"/lidar_raw.jsonl.gz",REV)).splitlines()]
    scan_times = np.array([s["t"] for s in scans if s.get("ranges_mm")])
    trial = list(legs(folder,"100-ramp",rep,model,REV))
    assert len(steps)==len(trial)==8
    for r,e in zip(trial,steps):
        d = int(np.sign(r["rpm"]))
        for axis in ("x","y"):
            r["frozen_"+axis] = float(np.dot([r["area"],1],coeff["drive"+str(d)][axis]))
            if rep==3:
                matches = [p for p in rows if p["rpm"]==r["rpm"] and p["ramp"]==r["ramp"] and p["repeat"]<3]
                assert len(matches)==2
                r["matched_"+axis] = float(r["area"]*np.mean([p[axis]/p["area"] for p in matches]))
        peaks = [np.max(d*s[(s[:,0]>=e["t"]) & (s[:,0]<e["t"]+e["seconds"]),1]) for s in states]
        r["peak_max_rpm"] = float(max(peaks))
        r["lidar_endpoint_gap_s"] = float(max(np.min(abs(scan_times-at)) for at in (e["t"],e["t"]+e["seconds"]+.5)))
        rows.append(r)
out=Path(sys.argv[1])
out.mkdir(parents=True,exist_ok=True)
with (out/"intervals.csv").open("w") as f:
    writer=csv.DictWriter(f,fieldnames=list(dict.fromkeys(k for r in rows for k in r)),lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
for ramp in (50,100,200,None,"all"):
    subset=[r for r in rows if ramp=="all" or r["ramp"]==ramp]
    test=[r for r in subset if r["repeat"]==3]
    print(ramp,[[round(np.mean([abs(r[p+k]-r[k]) for r in test]),2) for k in ("x","y")]
                for p in ("frozen_","matched_")],round(max(r["peak_max_rpm"] for r in subset),1))
print("scan endpoint gaps",max(r["lidar_endpoint_gap_s"] for r in rows))
