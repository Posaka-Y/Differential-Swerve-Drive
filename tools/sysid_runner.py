"""Single supervised open-loop body twist trial. No trajectory or rotation setup."""
import argparse
import json
import math
from pathlib import Path
import struct
import tempfile
import time

from tools import ob_demo
from tools.constants.robot_constants import DRIVE, SAFETY_LIMITS
from tools.current_size import records
from tools.firmware_v3.images import CENTRAL_YAW6_R6_FIFO, DRIVE_R6, ODOM_20261221, fullrate_tags
from tools.fullrate.bus_errors import drive
from tools.fullrate.capture import Capture
from tools.fullrate.usb_mcap import indexed
from tools.link import dsd_link as link
from tools.rotation_trial import (TrialLog, buttons, counter_baseline, drain_executor, readings,
                                  stop_and_verify, trial_baseline, trial_record)

BENCH, GROUND = "bench-layer1", "ground-steer-layer2"
IMAGES = CENTRAL_YAW6_R6_FIFO, DRIVE_R6, ODOM_20261221
MPS_PER_RPM = math.tau * DRIVE["wheel_radius_m"] / 60
CREEP = DRIVE["zero_speed_epsilon_mps"] * 1.1
ZERO = link.CONNECTED | link.NEUTRAL


def plan(preset):
    steps = []

    def add(kind, ms, deg=0, rpm=0, end=None):
        steps.append(dict(kind=kind, ms=ms, deg=deg, rpm=rpm, end_rpm=rpm if end is None else end))

    if preset == BENCH:
        angles = (0, 90, -90, 0, 45, -45, 0)
    elif preset == GROUND:
        angles = (0, 5, -5, 15, -15, 45, -45, 90, -90, 0)
    else:
        raise ValueError(preset)
    for angle in angles:
        add("steer", 2000, angle, CREEP / MPS_PER_RPM)
        if preset == GROUND:
            add("hold", 1000)
    if preset == BENCH:
        for rpm in (30, -30, 60, -60, 120, -120, 240, -240):
            add("step", 1500, rpm=rpm)
            add("hold", 800)
        for a, b in ((0, 240), (240, 0), (0, -240), (-240, 0)):
            add("ramp", 2000, rpm=a, end=b)
        add("hold", 800)
    return steps


def demand(steps, ms):
    for i, step in enumerate(steps):
        if ms < step["ms"]:
            rpm = step["rpm"] + (step["end_rpm"] - step["rpm"]) * ms / step["ms"]
            angle = math.radians(step["deg"])
            speed = rpm * MPS_PER_RPM
            return i, speed * math.cos(angle), speed * math.sin(angle)
        ms -= step["ms"]
    return None


def motion_device(pad):
    # A held button produces no evdev changes. Linux hid-playstation publishes
    # timestamps on the same controller's sibling motion node even at rest.
    from evdev import InputDevice, ecodes as e
    parent = (Path("/sys/class/input") / Path(pad.path).name / "device").resolve(strict=True).parent
    for node in parent.glob("input*/event*"):
        if node.name == Path(pad.path).name:
            continue
        dev = InputDevice("/dev/input/" + node.name)
        if e.MSC_TIMESTAMP in dev.capabilities(absinfo=False).get(e.EV_MSC, []):
            # EVIOCSCLOCKID, so an old queued event cannot refresh a dead link.
            import fcntl
            fcntl.ioctl(dev.fd, 0x400445a0, struct.pack("i", time.CLOCK_MONOTONIC))
            # Changing clocks may flush old events with SYN_DROPPED. Discard
            # that initial batch only, before accepting any input or ARM.
            try:
                list(dev.read())
            except BlockingIOError:
                pass
            return dev
        dev.close()
    raise RuntimeError("同一DualSenseのモーション入力を確認できません")


def heartbeat(dev, last):
    from evdev import ecodes as e
    for _ in range(32):
        try:
            for event in dev.read():
                if event.type == e.EV_SYN and event.code == e.SYN_DROPPED:
                    raise RuntimeError("DualSense motion SYN_DROPPED")
                if event.type == e.EV_MSC and event.code == e.MSC_TIMESTAMP:
                    last = event.timestamp()
        except BlockingIOError:
            break
    else:
        raise RuntimeError("DualSense motion backlog")
    if last is not None and not 0 <= time.monotonic() - last < SAFETY_LIMITS["teleop_timeout_ms"] / 1000:
        raise RuntimeError("DualSense入力途絶")
    return last


def transmit(bridge, commands, now, flags, vx=0., vy=0., *, action=None, segment=None):
    ns = time.monotonic_ns()
    age = int((ns / 1e9 - now) * 1000)
    if not 0 <= age < 40:
        raise RuntimeError("操作入力期限超過")
    bridge.sample += 1
    data = link.LAYOUT[link.TELEOP_INPUT].pack(bridge.sample, age, flags, vx, vy, 0.)
    if action == link.ARM:
        bridge.send_rotation_arm(data)
    else:
        bridge.send(link.TELEOP_INPUT, data)
        if action:
            bridge.send_mode(action)
    sample, age, flags, vx, vy, omega = link.LAYOUT[link.TELEOP_INPUT].unpack(data)
    commands.write(json.dumps(dict(host_ns=ns, central_us=bridge.sync.central_us(ns), sample=sample,
                                   age_ms=age, flags=flags, vx=vx, vy=vy, omega=omega,
                                   action=action, segment=segment)) + "\n")


