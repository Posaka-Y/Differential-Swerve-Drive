"""Measure agreement with field F405 feedback at equal times, without fitting the plant."""

import argparse
import json
import math
from pathlib import Path
from statistics import median

REFERENCE = Path(__file__).with_name("curve_field_reference.json")


def collect(paths):
    """Export only route-relative, elapsed-time samples. No CAN packets or machine identifiers."""
    import curve_validation as cv
    import numpy as np
    from runlog import decode_rx

    ref = {
        "date": "2026-12-11",
        "columns": ["elapsed_s", "f405_x_mm", "f405_y_mm", "f405_yaw_deg", "speed_scale",
                    "wheel1_abs_rpm", "wheel2_abs_rpm", "wheel3_abs_rpm"],
        "routes": {},
    }
    for folder in paths:
        plan = json.loads((folder / "plan.json").read_text())
        route = f'eight_{plan["trajectory"]["constraints"]["a_lat_max_mps2"]}'
        expected = cv.plan_spec(route)
        for k in ("waypoints", "constraints", "ds_m", "follower"):
            if plan["trajectory"][k] != expected[k]:
                raise ValueError(f"Field {route} {k} does not match the validation plan")
        events = []
        wheel = {f"0x2b{i}": [] for i in (1, 2, 3)}
        with (folder / "manual.jsonl").open() as stream:
            for line in stream:
                rec = json.loads(line)
                if "event" in rec:
                    events.append(rec)
                if rec.get("id") in wheel:
                    ident = rec["id"]
                    _, state = decode_rx(int(ident, 16), bytes.fromhex(rec["data"]))
                    wheel[ident].append((rec["t"], state))
        steps = events[0]["steps"]
        if (steps[0]["max_yaw_deg"] != cv.PROFILE_YAW_DEG or steps[0]["max_travel_m"] + .10 != cv.PROFILE_MOVE_M
                or steps[1]["seconds"] != cv.STEP_LIMIT_S or steps[0]["seconds"] != cv.REST_S
                or steps[2]["seconds"] != cv.REST_S or events[0]["wheel_cap_rpm"] != 500):
            raise ValueError("Grounded profile changed")
        start, = [e["t"] for e in events if e["event"] == "float_step" and e["index"] == 1]
        end, = [e for e in events if e["event"] == "trajectory_step_end"]
        if not end["done"] or not end["settling"] or route in ref["routes"]:
            raise ValueError("Expected a single recorded arrival for each field route")
        rows = [e for e in events if e["event"] == "trajectory_fb"] + [end]
        samples = [[round(e["t"] - start, 6), round(e["local_x_m"] * 1000, 2),
                    round(e["local_y_m"] * 1000, 2), e["local_yaw_deg"], e["curve_speed_scale"]] for e in rows]
        # The first feedback event is written just after issuing the first update.
        samples[0][0] = 0.
        # Absolute wheel speed is independent of steering reversal and wire zero offsets.
        for stream in wheel.values():
            local = [(t - start, s) for t, s in stream if start - .1 < t < end["t"] + .1]
            times = np.asarray([t for t, _ in local])
            if (len(times) < 2 or times[0] > 0 or times[-1] < samples[-1][0]
                    or min(np.diff(times)) <= 0 or max(np.diff(times)) > .06
                    or any(s["errors"] or s["validity"] != 31 or s["wheel_rpm"] is None for _, s in local)):
                raise ValueError("Missing or invalid field wheel speed")
            speeds = np.interp([s[0] for s in samples], times, [abs(s["wheel_rpm"]) for _, s in local])
            for sample, rpm in zip(samples, speeds, strict=True):
                sample.append(round(float(rpm), 2))
        lidar = json.loads((folder / "score.json").read_text())["lidar_static"]
        stop = lidar["stops"][-1]
        if not all(stop["observable"]) or stop["matched"] != stop["scans"]:
            raise ValueError("No reliable stationary reference")
        ref["routes"][route] = {
            "end_f405_mm": end["pos_err_mm"], "end_s": samples[-1][0],
            "rest_lidar_mm_deg": stop["lidar_mm_deg"], "rest_lidar_radius_mm": lidar["closure_xy_mm"],
            "rest_f405_mm_deg": stop["f405_mm_deg"], "samples": samples,
        }
    if set(ref["routes"]) != set(cv.ROUTES[:-1]):
        raise ValueError("Missing field route")
    return ref


