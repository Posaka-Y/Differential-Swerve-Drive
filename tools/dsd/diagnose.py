"""Read-only interpretation of monitor snapshots and archived evidence."""
import json
import math
from pathlib import Path

from .explain import decode, name
from .report import fresh

POWER = ("battery_v", "battery_a", "aux_v", "aux_a")
SCHEMA = "dsd-diagnosis/1"


def fields(s):
    return next((r["values"] for r in s.get("diagnostics", {}).get("status", [])
                 if r["name"] == "Central"), {})


def number(x, scale=1):
    if x is not None and x != "None" and math.isfinite(float(x)):
        return round(float(x)*scale, 3)


def integer(x):
    return None if x in (None, "None") else int(x)


def counters(s):
    p, f = s.get("power", {}), fields(s)
    return dict(can=p.get("can_drops"), usb=p.get("usb_drops"),
                decoder=integer(f.get("drops")), odom=integer(f.get("odom_tx_drops")))


def deltas(old, new):
    a, b = counters(old), counters(new)
    same = old.get("central", {}).get("boot_id") == new.get("central", {}).get("boot_id")
    result = {}
    for k, v in b.items():
        limit = 65535 if k == "odom" else 4294967295
        valid = same and a[k] is not None and v is not None and a[k] <= v < limit
        if k == "odom":
            valid &= fields(old).get("odom_boot") == fields(new).get("odom_boot")
        result[k] = v-a[k] if valid else None
    return result


def drive(w):
    return dict(deg=number(w.get("steer_rad"), 180/math.pi),
                rpm=number(w.get("wheel_rad_s"), 60/math.tau),
                amps=number(w.get("motor_current_a")),
                flags=name("drive_state", w.get("unit_state")),
                fault=name("drive_fault", w.get("fault_code")))


def diagnose_live(snapshot, report=None):
    s = snapshot
    c, f, p = s["central"], fields(s), s.get("power", {})
    op = c.get("op_state")
    reason = integer(f.get("op_reason", c.get("fault_reason")))
    motor = integer(f.get("motor_en", c.get("motor_enabled")))
    flags = integer(f.get("degraded_flags", c.get("degraded_flags")))
    quality = integer(f.get("quality"))
    sync = number(f.get("sync_us"))
    drops = deltas(s.get("previous", {}), s)
    drives = [drive(w) for w in s["wheels"]]
    causes, actions = [], []
    fault = op == 5 or bool((flags or 0) & 32768 or integer(f.get("bus_off")))
    current = fresh(c) and fresh(s.get("diagnostics", {}), 250) and all(
        k not in f or integer(f[k]) == c.get(k) for k in ("boot_id", "control_epoch"))
    off = current and motor == 0 and len(drives) == 3 and all(
        fresh(w) and w.get("unit_state") is not None and not w["unit_state"] & 129
        for w in s["wheels"])

    def issue(label, action):
        causes.append(label)
        if action not in actions:
            actions.append(action)

    if not current or op not in range(6) or motor is None:
        issue("Central stale/unknown", "中央通信とboot・epochを確認")
    if integer(f.get("bus_off")):
        issue("BUS_OFF", "CAN配線とバス状態を確認")
    for i, w in enumerate(s["wheels"], 1):
        mismatch = integer(f.get(f"drive{i}_mismatch"))
        if mismatch:
            info = decode("mismatch", mismatch)
            issue(f"D{i} "+info["name"], info["action"])
        if not fresh(w) or (w.get("unit_state") or 0) & 128:
            issue(f"D{i} stale/missing", "駆動の通信周期を確認")
        if w.get("fault_code"):
            fault = True
            info = decode("drive_fault", w["fault_code"])
            issue(f"D{i} "+info["name"], info["action"])
    if op == 0 and (motor or any((w.get("unit_state") or 0) & 1 for w in s["wheels"])):
        fault = True
        issue("Off / 出力矛盾", "現地で動力を確認")
    if flags:
        info = decode("degraded", flags)
        issue(info["name"], info["action"])
    if quality is not None and quality & 7 != 5:
        issue("Odom "+name("odom_quality", quality), "測位とIMUの状態を確認")
    if sync is not None and abs(sync) > 1000:
        issue("sync", "時刻同期とUSB遅延を確認")
    if (integer(f.get("raw_age_ms")) or 0) >= 250 or integer(f.get("raw_finite")) == 0:
        issue("Odom stale/invalid", "RAW時刻と測位通信を確認")
    if (integer(f.get("sync_age_ms")) or 0) >= 2000:
        issue("sync stale", "TIME_SYNC応答を確認")
    if p.get("fresh") is False:
        issue("POWER stale", "電源計測の更新を確認")
    if integer(f.get("led_fresh")) == 0:
        issue("LED stale", "LED応答を確認")
    if (volts := number(p.get("battery_v"))) is not None and volts < 21.6:
        issue("J511 <21.6V", "電池残量・負荷時の電圧降下を確認")
    if any(drops.values()):
        issue("drop増加", "CAN/USBの配線と受信負荷を確認")
    if op == 5:
        issue("Central "+name("op_reason", reason)+" Fault", decode("op_reason", reason)["action"])
    for check in (report or {}).get("checks", []):
        # Off-only readiness criteria are expected to fail during operation.
        if check["result"] == "FAIL" and not (op in (1, 2, 3, 4) and
                                               check["check"] in ("motor_en", "state", "drive")):
            issue(check["check"], "preflightの該当項目を確認")
    verdict = "WARN" if causes else "OK"
    if fault:
        verdict = "FAULT(動力OFF確認済み)" if off else "FAULT(要電源確認)"
        causes.append(f"motor_en={motor}")
        if not off:
            actions.insert(0, "現地で動力遮断を確認")
    history = [name(k, integer(f[k])) for k in ("odom_fault_cause", "odom_tx_fault_reason")
               if integer(f.get(k))]
    return dict(schema=SCHEMA, verdict=verdict, state=name("op_state", op),
                reason=name("op_reason", reason), motor_en=motor, boot=c.get("boot_id"),
                epoch=c.get("control_epoch"), sync_us=sync, drives=drives,
                quality=name("odom_quality", quality), period_us=[integer(f.get(k)) for k in ("min_us", "max_us")],
                history=history, power={k: number(p.get(k)) for k in POWER},
                led=[integer(f.get(k)) for k in ("led_fresh", "led_display", "led_rejects")],
                drops=drops, causes=causes, actions=actions)