def run(steps, bridge, monitor, executor, log, commands, pad, motion):
    initial = monitor.store.snapshot()
    peers = trial_baseline(initial)
    counters = counter_baseline(initial)
    boot, epoch = bridge.boot, bridge.epoch
    if (bridge.ob_mode != "rotation" or initial["central"]["control_epoch"] != epoch
            or initial["central"]["boot_id"] != boot or not bridge.valid):
        raise RuntimeError("試験開始時の中央・運転世代不一致")
    losses = {k: initial["power"][k] for k in ("usb_drops", "can_drops")}
    start = next_poll = time.monotonic()
    beat = armed = ready = held = None
    released = False
    moving_since = None
    bridge.ob_ready = True
    try:
        while True:
            drain_executor(executor)
            now = time.monotonic()
            if now < next_poll:
                continue
            if now - next_poll >= .050 or now - start > 150:
                raise RuntimeError("操作周期または試験時間超過")
            next_poll = now + .020
            keys = buttons(pad, neutral_only=True)
            if keys["cancel"] or (held is not None and not keys["r1"]):
                raise RuntimeError(keys["cancel_reason"] or "R1解放")
            beat = heartbeat(motion, beat)
            snap = monitor.store.snapshot()
            diag, current = readings(snap, baseline=counters)
            state = snap["central"]
            op = state["op_state"]
            if not snap["power"]["fresh"]:
                raise RuntimeError("電源診断期限超過")
            for key, baseline in losses.items():
                if snap["power"][key] != baseline:
                    raise RuntimeError(f"{key} {baseline}->{snap['power'][key]}")
            if (not bridge.valid or bridge.build_id != 0x7f64ec67 or bridge.boot != boot
                    or state["boot_id"] != boot or bridge.decoder.drops or current != peers
                    or bridge.epoch not in ((epoch,) if armed is None else (epoch, epoch+1))
                    or bridge.capture.error or bridge.capture.dropped or op not in (0, 1, 2, 3)
                    or bridge.last_state[0] in (4, 5) or bridge.last_state[2]):
                raise RuntimeError("中央・駆動・通信・収録異常")
            log.write(json.dumps(trial_record(snap, bridge), allow_nan=False) + "\n")
            if beat is None or bridge.capture.binding != (boot, epoch+1):
                if now-start > 1 or keys["options"] or keys["r1"]:
                    raise RuntimeError("入力・収録準備未完了")
                continue
            if armed is None:
                if op or diag["motor_en"] != "0" or keys["r1"]:
                    raise RuntimeError("開始前の状態・入力異常")
                if not released:
                    if keys["options"]:
                        raise RuntimeError("Optionsを離してください")
                    print("中立でOptionsを1回。○で中止。", flush=True)
                    released = True
                if keys["options"]:
                    transmit(bridge, commands, now, ZERO | link.OPTIONS, action=link.ARM)
                    armed = now
                else:
                    transmit(bridge, commands, now, ZERO)
                continue
            status = bridge.telemetry.trace_status
            if status and (status[3] or status[5] != losses["usb_drops"] or bridge.fast_us - status[0] > 200000):
                raise RuntimeError("fullrate欠落・期限超過")
            if ready is None:
                if now-armed > 5 or op == 3 or keys["r1"]:
                    raise RuntimeError("Ready未成立または早期R1")
                if status and op == 2 and bridge.epoch == epoch+1 and not keys["options"]:
                    ready = now
                    print("Ready。R1を保持。解放で終了。", flush=True)
                transmit(bridge, commands, now, ZERO, action=link.RUN_TELEOP if ready else None)
                continue
            if (op not in (2, 3) or bridge.epoch != epoch+1 or keys["options"]
                    or bridge.last_state[0] not in (2, 3) or not bridge.last_state[1]):
                raise RuntimeError("Ready喪失またはOptions再押下")
            if held is None and keys["r1"]:
                held = now
            if held is None or now-held < .1:
                # Central must observe a new R1 + neutral sample in Ready.
                transmit(bridge, commands, now, ZERO | (link.R1 if keys["r1"] else 0))
                continue
            point = demand(steps, (now-held-.1)*1000)
            if point is None:
                return
            segment, vx, vy = point
            moving = bool(vx or vy)
            if moving and op != 3:
                moving_since = moving_since or now
                if now-moving_since > .25:
                    raise RuntimeError("中央RUN応答なし")
            else:
                moving_since = None
            transmit(bridge, commands, now, link.R1 | (link.CONNECTED if moving else ZERO),
                     vx, vy, segment=segment)
    finally:
        try:
            if bridge.valid:
                transmit(bridge, commands, time.monotonic(), ZERO | link.CIRCLE)
        finally:
            ns = time.monotonic_ns()
            stop_and_verify(bridge, executor, monitor, log)
            commands.write(json.dumps(dict(host_ns=ns, action=link.STOP, off_verified=True)) + "\n")


