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
    CENTRAL_DEV9,
    CENTRAL_YAW6, CENTRAL_YAW6_R6, CENTRAL_YAW6_R6_FIFO, CENTRAL_YAW6_R7, DRIVE_R6, DRIVE_R7,
    CENTRAL_YAW6_R7_FIFO_H10J4B, CENTRAL_YAW6_R8_FIFO_H10J4B, DRIVE_R8,
    DRIVE_DEV7_A,
    ODOM_DEV2,
    CENTRAL_20261221,
    CENTRAL_20261221_R2,
    CENTRAL_20261221_R3,
    DRIVE_20261221_R2,
    DRIVE_20261221_R3,
    CENTRAL_20261221_R8,
    CENTRAL_20261221_R10, CENTRAL_20261221_R11, DRIVE_20261221_R5,
    DRIVE_20261221_R4,
    DRIVE_20261221,
    ODOM_20261221,
    CENTRAL_R4,
    CENTRAL_R7,
    CENTRAL_R8,
    DRIVE,
    LEGACY_DRIVE,
    LEGACY_ODOM,
    ODOM,
    ODOM_50HZ,
    ODOM_100HZ_R1,
    ODOM_100HZ_R2,
    ODOM_100HZ_R3,
    ODOM_100HZ_R4,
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
        for name in (CENTRAL_DEV9, DRIVE_DEV7_A, ODOM_DEV2,
                     CENTRAL_20261221, CENTRAL_20261221_R2, DRIVE_20261221, ODOM_20261221,
                     CENTRAL_20261221_R3, DRIVE_20261221_R2,
                     CENTRAL_R7, CENTRAL_R4, CENTRAL_R8, DRIVE, ODOM_100HZ_R4,
                     ODOM_100HZ_R3, ODOM_100HZ_R2, ODOM_100HZ_R1,
                     ODOM_50HZ, LEGACY_DRIVE, LEGACY_ODOM)
    }
    for relay, drive, odometry in (
        (CENTRAL_R7, DRIVE, ODOM_100HZ_R3),
        (CENTRAL_R4, DRIVE, ODOM_100HZ_R2),
        (CENTRAL_R8, DRIVE, ODOM_100HZ_R4),
        (CENTRAL_20261221_R3, DRIVE_20261221_R2, ODOM_20261221),
        (CENTRAL_20261221, DRIVE_20261221, ODOM_20261221),
        (CENTRAL_20261221_R2, DRIVE_20261221, ODOM_20261221),
    ):
        for child in (drive, odometry):
            require(
                struct.pack("<I", catalog[child].tag) in catalog[relay].data,
                "central image does not contain the expected application tag",
            )
    for name, image in catalog.items():
        print(f"OK {name} tag={image.tag:08x} bytes={len(image.data)} sha256={digest(image.data)[:12]}")
    if robot:
        uids = [enrollment(robot, i) for i in range(1, 5)]
        require(len(set(uids)) == 4, "duplicate enrolled unit")
        print("OK enrollments 1/2/3/4, respective loader and full archived readback")
    return catalog


def audit_pi_pair(catalog):
    # New artifacts are materialized locally from the release manifests.
    central = read_image(CENTRAL_20261221_R8)
    drive = read_image(DRIVE_20261221_R3)
    for peer in (drive, catalog[ODOM_20261221]):
        require(struct.pack("<I", peer.tag) in central.data, "wrong low-speed PI relay peer")
    catalog.update({central.release: central, drive.release: drive})
    print(f"OK PI pair Central={central.tag:08x} Drive={drive.tag:08x}")


