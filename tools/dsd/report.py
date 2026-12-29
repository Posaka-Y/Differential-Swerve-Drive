"""Read-only checks on a monitor v1 snapshot."""
import math
from .source import tty_path
from tools.constants.control_gains import GAINS
from tools.constants.robot_constants import CONSTANTS_HASH


def fresh(item, limit=100):
    return item.get("fresh") is True and 0 <= item["age_ms"] < limit


def evaluate(snapshot, source, port=None, expected=None, stage="all", no_upper=False,
             previous=None, window_ms=None):
    if stage not in ("all", "unpowered", "bench", "ground"):
        raise ValueError(stage)
    need_upper = not no_upper and stage != "unpowered"
    previous = previous or snapshot.get("previous", {})
    window_ms = window_ms if window_ms is not None else snapshot.get("window_ms")
    old_diag = previous.get("diagnostics", {})
    old = next((s["values"] for s in old_diag.get("status", []) if s["name"] == "Central"), {})
    prior = previous.get("central", {})
    old_power = previous.get("power", {})

    c, diag = snapshot["central"], snapshot["diagnostics"]
    wheels, upper = snapshot["wheels"], snapshot.get("upper", {"age_ms": None})
    power = snapshot.get("power", {})
    if len(wheels) != 3:
        raise ValueError("expected three wheel slots")
    fields = next((s["values"] for s in diag.get("status", []) if s["name"] == "Central"), {})
    valid = (fresh(diag, 250) and bool(fields) and
             all(int(fields[k]) == c.get(k) for k in ("boot_id", "control_epoch") if k in fields))
    if not valid:
        fields = {}

    def number(key):
        return int(str(fields[key]), 0) if key in fields else None

    sil = fields.get("transport") == "pipe"
    synced = "sync_us" in fields and 0 <= number("sync_age_ms") < 2000
    residual = float(fields["sync_us"]) if synced else None
    build = number("build_id") or None
    match = number("constants_hash") == CONSTANTS_HASH if "constants_hash" in fields else None
    raw_age = number("raw_age_ms")
    if raw_age is not None:
        raw_age += diag["age_ms"]
    rows, checks = [], []

    def row(name, age, **data):
        rows.append(dict(node=name, age_ms=age, **data))

    def check(name, passed, detail):
        result = "SKIP" if passed is None else "PASS" if passed else "FAIL"
        if (not need_upper and name in ("upper ID", "upper", "limits")) or (
                stage in ("bench", "unpowered") and name in ("ODOM valid", "IMU valid")) or (
                stage == "unpowered" and name in ("steering", "sync", "ODOM/IMU")):
            result = "SKIP"
            detail = f"unused for {stage}"
        checks.append(dict(check=name, result=result, detail=detail))

    def link_check(name, current, keys, detail, *, peer=None, power_counter=False, history=False):
        # A stale sample, reset or saturated counter cannot establish a zero delta.
        same = (valid and bool(old) and fresh(old_diag, 250) and fresh(prior) and fresh(c)
                and bool(c.get("boot_id")) and all(prior.get(k) == c.get(k)
                and (k not in old or int(old[k]) == prior.get(k)) for k in ("boot_id", "control_epoch")))
        if peer:
            age_key, limit = peer + "_link_age_ms", 1000 if peer == "odom" else 250
            same = same and 0 <= int(old.get(age_key, -1)) < limit - old_diag["age_ms"]
            boots = ["odom_boot"] if peer == "odom" else [f"drive{i}_boot" for i in range(1, 4)]
            for key in boots:
                if key in old or key in fields:
                    same = same and bool(number(key)) and number(key) == int(old.get(key, -1))
        if power_counter:
            same = same and fresh(old_power, 1000) and fresh(power, 1000)
        start, end, delta = {}, {}, {}
        for key in keys:
            before = (old_power if power_counter else old).get(key)
            a = start[key] = int(before) if before is not None else None
            b = end[key] = power.get(key) if power_counter else number(key)
            maximum = 65535 if key.startswith("odom_tx_") else 4294967295
            delta[key] = b-a if same and current and a is not None and b is not None and 0 <= a <= b < maximum else None
        unknown = any(v is None for v in delta.values())
        # Successful retries and lost arbitration are advisory without loss.
        increased = any(v for k, v in delta.items() if k not in ("odom_tx_alst", "odom_tx_retries"))
        legacy = not previous and stage == "all"
        fail = (not current or increased or (legacy and (history or any(end.values())))
                or (unknown and bool(previous) and stage in ("ground", "all")))
        check(name, not fail, detail)
        item = checks[-1]
        if not fail and (history or any(end.values()) or (unknown and not legacy)):
            item["result"] = "WARN"
        item.update(current="healthy" if current else "fault_or_stale", window_delta=delta,
                    boot_history=end, start=start, window_ms=window_ms)
        item["age_ms"] = (number(age_key) if peer else power.get("age_ms") if power_counter else diag["age_ms"])
        if peer:
            item["peer_boot"] = {key: [old.get(key), number(key)] for key in boots}
            item["detail"] += f" boot={item['peer_boot']}"
        item["detail"] += f" current={item['current']} start={start} delta={delta} history={end}"

    motor, flags = number("motor_en"), number("degraded_flags")
    state = c.get("op_state")
    row("central", c["age_ms"], fw=build, hash_ok=match, boot=c.get("boot_id"),
        epoch=c.get("control_epoch"), state=state, motor=motor, flags=flags,
        reason=number("op_reason"), sync_us=residual)
    for i, w in enumerate(wheels, 1):
        row(f"drive{i}", w["age_ms"], state=w.get("unit_state"),
            motor=w["unit_state"] & 1 if w.get("unit_state") is not None and not sil else None,
            flags=w.get("fault_code"), reason=w.get("fault_code"),
            tec=w.get("can_tec") or None, rec=w.get("can_rec") or None)
    row("odom", raw_age, flags=number("quality") if not sil else None)
    guard = number("upper_guard_state") if fresh(upper) else None
    dm = snapshot.get("upper_dm", {})
    dm_seen = dm.get("age_ms") is not None
    dm_ok = (fresh(dm,150) and dm.get("uid_ok") is True and dm.get("tag") == "6e8ee084"
             and dm.get("state") == "off" and dm.get("idle_verified") is True
             and fresh(upper) and dm.get("limits") == upper.get("limit_flags"))
    if dm_seen:
        guard = 0 if dm_ok else None
    row("upper", upper.get("age_ms"), limits=upper.get("limit_flags"),
        fw=dm.get("tag") if dm_ok else None,
        state=guard & 127 if guard is not None else None,
        flags=guard & 128 if guard is not None else None)
    row("bridge", diag["age_ms"], flags=number("drops"), sync_us=residual, sync_raw_us=fields.get("sync_raw_us"),
        state="direct" if source == "direct" else fields.get("transport", "ROS"))

    check("streams", fresh(c) and valid and (not need_upper or fresh(upper)) and all(map(fresh, wheels))
          and bool(c.get("boot_id")) and c.get("control_epoch") is not None,
          "required streams fresh + identity")
    mask = number("peer_mask")
    if mask is None:
        check("node IDs", False if "peer_mask" in old else None, "no individual heartbeat, build or hash for peers")
    else:
        age = number("peer_age_ms")
        current = age is not None and 0 <= age and age + diag["age_ms"] < 250
        matched = current and mask == 15
        for i, name in enumerate(("drive1", "drive2", "drive3", "odom")):
            boot = number(name+"_boot")
            tag = fields.get(name+"_tag")
            good = bool(current and mask & (1 << i) and boot and tag and tag != "unknown")
            matched &= good
            rows[i+1].update(boot=boot if good else None, fw=tag if good else None)
        check("node IDs", matched, f"drive 1..3 + odometry, matched mask={mask:#x}, age={age} ms")
        check("upper ID", dm_ok if dm_seen else None,
              "J301 tag, UID, idle and limit readback" if dm_seen else "verify upper separately on DM-USB2FDCAN")
    if not sil and (mask is not None or "drive_link_age_ms" in fields or "drive_link_age_ms" in old):
        losses = number("can3_rx_loss_events")
        link_age = number("drive_link_age_ms")
        reasons = [number(f"drive{i}_mismatch") for i in (1, 2, 3)]
        gaps = [f"drive{i}_sequence_gaps" for i in (1, 2, 3) if f"drive{i}_sequence_gaps" in fields]
        link_check("drive link", link_age is not None and 0 <= link_age and link_age + diag["age_ms"] < 250
              and losses is not None and reasons == [0, 0, 0],
              ["can3_rx_loss_events", *(gaps if previous else [])],
              f"central RX loss events={losses}, mismatch={reasons}, age={link_age} ms", peer="drive")
    check("central FW", build == expected if build and expected else None,
          f"actual={build or '-'} expected={expected or '-'}")
    check("constants", match is True, f"central vs {CONSTANTS_HASH:#x}")
    check("motor_en", fresh(c) and motor == 0, f"central={motor if motor is not None else 'unknown'} (require 0)")
    link_check("state", fresh(c) and valid and state == 0 and flags == 0 and number("drops") is not None, ["drops"],
          f"state={state} degraded={flags} linkDrops={number('drops')}")
    check("sync", residual is not None and 0 <= residual <= 1000,
          f"{residual} us (limit 1000)" if synced else "need two recent exchanges")
    check("CAN1 load", None, "no bus occupancy measurement")
    drops = power.get("can_drops") if fresh(power, 1000) else None
    if sil or (drops is None and power.get("age_ms") is None and not old_power.get("fresh")):
        check("CAN drops", None, "SIL placeholder" if sil else "no POWER_DIAG")
    else:
        keys = ["can_drops"] + (["usb_drops"] if "usb_drops" in power or "usb_drops" in old_power else [])
        link_check("CAN drops", drops is not None and all(k in power for k in keys), keys, f"power age={power.get('age_ms')} ms", power_counter=True)
    if not sil and (mask is not None or "odom_link_age_ms" in fields or "odom_tx_fault_reason" in fields
                    or "odom_link_age_ms" in old or "odom_tx_drops" in fields):
        tx_drop, rx_lost = number("odom_tx_drops"), number("can1_rx_loss_events")
        link_age = number("odom_link_age_ms")
        reason = number("odom_tx_fault_reason")
        detail = f"sensor TX drops={tx_drop}, central RX loss events={rx_lost}, age={link_age} ms"
        if reason is not None:
            detail += (f", first TX reason={reason}, id={fields.get('odom_tx_fault_id')}"
                       f", seq={fields.get('odom_tx_fault_seq')}, age={fields.get('odom_tx_fault_age_us')} us")
        ancillary = [k for k in ("odom_tx_errors", "odom_tx_retries", "odom_tx_alst") if k in fields]
        link_check("ODOM link", link_age is not None and 0 <= link_age and link_age + diag["age_ms"] < 1000
              and tx_drop is not None and rx_lost is not None,
              ["odom_tx_drops", "can1_rx_loss_events", *ancillary], detail,
              peer="odom", history=reason is not None)
    lo, hi = number("min_us"), number("max_us")
    check("ODOM/IMU", raw_age is not None and 0 <= raw_age < 250 and lo is not None
          and 0 < lo <= hi <= 20000 and number("raw_finite") == 1,
          f"RAW period {lo}..{hi} us, age={raw_age} ms, finite required")
    q = number("quality")
    check("ODOM valid", None if sil else q is not None and q & 7 == 5,
          "SIL omits quality" if sil else f"quality={q} require valid+bias, no degradation")
    check("IMU valid", None, "no independent IMU validity bit")
    angles = [w.get("steer_rad") for w in wheels]
    check("steering", all(fresh(w) and type(a) in (float, int) and math.isfinite(a)
                          and (sil or (w.get("unit_state") or 0) & 36 == 36)
                          for w, a in zip(wheels, angles)), "3 finite angles" + ("" if sil else " + AMT/CAL"))
    check("drive", all(w.get("fault_code") == 0 and w.get("unit_state") is not None
                       and not (w["unit_state"] & 129)
                       and not w.get("can_tec") and not w.get("can_rec") for w in wheels)
          and not number("bus_off"), f"reasons={[w.get('fault_code') for w in wheels]} bus_off={number('bus_off')}")
    limits = upper.get("limit_flags")
    check("upper", guard in (0, 2), f"state_guard={guard} require idle/ready without guard")
    check("limits", fresh(upper) and limits in range(16) and limits & 5 != 5 and limits & 10 != 10,
          f"mask={limits} (opposing inputs forbidden)")
    if sil or not port:
        check("USB", None, "SIL pipe" if sil else "no --port")
    else:
        check("USB", tty_path(port), "specified path resolves to tty")
    return dict(schema="dsd-readiness/1", source=source, stage=stage, boot_id=c.get("boot_id"), previous_boot=prior.get("boot_id"),
                window_ms=window_ms, nodes=rows, checks=checks,
                control={k: fields[k] for k in ("gains_status", "gains_hash", *GAINS) if k in fields})


def render(report, command):
    lines = [f"{report['schema']} {command} via {report['source']} stage={report['stage']} boot={report['boot_id']} window_ms={report['window_ms']}"]
    if command == "status":
        control = report.get("control", {})
        lines.append("CONTROL " + (" ".join(f"{k}={v}" for k, v in control.items()) or "unreported"))
        keys = "node fw hash_ok boot epoch state motor flags reason limits age_ms tec rec sync_us".split()
        table = [keys] + [[str(row[k]) if row.get(k) is not None else "-" for k in keys]
                          for row in report["nodes"]]
        widths = [max(map(len, col)) for col in zip(*table)]
        for cells in table:
            lines.append(" ".join(cell.ljust(width) for cell, width in zip(cells, widths)).rstrip())
    else:
        for item in report["checks"]:
            lines.append("{result:4} {check:11} {detail}".format(**item))
    return "\n".join(lines)
