"""OB manual demo. Start in inspection mode unless the operator explicitly selects manual."""

import argparse
import json
import secrets
import sys
import tempfile
import time
from contextlib import ExitStack
from threading import Thread
from pathlib import Path

from tools.dsd.inspection import Inspection
from tools.dsd.report import evaluate, render
from tools.link import dsd_link as link
from tools.upper_dm.transport import paths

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
    "central/state",
    "diagnostics",
    "state/upper",
    "state/drive",
    "state/power",
    "joint_states",
    "upper/ob_status",
    "upper/drive_ok",
)


def summary(snapshot):
    upper = snapshot.get("upper_dm", {})
    op = snapshot.get("central", {}).get("op_state")
    phase = PHASES.get(upper.get("phase"), UPPER.get(upper.get("state"), "応答待ち"))
    if upper.get("guard"):
        phase += "（干渉防止中）"
    return f"足回り {STATES.get(op, '応答待ち')}　上半身 {phase}　{upper.get('error', '')}".rstrip()


def observe_upper(stack, options, args, manual):
    """Keep J301 timeouts and setup work off the operator/USB executor."""
    from dsd_ros2.upper_dm_node import UpperDm
    from rclpy.executors import SingleThreadedExecutor

    try:
        sdk, record = paths(args.robot_root)
        upper = UpperDm(**options(sdk_path=str(sdk), uid_dir=str(record), observe_only=not manual))
    except (OSError, ImportError, RuntimeError, ValueError) as exc:
        print(f"上半身は未接続　{exc}", flush=True)
        return None
    upper.ob_ready = False
    worker = SingleThreadedExecutor()
    worker.add_node(upper)
    thread = Thread(target=worker.spin, daemon=True)
    stack.callback(upper.destroy_node)
    stack.callback(thread.join)
    stack.callback(worker.shutdown)
    thread.start()
    return upper


def operate(args):
    import rclpy
    from dsd_ros2.central_bridge_node import CentralBridge
    from dsd_ros2.monitor_api_node import MonitorApiNode
    from dsd_ros2.teleop_node import Teleop
    from rclpy.executors import SingleThreadedExecutor
    from rclpy.parameter import Parameter

    manual = args.mode == "manual"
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
        rclpy.init(args=[])
        stack.callback(rclpy.try_shutdown)
        executor = SingleThreadedExecutor()

        def add(node):
            stack.callback(node.destroy_node)
            executor.add_node(node)
            return node

        monitor = add(MonitorApiNode(**options(host="127.0.0.1", port=args.api_port)))
        upper = observe_upper(stack, options, args, manual)
        bridge = add(
            CentralBridge(
                **options(
                    transport="serial",
                    port="/dev/dsd-central",
                    forward_upper_goal=False,
                    ob_mode="manual" if manual else "inspect",
                )
            )
        )
        stack.callback(executor.shutdown)
        log = stack.enter_context((out / "samples.jsonl").open("x", buffering=1))
        port = monitor.server.server_port
        print(f"監視API 127.0.0.1:{port}　動力OFF点検中", flush=True)
        start = time.monotonic()
        inspection = Inspection()
        next_log = start
        ready = False
        last_msg = None
        try:
            while rclpy.ok():
                executor.spin_once(timeout_sec=.005)
                now = time.monotonic()
                if now < next_log:
                    continue
                next_log = now + .1
                snapshot = monitor.store.snapshot()
                print(json.dumps(snapshot, allow_nan=False, separators=(",", ":")), file=log)
                line = summary(snapshot)
                if line != last_msg:
                    print(line, flush=True)
                    last_msg = line
                if ready:
                    continue
                if now - start < args.seconds:
                    inspection.sample(snapshot)
                    continue
                report = evaluate(snapshot, "monitor", inspection=inspection)
                (out / "preflight.json").write_text(json.dumps(report, ensure_ascii=False, indent=2))
                print(render(report, "preflight"), flush=True)
                if not manual:
                    return 0
                add(Teleop(**options(manual=True, require_upper_drive_ok=False)))
                ready = bridge.ob_ready = True
                if upper:
                    upper.ob_ready = True
                print("中立でOptions。R1で走行。L1で上半身。○で停止。", flush=True)
        finally:
            if ready:
                bridge.send_mode(link.STOP)
        return 0


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv and argv[0] == "dev":
        from tools.dev_drive import main as develop
        return develop(argv[1:])
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["check", "manual", "dev"], nargs="?", default="check",
                        help="dev --speed MPS for local chassis only")
    parser.add_argument("--robot-root", type=Path, default=Path.cwd())
    parser.add_argument("--api-port", type=int, default=18780)
    parser.add_argument("--seconds", type=float, default=3.0)
    args = parser.parse_args(argv)
    if not 0 < args.seconds <= 180:
        parser.error("--seconds must be in (0, 180]")
    try:
        return operate(args)
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main())
