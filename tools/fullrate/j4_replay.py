"""Replay shadow and guarded V3 captures through the C++ guarded J4 bridge."""
import argparse
from bisect import bisect_right
import cmath
import csv
import json
import math
from pathlib import Path
import statistics
import struct
import subprocess
import sys

from tools.bagpack import mcap_reader
from tools.constants.drive_installation import AZIMUTH_DEG
from tools.constants.robot_constants import DRIVE, ODOMETRY
from tools.fullrate.tx_windows import packets
from tools.link import dsd_link as link


def wheel_vectors(data, full, polarity=None):
    base, stride = (56, 48) if full else (32, 32)
    mask = data[base-1] if polarity is None else polarity
    for i, mount in enumerate(AZIMUTH_DEG):
        angle, rpm = struct.unpack_from("<i4xi" if full else "<ii", data,
                                        base+(36 if full else 24)+stride*i)
        local = math.radians(.001*angle)
        speed = (.001*rpm*math.tau/60*DRIVE["wheel_radius_m"] / 3
                 * (-1 if mask & (1 << i) else 1))
        yield cmath.rect(speed, local+math.radians(mount)), speed*math.sin(local)/DRIVE["module_radius_m"]


def recorded_fk(left, right, raw, polarity=None, tolerance=1e-6):
    # Drive CAN updates are asynchronous. Use only combinations corroborated
    # by the *recorded* norm in IMU_ODOM_RAW, independent of bridge output.
    j4, j5, j6 = raw[1:4]
    vy = j4-ODOMETRY["j4"]["x_m"]*raw[9]*ODOMETRY["imu_link"]["rotation_to_base"][2][2]
    odom = complex(.5*(j5+j6), vy)
    a, b = [list(wheel_vectors(*tick, polarity)) for tick in (left, right)]
    matches = []
    for mask in range(8):
        wheels = [(b if mask & (1 << i) else a)[i] for i in range(3)]
        v = sum(x for x, _ in wheels)
        if abs(abs(odom-v)-raw[12]) < tolerance:
            matches.append((v, sum(w for _, w in wheels)))
    if not matches or any(abs(v-matches[0][0]) > 1e-4 for v, _ in matches):
        return None
    return matches[0]


