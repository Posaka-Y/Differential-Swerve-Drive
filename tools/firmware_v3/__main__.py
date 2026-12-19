"""Verify offline by default. Hardware access requires explicit target and power isolation."""

import argparse
import fcntl
import json
import os
import struct
import sys
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path

from .client import Relay
from .images import (
    CENTRAL,
    CENTRAL_R4,
    CENTRAL_R7,
    CENTRAL_R8,
    CENTRAL_R9,
    CENTRAL_R10,
    CENTRAL_R11,
    DRIVE_R2,
    DRIVE,
    LEGACY_DRIVE,
    LEGACY_ODOM,
    ODOM,
    ODOM_50HZ,
    ODOM_100HZ_R1,
    ODOM_100HZ_R2,
    ODOM_100HZ_R3,
    ODOM_100HZ_R4,
    Image,
    check_image,
    digest,
    enrollment,
    read_image,
    require,
)


def reserve(root):
    # Same persistent sequence range as the legacy JG1 subscriber on the mini PC.
    path = root / ".local/firmware/config/canable-rc-subscription-counter"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        f.seek(0)
        first = max(int(f.read() or 0) + 1, int(time.time()) + 100000)
        end = first + 100000
        require(end < 0xFFFFFFFF, "subscription counter exhausted")
        f.seek(0)
        f.truncate()
        f.write(str(end))
        f.flush()
        os.fsync(f.fileno())
    return first


def audit(robot):
    catalog = {
        name: read_image(name)
        for name in (CENTRAL_R7, CENTRAL_R4, CENTRAL_R8, CENTRAL_R9, CENTRAL_R10, CENTRAL_R11, DRIVE, DRIVE_R2,
                     ODOM_100HZ_R4, ODOM_100HZ_R3, ODOM_100HZ_R2, ODOM_100HZ_R1,
                     ODOM_50HZ, LEGACY_DRIVE, LEGACY_ODOM)
    }
    for relay, odometry in ((CENTRAL_R7, ODOM_100HZ_R3), (CENTRAL_R4, ODOM_100HZ_R2),
                            (CENTRAL_R8, ODOM_100HZ_R4), (CENTRAL_R9, ODOM_100HZ_R3),
                            (CENTRAL_R10, ODOM_100HZ_R3), (CENTRAL_R11, ODOM_100HZ_R3)):
        drive = DRIVE_R2 if relay in (CENTRAL_R10, CENTRAL_R11) else DRIVE
        other = DRIVE if relay in (CENTRAL_R10, CENTRAL_R11) else DRIVE_R2
        require(struct.pack("<I", catalog[other].tag) not in catalog[relay].data,
                "central image contains an unexpected drive tag")
        for child in (drive, odometry):
            require(
                struct.pack("<I", catalog[child].tag) in catalog[relay].data,
                "central image does not contain the expected application tag",
            )
    for other in (ODOM_50HZ, ODOM_100HZ_R1, ODOM_100HZ_R2, ODOM_100HZ_R4):
        for relay in (CENTRAL_R10, CENTRAL_R11):
            require(struct.pack("<I", catalog[other].tag) not in catalog[relay].data,
                    "central image contains an unexpected odometry tag")
    for name, image in catalog.items():
        print(f"OK {name} tag={image.tag:08x} bytes={len(image.data)} sha256={digest(image.data)[:12]}")
    if robot:
        uids = [enrollment(robot, i) for i in range(1, 5)]
        require(len(set(uids)) == 4, "duplicate enrolled unit")
        print("OK enrollments 1/2/3/4, respective loader and full archived readback")
    return catalog


def select_relay(args, catalog):
    if args.via_r10 or args.via_r11:
        peer = ODOM_100HZ_R3 if args.unit == 4 else DRIVE_R2
        require(args.action == "identify" and args.expected == catalog[peer].tag,
                "r10/r11 only support identification of drive r2 and odometry r3")
        return catalog[CENTRAL_R10 if args.via_r10 else CENTRAL_R11]
    if args.via_r8:
        require(not args.via_r4 and (
            (args.action == "identify" and args.expected ==
             catalog[ODOM_100HZ_R4 if args.unit == 4 else DRIVE].tag)
            or (args.unit == 4 and args.action == "restore-100hz-r3"
                and args.expected == catalog[ODOM_100HZ_R4].tag)
        ), "--via-r8 only supports matching identification and explicit ID 4 rollback to r3")
        return catalog[CENTRAL_R8]
    if args.action in ("install-100hz-r4", "restore-100hz-r3"):
        source = ODOM_100HZ_R3 if args.action == "install-100hz-r4" else ODOM_100HZ_R4
        require(not args.via_r4 and args.unit == 4 and args.expected == catalog[source].tag,
                "r3/r4 transition requires the preceding ID 4 tag via r7")
        return catalog[CENTRAL_R7]
    if args.action in ("install-drive-r2", "restore-drive-r1"):
        require(not args.via_r4, "drive transition requires r7")
        return catalog[CENTRAL_R7]
    if not args.via_r4:
        return catalog[CENTRAL]
    # Update the odometer first so the new central starts with its pinned
    # sensor already streaming. Never auto-detect, downgrade or touch a drive.
    previous = catalog[ODOM_100HZ_R2].tag
    require(args.unit == 4 and (
        (args.action == "identify" and args.expected in (previous, catalog[ODOM_100HZ_R3].tag))
        or (args.action == "install" and args.expected == previous)
    ), "--via-r4 only supports ID 4 r2 to r3 installation and identification")
    return catalog[CENTRAL_R4]