def match(row, field, names):
    """Score common observed times only. Never splice, rescale time, or extend a stopped run."""
    import numpy as np

    actual = np.array(field["samples"], dtype=float)
    sim = np.array(row["trace"], dtype=float)
    if not len(sim):
        return {"reached_end": False, "overlap_s": 0.}
    if (actual[0, 0] != 0 or sim[0, 0] != 0 or not np.all(np.diff(sim[:, 0]) > 0)
            or not np.all(np.diff(actual[:, 0]) > 0)):
        raise ValueError("Expected chronological samples from the start of each run")
    full = sim
    sim = full[full[:, 0] <= actual[-1, 0]]
    t = sim[:, 0]
    x, y, yaw, scale = (np.interp(t, actual[:, 0], actual[:, i]) for i in range(1, 5))
    dx = sim[:, names.index("odom_x_m")] * 1000 - x
    dy = sim[:, names.index("odom_y_m")] * 1000 - y
    dyaw = (sim[:, names.index("odom_yaw_deg")] - yaw + 180.) % 360. - 180.
    speed_scale = sim[:, names.index("speed_scale")]
    full_scale = full[:, names.index("speed_scale")]
    wheel_diff = np.column_stack([
        np.abs(sim[:, names.index(f"wheel{i}_rpm")]) - np.interp(t, actual[:, 0], actual[:, 4 + i])
        for i in (1, 2, 3)
    ])
    reached = not row["failed"] or row["reason"] == "settle_timeout" or "rest_stop_s" in row
    result = {
        "reached_end": reached, "overlap_s": float(t[-1]),
        "field_duration_s": field["end_s"],
        "xy_rms_mm": round(float(np.sqrt(np.mean(dx * dx + dy * dy))), 2),
        "yaw_rms_deg": round(float(np.sqrt(np.mean(dyaw * dyaw))), 3),
        "scale_rms": round(float(np.sqrt(np.mean((speed_scale - scale) ** 2))), 4),
        "wheel_abs_rms_rpm": round(float(np.sqrt(np.mean(wheel_diff ** 2))), 2),
        "sim_scale_min": round(float(full_scale.min()), 4),
        "field_scale_min": round(float(actual[:, 4].min()), 4),
        "field_slowdown_s": first_slowdown(actual[:, 0], actual[:, 4]),
        "sim_slowdown_s": first_slowdown(full[:, 0], full_scale),
    }
    if t[-1] >= 1.:
        first = t <= 1.
        result["first1_xy_rms_mm"] = round(float(np.sqrt(np.mean((dx * dx + dy * dy)[first]))), 2)
        result["first1_wheel_abs_rms_rpm"] = round(float(np.sqrt(np.mean(wheel_diff[first] ** 2))), 2)
    if reached:
        result["end_time_delta_s"] = round(row["elapsed_s"] - field["end_s"], 3)
        result["end_estimate_mm"] = round(math.hypot(*(full[-1, names.index(k)] for k in
                                                     ("odom_x_m", "odom_y_m"))) * 1000, 2)
        if "rest_truth_mm" in row:
            actual_xy = field["rest_lidar_mm_deg"][:2]
            result["rest_lidar_residual_mm"] = round(math.dist(row["rest_truth_mm"], actual_xy), 2)
            result["rest_true_radius_mm"] = round(math.hypot(*row["rest_truth_mm"]), 2)
    return result


def first_slowdown(times, scales):
    return next((round(float(t), 3) for t, k in zip(times, scales) if k < .99), None)


def summarize(rows):
    result = {}
    for route in sorted({r["route"] for r in rows if "field_match" in r}):
        data = [r["field_match"] for r in rows if "field_match" in r and r["route"] == route]
        arrived = [m for m in data if m["reached_end"]]
        group = {"runs": len(data), "arrivals": len(arrived),
                 "first1_runs": sum("first1_xy_rms_mm" in m for m in data),
                 "median_overlap_s": round(median(m["overlap_s"] for m in data), 3)}
        for key in ("first1_xy_rms_mm", "first1_wheel_abs_rms_rpm", "xy_rms_mm", "yaw_rms_deg",
                    "scale_rms", "wheel_abs_rms_rpm", "end_time_delta_s", "rest_lidar_residual_mm"):
            group_data = data if key.startswith("first1_") else arrived
            values = [m[key] for m in group_data if key in m]
            if values:
                group["median_" + key] = round(median(values), 3)
        result[route] = group
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directories", nargs=3, type=Path)
    args = parser.parse_args()
    data = collect(args.directories)
    REFERENCE.write_text(json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n")
