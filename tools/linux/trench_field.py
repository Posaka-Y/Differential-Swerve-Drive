"""One supervised four-trench session and at most one fresh return-only session.

LiDAR runs separately across the handoff. This supervisor never publishes a
motion command. Only a new neutral Options edge on the local pad can ARM.
"""

import argparse
import json
import math
import os
import signal
import subprocess
import sys
import time
import uuid
from collections import deque
from contextlib import ExitStack, contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUTBOUND = "trench_four_smooth"
FAST = "trench_four_fast"
RETURN = "return_home"
TAGS = {
    "r15": "eee8800c", "b20": "8a5cfc23", "b40": "d8e81b2b", "ff40": "165e5bc5",
    "yaw6": "d907aa09", "yaw6r6": "6c341bc2", "yaw6r6tx": "5d8efb4a",
    "yaw6r6fifo": "7f64ec67", "yaw6r7": "9af64f34", "yaw6r7fifo": "7eb7cb37",
    "yaw6r7fifo_h10": "34fda41c", "yaw6r7fifo_h10j4": "96a79b99",
    "yaw6r7fifo_h10j4b": "f8d8338b", "yaw6r8fifo_h10j4b": "53ebb5b6",
}
BRAKE_PROFILES = (
    "r15", "b40", "ff40", "yaw6", "yaw6r6", "yaw6r6tx", "yaw6r6fifo",
    "yaw6r7", "yaw6r7fifo", "yaw6r7fifo_h10", "yaw6r7fifo_h10j4", "yaw6r7fifo_h10j4b",
    "yaw6r8fifo_h10j4b",
)


def return_requested(event, session, outbound=OUTBOUND):
    return bool(
        session
        and event.get("session") == list(session)
        and event.get("scenario") == outbound
        and event.get("team") == "blue"
        and event.get("field_margin") is True
        and event.get("phase") == "aborted"
        and event.get("seq", 0) > 0
    )


class Watch:
    def __init__(self, node, route):
        from dsd_ros2 import contract_msgs as cm
        from dsd_ros2 import qos
        from geometry_msgs.msg import PoseWithCovarianceStamped
        from std_msgs.msg import String, UInt64MultiArray

        self.route = route
        self.session = self.running = self.result = self.off_at = None
        self.state_at = 0
        self.poses = {}
        self.fixes = deque(maxlen=12)
        self.fault = False

        def status(msg):
            s = cm.decode_localization_status(msg)
            if (
                s.frame_id == "map"
                and s.mode == cm.MODE_FULL
                and s.constrained_x
                and s.constrained_y
                and s.constrained_yaw
            ):
                self.fixes.append(s.stamp_ns)
            else:
                self.fixes.clear()

        def pose(msg):
            if msg.header.frame_id != "map":
                return
            p, q = msg.pose.pose.position, msg.pose.pose.orientation
            stamp = msg.header.stamp.sec * 10**9 + msg.header.stamp.nanosec
            self.poses[stamp] = (p.x, p.y, math.degrees(2 * math.atan2(q.z, q.w)))
            if len(self.poses) > 30:
                self.poses.pop(next(iter(self.poses)))

        def result(msg):
            event = json.loads(msg.data)
            if (
                self.session
                and event.get("scenario") == route
                and event.get("session") == list(self.session)
                and event.get("phase") in ("aborted", "complete")
            ):
                self.result = event

        node.create_subscription(
            UInt64MultiArray, "/central/state", self.state, qos.QOS_STATE
        )
        node.create_subscription(String, "/trial/status", result, qos.QOS_EVENT)
        node.create_subscription(
            PoseWithCovarianceStamped, "/localization/pose", pose, qos.QOS_EVENT
        )
        node.create_subscription(
            cm.localization_status_ros_type(),
            "/localization/status",
            status,
            qos.QOS_EVENT,
        )

    def state(self, msg):
        _, epoch, state, applied, ns, boot = msg.data
        if self.session and (
            boot != self.session[0] or (self.running and epoch != self.running[1])
        ):
            self.fault = True
        self.session = boot, epoch
        self.state_at = ns
        if state == 5:
            self.fault = True
        if state == 3 and applied:
            self.running = self.session
        if state == 0 and boot:
            if self.off_at is None:
                self.off_at = ns
        else:
            self.off_at = None

    def ready(self):
        now = time.time_ns()
        return bool(
            not self.fault
            and self.off_at
            and self.state_at - self.off_at >= 500_000_000
            and 0 <= now - self.state_at < 100_000_000
            and len(self.fixes) == 12
            and self.fixes[0] > self.off_at
            and self.fix() is not None
        )

    def fix(self):
        for stamp in reversed(self.fixes):
            if stamp in self.poses and 0 <= time.time_ns() - stamp < 100_000_000:
                v = self.poses[stamp]
                return v if all(map(math.isfinite, v)) else None


