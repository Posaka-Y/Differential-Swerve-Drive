"""Local DualSense input for a single V3 commissioning stage. No serial or upper API."""

import json
import math
import secrets
import time

from tools.dsd.inspection import sync_ok
from tools.link import dsd_link as link

PROFILES = {"turn-power": link.MOTOR_CHECK, "turn-lift": link.LIFTED, "turn-ground": link.GROUND}
WAIT, PREPARE, READY, ALIGN, SPIN, BRAKE, DONE, ABORT = range(1, 9)
PHASES = ("", "開始待ち", "準備中", "準備完了", "接線に整列", "低速回転", "停止中", "終了", "中止")


class Operator:
    def __init__(self, kind):
        self.kind = kind
        self.released = self.armed = self.enabled = self.hold = self.go = False

    def step(self, phase, *, options=False, r1=False, left=False, cancel=False):
        """Only a fresh Options edge, then R1 at neutral, then right stick left."""
        if cancel or (options and (r1 or left)) or (left and not r1):
            raise RuntimeError("停止入力または試験外の入力")
        if phase >= BRAKE:
            return None, None
        if (r1 or left) and (phase < READY or self.kind == link.MOTOR_CHECK):
            raise RuntimeError("準備完了前または給電確認中の操作")
        action = None
        if not self.armed:
            if phase != WAIT:
                raise RuntimeError("開始操作前に中央状態が変化")
            if options:
                if not self.released:
                    raise RuntimeError("Options押しっぱなし")
                self.armed = True
                action = link.ARM
            else:
                self.released = True
        elif options and self.released:
            raise RuntimeError("再開始要求")
        self.released = not options
        if self.armed and phase == READY and self.kind != link.MOTOR_CHECK and not self.enabled:
            if r1 or left:
                raise RuntimeError("中立待ちでのR1入力")
            self.enabled = True
            action = link.RUN_TELEOP
        if (self.hold and not r1) or (self.go and not left):
            raise RuntimeError("R1または右スティックを解放")
        if left and not self.hold:
            raise RuntimeError("中立でR1を保持してから操作してください")
        self.hold, self.go = r1, left
        flags = link.CONNECTED | (link.OPTIONS if options else 0) | (link.R1 if r1 else 0)
        return (flags | (0 if left else link.NEUTRAL), .25 if left else 0.0), action


def buttons(pad, *, inspecting=False, left_held=False, low_speed=False, manual_axes=False):
    from evdev import ecodes as e

    cancel = False
    extrema = {}
    # evdev may deliver more than one batch. Check every release and stop
    # event, and bound the work so an input flood cannot stall the executor.
    for _ in range(8):
        try:
            for event in pad.read():
                if event.type == e.EV_SYN and event.code == e.SYN_DROPPED:
                    raise RuntimeError("DualSense入力欠落 (SYN_DROPPED)")
                if event.type == e.EV_KEY and (
                    (event.code == e.BTN_TR and not event.value) or
                    (inspecting and event.value) or
                    (event.code not in (e.BTN_START, e.BTN_TR) and event.value)
                ):
                    cancel = True
                if event.type == e.EV_ABS:
                    low, high = extrema.get(event.code, (event.value, event.value))
                    extrema[event.code] = min(low, event.value), max(high, event.value)
        except BlockingIOError:
            break
    else:
        raise RuntimeError("DualSense入力の滞留")
    # Drain first so a release during the read cannot become an Options
    # press from a stale EVIOCGKEY snapshot.
    keys = set(pad.active_keys())
    cancel |= bool(keys - {e.BTN_START, e.BTN_TR})

    def axis(code):
        data = pad.absinfo(code)
        if data is None or not data.min <= data.value <= data.max or data.min >= data.max:
            raise RuntimeError("DualSense軸データ不正")
        low, high = extrema.get(code, (data.value, data.value))
        if not data.min <= low <= high <= data.max:
            raise RuntimeError("DualSense軸イベント不正")
        # Include the full range traversed between polls. A release and a
        # re-press in one evdev batch must never look like a continuous hold.
        return tuple(1.0 - 2.0 * (value - data.min) / (data.max - data.min)
                     for value in (data.value, min(low, data.value), max(high, data.value)))

    if low_speed:
        def stick(key):
            x, high, low = axis(key)
            if abs(x) <= .1:
                if not manual_axes and (high > .1 or low < -.1):
                    raise RuntimeError("中立確認中のスティック変化")
                return 0.
            return x
        cancel |= any(abs(x) > .1 for key in (e.ABS_X, e.ABS_RY, e.ABS_HAT0X, e.ABS_HAT0Y)
                      for x in axis(key))
        return dict(options=e.BTN_START in keys, r1=e.BTN_TR in keys, cancel=cancel,
                    forward=stick(e.ABS_Y), yaw=stick(e.ABS_RX))
    if any(abs(x) > .1 for key in (e.ABS_X, e.ABS_Y, e.ABS_RY, e.ABS_HAT0X, e.ABS_HAT0Y)
           for x in axis(key)):
        cancel = True
    x, most_left, most_right = axis(e.ABS_RX)
    cancel |= most_right < -.1 or (left_held and most_right <= .1) or (inspecting and most_left > .1)
    return dict(options=e.BTN_START in keys, r1=e.BTN_TR in keys, left=x > .1, cancel=cancel)


