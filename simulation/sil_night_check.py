"""Audit archived, completed Dec 15–18 V2 simulation batches, separately by night."""
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path
from statistics import median

from tools.linux.path_planner import LineSegment, plan_from_dict


def audit(root, day):
    folder = root / f"tmp/straight-f405-lab-202612{day}-night"
    summary = json.loads((folder/"summary.json").read_text())
    batches = folder/"batches"
    spec = json.loads((batches/"inputs/cross20.json").read_text())["trajectory"]
    path = plan_from_dict({k: v for k, v in spec.items() if k != "follower"}).path
    first, second = [s for s in path.segments if isinstance(s, LineSegment) and s.s1-s.s0 > .5]
    rows = []
    for label in ("search", "panel"):
        group = [r for file in sorted(batches.glob(f"{label}-*.result.json"))
                 for r in json.loads(file.read_text())["rows"]]
        print(day, label, len(group), {k: sum(r[k] for r in group) for k in
                                      ("valid", "finished", "settled", "success")})
        rows.extend(group)
        if label == "panel":
            for setting, item in summary["validation"].items():
                selected = [r for r in group if r["setting"] == setting]
                assert len(selected) == item["score"]["runs"]
                assert sum(not r["finished"] for r in selected) == item["score"]["hard_stops"]
                cases = defaultdict(list)
                for row in selected:
                    cases[row["case"]].append(row)
                assert all(len(v) == 4 for v in cases.values())
                mixed = {k: sum(len({r[k] for r in v}) > 1 for v in cases.values())
                         for k in ("finished", "success")}
                print(setting, "mixed", mixed, Counter("stop" if not r["finished"] else
                                       "timeout" if not r["settled"] else
                                       "speed" if not r["both_fast"] else
                                       "return" if not r["returned"] else "pass" for r in selected))
    assert len(rows) == summary["completed_runs"] and all(r["valid"] for r in rows)
    stops, positions, peaks = Counter(), [], []
    for row in rows:
        if row["finished"]:
            continue
        s = path.total_length_m * row["phase_fraction"]
        reason = row["reason"].split(" error ")[0]
        where = ("exit1" if abs(s-first.s1) <= .35 else "before1" if s < first.s0
                 else "line1" if s <= first.s1 else "between" if s < second.s0
                 else "line2" if s <= second.s1 else "after2")
        stops[reason, where] += 1
        if reason == "trajectory follower: position":
            positions.append(s)
            peaks.append(row["f405_peak_mm"])
    guards = [r for r in rows if r["reason"].startswith("trajectory follower: position")]
    print(stops, "position stop s, peak mm", median(positions), max(peaks),
          "normal below 100 mm", sum(r["f405_normal_peak_mm"] < 100 for r in guards),
          "truth above 150 mm", sum(r["truth_peak_mm"] > 150 for r in guards))


if __name__ == "__main__":
    for d in range(15, 19):
        audit(Path(sys.argv[1]), d)
