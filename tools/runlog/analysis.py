"""Offline trial analysis. Never import the hardware runner."""

import hashlib
import itertools
import json
import math
import re
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory

from tools.linux import runlog as codec


def source(path):
    if path.is_file() and path.suffix == ".jsonl":
        return path
    for name in ("rc.jsonl", "manual.jsonl", "counts.jsonl"):
        if (path / name).is_file():
            return path / name
    if path.suffix == ".mcap":
        return path
    bags = sorted(path.glob("*.mcap")) or sorted(path.glob("bag/*.mcap"))
    if bags:
        return bags[0]
    raise ValueError("specify a trial directory or static JSONL file")


def records(path):
    """Adapter contract: iterable of (host seconds, channel, scalar mapping)."""
    if path.suffix == ".mcap":
        try:
            from mcap.exceptions import McapError

            from simulation.twin.bag import scalar_records
        except ImportError as exc:
            raise ValueError("MCAP requires numpy, mcap, mcap-ros2-support") from exc
        try:
            return scalar_records(path)
        except (McapError, EOFError, ValueError) as exc:
            raise ValueError(f"MCAP read failed: {exc}") from exc
    return jsonl_records(path)


def jsonl_records(path):
    with path.open() as stream:
        for line in stream:
            row = json.loads(line)
            t = row.get("t")
            if "odom_rec" in row:
                rec = row["odom_rec"]
                t = rec.get("received_monotonic_s", rec.get("host_s"))
                pair = codec.decode_odom(rec)
            elif "data" in row and ("id" in row or "tx_id" in row):
                rx = "id" in row
                ident = int(row["id" if rx else "tx_id"], 16)
                data = bytes.fromhex(row["data"])
                if rx and 0x421 <= ident <= 0x423 and len(data) == 48:
                    pair = (
                        f"u{ident - 0x420}_ready",
                        {"status": int.from_bytes(data[28:32], "little")},
                    )
                else:
                    pair = (codec.decode_rx if rx else codec.decode_tx)(ident, data)
            else:
                pair = codec.decode_line(row)
            if row.get("event") in ("capture_start", "capture_stop") and "wall" in row:
                yield row["wall"], "wall", {"event": row["event"]}
            if pair and isinstance(t, (float, int)) and math.isfinite(t):
                yield t, *pair


def read(path):
    src = source(path)
    channels = defaultdict(list)
    events = []
    files = [src]
    if src.name == "rc.jsonl":
        files.extend(sorted(src.parent.glob("post-observe*.jsonl")))
    for f in files:
        for t, ch, v in records(f):
            if f != src and not ch.endswith("_health"):
                continue
            if ch == "event":
                events.append(v)
                if v["event"] != "trajectory_fb":
                    continue
                ch = "trajectory_fb"
                v = {k: x for k, x in v.items() if type(x) in (float, int, bool)}
            channels[ch].append((t, v))
    walls = channels.pop("wall", [])
    if walls and not channels and not events:
        events = [dict(t=t, **v) for t, v in walls]
    if not channels and not events:
        raise ValueError("no timed records")
    first = min([rows[0][0] for rows in channels.values()] + [e["t"] for e in events])
    start = next(
        (
            e["t"]
            for e in events
            if e["event"] == "float_step"
            and e["kind"] in ("trajectory", "drive", "spin")
        ),
        first,
    )
    return src, start, events, channels