def rotation(s):
    r = s.get("rotation")
    if isinstance(r, dict):
        return r.get("phase"), r.get("error", 0)
    return (r[3], r[5]) if r else (None, 0)


def timestamp(s):
    t = s["central"].get("central_time_us")
    if t is None and s.get("rotation"):
        r = s["rotation"]
        t = r.get("time_us") if isinstance(r, dict) else r[0]
    return t


def bounds(values):
    xs = [x for x in values if x is not None]
    return [min(xs), max(xs)] if xs else None


def motor_peaks(samples):
    """Independent raw peaks, not simultaneous torque or a tracking ratio."""
    units = {}
    for row in samples:
        unit = row["unit"]
        key = (unit, row["drive_boot"])
        peaks = units.setdefault(key, dict(unit=unit, boot=row["drive_boot"], count=0,
                                          cmd=[0, 0], feedback=[0, 0]))
        peaks["count"] += 1
        for key, field in (("cmd", "command_raw"), ("feedback", "feedback_raw")):
            for i in range(2):
                peaks[key][i] = max(peaks[key][i], abs(row[field][i]))
    return list(units.values())


def bag(path):
    from tools.bagpack.digest import DROP_KEYS, read, summarize, vector
    rows = read(path)
    d = summarize(path, rows=rows, full=True)
    causes, actions = [], []
    routine_reasons = {}
    for _, topic, row in rows:
        if topic == "/diagnostics":
            row = fields({"diagnostics": row})
        for key, kind in (("fault_code", "drive_fault"), ("op_reason", "op_reason"),
                          ("fault_reason", "op_reason"), ("degraded_flags", "degraded")):
            for i, value in enumerate(vector(row.get(key, [])), 1):
                if not integer(value):
                    continue
                info = decode(kind, integer(value))
                label = (f"D{i} " if kind == "drive_fault" else "Central ")+info["name"]
                if kind == "op_reason" and integer(value) in (1, 3):
                    routine_reasons[label] = info["action"]
                elif label not in causes:
                    causes.append(label)
                    actions.append(info["action"])
    causes.extend(d["faults"])
    drops = {k: v["new"] for k, v in d["counters"].items()
             if k.split(":")[-2] in (*DROP_KEYS, "usb_drops")}
    power = d.get("power", {})
    if power.get("battery_v") and power["battery_v"][0] < 21.6:
        causes.append("J511 <21.6V")
    if any(drops.values()):
        causes.append("drop増加")
    if d["fault_count"] or causes or d.get("bus_off") or any(d.get("bus", {}).values()):
        causes.extend(routine_reasons)
        actions.extend(routine_reasons.values())
    topics = d.get("topics", {})
    missing = sorted({"/central/state", "/state/drive", "/state/power"} - set(topics))
    if missing or causes or d["uncertain"]:
        actions.append("最初の異常時刻と収録トピックを照合")
    verdict = "FAULT(要電源確認)" if d["fault_count"] else "WARN" if actions else "OK"
    feedback = motor_peaks(sample for _, topic, data in rows if topic == "/sysid/telemetry"
                           for sample in data.get("motor_feedback", []))
    return dict(schema=SCHEMA, source="mcap", verdict=verdict, missing=missing, motor_peaks=feedback,
                messages=d["messages"], first_fault=d.get("first_fault"), power=power,
                drops=drops, drives=d.get("drive"), causes=causes,
                actions=actions)


