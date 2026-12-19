"""Read-only checks on a monitor v1 snapshot."""
import math
from .inspection import Inspection, sync_ok
from .source import tty_path
from tools.constants.robot_constants import CONSTANTS_HASH


def fresh(item, limit=100):
    return item.get("fresh") is True and 0 <= item["age_ms"] < limit


def evaluate(snapshot, source, port=None, expected=None, inspection=None):
    c, diag = snapshot["central"], snapshot["diagnostics"]
    wheels, upper = snapshot["wheels"], snapshot["upper"]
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
    links = (snapshot["link_results"] if source == "direct" and "link_results" in snapshot
             else (inspection or Inspection()).observe(c, fields, diag["age_ms"]))
    residual = float(fields["sync_us"]) if "sync_us" in fields else None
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
        checks.append(dict(check=name, result=result, detail=detail))

    motor, flags = number("motor_en"), number("degraded_flags")
    state = c.get("op_state")
    row("central", c["age_ms"], fw=build, hash_ok=match, boot=c.get("boot_id"),
        epoch=c.get("control_epoch"), state=state, motor=motor, flags=flags,
        reason=number("op_reason"), sync_us=residual)
    for i, w in enumerate(wheels, 1):
        row(f"drive{i}", w["age_ms"], state=w.get("unit_state"),
            motor=w["unit_state"] & 1 if w.get("unit_state") is not None and not sil else None,
            flags=w.get("fault_code"),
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
    row("upper", upper["age_ms"], limits=upper.get("limit_flags"),
        fw=dm.get("tag") if dm_ok else None,
        state=guard & 127 if guard is not None else None,
        flags=guard & 128 if guard is not None else None)
    row("bridge", diag["age_ms"], flags=number("drops"), sync_us=residual,
        state="direct" if source == "direct" else fields.get("transport", "ROS"))

    check("streams", fresh(c) and valid and fresh(upper) and all(map(fresh, wheels))
          and bool(c.get("boot_id")) and c.get("control_epoch") is not None,
          "central/drive aggregate/upper/diagnostics fresh + identity")
    mask = number("peer_mask")
    if mask is None:
        check("node IDs", None, "no individual heartbeat, build or hash for peers")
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
        if not sil:
            reasons = [number(f"drive{i}_mismatch") for i in (1, 2, 3)]
            passed, detail = links["drive"]
            check("drive link", passed if reasons == [0, 0, 0] else False,
                  f"{detail}, mismatch={reasons}")
        check("upper ID", dm_ok if dm_seen else None,
              "J301 tag, UID, idle and limit readback" if dm_seen else "verify upper separately on DM-USB2FDCAN")
    check("central FW", build == expected if build and expected else None,
          f"actual={build or '-'} expected={expected or '-'}")
    check("constants", match is True, f"central vs {CONSTANTS_HASH:#x}")
    check("motor_en", fresh(c) and motor == 0, f"central={motor if motor is not None else 'unknown'} (require 0)")
    check("state", state == 0 and flags == 0 and number("drops") == 0,
          f"state={state} degraded={flags} linkDrops={number('drops')}")
    check("sync", sync_ok(fields, diag["age_ms"]),
          f"{residual} us median (limit 1000), n={number('sync_count') or 0} (need 5), "
          f"age={number('sync_age_ms')} ms, excluded={number('sync_excluded')}, "
          f"selected max RTT={fields.get('sync_rtt_max_us')} us, "
          f"max={fields.get('sync_max_us')} us, >1000 us={number('sync_outliers')}")
    check("CAN1 load", None, "no bus occupancy measurement")
    drops = power.get("can_drops") if fresh(power, 1000) else None
    check("CAN drops", None if drops is None or (sil and not drops) else drops == 0,
          "SIL placeholder" if sil else f"counter={drops}" if drops is not None else "no POWER_DIAG")
    if not sil and (mask is not None or "odom_link_age_ms" in fields or "odom_tx_fault_reason" in fields):
        passed, detail = links["odom"]
        reason = number("odom_tx_fault_reason")
        if reason is not None:
            detail += (f", first TX reason={reason}, id={fields.get('odom_tx_fault_id')}"
                       f", seq={fields.get('odom_tx_fault_seq')}, age={fields.get('odom_tx_fault_age_us')} us")
        check("ODOM link", passed, detail)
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
    history = sum(w.get("fault_code") not in (0, None) for w in wheels) if state == 0 else 0
    check("drive", all((w.get("fault_code") == 0 or history) and w.get("unit_state") is not None
                       and not (w["unit_state"] & 129)
                       and not w.get("can_tec") and not w.get("can_rec") for w in wheels)
          and not number("bus_off"), "no fault/output/missing; zero CAN counters unverified"
          + (f"; {history} drives keep errors from the last power-off, cleared at next start" if history else ""))
    limits = upper.get("limit_flags")
    check("upper", guard in (0, 2), f"state_guard={guard} require idle/ready without guard")
    check("limits", fresh(upper) and limits in range(16) and limits & 5 != 5 and limits & 10 != 10,
          f"mask={limits} (opposing inputs forbidden)")
    if sil or not port:
        check("USB", None, "SIL pipe" if sil else "no --port")
    else:
        check("USB", tty_path(port), "specified path resolves to tty")
    return dict(schema="dsd-readiness/1", source=source, nodes=rows, checks=checks)


def render(report, command):
    lines = [f"{report['schema']} {command} via {report['source']}"]
    if command == "status":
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