def trial(args, bridge, monitor, executor, log, out, pad):
    from contextlib import closing
    with closing(motion_device(pad)) as motion, TrialLog(log) as samples, TrialLog(args.commands) as commands:
        bridge.fullrate_tags = args.tags
        bridge.capture = Capture(out)
        run(args.steps, bridge, monitor, executor, samples, commands, pad, motion)
    return 0


def summarize(stream):
    from tools.fullrate.decode import Stream
    motors = [Stream() for _ in range(3)]
    units = [dict(unit=i, diagnostics=0) for i in (1, 2, 3)]
    failures = peak = None
    first = last = None
    for kind, data in stream:
        if kind == link.TRACE_STATUS:
            last = link.LAYOUT[kind].unpack(data)
            first = first or last
        elif kind == link.TRACE_TX:
            row = link.LAYOUT[kind].unpack(data)
            failures = (failures or 0) + int(row[6] != 0)
            peak = max(peak or 0, row[2], row[4])
        elif kind == link.TRACE_CAN:
            us, ident, n = struct.unpack_from("<QHB", data)
            if len(data) != 11+n:
                raise ValueError("CAN length")
            if ident >> 4 in (0x5e, 0x5f) and 1 <= ident % 16 <= 3:
                motors[ident % 16-1].accept(ident >= 0x5f0, data[11:], us)
            if 0x5a1 <= ident <= 0x5a3 and n == 64:
                unit = units[ident-0x5a1]
                row = drive(us, unit["unit"], data[11:])
                unit["diagnostics"] += 1
                for key in ("tec", "rec"):
                    unit[key] = list(map(max, unit.get(key, [0, 0]), row[key]))
                for key in ("bus", "errors"):
                    unit[key] = unit.get(key, 0) | row[key]
    for unit, motor in zip(units, motors):
        result = motor.result()
        unit.update(records=result["records"], continuous=result["continuous"])
    return dict(drives=units, tx97_failures=failures, tx97_max_us=peak,
                trace_drops=last and last[3], usb_losses=[first[5], last[5]] if last else None)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("preset", choices=(BENCH, GROUND))
    parser.add_argument("--robot-root", type=Path, default=Path("/home/tirobot/Desktop/Differential-Swerve-Drive"))
    parser.add_argument("--dry-plan", action="store_true")
    args = parser.parse_args(argv)
    args.steps = plan(args.preset)
    args.stage = "bench" if args.preset == BENCH else "ground"
    # Attach Capture after OFF inspection. A failed check has no epoch to record.
    args.mode, args.no_upper, args.fullrate, args.start_windows = "sysid", True, False, False
    args.api_port, args.seconds = 18780, 8.
    info = dict(preset=args.preset, stage=args.stage, images=IMAGES, creep_mps=CREEP,
                duration_s=sum(s["ms"] for s in args.steps)/1000, steps=args.steps,
                warning="方向は車体座標。中央の反転あり。微速並進あり、静止保証なし。")
    if args.dry_plan:
        print(json.dumps(info, indent=2, ensure_ascii=False))
        return 0
    root = args.robot_root / ".local/firmware/tests"
    root.mkdir(parents=True, exist_ok=True)
    out = Path(tempfile.mkdtemp(dir=root, prefix=f"sysid-{args.preset}-"))
    print(f"記録 {out}  {args.stage}  上半身電源隔離。{info['warning']}", flush=True)
    (out/"plan.json").write_text(json.dumps(info, ensure_ascii=False, indent=2)+"\n")
    result = dict(preset=args.preset, completed=False, reason="無励磁点検FAIL")
    try:
        with (out/"commands.jsonl").open("x") as args.commands:
            args.tags = fullrate_tags()
            if ob_demo.operate_session(args, IMAGES, trial=trial, out=out) == 0:
                result.update(completed=True, reason="波形完了・出力OFF確認")
    except (Exception, KeyboardInterrupt) as exc:
        result["reason"] = f"{type(exc).__name__}: {exc}"
    result["recording_ok"] = False
    try:
        if (out/"fullrate_capture.json").exists():
            capture = json.loads((out/"fullrate_capture.json").read_text())
            result["capture"] = capture
            decoder = link.Decoder()
            stream = (item for _, data in indexed(out) for packet in decoder.feed(data)
                      for item in records(packet))
            result.update(summarize(stream))
            result["decoder_drops"] = decoder.drops
            losses = result["usb_losses"]
            result["recording_ok"] = bool(
                capture["binding"] and not capture["dropped_batches"] and not capture["error"]
                and not decoder.drops and losses and losses[0] == losses[1] < 0xffffffff and result["trace_drops"] == 0
                and all(u["continuous"] and u["diagnostics"] for u in result["drives"]))
    except Exception as exc:
        result["summary_error"] = str(exc)
    summary = json.dumps(result, ensure_ascii=False, indent=2)
    print(summary, flush=True)
    (out/"result.json").write_text(summary+"\n")
    return 0 if result["completed"] and result["recording_ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