def audit_fullrate_pair(catalog, r11=False):
    central = read_image(CENTRAL_20261221_R11 if r11 else CENTRAL_20261221_R10)
    drive = read_image(DRIVE_20261221_R5 if r11 else DRIVE_20261221_R4)
    previous = read_image(DRIVE_20261221_R4 if r11 else DRIVE_20261221_R3)
    for peer in (drive, catalog[ODOM_20261221]):
        require(struct.pack("<I", peer.tag) in central.data, "wrong full-rate relay peer")
    catalog.update({x.release: x for x in (central, drive, previous)})
    print(f"OK full-rate pair Central={central.tag:08x} Drive={drive.tag:08x}")


def audit_yaw6_pair(catalog, *, r7=False, r8=False):
    old, new, yaw6, candidate = (read_image(name) for name in (
        (DRIVE_R7, DRIVE_R8, CENTRAL_YAW6_R7_FIFO_H10J4B, CENTRAL_YAW6_R8_FIFO_H10J4B) if r8 else
        (DRIVE_R6, DRIVE_R7, CENTRAL_YAW6_R6, CENTRAL_YAW6_R7) if r7 else
        (DRIVE_20261221_R5, DRIVE_R6, CENTRAL_YAW6, CENTRAL_YAW6_R6)))
    if r8:
        require((yaw6.tag, candidate.tag, old.tag, new.tag) ==
                (0xf8d8338b, 0x53ebb5b6, 0x487973be, 0x980fce1c), "unexpected H10J4B release pair")
    # Reject any central change beyond the two tag words.
    expected = yaw6.data
    for before, after in ((yaw6, candidate), (old, new)):
        word = struct.pack("<I", before.tag)
        require(expected.count(word) == 1, "ambiguous YAW6 tag")
        expected = expected.replace(word, struct.pack("<I", after.tag))
    require(expected == candidate.data, "unexpected YAW6 control change")
    require(struct.pack("<I", catalog[ODOM_20261221].tag) in expected, "YAW6 odometry")
    catalog.update({x.release: x for x in (old, new, yaw6, candidate)})
    if r7:
        fifo = read_image(CENTRAL_YAW6_R6_FIFO)
        catalog[fifo.release] = fifo


YAW6R7_ACTIONS = ("install-yaw6r7-r8", "restore-yaw6r7-r7", "recover-yaw6r7-r8")
YAW6R6_ACTIONS = ("install-yaw6r6-r7", "restore-yaw6r6-r6", "recover-yaw6r6-r7")
YAW6_ACTIONS = ("install-yaw6-r6", "restore-yaw6-r5", "recover-yaw6-r6")
R11_ACTIONS = ("install-20261221-r5", "restore-20261221-r4", "recover-20261221-r5")
R10_ACTIONS = ("install-20261221-r4", "restore-20261221-r3", "recover-20261221-r4")
R8_ACTIONS = ("install-20261221-r3", "restore-20261221-r2", "recover-20261221-r3")
R3_ACTIONS = ("install-20261221-r2", "restore-20261221-r1", "recover-20261221-r2")
DATED_ACTIONS = ("install-20261221", "restore-20261220", "recover-20261221")


ALL_DATED_ACTIONS = (DATED_ACTIONS + R3_ACTIONS + R8_ACTIONS + R10_ACTIONS + R11_ACTIONS
                     + YAW6_ACTIONS + YAW6R6_ACTIONS + YAW6R7_ACTIONS)


