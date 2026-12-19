"""Single-use V3 commissioning stages. Only the local pad can arm a trial."""

import json
import math
import struct
import time

from tools.link import dsd_link as link
from tools.localization.core import Pose
from tools.low_speed_can import Reversal, listen
from tools.low_speed_ground import RoundTrip, Shadow
from tools.rotation_trial import buttons, readings, stop_and_verify, trial_baseline


def idle_check(stack, monitor, sdk, record):
    """Keep the OFF J301 gate without starting an upper node or enabling its control API."""
    from tools.upper_dm.client import UpperClient
    from tools.upper_dm.link import load_uid
    from tools.upper_dm.transport import J301

    uid = load_uid(record)
    client = UpperClient(stack.enter_context(J301(sdk, uid, control=False)), uid)
    previous = None

    def poll():
        nonlocal previous
        state = monitor.store.snapshot()["central"]
        if not state["fresh"]:
            return
        if state["op_state"] != 0:
            raise RuntimeError("点検中に中央がOFFを離脱")
        s = client.inspect_idle()
        if previous and (
            not 0 < (s["ms"] - previous["ms"]) % 2**32 < 2**31 or s["motor_rx"] != previous["motor_rx"]
        ):
            raise RuntimeError("上半身再起動またはモーター応答")
        previous = s
        monitor.store.update("upper_dm", dict(s, state="off", idle_verified=True))
        monitor.store.update("upper", {"limit_flags": s["limits"]})

    return monitor.create_timer(0.040, poll)


class UsbReversal:
    """Use the longitudinal component of each measured wheel velocity."""

    def __init__(self):
        self.vx = 0.0
        self.powered = False  # central READY or later; older drive errors are history
        self.yaw_used = False
        self.samples = []
        self.peak = [0.0] * 3
        self.forward = set()
        self.reverse = {}

    def observe(self, us, values):
        angles, rpm = values[:3], values[3:6]
        if (not all(map(math.isfinite, values[:6])) or (self.powered and any(values[15:18]))
                or any(s & 0xc0 or s & 36 != 36 for s in values[12:15])):
            raise RuntimeError("USB駆動異常")
        if self.samples:
            previous = self.samples[-1]
            dt = (us - previous[0]) * 1e-6
            if dt <= 0:
                raise RuntimeError("駆動時刻異常")
            for i in range(3):
                rate = abs(math.remainder(angles[i] - previous[i + 1], 360)) / dt
                self.peak[i] = max(self.peak[i], rate)
        self.samples.append([us, *angles, *rpm])
        for i, (angle, speed) in enumerate(zip(angles, rpm), 1):
            along = speed * math.cos(math.radians(angle))
            if self.vx > 0 and along > 3:
                self.forward.add(i)
            if self.vx < 0 and along < -3 and i in self.forward:
                self.reverse.setdefault(i, speed)

    def report(self):
        passed = len(self.reverse) == 3
        return {
            "verdict": "PASS" if passed else "FAIL",
            "reason": "3輪反転を確認" if passed else "3輪の正逆方向を確認できず",
            "reversed_units": sorted(self.reverse),
            "drive_columns": ["us", "deg1", "deg2", "deg3", "rpm1", "rpm2", "rpm3"],
            "drive_samples": self.samples,
            "max_steer_deg_s": self.peak,
            "first_reverse_rpm": [self.reverse.get(i) for i in (1, 2, 3)],
            "resolution": "50 Hz（20 ms）、後退方向に3 rpmを超えた最初の実輪速",
            "command_delta": "5 ms指令差（2.7°・10 rpm）未測定（SILとARM模擬で確認済み）",
        }


def setup(stack, monitor, args, out):
    if args.mode == "base-lift":
        if args.can3 is None:
            return UsbReversal()
        return Reversal(
            listen(stack, args.can3),
            stack.enter_context((out / "can3.jsonl").open("x")),
        )
    shadow = Shadow(stack.enter_context((out / "lidar.jsonl").open("x")))
    shadow.subscribe(monitor)
    return RoundTrip(shadow)


