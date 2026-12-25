"""OB manual demo. Start in inspection mode unless the operator explicitly selects manual."""

import argparse
import json
import secrets
import sys
import tempfile
import time
from contextlib import ExitStack, closing
from pathlib import Path

from tools.dsd.report import evaluate, render
from tools.dsd.source import acquire
from tools.firmware_v3.images import (
    CENTRAL_20261221_R2, CENTRAL_20261221_R3, CENTRAL_20261221_R5, CENTRAL_20261221_R6, CENTRAL_20261221_R7, CENTRAL_20261221_R8, CENTRAL_20261221_R9, CENTRAL_20261221_R10, CENTRAL_20261221_R11,
    DRIVE_20261221, DRIVE_20261221_R2, DRIVE_20261221_R3, DRIVE_20261221_R4, DRIVE_20261221_R5, ODOM_20261221,
    CENTRAL, CENTRAL_R7, CENTRAL_R8, DRIVE, ODOM, ODOM_100HZ_R3, ODOM_100HZ_R4,
    PRE_FULLRATE, read_current_release_ids, read_image,
)
from tools.link import dsd_link as link
from tools.linux.v3_preflight import find_dualsense
from tools.upper_dm.transport import paths
from tools.rotation_trial import PROFILES, buttons, drain_executor, run_trial, trial_baseline

PHASES = {
    "z_min": "Z下限",
    "z_max": "Z上限",
    "park_z": "Z上限から25 mm下で保持",
    "r_min": "R収納",
    "r_max": "R伸展",
}
STATES = {0: "動力OFF", 1: "起動中", 2: "待機", 3: "走行", 4: "停止中", 5: "異常"}
UPPER = {
    "off": "停止",
    "settling": "給電待ち",
    "enabling": "準備中",
    "idle": "原点未確定",
    "hold": "保持",
    "manual": "手動",
    "fault": "異常",
}
# Isolate commands and state from other ROS sessions, including a bag or a simulator.
TOPICS = (
    "cmd/mode_req",
    "cmd/upper_goal",
    "cmd/teleop_input",
    "odom",
    "sysid/telemetry",
    "central/state",
    "diagnostics",
    "state/upper",
    "state/drive",
    "state/power",
    "joint_states",
    "upper/ob_status",
    "upper/drive_ok",
)


def summary(snapshot, no_upper=False):
    op = snapshot.get("central", {}).get("op_state")
    if no_upper:
        return f"足回り {STATES.get(op, '応答待ち')}　上半身 隔離(--no-upper)"
    upper = snapshot.get("upper_dm", {})
    phase = PHASES.get(upper.get("phase"), UPPER.get(upper.get("state"), "応答待ち"))
    if upper.get("guard"):
        phase += "（干渉防止中）"
    return f"足回り {STATES.get(op, '応答待ち')}　上半身 {phase}　{upper.get('error', '')}".rstrip()


def controller_ready(device=None):
    from evdev import ecodes as e

    dev = find_dualsense() if device is None else device
    if dev is None:
        raise RuntimeError("DualSenseが見つかりません")
    try:
        keys = dev.capabilities(absinfo=False)[e.EV_KEY]
        if e.BTN_NORTH not in keys:
            raise RuntimeError("DualSenseの△入力がありません")
        active = dev.active_keys()
        if active:
            raise RuntimeError(f"全ボタンを離して開始してください (active_keys={active})")
        axis_names = {
            e.ABS_X: "ABS_X", e.ABS_Y: "ABS_Y", e.ABS_RX: "ABS_RX", e.ABS_RY: "ABS_RY",
            e.ABS_HAT0X: "ABS_HAT0X", e.ABS_HAT0Y: "ABS_HAT0Y",
        }
        for axis, name in axis_names.items():
            a = dev.absinfo(axis)
            if a is None or a.max <= a.min:
                raise RuntimeError(f"DualSense軸データ不正 ({name})")
            norm = 1 - 2 * (a.value - a.min) / (a.max - a.min)
            if abs(norm) > 0.2:
                raise RuntimeError(f"スティックと十字キーを中立に戻してください ({name}={norm:+.2f})")
    finally:
        if device is None:
            dev.close()