def readings(snap, inspection):
    stale = [f"{k}={snap[k].get('age_ms')} ms" for k in ("central", "drive", "odom", "diagnostics")
             if not snap[k].get("fresh")]
    if stale:
        raise RuntimeError("状態期限超過 " + ", ".join(stale))
    data = next((d["values"] for d in snap["diagnostics"]["status"] if d["name"] == "Central"), {})
    diag_age = snap["diagnostics"]["age_ms"]

    def recent(field, limit):
        age = int(data.get(field, -1))
        return 0 <= age and age + diag_age < limit

    links = inspection.observe(snap["central"], data, diag_age)
    if (not all(ok for ok, _ in links.values()) or not 0 <= diag_age < 250 or int(data.get("peer_mask", 0)) != 15
            or any(int(data.get(k, -1)) != 0 for k in
                   ("drops", "degraded_flags", "bus_off", "drive1_mismatch", "drive2_mismatch", "drive3_mismatch"))
            or not recent("peer_age_ms", 250)
            or not recent("raw_age_ms", 250) or int(data.get("raw_finite", 0)) != 1
            or not sync_ok(data, diag_age)
            or ("odom_fault_cause" in data and
                int(data.get("odom_recovery_us", 0)) <= int(data.get("odom_fault_at_us", 0)))
            or int(data.get("quality", 0)) & 7 != 5
            or not 0 < int(data.get("min_us", 0)) <= int(data.get("max_us", 0)) <= 20000):
        raise RuntimeError("中央・測位診断の異常または未確認")
    # A drive keeps errors from the previous power-off until the next PREPARE clears them.
    if len(snap["wheels"]) != 3 or any(
           (w["fault_code"] != 0 and snap["central"].get("op_state") not in (0, 1)) or not isinstance(w["unit_state"], int)
           or w["unit_state"] & 0xc0 or w["unit_state"] & 36 != 36
           or not all(isinstance(w[k], (float, int)) and math.isfinite(w[k])
                      for k in ("wheel_rad_s", "steer_rad")) for w in snap["wheels"]):
        raise RuntimeError("駆動異常")
    peers = tuple(int(data.get(k + "_boot", 0)) for k in ("drive1", "drive2", "drive3", "odom"))
    if any(boot <= 0 for boot in peers):
        raise RuntimeError("下位基板の起動番号が未確認")
    return data, peers