def replay(src, start, end, result, emit):
    missing = result["unavailable"]
    try:
        from tools.localization import odom_spring_review as review
    except ImportError:
        missing["J4_IMU"] = missing["estimate"] = "requires numpy/scipy"
        return
    try:
        pose, imu, counts, _ = review.check.load_signals(src)
        ref, _ = review.check.rest_reference(pose, imu, start)
        aligned = review.check.align(imu, counts, ref)
        alert = review.first_signal(aligned, start, end)["y_first_s"]["0.16"]
        if alert is not None:
            emit(start + alert, "J4", "J4_IMU_mismatch")
            # Sample immediately before detection through at most 320 ms.
            a = (
                int(
                    review.np.searchsorted(
                        counts.receipt, start + alert - 1e-6, side="left"
                    )
                )
                - 1
            )
            b = (
                int(
                    review.np.searchsorted(
                        counts.receipt, min(end, counts.receipt[a] + 0.32), side="right"
                    )
                )
                - 1
            )
            if a >= 5 and b >= a + 5 and not counts.breaks(0.03)[a - 5 : b].any():
                delta = counts.values[b] - counts.values[a]
                prior = abs(int(counts.values[a, 0] - counts.values[a - 5, 0])) / 5
                if prior > 0 and abs(delta[0]) / (b - a) < 0.1 * prior:
                    emit(
                        counts.receipt[a],
                        "J4",
                        "count_drop",
                        until_s=round(float(counts.receipt[b] - start), 4),
                        delta_counts=delta.tolist(),
                    )
        times, diff = review.check.pair_disagreement(aligned, counts)
        diff[(times < start) | (times > end)] = float("nan")
        hits = review.np.flatnonzero(review.check.sustained(diff) > review.PAIR_MM)
        if len(hits):
            emit(times[hits[0]], "J5/J6", "wheel_disagreement")
    except (ValueError, KeyError, IndexError, RuntimeError):
        missing["J4_IMU"] = "requires valid config6 streams and initial rest"
        missing["estimate"] = "sensor prerequisites failed"
        return
    if result["outcome"] != "completed":
        missing["estimate"] = "incomplete profile"
        return
    try:
        with TemporaryDirectory() as tmp:
            root = Path(tmp) / src.parent.name
            root.mkdir()
            for name in ("rc.jsonl", "lidar.jsonl", "lidar-raw.jsonl"):
                f = src.parent / name
                if f.exists():
                    (root / name).symlink_to(f.resolve())
            review.ofm.level_scans(root)
            trial = review.read_trial(root / "rc.jsonl", expected_revision=6)
            initial, rests = review.windows(trial.events)
            if root.name == "g1_t420":
                initial = (initial[1] - 0.9, initial[1])
            scans = [(t, r) for t, r in trial.scans if start - 3 <= t <= end]
            t = review.np.array([s for s, r in scans])
            q = review.ofm.observe([r for s, r in scans], trial.angles, 0).poses(
                review.ofm.load_dimensions(review.MAP)
            )
            base, origin, _, _ = review.checkpoint(trial, t, q, initial)
            errors = []
            for i, w in rests.items():
                stop, p, _, _ = review.checkpoint(trial, t, q, w)
                xy = review.rotate(
                    stop.pose[:2] - base.pose[:2], origin[2] - base.pose[2]
                )
                x, y = (p[:2] - origin[:2]) * 1000 - xy
                errors.append(
                    {
                        "step": int(i),
                        "x_mm": round(float(x), 2),
                        "y_mm": round(float(y), 2),
                    }
                )
            if not errors:
                raise ValueError
            result["errors"]["estimate"] = errors[:16]
    except (OSError, ValueError, IndexError, KeyError, RuntimeError, StopIteration):
        missing["estimate"] = (
            "requires map, valid level scans and stationary checkpoints"
        )


