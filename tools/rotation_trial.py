"""Local DualSense input for a single V3 commissioning stage. No serial or upper API."""

from collections import deque
import json
import math
import queue
import secrets
import threading
import time

from tools.link import dsd_link as link

PROFILES = {"turn-power": link.MOTOR_CHECK, "turn-lift": link.LIFTED, "turn-ground": link.GROUND}
WAIT, PREPARE, READY, ALIGN, SPIN, BRAKE, DONE, ABORT = range(1, 9)
PHASES = ("", "開始待ち", "準備中", "準備完了", "接線に整列", "低速回転", "停止中", "終了", "中止")
ERROR_NAMES = (
    "None", "Cancelled", "Unhealthy", "MissedDeadline", "SteerError",
    "WheelError", "Displacement", "WrongYaw", "ChangedPeer", "InvalidCommand", "StartFailed",
)
CUMULATIVE_COUNTERS = ("can1_rx_loss_events", "odom_tx_drops", "can3_rx_loss_events")


def drain_executor(executor, timeout_sec=0.002, max_callbacks=32, budget_s=0.003):
    """Drain queued ROS callbacks without advancing single-step test mocks."""
    executor.spin_once(timeout_sec=timeout_sec)
    if not type(executor).__module__.startswith("rclpy."):
        return
    deadline = time.monotonic() + budget_s
    for _ in range(max_callbacks):
        if time.monotonic() >= deadline:
            break
        executor.spin_once(timeout_sec=0.0)


class Operator:
    def __init__(self, kind):
        self.kind = kind
        self.released = self.armed = self.enabled = self.hold = self.go = False

    def step(self, phase, *, options=False, r1=False, left=False, cancel=False, cancel_reason=""):
        """Only a fresh Options edge, then R1 at neutral, then right stick left."""
        if cancel:
            detail = f" ({cancel_reason})" if cancel_reason else ""
            raise RuntimeError(f"停止入力または試験外の入力{detail}")
        if options and (r1 or left):
            raise RuntimeError("停止入力または試験外の入力 (OptionsとR1/スティックの同時入力)")
        if left and not r1:
            raise RuntimeError("停止入力または試験外の入力 (R1なしで右スティック左入力)")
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


def buttons(pad, *, inspecting=False, left_held=False, neutral_only=False):
    from evdev import ecodes as e

    reasons = []
    extrema = {}
    key_names = {
        getattr(e, "BTN_EAST", -1): "BTN_EAST(○)",
        getattr(e, "BTN_SOUTH", -1): "BTN_SOUTH(×)",
        getattr(e, "BTN_NORTH", -1): "BTN_NORTH(△)",
        getattr(e, "BTN_WEST", -1): "BTN_WEST(□)",
        getattr(e, "BTN_TL", -1): "BTN_TL(L1)",
        getattr(e, "BTN_TR", -1): "BTN_TR(R1)",
        getattr(e, "BTN_START", -1): "BTN_START(Options)",
    }
    axis_names = {
        e.ABS_X: "ABS_X", e.ABS_Y: "ABS_Y", e.ABS_RX: "ABS_RX", e.ABS_RY: "ABS_RY",
        e.ABS_HAT0X: "ABS_HAT0X", e.ABS_HAT0Y: "ABS_HAT0Y",
    }

    def add_reason(text):
        if text not in reasons:
            reasons.append(text)

    # evdev may deliver more than one batch. Check every release and stop
    # event, and bound the work so an input flood cannot stall the executor.
    for _ in range(8):
        try:
            for event in pad.read():
                if event.type == e.EV_SYN and event.code == e.SYN_DROPPED:
                    raise RuntimeError("DualSense入力欠落 (SYN_DROPPED)")
                if event.type == e.EV_KEY:
                    label = key_names.get(event.code, f"KEY_{event.code}")
                    if event.code == e.BTN_TR and not event.value:
                        add_reason("BTN_TR(R1)解放")
                    elif inspecting and event.value:
                        add_reason(f"{label}押下")
                    elif event.code not in (e.BTN_START, e.BTN_TR) and event.value:
                        add_reason(f"{label}押下")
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
    for extra_key in sorted(keys - {e.BTN_START, e.BTN_TR}):
        add_reason(f"{key_names.get(extra_key, f'KEY_{extra_key}')}保持")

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

    neutral_deadband = .20
    for key in (e.ABS_X, e.ABS_Y, e.ABS_HAT0X, e.ABS_HAT0Y):
        vals = axis(key)
        worst = max(vals, key=abs)
        if abs(worst) > neutral_deadband:
            add_reason(f"{axis_names[key]}={worst:+.2f}")
    ry_limit = neutral_deadband if inspecting or neutral_only else .45
    ry_vals = axis(e.ABS_RY)
    ry_worst = max(ry_vals, key=abs)
    if abs(ry_worst) > ry_limit:
        add_reason(f"ABS_RY={ry_worst:+.2f}")
    x, most_left, most_right = axis(e.ABS_RX)
    if most_right < -neutral_deadband:
        add_reason(f"ABS_RX={most_right:+.2f}")
    if left_held and most_right <= .10:
        add_reason(f"ABS_RX戻し({most_right:+.2f})")
    if (inspecting or neutral_only) and most_left > neutral_deadband:
        add_reason(f"ABS_RX={most_left:+.2f}")
    left_threshold = .10 if left_held else .20
    return dict(
        options=e.BTN_START in keys,
        r1=e.BTN_TR in keys,
        left=x > left_threshold,
        cancel=bool(reasons),
        cancel_reason=", ".join(reasons),
    )