def dated_transition(args, catalog):
    dev9 = getattr(args, "via_dev9", False)
    candidate = getattr(args, "via_20261221", False)
    r2 = getattr(args, "via_20261221_r2", False)
    r3 = getattr(args, "via_20261221_r3", False)
    r8 = getattr(args, "via_20261221_r8", False)
    r11 = getattr(args, "via_20261221_r11", False)
    r10 = getattr(args, "via_20261221_r10", False)
    yaw6r6 = getattr(args, "via_yaw6r6", False)
    yaw6r6fifo = getattr(args, "via_yaw6r6fifo", False)
    yaw6 = getattr(args, "via_yaw6", False)
    yaw6r7 = getattr(args, "via_yaw6r7fifo_h10j4b", False)
    drive_relays = (r3, r8, r10, r11, yaw6, yaw6r6, yaw6r6fifo, yaw6r7)
    relays = (dev9, candidate, r2, *drive_relays)
    if not any(relays):
        require(args.action not in ALL_DATED_ACTIONS, "select a dated relay")
        return None
    require(sum(relays) == 1 and not args.via_r4 and not args.via_r8, "conflicting relays")
    if any(drive_relays):
        relay = catalog[
            CENTRAL_YAW6_R7_FIFO_H10J4B if yaw6r7 else
            CENTRAL_YAW6_R6_FIFO if yaw6r6fifo else CENTRAL_YAW6_R6 if yaw6r6 else
            CENTRAL_YAW6 if yaw6 else CENTRAL_20261221_R11 if r11 else
            CENTRAL_20261221_R10 if r10 else CENTRAL_20261221_R8 if r8 else CENTRAL_20261221_R3
        ]
        if args.unit == 4:
            odom = catalog[ODOM_20261221]
            require(args.action == "identify" and args.expected == odom.tag, "relay only identifies Odom")
            return relay, odom, odom
        require(args.unit in (1, 2, 3), "invalid drive unit")
        if yaw6r7:
            old, new = catalog[DRIVE_R7], catalog[DRIVE_R8]
            install, restore, recover = YAW6R7_ACTIONS
        elif yaw6r6 or yaw6r6fifo:
            old, new = catalog[DRIVE_R6], catalog[DRIVE_R7]
            install, restore, recover = YAW6R6_ACTIONS
        elif yaw6:
            old, new = catalog[DRIVE_20261221_R5], catalog[DRIVE_R6]
            install, restore, recover = YAW6_ACTIONS
        elif r11:
            old, new = catalog[DRIVE_20261221_R4], catalog[DRIVE_20261221_R5]
            install, restore, recover = R11_ACTIONS
        elif r10:
            old, new = catalog[DRIVE_20261221_R3], catalog[DRIVE_20261221_R4]
            install, restore, recover = R10_ACTIONS
        elif r8:
            old, new = catalog[DRIVE_20261221_R2], catalog[DRIVE_20261221_R3]
            install, restore, recover = R8_ACTIONS
        else:
            old, new = catalog[DRIVE_20261221], catalog[DRIVE_20261221_R2]
            install, restore, recover = R3_ACTIONS
    else:
        relay = catalog[CENTRAL_DEV9 if dev9 else CENTRAL_20261221_R2 if r2 else CENTRAL_20261221]
        old = catalog[ODOM_DEV2 if args.unit == 4 else DRIVE_DEV7_A]
        new = catalog[ODOM_20261221 if args.unit == 4 else DRIVE_20261221]
        install, restore, recover = DATED_ACTIONS
    if args.action == "reboot-drive":
        peer = old if any(drive_relays) and args.expected == old.tag else new
        require(args.unit in (1, 2, 3) and args.expected == peer.tag, "unexpected drive for reboot")
        return relay, peer, peer
    if args.action == "identify":
        peer = old if (dev9 or any(drive_relays)) and args.expected == old.tag else new
        require(args.expected == peer.tag, "unexpected peer for selected relay")
        return relay, peer, peer
    require(args.action in (install, restore, recover), "unsupported action for dated relay")
    source, target = {
        install: (old, new),
        restore: (new, old),
        recover: (None, new),
    }[args.action]
    require(args.expected == (source.tag if source else None), "wrong source for dated transition")
    return relay, source, target


def select_relay(args, catalog):
    transition = dated_transition(args, catalog)
    if transition:
        return transition[0]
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


