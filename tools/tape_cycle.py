"""One supervised 800 mm out-and-back, with independent cross and scan logging."""

import csv
import json
import math
import os
import signal
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path

from tools.dev_drive import DRIVE, Calibration, Session, controls, find_dualsense
from tools.dev_polarity import BASE, cache_key, mask_of
from tools.link import dsd_link as wire
from tools.linux.drive_polarity_probe import load_cache

DISTANCE = 0.8
SPEED = 30 * math.tau * DRIVE["wheel_radius_m"] / 60.0
ACCEL = 0.25
RAMP = SPEED / ACCEL
COAST = 0.15  # seconds of travel measured after commanding zero on 2026-12-20
CREEP = 0.05
APPROACH_GAIN = 2.5
APPROACH = 2.0
LEG = DISTANCE / SPEED + RAMP
REST = 3.0


def profile(t):
    t = max(0.0, min(t, LEG))
    edge = min(t, LEG - t)
    speed = SPEED * min(1.0, edge / RAMP)
    pos = 0.5 * speed * edge if edge < RAMP else SPEED * (edge - 0.5 * RAMP)
    return (pos if t <= LEG / 2 else DISTANCE - pos), speed


def relative(origin, pose):
    dx, dy = pose[1] - origin[1], pose[2] - origin[2]
    c, s = math.cos(origin[3]), math.sin(origin[3])
    return (
        dx * c + dy * s,
        dy * c - dx * s,
        math.degrees(math.remainder(pose[3] - origin[3], math.tau)),
    )


class Plan:
    def __init__(self):
        self.phase = "start"
        self.origin = self.since = self.arrival = self.last = None
        self.windows = {}
        self.leg_stops = {}
        self.target = 0.0
        self.done = False

    def update(self, t, pose, wheels):
        if self.done or self.last is not None and not 0 < t - self.last < 0.1:
            raise RuntimeError("制御周期または試験状態が不正")
        self.last = t
        if not all(map(math.isfinite, (*pose, *wheels))):
            raise RuntimeError("測位または輪速が不正")
        if self.origin is None:
            self.origin = pose
        x, y, yaw = relative(self.origin, pose)
        if abs(yaw) > 10 or abs(y) > 0.15:
            raise RuntimeError("方位または横ずれ上限")
        if self.phase in ("out", "back"):
            elapsed = t - self.since
            distance, v = profile(elapsed)
            direction = 1 if self.phase == "out" else -1
            self.target = distance if direction > 0 else DISTANCE - distance
            if math.hypot(x - self.target, y) > 0.15:
                raise RuntimeError("予定経路との偏差が150 mm超")
            goal = DISTANCE if direction > 0 else 0.0
            remaining = direction * (goal - x)
            # Project body velocity onto the start frame's x axis.
            angle = math.radians(yaw)
            vx = pose[4] * math.cos(angle) - pose[5] * math.sin(angle)
            left = remaining - COAST * max(0.0, direction * vx)
            timeout = elapsed >= LEG + APPROACH
            if left > 0 and not timeout:
                if elapsed < LEG - RAMP:
                    v += 2 * direction * (self.target - x)
                else:
                    v = max(min(CREEP, SPEED), APPROACH_GAIN * left)
                limit = math.sqrt(2 * ACCEL * left) + 0.03
                return direction * max(0.0, min(SPEED, v, limit))

            # Transition once, even if the next velocity sample drops to zero.
            self.leg_stops[self.phase] = {
                "t": t,
                "remaining_m": remaining,
                "vx_m_s": vx,
                "timeout": timeout and left > 0,
            }
            self.phase = "turn" if direction > 0 else "home"
            self.arrival = t
            self.since = None
        still = (
            math.hypot(*pose[4:6]) < 0.01
            and abs(pose[6]) < 0.02
            and max(map(abs, wheels)) < 3
        )
        if not still:
            if self.arrival is None or t - self.arrival > 1.5:
                raise RuntimeError("静止を確認できません")
            self.since = None
            return 0.0
        if self.since is None:
            self.since = t
        if t - self.since >= REST:
            self.windows[self.phase] = [self.since + 0.5, t - 0.1]
            if self.phase == "home":
                self.done = True
            elif self.phase == "turn" and abs(x - DISTANCE) > 0.05:
                raise RuntimeError("折返し位置差が50 mm超")
            else:
                self.phase = "out" if self.phase == "start" else "back"
                self.since = t
        return 0.0