def local_application(unit, path):
    role = "odometry" if unit == 4 else "drive"
    data = path.read_bytes()
    require(len(data) >= 544, "truncated V3 application")
    tag, = struct.unpack_from("<I", data, 540)
    check_image(role, data, tag)
    return Image("dev-" + role, role, tag, data, False)


def select_images(args, catalog):
    unit = args.unit
    if getattr(args, "via_dev", None) and args.action in ("install", "identify"):
        # Current V3 binary need not be published. Its actual tag, UID, role,
        # geometry, idle state and boot are checked by the relay and loader.
        require(0 < args.expected <= 0xffffffff, "expected a V3 application tag")
        role = "odometry" if unit == 4 else "drive"
        expected = Image("dev-" + role, role, args.expected, b"", False)
        if args.action == "identify":
            return expected, expected
        require(args.dev_bin, "use --dev-bin for a development application")
        target = local_application(unit, args.dev_bin)
        require(args.confirm_sha256 == digest(target.data), "confirm the complete target application SHA-256")
        return expected, target
    target = catalog[ODOM if unit == 4 else DRIVE]
    old = catalog[LEGACY_ODOM if unit == 4 else LEGACY_DRIVE]
    expected = old if args.expected == old.tag else target
    if args.action in ("install-drive-r2", "restore-drive-r1"):
        require(unit in (1, 2, 3), "drive transition requires ID 1..3")
        source, dest = (DRIVE, DRIVE_R2) if args.action == "install-drive-r2" else (DRIVE_R2, DRIVE)
        expected, target = catalog[source], catalog[dest]
        require(args.expected == expected.tag, "wrong preceding drive tag")
    if unit != 4 and args.action == "identify" and args.expected == catalog[DRIVE_R2].tag:
        expected = catalog[DRIVE_R2]
    if unit == 4:
        for release in (ODOM_50HZ, ODOM_100HZ_R1, ODOM_100HZ_R2):
            if args.expected == catalog[release].tag:
                expected = catalog[release]
        if args.action in ("identify", "restore-100hz-r3") and args.expected == catalog[ODOM_100HZ_R4].tag:
            expected = catalog[ODOM_100HZ_R4]
    if args.expected is not None:
        require(expected.tag == args.expected, "expected tag not in the target's catalog")
    if args.action in ("restore", "recover-legacy", "restore-faulted-odom"):
        target = old
    if args.action == "install-100hz-r4":
        require(unit == 4 and expected.release == ODOM_100HZ_R3, "requires config8 r3 on ID4")
        target = catalog[ODOM_100HZ_R4]
    if args.action == "restore-100hz-r3":
        require(unit == 4 and expected.release == ODOM_100HZ_R4, "requires config8 r4 on ID4")
        target = catalog[ODOM_100HZ_R3]
    if args.action == "restore-100hz-r1":
        require(unit == 4 and expected.release in (ODOM, ODOM_100HZ_R2), "requires config8 r2/r3 on ID4")
        target = catalog[ODOM_100HZ_R1]
    if args.action == "restore-100hz-r2":
        require(unit == 4 and expected.release == ODOM, "requires config8 r3 on ID4")
        target = catalog[ODOM_100HZ_R2]
    if args.action == "restore-50hz":
        require(unit == 4 and expected.release in (ODOM, ODOM_100HZ_R2, ODOM_100HZ_R1), "requires config8 on ID4")
        target = catalog[ODOM_50HZ]
    if args.action == "identify":
        target = expected  # audit the queried release, never imply an upgrade
    if args.action != "identify":
        require(args.confirm_sha256 == digest(target.data), "confirm the complete target application SHA-256")
    return expected, target