def stop_and_verify(bridge, executor, monitor, log, *, observe=None):
    """Confirm the command and three fresh drive reports even after a fault."""
    boot = bridge.boot
    send_error = None
    try:
        bridge.send_mode(link.STOP)
    except Exception as exc:
        send_error = exc
    finally:
        bridge.ob_ready = False
    # A stale snapshot has no clock. Never use zero as a substitute for the
    # time of STOP: start the confirmation interval at the next fresh report.
    previous = None
    end = time.monotonic() + 3
    residual = False
    while time.monotonic() < end:
        residual = False
        try:
            executor.spin_once(timeout_sec=.005)
            if observe is not None:
                observe()
            snap = monitor.store.snapshot()
        except Exception as exc:
            raise RuntimeError(f"停止確認に失敗 {exc}。現地で動力を遮断してください") from exc
        state, drive, diag = snap["central"], snap["drive"], snap["diagnostics"]
        if not (state["fresh"] and drive["fresh"] and diag["fresh"] and diag["age_ms"] < 150):
            continue
        if previous is None:
            previous = state["central_time_us"]
            continue
        fields = next((d["values"] for d in diag["status"] if d["name"] == "Central"), {})
        op = state.get("op_state")
        # DRIVE_STATE repeats cached CAN data even after a node disappears.
        # Require post-STOP link diagnostics with new samples from each drive.
        try:
            at = int(fields.get("drive_link_us", 0))
            ages = [int(fields.get(f"drive{i}_state_age_us", -1)) for i in (1, 2, 3)]
        except (TypeError, ValueError):
            continue
        if not (state.get("central_time_us", 0) > previous + 150000
                and drive.get("central_time_us", 0) >= at > previous + 30000
                and op in (0, 5) and fields.get("motor_en") == "0"
                and fields.get("op_state") == str(op)
                and state.get("boot_id") == bridge.boot == boot
                and fields.get("boot_id") == str(boot)
                and all(0 <= age < 30000 for age in ages)):
            continue
        units = [w.get("unit_state") for w in snap["wheels"]]
        # V2_MOTORS (24) can persist after coil release. It is not V2_OUTPUT (1).
        if len(units) != 3 or not all(isinstance(u, int) and 0 <= u <= 255 and not u & 1 for u in units):
            continue
        if op == 0 and units != [36] * 3:
            residual = True
            continue
        print(json.dumps(dict(snap, rotation=bridge.rotation_status), allow_nan=False), file=log)
        if op == 5:
            raise RuntimeError(f"故障停止・動力OFF確認済み（理由コード {fields.get('op_reason', '不明')}）")
        if send_error:
            raise RuntimeError(f"STOP送信失敗 {send_error}。動力OFF確認済み") from send_error
        return
    if residual:
        # C620 capacitors keep answering for a while. Coil and outputs are off.
        print("動力OFF・全輪出力停止を確認。C620はまだ返信中。", flush=True)
        return
    detail = f"STOP送信失敗 {send_error}。" if send_error else ""
    raise RuntimeError(detail + "試験後の中央OFF・全輪出力停止が未確認。現地で動力を遮断してください")


def trial_baseline(initial, inspection):
    fields, peers = readings(initial, inspection)
    if (fields.get("motor_en") != "0" or initial["central"]["op_state"] != 0 or
            not all(w["unit_state"] == 36 for w in initial["wheels"])):
        raise RuntimeError("試験開始条件が成立していません")
    return peers


