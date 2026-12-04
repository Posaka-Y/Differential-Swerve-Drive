"""Measure a map round trip against its surveyed centerline."""
import argparse
import json
import math
from pathlib import Path
from statistics import fmean, median


def read_rows(path):
    with path.open() as stream:
        for line in stream:
            yield json.loads(line)


def report(drive_log, map_log):
    rows = list(read_rows(drive_log))
    map_rows = list(read_rows(map_log))
    begin = next(row for row in rows if row.get("event") == "map_roundtrip_started")
    goal = tuple(begin["goal"])
    via = tuple(begin["via"])
    length = math.dist(goal, via)
    normal = (-(via[1] - goal[1]) / length, (via[0] - goal[0]) / length)
    end = next((r for r in rows if r.get("event") == "point_goal_end"), None)
    off = next((r for r in rows if r.get("event") == "rc_stop_confirmed"), None)
    fault = next((r for r in rows if r.get("event") == "rc_fault"), None)
    phases = {(r["leg"], r["phase"]): r for r in rows if r.get("event") == "origin_return_phase"}
    leg_stats = {}
    for name in ("out", "return"):
        travel = phases.get((name, "travel"))
        stop = phases.get((name, "face_origin"))
        if travel is None or stop is None:
            continue
        scans = [r for r in map_rows if travel["t"] <= r["match_at"] <= stop["t"]]
        lateral = [sum((r["pose"][i] - goal[i]) * normal[i] for i in range(2)) for r in scans]
        speed = [math.hypot(*r["twist"][:2]) for r in scans]
        leg_stats[name] = {
            "elapsed_s": stop["t"] - travel["t"],
            "estimated_travel_m": math.dist(travel["pose"][:2], stop["pose"][:2]),
            "end_error_mm": 1000 * math.dist(stop["pose"][:2], via if name == "out" else goal),
            "map_samples": len(scans),
            "max_lateral_mm": 1000 * max(map(abs, lateral)) if lateral else None,
            "rms_lateral_mm": 1000 * math.sqrt(fmean(y * y for y in lateral)) if lateral else None,
            "median_sampled_speed_mps": median(speed) if speed else None,
        }
    ready = next((r for r in rows if r.get("event") == "manual_waiting_for_options"), {})
    result = {"completed": bool(end and end["reason"] == "roundtrip_arrived"),
              "wheel_cap_rpm": ready.get("wheel_cap_rpm"),
              "motor_off_confirmed": bool(off and off["motor_en"] == 0 and off["port"] == "idle"),
              "start": begin["pose"], "via": via, "goal": goal, "distance_m": length,
              "legs": leg_stats, "fault": fault.get("reason") if fault else None}
    if end:
        result.update(duration_s=end["t"] - begin["t"], end=end["pose"],
                      end_error_mm=1000 * math.dist(end["pose"][:2], goal),
                      end_heading_deg=math.remainder(math.degrees(end["pose"][2]), 360.0))
        result["within_next_start_tolerance"] = (result["end_error_mm"] <= 75.
                                                  and abs(result["end_heading_deg"]) <= 3.5)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("drive_log", type=Path)
    parser.add_argument("map_log", type=Path)
    args = parser.parse_args()
    print(json.dumps(report(args.drive_log, args.map_log), indent=2))


if __name__ == "__main__":
    main()