@contextmanager
def process(cmd, folder, log):
    with (folder / log).open("xb") as f:
        child = subprocess.Popen(
            cmd,
            cwd=folder,
            start_new_session=True,
            stdout=f,
            stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL,
        )
        try:
            yield child
        finally:
            # Signal only our own group. No next session until the bridge and bag are closed.
            try:
                # Non-interactive ros2 launch forwards SIGINT to each node.
                # A second SIGINT can interrupt Capture.close during shutdown.
                if cmd[:2] == ["ros2", "launch"]:
                    child.send_signal(signal.SIGINT)
                else:
                    os.killpg(child.pid, signal.SIGINT)
            except ProcessLookupError:
                pass
            try:
                child.wait(timeout=18)
            except subprocess.TimeoutExpired:
                os.killpg(child.pid, signal.SIGTERM)
                child.wait(timeout=5)
                raise RuntimeError("session shutdown timed out")
            try:
                os.killpg(child.pid, 0)
            except ProcessLookupError:
                pass
            else:
                os.killpg(child.pid, signal.SIGTERM)
                raise RuntimeError("session processes still present")
            if cmd[:2] == ["ros2", "launch"]:
                capture = folder / "fullrate" / "fullrate_capture.json"
                if not capture.exists() or not any(folder.glob("rosbag*/metadata.yaml")):
                    raise RuntimeError(f"recording did not close in {folder}")


def inspect(folder, profile, label):
    with (folder / (label + ".log")).open("xb") as f:
        subprocess.run(
            [
                sys.executable,
                "-m",
                "tools.dsd",
                "preflight",
                "--stage",
                "ground",
                "--no-upper",
                "--expected-build",
                "0x" + TAGS[profile],
            ],
            cwd=ROOT,
            stdout=f,
            stderr=subprocess.STDOUT,
            timeout=8,
            check=True,
        )