class Operator:
    def __init__(self, trial):
        self.trial = trial
        self.ground = isinstance(trial, RoundTrip)
        self.released = self.armed = self.ready = self.held = self.done = False
        self.moved = self.back = False
        self.settled = None

    def step(
        self,
        now,
        state,
        pose,
        still,
        *,
        options=False,
        r1=False,
        cancel=False,
        forward=0.0,
        yaw=0.0,
    ):
        moving = bool(forward or yaw)
        if (
            cancel
            or (options and (r1 or moving))
            or (moving and (not self.held or self.ground))
            or not -1 <= forward <= 1
            or not -1 <= yaw <= 1
        ):
            raise RuntimeError("停止入力または試験外の操作")
        if (r1 and not self.ready) or (self.held and not r1):
            raise RuntimeError("R1の早押しまたは解放")
        if state not in (0, 1, 2, 3) or self.ready and state not in (2, 3):
            raise RuntimeError("中央の試験状態が変化")
        action = None
        if not self.armed:
            if state != 0 or options and not self.released:
                raise RuntimeError("開始前の状態変化またはOptions保持")
            if options:
                if self.ground:
                    self.trial.reference = self.trial.shadow.pose()  # fallback if the first stop lacks a fix
                self.armed = True
                action = link.ARM
        elif options and self.released:
            raise RuntimeError("Options再押下")
        elif not self.ready and state == 2 and not options:
            self.ready = True
            action = link.RUN_TELEOP
            print("Ready　中立でR1を保持。○またはR1解放で中止。", flush=True)
        self.released = not options
        self.held = r1
        vx = omega = 0.0
        if r1 and self.ground:
            vx = self.trial.step(now, pose, still)
            self.done = self.trial.done
        elif r1:
            vx, omega = 0.20 * forward, 0.5 * yaw
            self.trial.yaw_used |= bool(omega)
            if self.back and vx > 0:
                raise RuntimeError("反転後の再発進は禁止")
            self.moved |= vx > 0
            self.back |= self.moved and vx < 0
            self.settled = (self.settled or now) if self.back and not moving and still else None
            self.done = self.settled is not None and now - self.settled >= 0.3
        flags = link.CONNECTED | (link.OPTIONS if options else 0) | (link.R1 if r1 else 0)
        return flags | (0 if vx or omega else link.NEUTRAL), vx, omega, action