@contextmanager
def sensors(folder, root):
    ros = root / ".local/ros2"
    env = dict(
        os.environ,
        ROS_DOMAIN_ID="105",
        ROS_AUTOMATIC_DISCOVERY_RANGE="LOCALHOST",
        DSD_URG_DRIVER=str(ros / "ws/install/urg_node2/lib/urg_node2/urg_node2_node"),
    )
    procs = []
    try:
        for name, cmd in [
            (
                "lidar",
                [str(ros / "run"), "python", "tools/vision/tape_lidar.py", str(folder)],
            ),
            (
                "cam",
                [
                    sys.executable,
                    "tools/vision/tape_baseline.py",
                    "record",
                    "--out",
                    str(folder / "cam"),
                    "--device",
                    str(int(Path("/dev/dsd-camera").resolve(strict=True).name[5:])),
                    "--tape-width-mm",
                    "12",
                    "--save-every-s",
                    "1",
                ],
            ),
        ]:
            with (folder / (name + ".log")).open("x") as f:
                procs.append(
                    subprocess.Popen(
                        cmd,
                        env=env,
                        stdout=f,
                        stderr=subprocess.STDOUT,
                        stdin=subprocess.DEVNULL,
                        start_new_session=True,
                    )
                )

        paths = (folder / "cam/tape_baseline.csv", folder / "lidar-raw.jsonl")

        def check():
            if any(p.poll() is not None for p in procs):
                raise RuntimeError("カメラまたはLiDAR収録終了")
            if any(
                time.time() - p.stat().st_mtime > gap
                for p, gap in zip(paths, (1.8, 0.35))
            ):
                raise RuntimeError("センサー収録途絶")

        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            if all(p.exists() and p.stat().st_size > 2000 for p in paths):
                with paths[0].open() as f:
                    rows = list(csv.DictReader(f))
                if len(rows) >= 30 and paths[1].stat().st_size > 150000:
                    check()
                    if (
                        sum(
                            r["detected"] == "1" and r["cross_detected"] == "1"
                            for r in rows[-30:]
                        )
                        < 20
                    ):
                        raise RuntimeError("開始位置で十字が見えません")
                    break
            if any(p.poll() is not None for p in procs):
                raise RuntimeError("センサー起動失敗")
            time.sleep(0.1)
        else:
            raise RuntimeError("センサー準備時間超過")
        print("12 mm十字・LiDAR収録中", flush=True)
        yield check
    finally:
        for p in procs:
            if p.poll() is None:
                p.send_signal(signal.SIGINT)
        for p in procs:
            try:
                p.wait(timeout=4)
            except subprocess.TimeoutExpired:
                os.killpg(p.pid, signal.SIGTERM)
                p.wait(timeout=3)


def receive(s, port, start):
    t = time.monotonic()
    now = int((t - start) * 1000)
    s.receive(now, port.read(4096))
    return t, now


def safe_stop(s, port, start):
    port.write(s.frame(wire.MODE_REQ, wire.STOP, 1))
    last = s.odometry[0] if s.odometry else -1
    deadline = time.monotonic() + 3
    while time.monotonic() < deadline:
        _, now = receive(s, port, start)
        if (
            s.state
            and s.state[0] == 0
            and s.state[2] == 0
            and s.odometry[0] > last
            and s.status
            and s.status[0] > last
            and now - s.drive_at < 100
            and not any(v & 1 for v in s.status[13:16])
        ):
            return True
        time.sleep(0.002)
    return False