def session(args, route, seed, prior=None):
    import rclpy
    from dsd_ros2.field_map_node import rectangles
    from dsd_ros2.trajectory import ReturnHome, field_home

    folder = args.logs / (
        route
        + "_"
        + args.profile
        + "_"
        + time.strftime("%Y%m%d_%H%M%S")
        + "_"
        + uuid.uuid4().hex[:6]
    )
    folder.mkdir(parents=True, exist_ok=False)
    x, y, yaw = seed
    caps = args.caps if route != RETURN else "1.00"
    cmd = [
        "ros2",
        "launch",
        "dsd_ros2",
        "robot.launch.py",
        "sim:=false",
        "mode:=field",
        "team:=blue",
        "route:=" + route,
        "trench_speed:=" + args.speed,
        "trench_caps:=" + caps,
        "trench_corridor:=" + (args.corridor if route != RETURN else "standard"),
        "use_field_map:=true",
        "soft_map_correction:=true",
        "external_pad:=true",
        "use_monitor_api:=true",
        "bag_profile:=control",
        "fullrate_dir:=" + str(folder / "fullrate"),
        f"start_x_m:={x}",
        f"start_y_m:={y}",
        f"start_yaw_deg:={yaw}",
    ]
    print("Preparing", folder, "trench_caps=" + caps, flush=True)
    (folder / "session.json").write_text(
        json.dumps({"cmd": cmd, "trench_caps": caps, "expected": TAGS[args.profile], "prior": prior})
    )
    with ExitStack() as stack:
        node = rclpy.create_node("trench_session_watch")
        stack.callback(node.destroy_node)
        watch = Watch(node, route)
        launch = stack.enter_context(process(cmd, folder, "launch.log"))
        monitor_start = time.monotonic()

        def wait(check, timeout):
            limit = time.monotonic() + timeout
            while not check():
                rclpy.spin_once(node, timeout_sec=0.05)
                if launch.poll() is not None or watch.fault or time.monotonic() > limit:
                    raise RuntimeError("session unavailable, changed or timed out")

        wait(
            lambda: (
                time.monotonic() - monitor_start >= 9.0
                and watch.ready()
                and (folder / "fullrate/fullrate.usb").exists()
                and any(folder.glob("rosbag*/*.mcap"))
            ),
            25,
        )
        inspect(folder, args.profile, "before")
        # Discard any samples queued while the monitor was read.
        watch.fixes.clear()
        wait(watch.ready, 5)
        if prior and watch.session != prior:
            raise RuntimeError("return session changed")
        fx, fy, angle = watch.fix()
        point = complex(fx, fy)
        if args.check_only:
            print("Checked without pad", watch.session, watch.fix(), flush=True)
            return None
        if (
            abs(point - complex(x, y)) > 0.060
            or abs(math.remainder(angle - yaw, 360)) > 5
        ):
            raise RuntimeError("departure differs from seed")
        if route == RETURN:
            ReturnHome(
                "blue", map_start=(point, math.radians(angle)), field_margin=True
            )
            for l, b, r, t in rectangles()[1]:
                if math.hypot(max(l - fx, fx - r, 0), max(b - fy, fy - t, 0)) < 0.46:
                    raise RuntimeError("no turn clearance")
        elif abs(point - field_home("blue")) > 0.060:
            raise RuntimeError("not at trial home")
        if node.count_publishers("/cmd/teleop_input"):
            raise RuntimeError("another pad publisher is present")
        pad = stack.enter_context(
            process(
                [
                    "ros2",
                    "run",
                    "dsd_ros2",
                    "dsd_teleop",
                    "--ros-args",
                    "-p",
                    "multi_trial:=true",
                    "-p",
                    "manual:=false",
                ],
                folder,
                "pad.log",
            )
        )
        wait(
            lambda: (
                pad.poll() is not None
                or node.count_publishers("/cmd/teleop_input") == 1
            ),
            8,
        )
        if pad.poll() is not None:
            raise RuntimeError("pad failed to start")
        print(
            "Waiting for local neutral Options",
            route,
            watch.session,
            watch.fix(),
            flush=True,
        )
        wait(lambda: watch.result is not None or pad.poll() is not None, 300 + 60*caps.count(","))
        if not watch.result:
            raise RuntimeError("pad exited")
        print(watch.result, flush=True)
        (folder / "result.json").write_text(json.dumps(watch.result))
        if not return_requested(watch.result, watch.running, args.outbound):
            wait(
                lambda: (
                    watch.off_at is not None
                    and watch.state_at - watch.off_at >= 500_000_000
                ),
                8,
            )
            return None
        wait(watch.ready, 10)
        inspect(folder, args.profile, "after_abort")
        watch.fixes.clear()
        wait(watch.ready, 5)
        if watch.session != watch.running or not watch.ready():
            raise RuntimeError("stale abort")
        return watch.fix(), watch.session


def main():
    import rclpy
    from dsd_ros2.trajectory import field_home, parse_trench_caps

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", choices=TAGS, required=True)
    parser.add_argument("--speed", choices=["0.5", "1.0", "1.5", "2.0", "3.0"], required=True,
                        help="3.0 selects trench_four_fast, lower speeds use trench_four_smooth")
    parser.add_argument("--route", choices=[OUTBOUND, FAST], default=None,
                        help="override outbound route (default: fast for 3.0, smooth otherwise)")
    parser.add_argument("--corridor", choices=["standard", "gentle"], default="standard")
    parser.add_argument("--caps", default="1.00", help="1–5 laps, e.g. 1.00,1.20,1.20")
    parser.add_argument("--logs", type=Path, required=True)
    parser.add_argument(
        "--check-only",
        action="store_true",
        help="inspect recording and pose without starting teleop",
    )
    args = parser.parse_args()
    args.outbound = args.route or (FAST if args.speed == "3.0" else OUTBOUND)
    if args.speed == "2.0" and args.profile not in BRAKE_PROFILES:
        parser.error("2.0 m/s field brake comparison requires one of " + ", ".join(BRAKE_PROFILES))
    try:
        parse_trench_caps(args.caps, corridor=args.corridor, enabled=args.speed == "2.0" and args.outbound == OUTBOUND)
    except ValueError as exc:
        parser.error(str(exc))
    args.logs = args.logs.resolve()
    if os.environ.get("ROS_AUTOMATIC_DISCOVERY_RANGE") != "LOCALHOST":
        parser.error("use ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST")
    if not os.environ.get("ROS_DOMAIN_ID"):
        parser.error("use a dedicated ROS_DOMAIN_ID")
    rclpy.init()
    try:
        home = field_home("blue")
        recovery = session(args, args.outbound, (home.real, home.imag, 180.0))
        if recovery is not None:
            session(args, RETURN, *recovery)
    finally:
        rclpy.try_shutdown()


if __name__ == "__main__":
    main()