def analyze(path):
    src, start, events, c = read(path)
    folder = src.parent

    def event(name):
        return next((e for e in events if e["event"] == name), {})

    finish = event("manual_end")
    end = finish.get(
        "t", max([e["t"] for e in events] + [rows[-1][0] for rows in c.values()])
    )
    profile = event("float_profile")
    steps = [e for e in events if e["event"] == "float_step"]
    reason = finish.get("reason", "")
    outcome = "no_data" if not c and not steps else "unknown"
    if finish:
        outcome = "aborted"
        if reason == "float profile completed":
            outcome = (
                "completed"
                if event("float_profile_done")
                and steps
                and [s["index"] for s in steps] == list(range(len(steps)))
                and [s["kind"] for s in steps]
                == [s["kind"] for s in profile.get("steps", steps)]
                and sum(e["event"] == "float_profile_done" for e in events) == 1
                else "unknown"
            )
    group = next(
        (p.name for p in src.parents if re.match(r"\d{4}-\d\d-\d\d_", p.name)), None
    )
    errors = {"timing": {}, "estimate": None, "allocation": None, "tracking": {}}
    missing = {
        "configuration": "no verified machine manifest",
        "firmware": "only logged drive tag and ODOM config",
        "latency": "unsynchronised clocks",
        "allocation": "no matched unit reference or allocation trace",
    }
    tag = event("manual_waiting_for_options").get("drive_tag")
    plan = {
        k: v
        for k, v in (profile.get("pose_fb") or {}).items()
        if k in ("v_cap_mps", "max_pos_err_m", "lead_time_s", "duration_s")
    }
    for leg in (profile.get("pose_fb") or {}).get("legs", [])[:16]:
        plan.setdefault("legs", []).append(
            {
                k: leg[k]
                for k in ("axis", "duration_s", "v_cap_mps", "max_pos_err_m")
                if k in leg
            }
        )
    if src.name == "rc.jsonl" and (folder / "plan.json").is_file():
        raw = (folder / "plan.json").read_bytes()
        spec = json.loads(raw)
        plan["sha256"] = hashlib.sha256(raw).hexdigest()
        for k in ("max_travel_m", "max_yaw_deg"):
            if isinstance(spec.get(k), (float, int)):
                plan[k] = spec[k]
    plan["wheel_cap_rpm"] = profile.get("wheel_cap_rpm")
    if not group:
        missing["date"] = "no dated parent"
    if src.name == "rc.jsonl" and "sha256" not in plan:
        missing["plan"] = "plan.json absent"
    trial = folder.name if src.name == "rc.jsonl" else folder.name + "/" + src.stem
    result = {
        "schema": "dsd-run-summary/1",
        "id": trial,
        "date": group[:10] if group else None,
        "kind": group[11:].split("-")[0] if group else "unknown",
        "source": src.name,
        "drive_tag": tag if re.fullmatch("[a-fA-F0-9]{8}", str(tag)) else None,
        "plan": plan,
        "outcome": outcome,
        "duration_s": round(end - start, 3),
        "steps": [],
        "errors": errors,
        "unavailable": missing,
        "worst": None,
    }
    # Optional curated metadata. Never copy arbitrary fields from a manifest.
    meta = src.with_suffix(".meta.json")
    if meta.is_file():
        info = json.loads(meta.read_text())
        if "started_at" in info:
            stamp = datetime.fromisoformat(info["started_at"])
            if stamp.tzinfo is None:
                raise ValueError("started_at requires UTC offset")
            result["started_at"] = stamp.isoformat()
            result["date"] = stamp.date().isoformat()
            missing.pop("date", None)
        if type(info.get("upper_body")) is bool:
            result["upper_body"] = info["upper_body"]
            missing.pop("configuration")
        nodes = {}
        for node in ("central", "odom", "u1", "u2", "u3", "upper"):
            item = info.get("nodes", {}).get(node, {})
            if item:
                if not re.fullmatch(
                    r"[a-zA-Z0-9.+_-]{1,48}", item["fw"]
                ) or not re.fullmatch("[0-9a-f]{64}", item["config_sha256"]):
                    raise ValueError("invalid node metadata")
                nodes[node] = {"fw": item["fw"], "config_sha256": item["config_sha256"]}
        if nodes:
            result["nodes"] = nodes
            required = {"central", "odom", "u1", "u2", "u3"}
            if info.get("upper_body", True):
                required.add("upper")
            if required <= nodes.keys():
                missing.pop("firmware")
            else:
                missing["firmware"] = "partial node metadata"
    if "started_at" not in result:
        missing["started_at"] = "no wall clock anchor"
    alerts = []

    def emit(t, node, code, **kw):
        alerts.append(
            dict(t_s=round(float(t - start), 4), node=node, reason=code, **kw)
        )

    if finish:
        code = next(
            (
                s
                for s in (
                    "float profile completed",
                    "Node permission lost",
                    "Drive unit output permission lost",
                    "Drive feedback lost during operator session",
                    "axis leg did not settle",
                    "No 2.5 second stationary ODOM start window",
                    "grounded body left bounds",
                    "trajectory follower: position error",
                )
                if reason.startswith(s)
            ),
            "other_stop",
        )
        emit(end, "host", code)
    match = re.search(r"position error ([\d.]+) mm", reason)
    segments = []
    for i, step in enumerate(steps):
        idx = step["index"]
        stop = steps[i + 1]["t"] if i + 1 < len(steps) else end
        done = next(
            (
                e
                for e in events
                if e["event"] == "trajectory_step_end" and e["index"] == idx
            ),
            {},
        )
        ok = (
            bool(done.get("done"))
            if step["kind"] == "trajectory"
            else i + 1 < len(steps) or outcome == "completed"
        )
        state = "pass" if ok else "fail" if outcome == "aborted" else "unknown"
        if state != "pass" and outcome == "completed":
            outcome = result["outcome"] = "unknown"
        row = {
            "step": idx,
            "kind": step["kind"],
            "t_s": round(step["t"] - start, 3),
            "duration_s": round(stop - step["t"], 3),
            "status": state,
            "planned_s": step.get("seconds"),
        }
        samples = [
            (v["pos_err_mm"], t)
            for t, v in c["trajectory_fb"]
            if v.get("step") == idx and "pos_err_mm" in v
        ]
        if samples:
            row["p50_mm"] = round(codec._q([x for x, t in samples], 0.5), 2)
            row["p95_mm"] = round(codec._q([x for x, t in samples], 0.95), 2)
        if match and i == len(steps) - 1:
            samples.append((float(match[1]), end))
        if samples:
            peak, t = max(samples)
            row["peak_mm"] = peak
            if not result["worst"] or peak > result["worst"]["peak_mm"]:
                result["worst"] = {
                    "step": idx,
                    "peak_mm": peak,
                    "t_s": round(t - start, 3),
                }
        segments.append(row)
    for i, s in enumerate(profile.get("steps", [])[len(steps) :], len(steps)):
        segments.append({"step": i, "kind": s["kind"], "status": "not_run"})
    result["steps"] = segments[:16]
    result["steps_total"] = len(segments)
    for ch in ("odom_pose", "odom_imu", "odom_counts"):
        rows = c[ch]
        if not rows:
            missing[ch] = "absent"
            continue
        seq = [(t, v) for t, v in rows if start <= t <= end]
        dt = []
        gaps = 0
        for (a, u), (b, v) in itertools.pairwise(seq):
            period = round((v["t_capture_s"] - u["t_capture_s"]) * 1000, 4)
            dt.append(period)
            if (
                (v["seq"] - u["seq"]) % 2**32 != 1
                or not 0 < period <= (20 if ch == "odom_pose" else 30)
                or b - a > 0.1
            ):
                gaps += 1
                emit(b, ch, "gap")
            if ch == "odom_pose" and any(
                u[k] != v[k] for k in ("boot", "epoch", "config")
            ):
                emit(b, ch, "generation_change")
            if v.get("validity") != u.get("validity"):
                emit(b, ch, "validity", value=v["validity"])
        stats = {
            "n": len(seq),
            "gaps": gaps,
            "p50_ms": codec._q(dt, 0.5),
            "p95_ms": codec._q(dt, 0.95),
        }
        if seq and "validity" in seq[0][1]:
            stats["validity"] = seq[-1][1]["validity"]
        errors["timing"][ch] = stats
    if c["odom_pose"]:
        result["config_revision"] = c["odom_pose"][0][1]["config"]
    for unit in ("u1", "u2", "u3"):
        prev = None
        for t, v in c[unit + "_health"]:
            tec = v["central_tec_max"]
            if tec and tec != prev:
                emit(t, unit, "TEC_initial" if prev is None else "TEC_max", value=tec)
            prev = tec
        prev = None
        for t, v in c[unit + "_ready"]:
            status = v["status"]
            if t >= start and status != prev and status >> 8 & 255 == 8:
                emit(t, unit, "JOG_BUS", before=prev, status=status)
            prev = status
        cmds = {v["seq"]: (t, v) for t, v in c[unit + "_cmd"] if start <= t <= end}
        proxy = []
        rpm = []
        lag = []
        for t, v in c[unit + "_state"]:
            cmd = cmds.get(v["applied_seq"])
            if (
                cmd
                and cmd[0] <= t <= end
                and v["wheel_rpm"] is not None
                and v["validity"] & 4
            ):
                difference = abs(cmd[1]["wheel_rpm"] - v["wheel_rpm"])
                if not v["validity"] & 32:
                    proxy.append(difference)
                    continue
                rpm.append(difference)
                lag.append((t - cmd[0]) * 1000)
        if proxy:
            result.setdefault("unverified_seq", {})[unit] = {
                "n": len(proxy),
                "p95_abs_rpm": round(codec._q(proxy, 0.95), 2),
            }
            missing["applied_seq"] = "validity bit5 clear on proxy samples"
        if rpm:
            errors["tracking"][unit] = {
                "n": len(rpm),
                "p95_abs_rpm": round(codec._q(rpm, 0.95), 2),
                "p95_tx_rx_ms": round(codec._q(lag, 0.95), 2),
            }
    if not errors["tracking"]:
        missing["tracking"] = "no valid applied sequence match"
    if steps and c["odom_counts"] and any(s["kind"] == "trajectory" for s in steps):
        replay(src, start, end, result, emit)
    else:
        missing["estimate"] = missing["J4_IMU"] = "no trajectory or counts"
    alerts.sort(key=lambda a: a["t_s"])
    result["event_counts"] = dict(Counter(a["reason"] for a in alerts))
    priority = sorted(alerts, key=lambda a: a["reason"] in ("gap", "validity"))
    result["events"] = sorted(priority[:16], key=lambda a: a["t_s"])
    return result, alerts