def rotation_controller(stack):
    # Device enumeration can block the single-thread executor for >100 ms.
    # Keep one handle until STOP verification. Never bind to a replacement.
    pad = find_dualsense()
    if pad is None:
        raise RuntimeError("DualSenseが見つかりません")
    stack.enter_context(closing(pad))
    controller_ready(pad)
    return pad


def check_initial_input(mode):
    # Rotation and handoff validate their retained handle after J301 setup.
    if mode == "manual":
        controller_ready()


def inspect(snapshot, central_tag, expected, *, no_upper=False, baseline=None, window_ms=None, stage="all"):
    report = evaluate(snapshot, "monitor", "/dev/dsd-central", central_tag, stage=stage,
                      no_upper=no_upper, previous=baseline, window_ms=window_ms)
    values = next(
        (d["values"] for d in snapshot["diagnostics"].get("status", []) if d["name"] == "Central"), {}
    )
    tags = [values.get(f"{name}_tag") for name in ("drive1", "drive2", "drive3", "odom")]
    extra = [("OB peers", tags == expected, " ".join(str(x) for x in tags))]
    if not no_upper:
        dm = snapshot["upper_dm"]
        extra.append((
            "J301",
            bool(
                dm.get("idle_verified")
                and dm.get("fresh")
                and dm.get("uid_ok")
                and dm.get("latency_ms", 999) < 60
            ),
            f"tag={dm.get('tag')} limits={dm.get('limits')} readback={dm.get('latency_ms')} ms",
        ))
    for name, ok, detail in extra:
        report["checks"].append({"check": name, "result": "PASS" if ok else "FAIL", "detail": detail})
    return report


def inspection_result(snapshot, central_tag, expected, elapsed, duration, *,
                      no_upper=False, baseline=None, window_ms=None, stage="all"):
    """After warm-up, end on the first failure. A pass needs the full window."""
    if elapsed < 2.5:
        return None
    report = inspect(snapshot, central_tag, expected, no_upper=no_upper,
                     baseline=baseline, window_ms=window_ms, stage=stage)
    failed = any(item["result"] == "FAIL" for item in report["checks"])
    if not failed and elapsed < duration:
        return None
    return report, failed


def firmware_pair(mode, candidate_r8):
    if candidate_r8:
        if mode != "check":
            raise ValueError("候補版は無励磁点検専用です")
        return CENTRAL_R8, ODOM_100HZ_R4
    deployed = CENTRAL, ODOM
    if mode in PROFILES and deployed not in ((CENTRAL_R7, ODOM_100HZ_R3), (CENTRAL_R8, ODOM_100HZ_R4)):
        raise RuntimeError("中央と測位の組合せが旋回試験の照合対象外です")
    return deployed


def firmware_set(mode, candidate_r8=False, v3_20261221=False, v3_20261221_r3=False, v3_20261221_r5=False, v3_20261221_r6=False,
                 v3_20261221_r7=False, v3_20261221_r8=False, v3_20261221_r9=False, v3_20261221_r10=False, v3_20261221_r11=False,
                 current=False):
    if sum((candidate_r8, current, v3_20261221, v3_20261221_r3, v3_20261221_r5, v3_20261221_r6, v3_20261221_r7, v3_20261221_r8, v3_20261221_r9, v3_20261221_r10, v3_20261221_r11)) > 1:
        raise ValueError("firmware options are mutually exclusive")
    if current:
        return read_current_release_ids()
    if v3_20261221_r11:
        return CENTRAL_20261221_R11, DRIVE_20261221_R5, ODOM_20261221
    if v3_20261221_r10:
        return CENTRAL_20261221_R10, DRIVE_20261221_R4, ODOM_20261221
    if v3_20261221_r9:
        return CENTRAL_20261221_R9, DRIVE_20261221_R3, ODOM_20261221
    if v3_20261221_r8:
        return CENTRAL_20261221_R8, DRIVE_20261221_R3, ODOM_20261221
    if v3_20261221_r7:
        return CENTRAL_20261221_R7, DRIVE_20261221_R2, ODOM_20261221
    if v3_20261221_r6:
        return CENTRAL_20261221_R6, DRIVE_20261221_R2, ODOM_20261221
    if v3_20261221_r5:
        return CENTRAL_20261221_R5, DRIVE_20261221_R2, ODOM_20261221
    if v3_20261221_r3:
        return CENTRAL_20261221_R3, DRIVE_20261221_R2, ODOM_20261221
    if v3_20261221:
        return CENTRAL_20261221_R2, DRIVE_20261221, ODOM_20261221
    central, odom = firmware_pair(mode, candidate_r8)
    return central, DRIVE, odom