def load(trial, events=False):
    folder = trial/"fullrate"
    meta = json.loads((folder/"fullrate_capture.json").read_text())
    boot, epoch = meta["binding"]
    result = trial/"result.json"
    if result.exists() or not events:
        session_ok = [boot, epoch] == json.loads(result.read_text())["session"]
    else:
        # Field supervisor saves session.json even if no result was published.
        session_ok = meta["central_tag"] == json.loads((trial/"session.json").read_text())["expected"]
    if meta["error"] or meta["dropped_batches"] or not session_ok:
        raise ValueError("capture/session mismatch or USB loss")
    raw, states, ticks, masks = [], [], {}, []
    hello = False
    for k, b in packets(folder):
        if k == link.HELLO:
            role, tag, _, generation, _ = link.LAYOUT[k].unpack(b)
            if role == 1:
                if generation != boot or tag != int(meta["central_tag"], 16):
                    raise ValueError("unexpected Central boot/build")
                hello = True
        elif k == link.POLARITY_ACK:
            masks.append(link.LAYOUT[k].unpack(b))
        elif k in (link.TRACE_TICK, link.TRACE_SHORT):
            us, generation = struct.unpack_from("<QQ", b)
            if generation == epoch:  # ignore previous OFF epoch before ARM
                ticks[us] = b, k == link.TRACE_TICK
        elif k == link.IMU_ODOM_RAW:
            raw.append(link.LAYOUT[k].unpack(b))
        elif k == link.STATE_FAST:
            states.append(link.LAYOUT[k].unpack(b))
    if not hello or not masks or any(m[:2] != (boot, epoch) for m in masks):
        raise ValueError("missing or mixed boot/epoch/polarity")
    # Select the trajectory RUN containing the first J4 event, after any probes.
    first = next(i for i, s in enumerate(states) if s[7] == 3 and s[10] in (1, 5))
    t0 = states[first][0]
    run = states[1+max(i for i in range(first) if states[i][7] != 3)][0]
    end = next(s for s in states[first:] if s[7] != 3)
    stop = end[0]
    if masks[-1][2] > run or (not events and len(masks) != 1):
        raise ValueError("unexpected polarity change")
    polarity = masks[-1][-1]
    # After fatal the recorded residuals freeze. Never infer FK from them.
    cutoff = max(r[0] for r in raw if r[0] <= stop) if end[10] & 0x8000 else stop
    lo, hi = (run-300000, cutoff) if events else (t0-1300000, t0+1300000)
    times = sorted(ticks)
    rest = [0., 0.]
    inputs, rows = [], []
    for r in raw:
        us, j4, j5, j6, ax, ay, az, _, _, gz, lat, _, fk_error, quality = r
        if quality & 8:
            rest = [.9*a+.1*b for a, b in zip(rest, (ax, ay))]
        if not lo <= us <= hi:
            continue
        if rows and not 8000 < us-rows[-1]["us"] < 12000:
            raise ValueError("gap in 100 Hz sensor data")
        i = bisect_right(times, us)-1
        match = None
        if 0 <= i < len(times)-1 and times[i+1]-times[i] < 6000:
            pair = ticks[times[i]], ticks[times[i+1]]
            before, after = [b[55 if full else 31] for b, full in pair]
            # The first tick after fatal clears the mask. Both RPMs are raw,
            # so use the last ACK only for the sensor sample BEFORE that tick.
            reset = events and us == cutoff and end[10] & 0x8000 and after == 0
            if before == polarity and (after == polarity or reset):
                # Single precision trig can differ by >1e-6 at high wheel speed.
                match = recorded_fk(*pair, r, polarity, 2e-6 if events else 1e-6)
        valid = match is not None
        fk, w = match or (0j, 0.)
        if not events and abs(us-t0) < 120000 and not valid:
            raise ValueError(f"unverified FK near detection {us-t0} us")
        inputs.append([us, j4, j5, j6, ax-rest[0], ay-rest[1], az, gz, fk.real, fk.imag,
                       w, int(valid), int(run <= us < stop)])
        rows.append(dict(us=us, j4=j4, ax=ax, ay=ay, gz=gz,
                         fk_x=fk.real if valid else math.nan, fk_y=fk.imag if valid else math.nan,
                         logged_lat=lat, logged_fk_error=fk_error))
    if events:
        return inputs, rows, [s for s in states if run <= s[0] <= stop], t0
    # Both localization and drive use Central-derived ROS header times.
    bag, = trial.glob("rosbag*/*.mcap")
    pose, status, stamps = {}, {}, {}
    for _, topic, name, enc, payload in mcap_reader.raw(bag, "pure"):
        if topic in ("/state/drive", "/localization/pose", "/localization/status"):
            d = mcap_reader.decode(name, payload, enc)
            if topic == "/state/drive":
                stamps[d["central_time_us"]] = d["stamp_ns"]
            elif topic == "/localization/status":
                status[d["stamp_ns"]] = d
            else:
                pose[d["stamp_ns"]] = d
    near = min(stamps, key=lambda t: abs(t-t0))
    stamp = stamps[near]+(t0-near)*1000
    # A published STATE_FAST uses the most recent completed wheel interval.
    origin = max(r["us"] for r in rows if r["us"] <= t0)
    pose_times = sorted(pose)
    for r in rows:
        r["ms"] = round((r["us"]-origin)/1000)
        ns = stamp+r["ms"]*1_000_000
        j = bisect_right(pose_times, ns)
        p = pose[min(pose_times[max(0, j-1):j+1], key=lambda t: abs(t-ns))]
        if abs(p["stamp_ns"]-ns) > 2_000_000:
            raise ValueError(f"missing synchronized localization {r['ms']} ms")
        match = status[p["stamp_ns"]]
        r.update(map_x=p["x_m"], map_y=p["y_m"], map_yaw=p["yaw_rad"],
                 lidar_residual=match["residual_m"], matched_points=match["matched_points"])
    return inputs, rows, states, t0