def execute(folder, check):
    import serial

    plan = Plan()
    result = {
        "distance_m": DISTANCE,
        "speed_mps": SPEED,
        "windows": plan.windows,
        "leg_stops": plan.leg_stops,
        "completed": False,
        "off": False,
    }
    start = time.monotonic()
    with (
        (folder / "samples.jsonl").open("x", buffering=1) as log,
        serial.Serial(
            "/dev/dsd-central", 115200, timeout=0, write_timeout=0.02, exclusive=True
        ) as port,
    ):

        def emit(event):
            print(json.dumps(dict(t=time.monotonic(), **event)), file=log)

        cal = Calibration(emit=emit)
        s = Session(SPEED, cal)
        pad = find_dualsense()
        if pad is None:
            raise RuntimeError("DualSense未接続")
        next_poll = start
        phase = None
        mask = None
        pressed = ready = held = previous_options = False
        try:
            while not plan.done:
                t, now = receive(s, port, start)
                if t < next_poll:
                    time.sleep(0.001)
                    continue
                next_poll = t + 0.020
                check()
                reading = controls(pad)
                if reading is None or reading[2] or any(reading[3]):
                    raise RuntimeError("操作中止または入力異常")
                options, r1, _, _ = reading
                if now > 180000:
                    raise RuntimeError("試験時間超過")
                speed = 0.0
                if now >= 3000:
                    if (
                        not s.boot
                        or not s.state
                        or now - s.last_rx >= 100
                        or not s.status
                        or now - s.drive_at >= 100
                        or s.peer_mask != 15
                        or s.state[3]
                        or not s.imu_odom_raw
                        or now - s.imu_at >= 100
                        or s.imu_odom_raw[-1] & 5 != 5
                        or any(s.status[16:19])
                    ):
                        raise RuntimeError("中央・測位・駆動の状態不成立")
                    if mask is None:
                        key = cache_key(s, cal.boot_id)
                        flips = load_cache(cal.path, key, BASE)
                        if flips is None or options or r1 or s.state[0] != 0:
                            raise RuntimeError(
                                "校正結果または開始時の中立・OFFを確認できません"
                            )
                        mask = mask_of(flips)
                        result.update(mask=mask, boot=s.boot)
                        print("中立でOptionsを1回。R1はまだ離す", flush=True)
                    if pressed and options and not previous_options:
                        raise RuntimeError("Options再押下")
                    previous_options = options
                    if options and not pressed:
                        pressed = True
                        pressed_at = t
                    if pressed and not ready and t - pressed_at > 6:
                        raise RuntimeError("始動期限")
                    if s.state[0] in (4, 5) or ready and s.state[0] not in (2, 3):
                        raise RuntimeError("中央停止")
                    if not ready and cal.phase == "MANUAL" and s.state[0] == 2:
                        if not pressed or cal.ack_mask != mask:
                            raise RuntimeError("校正応答不一致")
                        ready = True
                        print(
                            "準備完了。中立でR1保持。3秒静止後に前進、3秒停止後に自動後退",
                            flush=True,
                        )
                    if held and (not r1 or options):
                        raise RuntimeError("R1解放またはOptions再押下")
                    if r1 and ready:
                        held = True
                        speed = plan.update(t, s.odometry, s.status[4:7])
                        if phase != plan.phase:
                            phase = plan.phase
                            print("区間", phase, flush=True)
                    elif r1:
                        raise RuntimeError("開始前のR1")
                elif r1 or options:
                    raise RuntimeError("点検中の操作")
                if held and cal.phase != "MANUAL":
                    raise RuntimeError("運転セッションの変化")
                demand = (
                    (options, r1, reading[2], (speed / SPEED, 0.0, 0.0))
                    if held
                    else reading
                )
                packet = s.poll(now, demand)
                if held and time.monotonic() - t >= 0.045:
                    raise RuntimeError("指令の有効時間超過")
                if packet:
                    port.write(packet)
                print(
                    json.dumps(
                        {
                            "t": t,
                            "phase": phase,
                            "x_ref": plan.target,
                            "v_ref": speed,
                            "odometry": s.odometry,
                            "drive": s.status,
                            "state": s.state,
                            "imu_odom_raw": s.imu_odom_raw,
                            "input": reading,
                            "drops": s.decoder.drops,
                        },
                        allow_nan=False,
                    ),
                    file=log,
                )
            result["completed"] = True
        except (RuntimeError, OSError, ValueError, KeyboardInterrupt) as e:
            result["error"] = str(e) or type(e).__name__
        finally:
            try:
                result["off"] = safe_stop(s, port, start)
            finally:
                pad.close()
                (folder / "result.json").write_text(
                    json.dumps(result, indent=2, ensure_ascii=False)
                )
                print(result, flush=True)
    return result


def main():
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--robot-root", type=Path, required=True)
    parser.add_argument(
        "--execute",
        action="store_true",
        help="実機の開始待ちに入る。省略時はセンサーのみ",
    )
    args = parser.parse_args()
    folder = Path(
        tempfile.mkdtemp(
            prefix="cross-cycle-", dir=args.robot_root / ".local/firmware/tests"
        )
    )
    print("記録", folder, flush=True)
    with sensors(folder, args.robot_root) as check:
        if args.execute:
            result = execute(folder, check)
            if not result["completed"] or not result["off"]:
                return 1
        else:
            time.sleep(4)
            check()
    from tools.vision.cross_score import check as compare
    from tools.vision.cross_score import score

    report = score(folder) if args.execute else compare(folder)
    print(json.dumps(report, ensure_ascii=False, allow_nan=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