def clear_fault(bridge, monitor, executor, ok, target, central):
    deadline = time.monotonic() + 4.0
    next_clear = None
    connected = False
    while ok() and time.monotonic() < deadline:
        drain_executor(executor, timeout_sec=0.005)
        snap = monitor.store.snapshot()
        c, diag = snap["central"], snap["diagnostics"]
        connected = c["fresh"] and diag["fresh"] and bridge.valid
        if not connected:
            continue
        if bridge.build_id != target:
            raise RuntimeError("中央の版が一致しません")
        fields = next((d["values"] for d in diag["status"] if d["name"] == "Central"), {})
        if fields.get("motor_en") != "0":
            raise RuntimeError("動力OFFではありません。24 Vを物理遮断してください")
        if next_clear is None and central in PRE_FULLRATE | {CENTRAL_20261221_R10, CENTRAL_20261221_R11}:
            print("R11以前では回転試験の選択が残ると、OFF復帰後も中央の再起動が必要です。"
                  "未書込み候補ではrebind()で選択を解除します。", flush=True)
        if c.get("op_state") == 0:
            print(
                f"中央Fault解除完了・動力OFF確認済み (boot={c.get('boot_id')}, epoch={c.get('control_epoch')})",
                flush=True,
            )
            return 0
        if c.get("op_state") != 5:
            raise RuntimeError(f"想定外の中央状態 op_state={c.get('op_state')}")
        if next_clear is None:
            print(
                f"中央Fault検出 (motor_en=0, op_reason={fields.get('op_reason')}, "
                f"degraded={fields.get('degraded_flags')})。CLEAR_FAULTを送信します。",
                flush=True,
            )
        if next_clear is None or time.monotonic() >= next_clear:
            bridge.send_mode(link.CLEAR_FAULT)
            next_clear = time.monotonic() + 0.25
    if not connected:
        raise RuntimeError("中央と通信できません（USB接続または定数ハッシュ不一致）")
    raise RuntimeError("CLEAR_FAULT後も中央がOFFへ復帰しませんでした（非常停止・駆動・測位の異常が継続中）")


def operate(args):
    images = firmware_set(args.mode, args.candidate_r8, args.v3_20261221, args.v3_20261221_r3, args.v3_20261221_r5, args.v3_20261221_r6,
                                         args.v3_20261221_r7, args.v3_20261221_r8, args.v3_20261221_r9, args.v3_20261221_r10, args.v3_20261221_r11,
                                         current=getattr(args, "current", False))
    return operate_session(args, images)