def counter_baseline(snap):
    status = snap.get("diagnostics", {}).get("status", ())
    data = next((d["values"] for d in status if d["name"] == "Central"), {})
    return {k: int(data[k]) for k in CUMULATIVE_COUNTERS if k in data}


def readings(snap, *, baseline=None):
    stale = [f"{k}={snap[k].get('age_ms')} ms" for k in ("central", "drive", "odom", "diagnostics")
             if not snap[k].get("fresh")]
    if stale:
        raise RuntimeError("状態期限超過 " + ", ".join(stale))
    data = next((d["values"] for d in snap["diagnostics"]["status"] if d["name"] == "Central"), {})
    diag_age = snap["diagnostics"]["age_ms"]

    def recent(field, limit):
        age = int(data.get(field, -1))
        return 0 <= age and age + diag_age < limit

    errors = []

    def report(key):
        errors.append(f"{key}={data.get(key, '未取得')}")

    if not 0 <= diag_age < 250:
        errors.append(f"diag_age_ms={diag_age}")
    for key, expected in (("peer_mask", 15), ("raw_finite", 1), ("drops", 0),
                          ("degraded_flags", 0), ("bus_off", 0), ("drive1_mismatch", 0),
                          ("drive2_mismatch", 0), ("drive3_mismatch", 0)):
        if int(data.get(key, -1)) != expected:
            report(key)
    for key in CUMULATIVE_COUNTERS:
        start = 0 if baseline is None else baseline.get(key)
        value = int(data.get(key, -1))
        if value < 0 or value != start:
            errors.append(f"{key} {start}->{data.get(key, '未取得')}")
    for key, limit in (("drive_link_age_ms", 250), ("peer_age_ms", 250), ("raw_age_ms", 250),
                       ("sync_age_ms", 2000), ("odom_link_age_ms", 1000)):
        if not recent(key, limit):
            report(key)
    if not 0 <= float(data.get("sync_us", -1)) <= 1000:
        report("sync_us")
    if baseline is None:
        for key in ("odom_tx_fault_reason", "odom_fault_cause"):
            if key in data:
                report(key)
    if int(data.get("quality", 0)) & 7 != 5:
        report("quality")
    if not 0 < int(data.get("min_us", 0)) <= int(data.get("max_us", 0)) <= 20000:
        report("min_us")
        report("max_us")
    if errors:
        raise RuntimeError("中央・測位診断の異常または未確認 " + ", ".join(errors))
    if len(snap["wheels"]) != 3 or any(
           w["fault_code"] != 0 or not isinstance(w["unit_state"], int)
           or w["unit_state"] & 0xc0 or w["unit_state"] & 36 != 36
           or not all(isinstance(w[k], (float, int)) and math.isfinite(w[k])
                      for k in ("wheel_rad_s", "steer_rad")) for w in snap["wheels"]):
        raise RuntimeError("駆動異常")
    peers = tuple(int(data.get(k + "_boot", 0)) for k in ("drive1", "drive2", "drive3", "odom"))
    if any(boot <= 0 for boot in peers):
        raise RuntimeError("下位基板の起動番号が未確認")
    return data, peers


def trial_record(snap, bridge):
    record = dict(snap, rotation=bridge.rotation_status)
    frames = getattr(bridge, "motor_frames", None)
    if isinstance(frames, deque) and frames:
        record["motor_frames"] = list(frames)
        frames.clear()
    return record


def stop_and_verify(bridge, executor, monitor, log, *, unwinding=False):
    """Finish on a later, fresh OFF observation, including on cancellation."""
    try:
        bridge.send_mode(link.STOP)
    finally:
        bridge.ob_ready = False
    # A stale snapshot has no clock. Never use zero as a substitute for the
    # time of STOP: start the confirmation interval at the next fresh report.
    previous = None
    end = time.monotonic() + 3
    while time.monotonic() < end:
        drain_executor(executor, timeout_sec=.005)
        snap = monitor.store.snapshot()
        state, drive, diag = snap["central"], snap["drive"], snap["diagnostics"]
        if not (state["fresh"] and drive["fresh"] and diag["fresh"] and diag["age_ms"] < 150):
            continue
        if previous is None:
            previous = state["central_time_us"]
            continue
        fields = next((d["values"] for d in diag["status"] if d["name"] == "Central"), {})
        if (state.get("central_time_us", 0) > previous + 150000
                and drive.get("central_time_us", 0) > previous
                and state.get("op_state") in (0, 5) and fields.get("motor_en") == "0"
                and state.get("boot_id") == bridge.boot and len(snap["wheels"]) == 3
                and all(w["unit_state"] == 36 for w in snap["wheels"])):
            log.write(json.dumps(trial_record(snap, bridge), allow_nan=False) + "\n")
            if state["op_state"] == 5:
                faults = [w.get("fault_code") for w in snap["wheels"]]
                detail = (f"中央Fault停止・動力OFF確認済み (motor_en=0, "
                          f"op_reason={fields.get('op_reason')}, drive_faults={faults})")
                print(detail, flush=True)
                if not unwinding:
                    raise RuntimeError(detail)
            return
    raise RuntimeError("試験後の中央OFF・全輪出力停止が未確認。現地で動力を遮断してください")