def replay(binary, inputs):
    data = "".join(" ".join(map(str, x))+"\n" for x in inputs)
    out = subprocess.run([binary, "--j4"], input=data, text=True, capture_output=True, check=True)
    return [list(map(float, line.split())) for line in out.stdout.splitlines()]


def rms(values):
    return math.sqrt(statistics.mean(x*x for x in values))


def events(trial, binary, reference):
    """Replay through the last observed RUN input, including a fatal trigger."""
    inputs, rows, states, t0 = load(trial, events=True)
    times = [r["us"] for r in rows]
    origin = times[bisect_right(times, t0)-1]
    result = replay(binary, inputs)
    guarded = next(s[10] for s in states if s[0] == t0) == 5
    if guarded and not reference:
        raise ValueError("supply --reference with the recorded guarded fusion_replay binary")
    baseline = replay(reference, inputs) if guarded else result
    offset = 6 if guarded else 0
    for s in states:
        i = bisect_right(times, s[0])-1
        if i < 0 or s[0]-times[i] > 12000 or baseline[i][offset] != s[10]:
            raise ValueError(f"recorded flags not reproduced at {s[0]} us")
    error = max(abs(r["logged_lat"]-v[offset+5]) for r, v in zip(rows, baseline, strict=True)
                if r["us"] >= states[0][0])
    if error > 1e-5:
        raise ValueError(f"recorded lateral residual differs by {error}")
    print(trial.name, "RUN states", len(states)-1, "max residual error", error,
          "unmatched FK", sum(not x[-2] for x in inputs))
    if result[times.index(origin)][6] != 5:
        raise ValueError("missing bridge at recorded J4 onset")
    if states[-1][10] & 0x8000 and result[-1][6] != 5:
        raise ValueError("bridge did not cover the recorded fatal trigger")
    if not states[-1][10] & 0x8000 and result[-1][6] != 0:
        raise ValueError("bridge did not recover before RUN ended")
    active = None
    for i, (row, v) in enumerate(zip(rows, result, strict=True)):
        flags = int(v[6])
        if flags not in (0, 5):
            raise ValueError(f"unexpected flags {flags:#x} at {row['us']} us")
        if flags == 5 and active is None:
            active = i
        if active is not None and (not flags or i == len(rows)-1):
            start = times[active]
            limit = i+1 if flags else i
            delta = [abs(result[j][10]-rows[j]["fk_y"]) for j in range(active, limit)]
            # The bridge publishes prediction + 0.25 * (FK - prediction).
            if not all(map(math.isfinite, delta)) or times[i]-start > 300000:
                raise ValueError("unverified or over-budget bridge")
            print(f"  +{(start-origin)/1000:.3f} ms, {(times[i]-start)/1000:.3f} ms",
                  "ongoing at cutoff" if flags else "recovered",
                  f"|vy-FK| m/s max {max(delta):.6f} RMS {rms(delta):.6f} last {delta[-1]:.6f}",
                  f"max pre-blend {max(delta)/.75:.6f}")
            active = None