def run_trial(args, bridge, monitor, executor, log, out, pad, inspection):
    """Called only after the full OFF preflight. Never auto-arm or repeat."""
    kind = PROFILES[args.mode]
    mask = sum(1 << i for i, ch in enumerate(args.wheel_signs or "") if ch == "-")
    initial = monitor.store.snapshot()
    peers = trial_baseline(initial, inspection)
    boot, epoch = bridge.boot, bridge.epoch
    if (not args.rotation_authorized or bridge.ob_mode != "rotation" or not bridge.valid
            or bridge.decoder.drops or initial["central"].get("boot_id") != boot
            or initial["central"].get("control_epoch") != epoch):
        raise RuntimeError("試験開始条件が成立していません")
    nonce = secrets.randbelow(0xFFFFFFFF) + 1
    request = link.LAYOUT[link.ROTATION_SETUP].pack(boot, epoch, *peers, nonce, kind, mask)
    operator = Operator(kind)
    if pad is None:
        raise RuntimeError("DualSense未接続")
    start = next_poll = time.monotonic()
    previous = 0
    stage = 0
    stopped = None
    bridge.ob_ready = True
    try:
        bridge.send(link.ROTATION_SETUP, request)
        while time.monotonic() - start < 76:
            executor.spin_once(timeout_sec=.002)
            now = time.monotonic()
            if now < next_poll:
                continue
            if now - next_poll >= .050:
                raise RuntimeError("操作処理の周期超過")
            next_poll = now + .020
            snap = monitor.store.snapshot()
            diag, current = readings(snap, inspection)
            state = snap["central"]
            if (bridge.boot != boot or state.get("boot_id") != boot or not bridge.valid
                    or bridge.decoder.drops or current != peers
                    or state["op_state"] == 5 or bridge.epoch not in (epoch, epoch + 1)):
                raise RuntimeError("試験中に個体・通信・状態が変化")
            if kind == link.MOTOR_CHECK and any(w["unit_state"] & 1 for w in snap["wheels"]):
                raise RuntimeError("給電確認中に駆動出力を検出")
            status = bridge.rotation_status
            if not status:
                if now - start >= 1:
                    raise RuntimeError("中央の試験受付なし")
                continue
            stamp, token, mode, phase, signs, error, *targets = status
            age = bridge.sync.central_us(time.monotonic_ns()) - stamp
            if ((token, mode, signs) != (nonce, kind, mask) or not 0 <= age < 100000
                    or stamp < previous or not 1 <= phase <= ABORT):
                raise RuntimeError("試験状態が古いか別セッションです")
            previous = stamp
            print(json.dumps(dict(snap, rotation=status), allow_nan=False, separators=(",", ":")),
                  file=log)
            if phase != stage:
                stage = phase
                print(PHASES[phase], flush=True)
                if phase == WAIT:
                    print("全操作を離して中立からOptionsを1回。○で中止。", flush=True)
                if phase == READY and kind != link.MOTOR_CHECK:
                    print("中立でR1を保持し、右スティックを左に倒したまま。解放で中止。", flush=True)
            if error or phase == ABORT:
                raise RuntimeError(f"中央が試験を中止しました code={error}")
            if phase == DONE:
                if (state["op_state"] == 0 and diag.get("motor_en") == "0" and
                        bridge.epoch == epoch + 1 and operator.armed and
                        all(w["unit_state"] == 36 for w in snap["wheels"])):
                    result = dict(
                        boot=boot, peers=peers, epoch=bridge.epoch, kind=kind,
                        reverse_mask=mask, targets=targets, motor_en=0,
                    )
                    break
                stopped = stopped or now
                if now - stopped >= 3:
                    raise RuntimeError("停止後の動力・モーター返信を要確認")
                continue
            demand, action = operator.step(phase, **buttons(pad, left_held=operator.go))
            if demand:
                flags, omega = demand
                bridge.sample += 1
                elapsed_ms = int((time.monotonic() - now) * 1000)
                if elapsed_ms >= 40:
                    raise RuntimeError("操作入力期限超過")
                bridge.send(link.TELEOP_INPUT, link.LAYOUT[link.TELEOP_INPUT].pack(
                    bridge.sample, elapsed_ms, flags, 0.0, 0.0, omega))
            if action:
                bridge.send_mode(action)
        else:
            raise TimeoutError("試験時間超過")
    except BaseException as original:
        try:
            stop_and_verify(bridge, executor, monitor, log)
        except Exception as stopped:
            raise RuntimeError(f"{type(original).__name__} {original}。{stopped}") from original
        raise
    else:
        stop_and_verify(bridge, executor, monitor, log)
    (out / "result.json").write_text(json.dumps(result, indent=2) + "\n")
    print("試験終了。中央OFF・駆動3台出力なし。", flush=True)
    return 0