def operate_session(args, images, *, trial=run_trial, out=None):
    """Shared exclusive bridge and OFF inspection. Trial runs only after handoff."""
    import rclpy
    from dsd_ros2.central_bridge_node import CentralBridge
    from dsd_ros2.monitor_api_node import MonitorApiNode
    from dsd_ros2.teleop_node import Teleop
    from rclpy.executors import SingleThreadedExecutor
    from rclpy.parameter import Parameter

    manual = args.mode == "manual"
    clearing = args.mode == "clear-fault"
    rotation = args.mode in PROFILES or args.mode == "sysid"
    verify_handoff = args.mode == "check" and args.verify_turn_handoff
    central, drive, odom = images
    inspect_stage = getattr(args, "stage", None) or "all"
    target = read_image(central).tag
    expected = [f"{read_image(drive).tag:08x}"] * 3 + [f"{read_image(odom).tag:08x}"]
    if not clearing and out is None:
        folder = args.robot_root / ".local/firmware/tests"
        folder.mkdir(exist_ok=True, parents=True)
        out = Path(tempfile.mkdtemp(dir=folder, prefix="ob-" + args.mode + "-"))
        print(f"記録 {out}", flush=True)
    prefix = "/ob_" + secrets.token_hex(6)
    remaps = ["--ros-args"]
    for key in TOPICS:
        remaps += ["-r", f"/{key}:={prefix}/{key}"]

    def options(**params):
        return {
            "cli_args": remaps,
            "use_global_arguments": False,
            "parameter_overrides": [Parameter(k, value=v) for k, v in params.items()],
        }

    with ExitStack() as stack:
        check_initial_input(args.mode)
        rclpy.init(args=[])
        stack.callback(rclpy.try_shutdown)
        executor = SingleThreadedExecutor()

        def add(node):
            stack.callback(node.destroy_node)
            executor.add_node(node)
            return node

        monitor = add(MonitorApiNode(**options(host="127.0.0.1", port=args.api_port)))
        upper = None
        if not clearing and not args.no_upper:
            from dsd_ros2.upper_dm_node import UpperDm

            sdk, record = paths(args.robot_root)
            upper = add(UpperDm(**options(sdk_path=str(sdk), uid_dir=str(record), observe_only=not manual)))
            upper.ob_ready = False
        # The J301 helper is built during startup. Open the gamepad only after
        # that blocking step, otherwise ordinary stick noise can fill evdev.
        pad = rotation_controller(stack) if rotation or verify_handoff else None
        bridge = add(
            CentralBridge(
                **options(
                    transport="serial", capture_mode="burst" if args.start_windows else "full", fullrate_dir=str(out) if args.fullrate else "",
                    port="/dev/dsd-central",
                    forward_upper_goal=False,
                    ob_mode="clear_fault" if clearing else ("rotation" if rotation else ("manual" if manual else "inspect")),
                )
            )
        )
        stack.callback(executor.shutdown)
        if clearing:
            return clear_fault(bridge, monitor, executor, rclpy.ok, target, central)
        log = stack.enter_context((out / "samples.jsonl").open("x", buffering=1))
        port = monitor.server.server_port
        print(f"監視API 127.0.0.1:{port}　動力OFF点検中", flush=True)
        start = time.monotonic()
        next_log = start
        next_pad = start
        baseline = baseline_at = None
        ready = False
        last_msg = None
        try:
            while rclpy.ok():
                drain_executor(executor, timeout_sec=0.005)
                now = time.monotonic()
                if pad is not None and not ready and now >= next_pad:
                    next_pad = now + .020
                    pad_state = buttons(pad, inspecting=True)
                    if verify_handoff and any(pad_state.values()):
                        raise RuntimeError(f"点検中の操作を検出。開始要求は受理しません ({pad_state.get('cancel_reason') or 'button'})")
                    if not verify_handoff and pad_state["cancel"] and "BTN_EAST" in pad_state.get("cancel_reason", ""):
                        raise RuntimeError("点検中に○中止入力を検出しました")
                if now < next_log:
                    continue
                next_log = now + 0.1
                # Inspection is always via the monitor. Never fall back to a second USB owner.
                _, snapshot = acquire(port, None)
                print(json.dumps(snapshot, allow_nan=False, separators=(",", ":")), file=log)
                line = summary(snapshot, no_upper=args.no_upper)
                if line != last_msg:
                    print(line, flush=True)
                    last_msg = line
                if not ready:
                    if bridge.valid and bridge.build_id != target:
                        raise RuntimeError("中央の版が一致しません")
                    op_state = snapshot["central"].get("op_state", 0)
                    fields = next((d["values"] for d in snapshot["diagnostics"].get("status", []) if d["name"] == "Central"), {})
                    if op_state not in (0, 5) or (op_state == 5 and (args.mode != "check" or fields.get("motor_en") != "0")):
                        if op_state == 5 and fields.get("motor_en") == "0":
                            raise RuntimeError("中央がFault保持中です (motor_en=0)。安全確認後に clear-fault で解除してください")
                        raise RuntimeError("中央が動力OFFではありません")
                    elapsed = now - start
                    if elapsed >= 2.0 and baseline is None and int(fields.get("peer_mask", 0)) == 15 and all(
                        snapshot.get(k, {}).get("fresh") is True for k in ("central", "diagnostics", "power")
                    ):
                        baseline, baseline_at = snapshot, now
                    if elapsed < args.seconds and (baseline is None or now - baseline_at < 1.0):
                        continue
                    result = inspection_result(
                        snapshot, target, expected, elapsed, args.seconds,
                        no_upper=args.no_upper, baseline=baseline,
                        window_ms=int(round((now - baseline_at) * 1000)) if baseline is not None else None,
                        stage=inspect_stage,
                    )
                    if result is None:
                        continue
                    report, failed = result
                    (out / "preflight.json").write_text(
                        json.dumps(report, ensure_ascii=False, indent=2) + "\n"
                    )
                    print(render(report, "preflight"), flush=True)
                    if failed:
                        if op_state == 5 and fields.get("motor_en") == "0":
                            print("補足: 中央Fault保持中 (motor_en=0)。安全確認後に clear-fault でOFF復帰を確認してください。", flush=True)
                        return 1
                    if rotation or verify_handoff:
                        # The J301 adapter has only been opened in observe mode.
                        # No upper callback or general teleop runs during the trial.
                        if upper is not None:
                            executor.remove_node(upper)
                        handoff_start = time.monotonic()
                        controller_ready(pad)
                        pad_state = buttons(pad, inspecting=True)
                        if any(pad_state.values()):
                            raise RuntimeError(f"切替中の操作を検出。試験を開始しません ({pad_state.get('cancel_reason') or 'button'})")
                        if verify_handoff:
                            snap = monitor.store.snapshot()
                            trial_baseline(snap)
                            ages = {k: snap[k]["age_ms"] for k in ("central", "drive", "odom", "diagnostics")}
                            check = dict(elapsed_ms=round(1000 * (time.monotonic() - handoff_start), 3),
                                         ages_ms=ages, mode=bridge.ob_mode)
                            (out / "handoff.json").write_text(json.dumps(check, indent=2) + "\n")
                            print("切替確認完了。試験選択・給電要求なし。", check, flush=True)
                            return 0
                        return trial(args, bridge, monitor, executor, log, out, pad)
                    if not manual:
                        print("点検完了。動力・軸の操作なし。")
                        return 0
                    controller_ready()
                    add(
                        Teleop(
                            **options(
                                manual=True, require_upper_drive_ok=True, allow_wait_for_device=False
                            )
                        )
                    )
                    ready = bridge.ob_ready = upper.ob_ready = True
                    print(
                        "中立でOptions。R1で走行。停止後L1＋△で原点出し。L1でZ・R、□で開閉。○で停止。",
                        flush=True,
                    )
                elif (
                    not snapshot["central"]["fresh"]
                    or (upper is not None and not snapshot["upper_dm"]["fresh"])
                    or not snapshot["diagnostics"]["fresh"]
                ):
                    raise RuntimeError("中央または上半身の監視が途絶しました")
                elif snapshot["central"]["op_state"] == 5 or (
                    upper is not None and snapshot["upper_dm"].get("state") == "fault"
                ):
                    raise RuntimeError("異常停止。原因の確認が必要です")
        finally:
            if manual and ready:
                bridge.send_mode(link.STOP)
        return 1


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["check", "clear-fault", "manual", *PROFILES], nargs="?", default="check")
    parser.add_argument("--rotation-authorized", action="store_true",
                        help="separate approval for this one supervised trial, upper power isolated")
    parser.add_argument("--verify-turn-handoff", action="store_true",
                        help="check only: verify the retained input and post-inspection freshness without selecting a trial")
    parser.add_argument("--stage", choices=["all", "unpowered", "bench", "ground"], default=None,
                        help="override preflight check stage (default: all)")
    versions = parser.add_mutually_exclusive_group()
    versions.add_argument("--current", action="store_true",
                          help="use the deployed firmware set from firmware/releases/CURRENT.json")
    versions.add_argument("--candidate-r8", action="store_true",
                          help="check only: require central r8, odometry r4 and the deployed drive tags")
    parser.add_argument("--fullrate", action=argparse.BooleanOptionalAction, default=None,
                        help="1 kHz USB capture (default on for R10+/--current turn-lift and turn-ground)")
    versions.add_argument("--v3-20261221-r11", action="store_true")
    parser.add_argument("--start-windows", action="store_true")
    versions.add_argument("--v3-20261221-r10", action="store_true")
    versions.add_argument("--v3-20261221-r9", action="store_true",
                          help="require central r9 with C620 telemetry and drive r3")
    versions.add_argument("--v3-20261221-r8", action="store_true",
                          help="require 20261221 central r8 and drive r3 with restored low-speed PI")
    versions.add_argument("--v3-20261221-r7", action="store_true",
                          help="require radial central r7, drive r2 and odometry")
    versions.add_argument("--v3-20261221-r6", action="store_true",
                          help="require radial central r6 with rotation acceleration, drive r2 and odometry")
    versions.add_argument("--v3-20261221-r5", action="store_true",
                          help="require radial central r5, drive r2 and odometry images")
    versions.add_argument("--v3-20261221-r3", action="store_true",
                          help="require the 20261221 central r3, drive r2 and odometry images")
    versions.add_argument("--v3-20261221", action="store_true",
                          help="require the 20261221 central r2, drive and odometry images")
    parser.add_argument("--no-upper", action="store_true",
                        help="check, clear-fault or rotation only: skip J301 with upper power isolated")
    parser.add_argument("--wheel-signs", help="floor only: three observed local command signs, e.g. +-+")
    parser.add_argument(
        "--robot-root", type=Path, default=Path.home() / "Desktop/Differential-Swerve-Drive"
    )
    parser.add_argument("--api-port", type=int, default=18780)
    parser.add_argument("--seconds", type=float, default=8.0)
    args = parser.parse_args(argv)
    supports_fullrate = args.v3_20261221_r10 or args.v3_20261221_r11 or args.current
    if args.fullrate is None:
        args.fullrate = supports_fullrate and args.mode in ("turn-lift", "turn-ground")
    if args.start_windows and (not (args.v3_20261221_r11 or args.current) or not args.fullrate):
        parser.error("--start-windows requires R11+/--current recording")
    if args.fullrate and (not supports_fullrate or args.mode not in ("turn-lift", "turn-ground", "manual")):
        parser.error("--fullrate needs R10/R11/--current and a motion profile")
    if args.no_upper and args.mode == "manual":
        parser.error("--no-upper is unavailable for manual")
    if args.verify_turn_handoff and args.mode != "check":
        parser.error("--verify-turn-handoff requires check")
    if args.candidate_r8 and args.mode != "check":
        parser.error("--candidate-r8 requires check")
    if (args.mode in PROFILES) != args.rotation_authorized:
        parser.error("rotation stages require --rotation-authorized, only for the approved stage")
    if args.mode == "turn-ground":
        if not args.wheel_signs or len(args.wheel_signs)!=3 or set(args.wheel_signs)-set("+-"):
            parser.error("turn-ground requires the three newly observed --wheel-signs")
    elif args.wheel_signs is not None:
        parser.error("--wheel-signs applies to turn-ground only")
    if not 4 <= args.seconds <= 180:
        parser.error("--seconds must be in 4..180")
    try:
        return operate(args)
    except KeyboardInterrupt:
        return 130
    except (OSError, ValueError, RuntimeError, TimeoutError) as exc:
        print(f"停止　{exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
