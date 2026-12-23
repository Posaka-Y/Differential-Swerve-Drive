"""Summarize completed Isaac batches, keeping partial validation distinct."""
import csv
import json
import sys
from collections import defaultdict
from pathlib import Path
from statistics import mean


def summarize(folder):
    groups = defaultdict(list)
    for path in [folder/"screen.csv", *sorted(folder.glob("hold-*.csv"))]:
        if not path.exists():
            continue
        with path.open() as f:
            rows = list(csv.DictReader(f))
        job = json.loads(path.with_suffix(".json").read_text())
        if len(rows) != len(job["lanes"]) or any(None in r.values() for r in rows):
            raise ValueError(f"incomplete batch: {path}")
        for r, lane in zip(rows, job["lanes"]):
            r["lag"] = lane.get("pose_lag_ms") or 0
            groups[path.stem.split("-")[0], r["accel"], r["brake"], r["cap"]].append(r)
    for (stage, accel, brake, cap), rows in groups.items():
        ok = [r for r in rows if r["ok"] == "True"]
        v = [float(r[f"{direction}_mps_{n}"]) for direction in ("in","out")
             for r in ok for n in (3,4,2,1)]
        half = len(v)//2
        # Central stops projecting past 10.5 ms, so 20 ms lanes trail along the path by
        # design. Report them as a sensitivity case beside the nominal lanes.
        nominal = [r for r in rows if r["lag"] <= 10]
        late = [r for r in rows if r["lag"] > 10]
        yield dict(stage=stage, accel=accel, brake=brake, cap=cap, runs=len(rows),
                   passed=len(ok), stopped=sum(r["stop"]!="settled" for r in rows),
                   validation_done=stage=="hold" and (folder/"ranking.json").is_file(),
                   nominal_runs=len(nominal), nominal_passed=sum(r["ok"] == "True" for r in nominal),
                   nominal_guard_mm=max((float(r["guard_mm"]) for r in nominal), default=None),
                   nominal_true_mm=max((float(r["peak_mm"]) for r in nominal), default=None),
                   late_true_mm=max((float(r["peak_mm"]) for r in late), default=None),
                   min_gap_mm=min(float(r["min_gap_mm"]) for r in rows),
                   max_guard_mm=round(max(float(r["guard_mm"]) for r in rows), 2),
                   max_true_mm=max(float(r["peak_mm"]) for r in rows),
                   mean_in=round(mean(v[:half]),3) if v else None,
                   mean_out=round(mean(v[half:]),3) if v else None,
                   max_crossing_excess=round(max(0., max(v)-float(cap)),3) if v else None,
                   worst_inside_s=max((float(r["total_inside_s"]) for r in ok), default=None),
                   worst_cycle_s=max((float(r["seconds"]) for r in ok), default=None))


if __name__ == "__main__":
    writer = None
    for row in summarize(Path(sys.argv[1])):
        if writer is None:
            writer = csv.DictWriter(sys.stdout, fieldnames=row, lineterminator="\n")
            writer.writeheader()
        writer.writerow(row)
    if writer is None:
        sys.exit("no completed Isaac batch")
