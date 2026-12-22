"""Offline comparison of fusion alerts and independent recorded motion guards."""
import argparse
from collections import Counter
import contextlib
import io
import json
import math
from pathlib import Path

from tools.localization.odom_recal import profile_start
from tools.localization.replay_wp4_fusion import REVIEW, ROOT, replay
from tools.runlog.analysis import records


def guards(events, states):
    """Only score between motion start and stop, never read the stop reason."""
    start = profile_start(events)
    ends = [e["t"] for e in events if e["event"] in ("manual_end", "float_profile_done")]
    if start is None or not ends or min(ends) <= start:
        raise ValueError("no bounded motion interval")
    stop = min(ends)
    hits = {}
    for e in events:
        if e["event"] == "trajectory_fb" and start <= e["t"] < stop:
            yaw = e.get("yaw_err_deg")
            if yaw is not None and math.isfinite(yaw) and abs(yaw) > 5:
                hits.setdefault("heading", e["t"]-start)
    enabled = set()
    for t, channel, row in states:
        if not start <= t < stop or channel not in ("u1_state", "u2_state", "u3_state"):
            continue
        if row["flags"] & 1:
            enabled.add(channel)
        elif channel in enabled:
            hits.setdefault(channel[:2]+"_permission", t-start)
    if len(enabled) != 3:
        raise ValueError("missing enabled drive state")
    return hits


def review(path, binary, revision):
    with path.open() as f:
        events = [json.loads(line) for line in f if '"event"' in line]
    with contextlib.redirect_stdout(io.StringIO()):
        fusion = replay(binary, path, {"run": path.parent.name}, revision=revision)
    return fusion, guards(events, records(path))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("local", type=Path, help="directory containing firmware/tests and sim-real-lab")
    parser.add_argument("--binary", type=Path, default=ROOT/"central_firmware/build/host/fusion_replay")
    args = parser.parse_args()
    tests = args.local/"firmware/tests"
    counts = Counter()
    for info in json.loads(REVIEW.read_text())["runs"].values():
        path = tests/("2026-12-18_"+info["group"])/info["run"]/"rc.jsonl"
        fusion, other = review(path, args.binary, 6)
        group = "control" if info["control"] else "fault"
        counts[group] += 1
        counts[group+"_fusion"] += int(fusion)
        counts[group+"_combined"] += int(fusion or bool(other))
        if other or fusion == info["control"]:
            print(info["run"], group, "fusion", fusion, other)
    print("config6", dict(counts))
    for day, files in [("1213", (args.local/"sim-real-lab/20261213-field").glob("**/manual.jsonl")),
                       ("1217", tests.glob("2026-12-17*/**/rc.jsonl"))]:
        summary = Counter()
        for path in sorted(files):
            summary["files"] += 1
            try:
                fusion, other = review(path, args.binary, 5)
            except ValueError as exc:
                summary["unscored"] += 1
                print(path.parent.relative_to(args.local), "unscored", exc)
                continue
            summary["replayed"] += 1
            summary["fusion"] += int(fusion)
            summary["combined"] += int(fusion or bool(other))
            if fusion or other:
                print(path.parent.relative_to(args.local), "fusion", fusion, other)
        print(day, "config5 (unlabelled)", dict(summary))


if __name__ == "__main__":
    main()