def run(args, bridge, monitor, executor, log, out, pad, inspection, trial):
    initial = monitor.store.snapshot()
    peers = trial_baseline(initial, inspection)
    boot, epoch, build = bridge.boot, bridge.epoch, bridge.build_id
    if (
        not args.base_authorized
        or bridge.ob_mode != "low_speed"
        or not bridge.valid
        or bridge.decoder.drops
        or not pad
        or initial["central"].get("boot_id") != boot
        or initial["central"].get("control_epoch") != epoch
    ):
        raise RuntimeError("足回り試験の開始条件不成立")
    op = Operator(trial)
    can_trace = isinstance(trial, Reversal)
    if can_trace:
        trial.session, trial.peers = (boot, epoch + 1), peers
    result = {
        "trial_id": out.name,
        "mode": args.mode,
        "boot": boot,
        "peers": peers,
        "off": False,
        "max_speed": 0.0,
        "max_command": 0.0,
        "tracking_gains": [0.0, 0.0],
    }
    last_stamp = None
    stopping = False
    trace_error = None

    def drain_stop():
        nonlocal trace_error
        if trace_error is None:
            try:
                trial.drain()
            except (OSError, RuntimeError, ValueError, struct.error) as exc:
                # A failed side channel must not cancel the independent OFF check.
                trace_error = exc

    def observe(kind, us, values):
        nonlocal last_stamp
        if kind in (link.STATE_FAST, link.IMU_ODOM_RAW, link.DRIVE_STATE):
            print(json.dumps([kind, us, *values], allow_nan=False), file=frames)
        if kind == link.DRIVE_STATE and isinstance(trial, UsbReversal):
            try:
                trial.observe(us, values)
            except RuntimeError as exc:
                if not stopping:
                    raise
                result["stop_error"] = str(exc)
        if kind == link.STATE_FAST:
            if isinstance(trial, UsbReversal):
                trial.powered = values[6] >= 2
            speed = math.hypot(*values[3:5])
            result["max_speed"] = max(speed, result["max_speed"])
            if (
                op.ground
                and speed > 0.30
                or values[9]
                or values[6] == 5
                or (not stopping and values[6] == 4)
                or last_stamp is not None
                and not 0 < us - last_stamp < 20000
            ):
                if stopping:
                    result["stop_error"] = "停止中に実速超過・状態欠落または中央異常"
                else:
                    raise RuntimeError("実速超過・状態欠落または中央異常")
            last_stamp = us

    with (out / "central.jsonl").open("x") as frames:
        start = next_poll = time.monotonic()
        phase = None
        bridge.trial_observer = observe
        try:
            try:
                while time.monotonic() - start < 76:
                    executor.spin_once(timeout_sec=0.002)
                    now = time.monotonic()
                    if can_trace:
                        trial.drain()
                    if now - start < 0.1:
                        if any(buttons(pad, inspecting=True).values()):
                            raise RuntimeError("開始案内前の操作")
                        continue
                    if now < next_poll:
                        continue
                    if phase is not None and now - next_poll >= 0.050:
                        raise RuntimeError("操作処理の周期超過")
                    next_poll = now + 0.020
                    snap = monitor.store.snapshot()
                    _, current = readings(snap, inspection)
                    c, od = snap["central"], snap["odom"]
                    if (
                        bridge.boot != boot
                        or c["boot_id"] != boot
                        or not bridge.valid
                        or bridge.build_id != build
                        or current != peers
                        or bridge.decoder.drops
                        or bridge.epoch not in ((epoch, epoch + 1) if op.armed else (epoch,))
                        or op.ready
                        and bridge.epoch != epoch + 1
                        or last_stamp is None
                    ):
                        raise RuntimeError("通信・個体・運転世代の不一致")
                    if op.ground:
                        trial.shadow.check(monitor.get_clock().now().nanoseconds * 1e-9)
                    elif can_trace:
                        trial.check(now, op.ready)
                    if phase is None:
                        bridge.ob_ready = True
                        print("中立からOptionsを1回。ReadyまでR1を離す。", flush=True)
                    pose = Pose(od["x_m"], od["y_m"], od["yaw_rad"])
                    still = (
                        math.hypot(od["vx_mps"], od["vy_mps"]) < 0.01
                        and abs(od["omega_rad_s"]) < 0.02
                        and all(abs(w["wheel_rad_s"]) < math.pi / 10 for w in snap["wheels"])
                    )
                    flags, vx, omega, action = op.step(
                        now,
                        c["op_state"],
                        pose,
                        still,
                        **buttons(pad, low_speed=True, manual_axes=op.held and not op.ground),
                    )
                    current_phase = trial.phase if op.ground else "浮上"
                    if phase != current_phase:
                        phase = current_phase
                        print(phase, flush=True)
                    result["max_command"] = max(abs(vx), result["max_command"])
                    print(
                        json.dumps(
                            dict(
                                snap,
                                phase=phase,
                                flags=flags,
                                vx=vx,
                                omega=omega,
                                action=action,
                                monotonic=now,
                            ),
                            allow_nan=False,
                        ),
                        file=log,
                    )
                    age = int((time.monotonic() - now) * 1000)
                    if not 0 <= age < 40:
                        raise RuntimeError("操作入力期限超過")
                    if not op.ground:
                        trial.vx = vx
                    bridge.sample += 1
                    bridge.send(
                        link.TELEOP_INPUT,
                        link.LAYOUT[link.TELEOP_INPUT].pack(bridge.sample, age, flags, vx, 0.0, omega),
                    )
                    if action:
                        bridge.send_mode(action)
                    if op.done:
                        break
                else:
                    raise TimeoutError("試験時間超過")
            finally:
                stopping = True
                if op.ground:
                    trial.shadow.stopping = True
                try:
                    stop_and_verify(
                        bridge,
                        executor,
                        monitor,
                        log,
                        observe=drain_stop if can_trace else None,
                    )
                    result["off"] = True
                finally:
                    bridge.trial_observer = None
            if trace_error:
                raise trace_error
            if result.get("stop_error"):
                raise RuntimeError(result["stop_error"])
            if op.done and (bridge.boot != boot or bridge.decoder.drops or bridge.epoch != epoch + 1):
                raise RuntimeError("停止時の識別・通信異常")
        except BaseException as exc:
            result.update(trial.report(), error=str(exc) or type(exc).__name__)
            result.update(verdict="FAIL", reason=result["error"])
            raise
        else:
            result.update(trial.report())
        finally:
            result["epoch"] = bridge.epoch
            (out / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
            print(result["verdict"], result.get("reason", ""), "OFF", result["off"], flush=True)
            if "completed" in result:
                print("完走" if result["completed"] else "未完走", flush=True)
            for stop in result.get("stops", []):
                if stop["lidar"] is None:
                    print(stop["phase"], "LiDAR欠測", flush=True)
                for pair, delta in stop["errors"].items():
                    print(
                        f"{stop['phase']} {pair} {delta['horizontal_mm']:.2f} mm {delta['yaw_deg']:+.3f}° "
                        f"参考 {'PASS' if delta['reference_pass'] else 'FAIL'}",
                        flush=True,
                    )
            if "command_delta" in result:
                print(result["resolution"], result["first_reverse_rpm"], "rpm", flush=True)
                print("最大舵角速度", result["max_steer_deg_s"], "°/s", result["command_delta"], flush=True)
            if "peak" in result:
                peak = result["peak"]
                print(
                    f"最大　舵差 {peak['steer_mdeg'] / 1000:.3f}° "
                    f"切替 {peak['flip_millirpm'] / 1000:.3f} rpm "
                    f"復帰差 {peak['rejoin_millirpm'] / 1000:.3f} rpm",
                    flush=True,
                )
    return int(result["verdict"] != "PASS")