def trial_baseline(initial):
    counters = counter_baseline(initial)
    fields, peers = readings(initial, baseline=counters)
    if (fields.get("motor_en") != "0" or initial["central"]["op_state"] != 0 or
            not all(w["unit_state"] == 36 for w in initial["wheels"])):
        raise RuntimeError("試験開始条件が成立していません")
    return peers


class TrialLog:
    """Keep disk stalls outside the 40 ms input budget, with bounded buffering."""

    def __init__(self, stream):
        self.stream = stream
        self.pending = queue.Queue(maxsize=128)
        self.error = None
        self.worker = threading.Thread(target=self._drain, name="rotation-log")

    def _drain(self):
        while (line := self.pending.get()) is not None:
            if self.error is None:
                try:
                    self.stream.write(line)
                except Exception as error:
                    # Keep consuming so shutdown cannot deadlock on a full queue.
                    self.error = error

    def write(self, text):
        if self.error is not None:
            raise RuntimeError("試験ログ書込み失敗") from self.error
        try:
            self.pending.put_nowait(text)
        except queue.Full as error:
            raise RuntimeError("試験ログ書込み滞留") from error

    def __enter__(self):
        self.worker.start()
        return self

    def __exit__(self, kind, value, traceback):
        # _run_trial sends STOP and verifies power-off before any blocking wait.
        self.pending.put(None)
        self.worker.join()
        if self.error is not None and kind is None:
            raise RuntimeError("試験ログ書込み失敗") from self.error


def run_trial(args, bridge, monitor, executor, log, out, pad):
    with TrialLog(log) as writer:
        result = _run_trial(args, bridge, monitor, executor, writer, pad)
    (out / "result.json").write_text(json.dumps(result, indent=2) + "\n")
    print("試験終了。中央OFF・駆動3台出力なし。", flush=True)
    return 0


def _run_trial(args, bridge, monitor, executor, log, pad):
    """Called only after the full OFF preflight. Never auto-arm or repeat."""
    kind = PROFILES[args.mode]
    mask = sum(1 << i for i, ch in enumerate(args.wheel_signs or "") if ch == "-")
    initial = monitor.store.snapshot()
    peers = trial_baseline(initial)
    counters = counter_baseline(initial)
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
    exc_active = False
    try:
        bridge.send(link.ROTATION_SETUP, request)
        while time.monotonic() - start < 150:
            drain_executor(executor, timeout_sec=.002)
            now = time.monotonic()
            if now < next_poll:
                continue
            if now - next_poll >= .050:
                raise RuntimeError("操作処理の周期超過")
            next_poll = now + .020
            snap = monitor.store.snapshot()
            diag, current = readings(snap, baseline=counters)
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
            log.write(json.dumps(trial_record(snap, bridge), allow_nan=False, separators=(",", ":")) + "\n")
            if phase != stage:
                stage = phase
                print(PHASES[phase], flush=True)
                if phase == WAIT:
                    print("全操作を離して中立からOptionsを1回。○で中止。", flush=True)
                if phase == READY and kind != link.MOTOR_CHECK:
                    print("中立でR1を保持し、右スティックを左に倒したまま。解放で中止。", flush=True)
            if error or phase == ABORT:
                err_name = ERROR_NAMES[error] if 0 <= error < len(ERROR_NAMES) else f"code={error}"
                wheel_info = ", ".join(
                    f"ID{i+1}:rpm={w['wheel_rad_s']*60/math.tau:+.1f} "
                    f"steer={math.degrees(w['steer_rad']):+.1f}deg(tgt={targets[i]:+.1f}) "
                    f"st={w['unit_state']} flt={w['fault_code']}"
                    for i, w in enumerate(snap["wheels"])
                )
                print(f"中止詳細 {err_name} (code={error}, phase={PHASES[phase]}): {wheel_info}", flush=True)
                raise RuntimeError(f"中央が試験を中止しました code={error} ({err_name})")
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
                    raise RuntimeError(f"操作入力期限超過 ({elapsed_ms} ms, phase={phase})")
                payload = link.LAYOUT[link.TELEOP_INPUT].pack(
                    bridge.sample, elapsed_ms, flags, 0.0, 0.0, omega)
                if action == link.ARM:
                    bridge.send_rotation_arm(payload)
                    continue
                bridge.send(link.TELEOP_INPUT, payload)
            if action:
                bridge.send_mode(action)
        else:
            raise TimeoutError("試験時間超過")
    except BaseException:
        exc_active = True
        raise
    finally:
        stop_and_verify(bridge, executor, monitor, log, unwinding=exc_active)
    return result