def select_images(args, catalog):
    transition = dated_transition(args, catalog)
    if transition:
        _, source, target = transition
        if args.action not in ("identify", "reboot-drive"):
            require(args.confirm_sha256 == digest(target.data), "confirm the complete target application SHA-256")
        return source, target
    unit = args.unit
    target = catalog[ODOM if unit == 4 else DRIVE]
    if args.action == "reboot-drive":
        require(unit in (1, 2, 3) and args.expected == target.tag, "unexpected drive for reboot")
        return target, target
    old = catalog[LEGACY_ODOM if unit == 4 else LEGACY_DRIVE]
    expected = old if args.expected == old.tag else target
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
    central = select_relay(args, catalog)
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
            "requested", action=args.action, unit=unit, release=target.release, sha256=digest(target.data)
        )
        # No controller, gamepad or ROS subscriptions. The MCU independently checks the coil pin.
        with serial.Serial(str(path), 115200, timeout=0.002, write_timeout=0.1, exclusive=True) as port:
            port.reset_input_buffer()
            relay = Relay(port, unit, central.tag, reserve(root))
            try:
                relay.open()
                log("central_ready", boot=relay.boot, tag=f"{central.tag:08x}", motor_en=0)
                if args.action == "identify":
                    result = relay.identify(expected)
                    log("identity", unit=unit, tag=f"{result.tag:08x}", boot=result.boot)
                elif args.action == "reboot-drive":
                    relay.reboot_drive(expected, uid, log)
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
            *ALL_DATED_ACTIONS,
            "verify",
            "identify",
            "reboot-drive",
            "install",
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
    relay.add_argument("--via-yaw6r7fifo-h10j4b", action="store_true")
    relay.add_argument("--via-yaw6r6", action="store_true")
    relay.add_argument("--via-yaw6r6fifo", action="store_true")
    relay.add_argument("--via-yaw6", action="store_true")
    relay.add_argument("--via-dev9", action="store_true")
    relay.add_argument("--via-20261221", action="store_true")
    relay.add_argument("--via-20261221-r2", action="store_true")
    relay.add_argument("--via-20261221-r11", action="store_true")
    relay.add_argument("--via-20261221-r10", action="store_true")
    relay.add_argument("--via-20261221-r8", action="store_true")
    relay.add_argument("--via-20261221-r3", action="store_true")
    relay.add_argument("--via-r4", action="store_true", help="ID 4 r2 to r3 transition via the exact r4 relay")
    relay.add_argument("--via-r8", action="store_true", help="identify r8 peers or restore ID 4 r3 via r8")
    parser.add_argument(
        "--motor-power-off", action="store_true", help="on-site confirmation of physical isolation"
    )
    parser.add_argument(
        "--expected", type=lambda s: int(s, 16), help="currently running application tag, hex"
    )
    parser.add_argument("--confirm-sha256", help="explicit target application digest for a write")
    a = parser.parse_args(argv)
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
        if a.action == "reboot-drive":
            if a.unit not in (1, 2, 3):
                parser.error("reboot-drive requires --unit 1, 2 or 3")
            if a.confirm_sha256 is not None:
                parser.error("reboot-drive does not accept --confirm-sha256")
        elif a.action != "identify" and not a.confirm_sha256:
            parser.error("each write needs its own --confirm-sha256")
    elif any((a.unit, a.expected, a.confirm_sha256, a.motor_power_off)) or any(
        value for key, value in vars(a).items() if key.startswith("via_")
    ):
        parser.error("offline verify only accepts --robot-root")
    try:
        catalog = audit(a.robot_root)
        if a.via_yaw6r7fifo_h10j4b:
            audit_yaw6_pair(catalog, r8=True)
        elif a.via_yaw6 or a.via_yaw6r6 or a.via_yaw6r6fifo:
            audit_yaw6_pair(catalog, r7=(a.via_yaw6r6 or a.via_yaw6r6fifo))
        if a.via_20261221_r10 or a.via_20261221_r11:
            audit_fullrate_pair(catalog, a.via_20261221_r11)
        if a.via_20261221_r8:
            audit_pi_pair(catalog)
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
