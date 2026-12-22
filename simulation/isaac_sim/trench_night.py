"""One bounded V3 Isaac comparison. Build dsd_sim_f405 under OUTPUT/build first."""
import csv
import hashlib
import json
import os
import sys
import time
from pathlib import Path

import numpy as np
from control_cases import layout, training_cases, validation_cases
from simulation_process import run_simulation
from trench_night_plan import LocalPlan
from v3_field_lab import LIB, data_root
from v3_overnight import DEFAULT, HERE, prepare


def score(lane, trace, stop, failed):
    plan = LocalPlan(lane)
    samples = trace[:len(stop["phase"])]
    refs = [plan.sample(t) for _, t in stop["phase"]]
    xy = np.array([(r.x_m, r.y_m) for r in refs])*1000
    err = np.linalg.norm(samples[:, 1:3]-xy, axis=1)
    x = plan.plan.home.real - samples[:, 1]/1000
    y = plan.plan.home.imag + plan.sign*samples[:, 2]/1000
    crossings = np.where((x[:-1] > 5.038) & (x[1:] <= 5.038))[0]+1
    row = dict(case=lane["case"], setting=lane["setting"], **lane["trench"],
               preview_ms=lane["preview_ms"], mirrored=lane["mirrored"],
               stop=stop["reason"], failed=failed, rest=stop.get("rest_fault", ""),
               seconds=stop["motion_s"], peak_mm=round(err.max(), 2),
               peak_deg=round(abs(samples[:, 3]).max(), 3), entries=len(crossings))
    for j, (name, center) in enumerate(zip((3, 4, 2, 1), plan.plan.trench_ys)):
        row[f"entry{name}_mm"] = round((y[crossings[j]]-center)*1000, 2) if j < len(crossings) else ""
    return row


def main(out, until):
    root = data_root(None)
    prepare(out, root)
    files = [LIB, out/"build/libdsd_sim_f405.so", out/"inputs/cross20.npz"]
    hashes = {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in files}
    (out/"inputs.sha256.json").write_text(json.dumps(hashes, indent=2))
    variants = {"base": (0., 1.), "align": (.08, 1.), "brake": (0., .85), "both": (.08, .85)}
    env = dict(os.environ, OMNI_KIT_ACCEPT_EULA="YES", ACCEPT_EULA="Y", OPENBLAS_NUM_THREADS="1")
    env.pop("OPENAI_API_KEY", None)
    with (out/"isaac.csv").open("x") as f:
        writer = None
        for phase, cases in (("train", training_cases()), ("holdout", validation_cases(20261222, 1))):
            for speed in (1.5, 2.):
                for ms in (40, 0, 20):
                    for rotation in range(len(variants)):
                        if time.time() >= until or (phase == "train" and time.time() >= until-9000):
                            break
                        lanes = layout(cases, dict.fromkeys(variants, DEFAULT), rotation)
                        for lane in lanes:
                            d, b = variants[lane["setting"]]
                            lane.update(arch="v3", preview_ms=ms, trench=dict(speed=speed, offset=d, brake_scale=b))
                        cfg = out/f"{phase}-{speed}-{ms}-{rotation}.json"
                        cfg.write_text(json.dumps(dict(rig="rollers", gyro_hz=1000, closed=True,
                                                       duration_s=61, lanes=lanes, data_root=str(root))))
                        print("launch", cfg.name, len(lanes), flush=True)
                        with cfg.with_suffix(".log").open("w") as log:
                            run_simulation([sys.executable, str(HERE/"v3_field_lab.py"), str(cfg)],
                                           timeout=max(1, until-time.time()), env=env,
                                           stdout=log, stderr=subprocess.STDOUT)
                        with np.load(cfg.with_suffix(".npz")) as a:
                            meta = json.loads(str(a["meta"]))
                            for args in zip(lanes, a["trace"], meta["closed"], meta["failed"], strict=True):
                                row = dict(phase=phase, rotation=rotation, **score(*args))
                                if writer is None:
                                    writer = csv.DictWriter(f, fieldnames=row)
                                    writer.writeheader()
                                writer.writerow(row)
                        f.flush()
                        print("saved", cfg.name, flush=True)


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve(), float(sys.argv[2]))