def hardware(args, catalog):
    relay_tag = args.via_dev or select_relay(args, catalog).tag
    expected, target = select_images(args, catalog)
    import serial

    root = args.robot_root
    unit = args.unit
    uid = enrollment(root, unit)
    path = Path("/dev/dsd-central")
    require(
        path.resolve(strict=True).name.startswith("ttyACM"),
        "missing or unexpected persistent central port",
    )
    logs = root / ".local/firmware/deployments"
    logs.mkdir(exist_ok=True, parents=True)
    work = Path(tempfile.mkdtemp(prefix=f"v3-can-{unit}-", dir=logs))
    print(work, flush=True)
    with (work / "events.jsonl").open("x", buffering=1) as stream:

        def log(phase, **extra):
            row = dict(phase=phase, utc=datetime.now(UTC).isoformat(), **extra)
            print(json.dumps(row), file=stream)
            print(json.dumps(row), flush=True)

        log(
            "requested", action=args.action, unit=unit, release=target.release, sha256=digest(target.data) if target.data else None
        )
        # No controller, gamepad or ROS subscriptions. The MCU independently checks the coil pin.
        with serial.Serial(str(path), 115200, timeout=0.002, write_timeout=0.1, exclusive=True) as port:
            port.reset_input_buffer()
            relay = Relay(port, unit, relay_tag, reserve(root))
            try:
                relay.open()
                log("central_ready", boot=relay.boot, tag=f"{relay_tag:08x}", motor_en=0)
                if args.action == "identify":
                    result = relay.identify(expected)
                    log("identity", unit=unit, tag=f"{result.tag:08x}", boot=result.boot)
                else:
                    source = None if args.action.startswith("recover-") else expected
                    relay.install(
                        target, uid, source, log, failed_imu=args.action == "restore-faulted-odom"
                    )
            except Exception as exc:
                log("stopped", error=str(exc), retries=dict(relay.retries))
                raise
            finally:
                relay.close()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "action",
        nargs="?",
        default="verify",
        choices=(
            "verify",
            "identify",
            "install",
            "install-drive-r2",
            "restore-drive-r1",
            "install-100hz-r4",
            "restore",
            "recover-v3",
            "recover-legacy",
            "restore-faulted-odom",
            "restore-50hz",
            "restore-100hz-r1",
            "restore-100hz-r2",
            "restore-100hz-r3",
        ),
    )
    parser.add_argument(
        "--robot-root", type=Path, help="root containing the on-site .local/firmware records"
    )
    parser.add_argument("--unit", type=int, choices=range(1, 5))
    relay = parser.add_mutually_exclusive_group()
    relay.add_argument("--via-dev", type=lambda value: int(value, 16), metavar="TAG",
                       help="installed development Central build tag (hex), while power is isolated")
    relay.add_argument("--via-r4", action="store_true", help="ID 4 r2 to r3 transition via the exact r4 relay")
    relay.add_argument("--via-r11", action="store_true", help="identify r11 peers only")
    relay.add_argument("--via-r10", action="store_true", help="identify r10 peers only")
    relay.add_argument("--via-r8", action="store_true", help="identify r8 peers or restore ID 4 r3 via r8")
    parser.add_argument(
        "--motor-power-off", action="store_true", help="on-site confirmation of physical isolation"
    )
    parser.add_argument(
        "--expected", type=lambda s: int(s, 16), help="currently running application tag, hex"
    )
    parser.add_argument("--dev-bin", type=Path, help="verified V3 CAN application for install --via-dev")
    parser.add_argument("--confirm-sha256", help="explicit target application digest for a write")
    a = parser.parse_args(argv)
    if a.dev_bin and not (a.via_dev and a.action == "install"):
        parser.error("--dev-bin requires install --via-dev")
    if a.via_dev is not None and not 0 < a.via_dev <= 0xffffffff:
        parser.error("invalid development relay tag")
    if a.action != "verify":
        if a.action == "restore-faulted-odom" and a.unit != 4:
            parser.error("IMU fault recovery requires --unit 4")
        if not (a.unit and a.robot_root and a.motor_power_off):
            parser.error("hardware access needs --unit, --robot-root and --motor-power-off")
        if a.action.startswith("recover-"):
            if a.expected is not None:
                parser.error("recovery only handles a loader already waiting")
        elif not a.expected:
            parser.error("specify --expected for an application already running")
        if a.action != "identify" and not a.confirm_sha256:
            parser.error("each write needs its own --confirm-sha256")
    elif any((a.unit, a.expected, a.confirm_sha256, a.motor_power_off, a.via_r4, a.via_r8, a.via_r10, a.via_r11, a.via_dev)):
        parser.error("offline verify only accepts --robot-root")
    try:
        # A single development target requires only its own enrollment.
        catalog = {} if a.via_dev and a.action in ("install", "identify") else audit(a.robot_root)
        if a.action == "verify":
            print("Offline only. No port opened.")
        else:
            hardware(a, catalog)
    except (OSError, RuntimeError, ValueError, KeyError, ImportError) as exc:
        print(f"STOP: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