def diagnose_path(path):
    path = Path(path)
    log = path / "samples.jsonl" if path.is_dir() else path
    if log.suffix != ".jsonl" or path.is_dir() and not log.exists():
        return bag(path)
    meta = {}
    for key in ("preflight", "result"):
        file = log.parent / (key+".json")
        if file.exists():
            meta[key] = json.loads(file.read_text())
    with log.open() as stream:
        rows = [json.loads(line) for line in stream if line.strip()]
    rows = [s for s in rows if timestamp(s) is not None]
    if not rows:
        raise ValueError("no timestamped snapshots")
    arm = next((timestamp(s) for s in rows if s.get("event") == "ARM"), None)
    origin = "ARM"
    if arm is None:
        arm = next((timestamp(s) for s in rows if s["central"].get("op_state") == 1
                    or rotation(s)[0] == 2), None)
        origin = "ARM推定" if arm is not None else "先頭"
    zero = arm if arm is not None else timestamp(rows[0])
    timeline, context, causes, actions = [], [], [], []
    started = arm is not None
    completed = hard_fault = False
    wake, ready, first = [None]*3, None, None
    last = {}
    traces = [[], [], []]
    previous = None

    def event(key, value):
        if value is not None and last.get(key) != value:
            timeline.append([ms, key, value])
            last[key] = value

    def issue(label, action):
        if label not in causes:
            causes.append(label)
        if action not in actions:
            actions.append(action)

    for s in rows:
        ms = round((timestamp(s)-zero)/1000)
        op = s["central"].get("op_state")
        phase, error = rotation(s)
        started |= phase is not None and phase >= 2
        completed |= phase == 7
        hard_fault |= op == 5 or error not in (0, 1, 3)
        failed = op == 5 or phase == 8 or bool(error)
        event("Central", name("op_state", op))
        if phase:
            event("phase", name("rotation_phase", phase))
        if ms >= 0 and op == 2 and ready is None:
            ready = ms
        if phase == 8 and not error:
            issue("Aborted", "操作履歴と停止理由を確認")
        if error:
            info = decode("rotation_error", error)
            issue(info["name"], info["action"])
        event("motor_en", integer(fields(s).get("motor_en")))
        online = []
        for i, w in enumerate(s.get("wheels", [])):
            hard_fault |= bool(w.get("fault_code"))
            if w.get("fresh") is False:
                continue
            traces[i].append(drive(w))
            flags, code = w.get("unit_state"), w.get("fault_code")
            up = flags is not None and flags & 24 == 24
            if flags is not None:
                event(f"D{i+1}", "MOTORS" if up else "offline")
            if up:
                online.append(i+1)
                if ms >= 0 and arm is not None and wake[i] is None:
                    wake[i] = ms
            if code:
                failed = True
                info = decode("drive_fault", code)
                issue(f"D{i+1} "+info["name"], info["action"])
                event(f"D{i+1} fault", info["name"])
        if op == 5:
            info = decode("op_reason", integer(fields(s).get("op_reason", s["central"].get("fault_reason"))))
            issue("Central "+info["name"], info["action"])
        if previous and timestamp(s) < timestamp(previous):
            raise ValueError("central time reversed; separate logs by boot")
        if previous and any(deltas(previous, s).values()):
            event("drops", ms)
            issue("CAN/USB/Odom drop増加", "増加時刻の通信負荷を確認")
        previous = s
        if first is None:
            context = [x for x in context if x[0] >= ms-100]
            if failed:
                first = ms
            else:
                context.append([ms, op, phase, online, number(s.get("power", {}).get("battery_v")),
                                [trace[-1]["rpm"] if trace else None for trace in traces]])
    power = {k: bounds(number(s.get("power", {}).get(k)) for s in rows) for k in POWER}
    if power["battery_v"] and power["battery_v"][0] < 21.6:
        issue("J511 <21.6V", "電池残量と負荷時の電圧降下を確認")
    if any("TIMEOUT" in x or "StartTimeout" in x for x in causes) and arm is not None:
        issue(f"C620起動 {wake} ms / Ready {ready} ms / PREPARE 2000 ms",
              "PREPARE開始・許可受信と各C620応答の時差を照合")
    metrics = []
    for trace in traces:
        span = bounds(w["deg"] for w in trace)
        def peak(key):
            return max((abs(w[key]) for w in trace if w[key] is not None), default=None)
        metrics.append(dict(peak_rpm=peak("rpm"), peak_a=peak("amps"),
                            span_deg=round(span[1]-span[0], 3) if span else None))
    final = rows[-1]
    op = final["central"].get("op_state")
    motor = integer(fields(final).get("motor_en", final["central"].get("motor_enabled")))
    if first is not None:
        wheels = final.get("wheels", [])
        ended_off = op == 0 and motor == 0 and len(wheels) == 3 and all(
            w.get("fresh") is not False and w.get("unit_state") == 36 and w.get("fault_code") == 0
            for w in wheels)
        if ended_off:
            verdict = "FAULT(動力OFF記録あり)" if hard_fault else "WARN(中止・動力OFF記録あり)"
        else:
            verdict = "FAULT(要電源確認)"
            actions.insert(0, "記録後の動力状態を現地確認")
    elif started and not completed and not meta.get("result"):
        if motor == 1 or op in (1, 2, 3, 4):
            verdict = "FAULT(要電源確認)"
            issue("完了未記録・出力状態残存", "現地で動力遮断を確認")
        else:
            verdict = "WARN"
            issue("完了未記録・途中終了", "ライブ状態で現在の動力・異常を確認")
    else:
        verdict = "WARN" if causes else "OK"
    feedback = motor_peaks(sample for row in rows for batch in row.get("motor_frames", [])
                           for sample in batch["samples"])
    return dict(schema=SCHEMA, source="jsonl", verdict=verdict, origin=origin, motor_peaks=feedback,
                kind=meta.get("result", {}).get("kind"), preflight="preflight" in meta,
                wake_ms=wake, ready_ms=ready, first_fault_ms=first, timeline=timeline,
                pre_fault=context if first is not None else [], drives=metrics, power=power,
                drops=deltas(rows[0], rows[-1]), causes=causes, actions=actions)


