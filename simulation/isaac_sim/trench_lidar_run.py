"""Bounded matched Isaac batches, with and without the field localization pipeline."""
import csv
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import numpy as np

from trench_night import score, HERE, DEFAULT, data_root, layout, validation_cases, run_simulation
from control_cases import training_cases


def main(out, deadline):
    env = dict(os.environ, OMNI_KIT_ACCEPT_EULA="YES", ACCEPT_EULA="Y", OPENBLAS_NUM_THREADS="1")
    env.pop("OPENAI_API_KEY", None)
    cases = [c for c in validation_cases(20261222, 1) if not c["mirrored"]]
    panels = [("ref", [training_cases()[0]], 1.5, 0.)]
    for speed, shift in [(1.5, 0.), (2., 0.), (1.5, .015), (2., .015)]:
        for i in (0, 3):
            panels.append((f"test{i}", cases[i:i+3], speed, shift))
    with (out/"summary.csv").open("x") as f:
        writer = None
        for label, group, speed, shift in panels:
            if time.time()+150 >= deadline:
                break
            lanes = []
            for rot in (0, 1):
                for lane in layout(group, dict.fromkeys(["off", "on"], DEFAULT), rot):
                    lane.update(arch="v3", preview_ms=0, trench=dict(speed=speed),
                                lidar=lane["setting"]=="on", seed=20261223, rotation=rot,
                                timber_shift_m=shift)
                    lanes.append(lane)
            cfg = out/f"{label}-{speed}-{int(1000*shift)}.json"
            cfg.write_text(json.dumps(dict(rig="rollers", gyro_hz=1000, closed=True,
                                           duration_s=60, lanes=lanes, data_root=str(data_root(None)))))
            print("launch", cfg.name, flush=True)
            try:
                with cfg.with_suffix(".log").open("w") as log:
                    run_simulation([sys.executable, str(HERE/"v3_field_lab.py"), str(cfg)],
                                   timeout=max(1, deadline-time.time()), env=env,
                                   stdout=log, stderr=subprocess.STDOUT)
            except subprocess.TimeoutExpired:
                print("deadline, incomplete", cfg.name, flush=True)
                break
            with np.load(cfg.with_suffix(".npz")) as a:
                meta = json.loads(str(a["meta"]))
                for lane, trace, stop, failed in zip(lanes, a["trace"], meta["closed"], meta["failed"], strict=True):
                    row = score(lane, trace, stop, failed)
                    matches = stop.get("matches", {})
                    row.update(batch=cfg.stem, rotation=lane["rotation"], shift_m=shift,
                               full=matches.get("accepted", 0), partial=matches.get("accepted_partial", 0),
                               scans=sum(matches.values()), updates=stop.get("updates", 0))
                    if writer is None:
                        writer = csv.DictWriter(f, fieldnames=row)
                        writer.writeheader()
                    writer.writerow(row)
            f.flush()
            print("saved", cfg.name, flush=True)


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve(), float(sys.argv[2]))
