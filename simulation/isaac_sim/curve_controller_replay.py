"""Replay recorded host F405 input through the unchanged trajectory follower, offline only."""
import argparse
from bisect import bisect_right
import json
import math
from pathlib import Path
from statistics import mean, median
from types import SimpleNamespace

import curve_validation as cv


def host_samples(folder):
    """Associate each saved feedback event with the following input record in the same cycle."""
    samples = []
    latest = pending = start = None
    active = False
    with (folder / "manual.jsonl").open() as stream:
        for line in stream:
            event = json.loads(line)
            kind = event.get("event")
            if event.get("odom_rec", {}).get("id") == "0x304":
                value = event["odom_rec"]["value"]
                latest = SimpleNamespace(**{k: value[k] for k in ("x_mm", "y_mm", "yaw_deg", "validity")})
            if kind == "float_step" and event["index"] == 1:
                active = True
            if not active:
                continue
            if kind in ("trajectory_fb", "trajectory_step_end"):
                if pending is not None:
                    raise ValueError("No input record for feedback event")
                pending = event
            if "input" not in event:
                continue
            if start is None:
                start = event["t"]
            t = event["t"] - start
            if latest is None or (samples and t <= samples[-1][0]):
                raise ValueError("Missing F405 data or invalid cycle timestamps")
            samples.append((t, latest, pending))
            if pending and pending["event"] == "trajectory_step_end":
                return samples
            pending = None
    raise ValueError("No trajectory end event")


def replay(route, samples, period=None):
    """Use host timestamps or causally sample the same recorded poses on the Lab clock."""
    traj = cv.path_planner.plan_from_dict(cv.plan_spec(route))
    follower = cv.make_follower(route, traj, "current")
    follower.start(samples[0][1])
    times = [s[0] for s in samples]
    clock = times if period is None else [i * period for i in range(math.floor(times[-1] / period) + 1)]
    simulated = []
    for t in clock:
        pose = samples[bisect_right(times, t) - 1][1]
        follower.update(t, pose)
        simulated.append(follower.last)
        if follower.done:
            break
    pairs = [(record, simulated[min(len(simulated), bisect_right(clock, t)) - 1])
             for t, _, record in samples if record is not None and t <= clock[len(simulated) - 1]]
    if not pairs:
        raise ValueError("No overlapping command samples")
    if period is None:
        if len(simulated) != len(samples) or not follower.done:
            raise ValueError("Unexpected finish time for recorded input")
        for logged, predicted in pairs:
            if any(logged[key] != predicted[key] for key in ("local_x_m", "local_y_m", "local_yaw_deg")):
                raise ValueError("Cannot reconstruct the recorded pose at this cycle")
    dv = [1000 * math.hypot(b["vx_cmd"] - a["vx_cmd"], b["vy_cmd"] - a["vy_cmd"]) for a, b in pairs]
    return dict(
        input_period_median_ms=round(1000 * median(b-a for a, b in zip(clock, clock[1:])), 3),
        steps=len(simulated), checked_commands=len(pairs),
        velocity_vector_rms_mm_s=round(math.sqrt(mean(e*e for e in dv)), 3),
        velocity_vector_peak_mm_s=round(max(dv), 3),
        omega_peak_rad_s=round(max(abs(a["omega_cmd"] - b["omega_cmd"]) for a,b in pairs), 5),
        scale_peak=round(max(abs(a["curve_speed_scale"] - b["curve_speed_scale"]) for a,b in pairs), 5),
        max_position_error_mm=max(s["pos_err_mm"] for s in simulated),
        end_error_mm=simulated[-1]["pos_err_mm"] if follower.done else None,
        settled_at_last_sample=bool(follower.done and follower._in_tol_since_s is not None and
                                    clock[len(simulated)-1] - follower._in_tol_since_s >= follower.cfg["end_settle_s"]),
        min_scale=min(s["curve_speed_scale"] for s in simulated),
    )


def run(folders):
    reference = json.loads(cv.field.REFERENCE.read_text())
    if cv.field.collect(folders) != reference:
        raise ValueError("The recorded trajectory or field samples changed")
    result = {}
    for folder in folders:
        spec = json.loads((folder / "plan.json").read_text())["trajectory"]
        route = f'eight_{spec["constraints"]["a_lat_max_mps2"]}'
        samples = host_samples(folder)
        matched = replay(route, samples)
        if matched["checked_commands"] != len(reference["routes"][route]["samples"]):
            raise ValueError("Some recorded commands were not checked")
        result[route] = dict(host=matched, sampled_20ms=replay(route, samples, cv.PERIOD))
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directories", nargs=3, type=Path)
    args = parser.parse_args()
    print(json.dumps(run(args.directories), indent=2, sort_keys=True))