def render_diagnosis(r):
    lines = [r["verdict"]]
    if "state" in r:
        if "OFF確認済み" in r["verdict"]:
            lines.append("通信上の出力OFF。物理遮断は未確認")
        lines.append("Central {state}/{reason} motor_en={motor_en} boot={boot} epoch={epoch} sync={sync_us}us".format(**r))
        for i, d in enumerate(r["drives"], 1):
            lines.append(f"D{i} "+"{deg}deg {rpm}rpm {amps}A {flags} fault={fault}".format(**d))
        lines.append("Odom {quality} {period_us}us 履歴={history} LED(fresh/display/rejects)={led}".format(**r))
        lines.append("J511 {battery_v}V {battery_a}A  J512 {aux_v}V {aux_a}A".format(**r["power"]))
    else:
        if "timeline" in r:
            lines.append("{origin} C620={wake_ms}ms Ready={ready_ms}ms".format(**r))
            lines.extend(f"{t:+}ms {key} {value}" for t, key, value in r["timeline"])
            if r["pre_fault"]:
                lines.append(f"直前(ms/op/phase/online/V/rpm) {r['pre_fault']}")
        else:
            lines.append("MCAP {messages} msgs first={first_fault} missing={missing}".format(**r))
        lines.append("Drive {drives}\nPower {power}".format(**r))
        if not r.get("motor_peaks"):
            lines.append("C620電流返信の記録なし（Driveのpeak_aは指令絶対値和）")
        for motor in r.get("motor_peaks", []):
            lines.append("D{unit} boot={boot} C620 {count}点 全区間絶対最大raw M1/M2 "
                         "指令{cmd} 返信{feedback}".format(**motor))
    lines.append(f"Δdrops {r['drops']}")
    if r["causes"]:
        lines.append(" → ".join(r["causes"]))
    lines.extend("確認: "+a for a in r["actions"])
    return "\n".join(lines)