def analyze(trial, binary, waveform):
    inputs, rows, states, t0 = load(trial)
    results = replay(binary, inputs)
    for r, values in zip(rows, results, strict=True):
        for name, data in zip(("old", "new"), (values[:6], values[6:])):
            for key, x in zip(("flags", "x", "y", "yaw", "vy", "lat"), data, strict=True):
                r[name+"_"+key] = x
    center = min(range(len(rows)), key=lambda i: abs(rows[i]["ms"]))
    # Counterfactual: remove only the early disturbance, leave all later samples unchanged.
    clean = [s.copy() for s in inputs]
    a, b = center-6, center+3
    for i in range(a+1, b):
        clean[i][1] = clean[a][1]+(clean[b][1]-clean[a][1])*(i-a)/(b-a)
    for r, values in zip(rows, replay(binary, clean), strict=True):
        r["clean_lat"] = values[5]
    window = [r for r in rows if abs(r["ms"]) <= 1000]
    error = max(abs(r["logged_lat"]-r["old_lat"]) for r in window)
    if error > 1e-5 or len(window) != 201:
        raise ValueError("incomplete window or residual differs from deployed fusion")
    times = [r["us"] for r in rows]
    for state in states:
        if abs(state[0]-t0) <= 1_000_000 and rows[bisect_right(times, state[0])-1]["old_flags"] != state[10]:
            raise ValueError("deployed flags not reproduced")
    if waveform:
        writer = csv.DictWriter(sys.stdout, fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(window)
        return
    print(trial.name)
    print("peak absolute +/-1s", {k: round(max(abs(r[k]) for r in window), 4)
                                  for k in ("ax", "ay", "gz")})
    print("max residual reproduction error", error)
    print("unverified FK samples (ms)", [r["ms"] for r in window if math.isnan(r["fk_y"])])
    for mode in ("old", "new"):
        print(mode, [(r["ms"], int(r[mode+"_flags"])) for p, r in zip(rows, rows[1:])
                     if p[mode+"_flags"] != r[mode+"_flags"]])
    for i in (center, center+9, center+10):
        r = rows[i]
        print(r["ms"], {k: round(r[k], 4) for k in
                        ("j4", "fk_y", "logged_lat", "old_lat", "clean_lat", "new_lat", "map_x", "map_y")})
    bridge = [r for r in rows if r["new_flags"] == 5]
    if (not bridge or bridge[0] != rows[center] or len(bridge) > 30
            or rows[center:center+len(bridge)] != bridge
            or any(r["new_flags"] not in (0, 5) for r in rows)):
        raise ValueError("expected one bounded bridge without recurrence or additional fault")
    start, end = rows[center-10], bridge[-1]
    motion = rows[center-9:rows.index(end)+1]
    if any(not r["matched_points"] or math.isnan(r["fk_y"]) for r in motion):
        raise ValueError("no FK or scan match in comparison interval")
    print("scan match RMS range mm", *(round(f(r["lidar_residual"] for r in motion)*1000, 2)
                                       for f in (min, max)))

    def displacement(prefix, sample=end):
        return complex(sample[prefix+"_x"]-start[prefix+"_x"], sample[prefix+"_y"]-start[prefix+"_y"])

    for mode in ("old", "new"):
        rot = cmath.exp(1j*(start["map_yaw"]-start[mode+"_yaw"]))
        delta = displacement(mode)
        fk = sum(cmath.rect(1., (p["old_yaw"]+s["old_yaw"])/2) *
                 complex(s["fk_x"], s["fk_y"])*(s["us"]-p["us"])*1e-6
                 for p, s in zip([start]+motion, motion))
        pos_rms = rms(abs(displacement(mode, r)*rot-displacement("map", r)) for r in bridge)
        print(mode, "bridge pose-map RMS mm", round(pos_rms*1000, 3), "bridge vy-FK rms", round(rms(r[mode+"_vy"]-r["fk_y"] for r in bridge), 5),
              "from/to ms", start["ms"], end["ms"], "delta pose mm vs map, FK",
              round(abs(delta*rot-displacement("map"))*1000, 3), round(abs(delta-fk)*1000, 3))
    print("recorded STATE_FAST", [((s[0]-t0)/1000, s[10]) for s in states if s[10]])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trial", type=Path, nargs="+")
    parser.add_argument("--binary", type=Path, default=Path("central_firmware/build/host/fusion_replay"))
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--waveform", action="store_true")
    mode.add_argument("--events", action="store_true", help="check all J4 events in the trajectory RUN")
    parser.add_argument("--reference", type=Path, help="recorded guarded fusion_replay for --events")
    args = parser.parse_args()
    if args.waveform and len(args.trial) != 1:
        parser.error("select one trial for CSV output")
    for trial in args.trial:
        if args.events:
            events(trial, args.binary, args.reference)
        else:
            analyze(trial, args.binary, args.waveform)
