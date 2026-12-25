"""Offline verification of the OB field images and local loader enrollment records."""

import hashlib
import json
import struct
from dataclasses import dataclass
from pathlib import Path

from tools.constants.robot_constants import CONSTANTS_HASH

RELEASES = Path(__file__).resolve().parents[2] / "firmware/releases"
CENTRAL_R4 = "central-v3-can-relay-20261219-r4"
CENTRAL_R5 = "central-v3-can-relay-20261219-r5"
CENTRAL_R6 = "central-v3-can-relay-20261219-r6"
CENTRAL_R7 = "central-v3-can-relay-20261219-r7"
CENTRAL_R8 = "central-v3-can-relay-20261219-r8"
DRIVE = "drive-v3-can-20261219"
ODOM_100HZ_R4 = "odom-v3-can-100hz-20261219-r4"
ODOM_100HZ_R3 = "odom-v3-can-100hz-20261219-r3"
ODOM_100HZ_R2 = "odom-v3-can-100hz-20261219-r2"
ODOM_100HZ_R1 = "odom-v3-can-100hz-20261219"
ODOM_50HZ = "odom-v3-can-20261219"
CENTRAL_DEV9 = "central-v3-dev9-fullrate-20261220"
DRIVE_DEV7_A = "drive-v3-dev7-guard-a-20261220"
ODOM_DEV2 = "odometry-v3-dev2-20261220"
CENTRAL_20261221 = "central-v3-can-relay-20261221"
CENTRAL_20261221_R2 = "central-v3-can-relay-20261221-r2"
CENTRAL_20261221_R3 = "central-v3-can-relay-20261221-r3"
CENTRAL_20261221_R4 = "central-v3-can-relay-20261221-r4"
CENTRAL_20261221_R5 = "central-v3-can-relay-20261221-r5"
CENTRAL_20261221_R6 = "central-v3-can-relay-20261221-r6"
CENTRAL_20261221_R7 = "central-v3-can-relay-20261221-r7"
CENTRAL_20261221_R8 = "central-v3-can-relay-20261221-r8"
CENTRAL_20261221_R9 = "central-v3-can-relay-20261221-r9"
CENTRAL_20261221_R10 = "central-v3-can-relay-20261221-r10"
CENTRAL_20261221_R11 = "central-v3-can-relay-20261221-r11"
CENTRAL_20261221_R12 = "central-v3-can-relay-20261221-r12"
DRIVE_20261221 = "drive-v3-can-20261221"
DRIVE_20261221_R2 = "drive-v3-can-20261221-r2"
DRIVE_20261221_R3 = "drive-v3-can-20261221-r3"
DRIVE_20261221_R4 = "drive-v3-can-20261221-r4"
CENTRAL_YAW6 = "central-v3-can-relay-20261223-yaw6"
CENTRAL_YAW6_R6 = "central-v3-can-relay-20261223-yaw6r6"
CENTRAL_YAW6_R6_TX = "central-v3-can-relay-20261224-yaw6r6tx"
CENTRAL_YAW6_R6_FIFO = "central-v3-can-relay-20261224-yaw6r6fifo"
DRIVE_R6 = "drive-v3-can-20261223-r6"
CENTRAL_YAW6_R7 = "central-v3-can-relay-20261224-yaw6r7"
CENTRAL_YAW6_R7_FIFO = "central-v3-can-relay-20261225-yaw6r7fifo"
CENTRAL_YAW6_R7_FIFO_H10 = "central-v3-can-relay-20261225-yaw6r7fifo-h10"
CENTRAL_YAW6_R7_FIFO_H10J4 = "central-v3-can-relay-20261225-yaw6r7fifo-h10j4"
CENTRAL_YAW6_R7_FIFO_H10J4B = "central-v3-can-relay-20261225-yaw6r7fifo-h10j4b"
DRIVE_R7 = "drive-v3-can-20261224-r7"
CENTRAL_YAW6_R8_FIFO_H10J4B = "central-v3-can-relay-20261225-yaw6r8fifo-h10j4b"
DRIVE_R8 = "drive-v3-can-20261225-r8"
DRIVE_20261221_R5 = "drive-v3-can-20261221-r5"
ODOM_20261221 = "odom-v3-can-20261221"
# Deployed pair. Building or verifying a candidate never changes this choice.
CENTRAL, ODOM = CENTRAL_R7, ODOM_100HZ_R3
LEGACY_DRIVE = "drive-can-maintenance-dev16"
LEGACY_ODOM = "odom-can-dev14"
# Only the application bytes may enter UPD1. Loader files are evidence for enrollment.
LOADERS = {
    "drive": "0b08ab31b73927f07bb43960d77d7e9865684f228141cb296f2e71bc23af8543",
    "odometry": "209d835ed21190f8a0a52337da5264b3a155a10955dbb4203a5b359738619546",
}
LEGACY = {
    "drive": (0xCBC11E52, "3904b53f724ccc0e077e57928bfb489a846c75f5f765c3b83c30f3f66df4a683"),
    "odometry": (0x378CF82F, "1c6d3cd81259c7b83c8fa3f160ff55f8fa6f52bfcd11c3a6f51af2cc6d92b6ff"),
}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


@dataclass(frozen=True)
class Image:
    release: str
    role: str
    tag: int
    data: bytes
    legacy: bool


def read_file(folder, manifest, name):
    key = "artifacts/" + name
    data = (folder / key).read_bytes()
    meta = manifest["artifacts"][key]
    require(len(data) == meta["bytes"] and digest(data) == meta["sha256"], f"{name} checksum or length")
    return data


def check_image(role, data, tag, legacy=False):
    require(role in ("central", "drive", "odometry") and 0 < tag <= 0xFFFFFFFF, "unknown role or tag")
    drive = role == "drive"
    central = role == "central"
    base = 0x08000000 if central else (0x08040000 if drive else 0x08010000)
    require(0x220 <= len(data) <= (0x7E800 if central else 65536), "image size outside application")
    sp, reset = struct.unpack_from("<II", data)
    require(sp == (0x20020000 if role == "odometry" else 0x20018000), "wrong initial stack")
    start = 0 if central else (0x210 if legacy else 0x220)
    require(
        reset & 1 and base + start <= reset - 1 < base + len(data), "invalid Thumb reset vector or slot"
    )
    if central:
        require(b"DSD Central V3" in data, "missing USB CDC")
    else:
        marker = b"DSD-G474RE-RC-V1" if drive else b"DSD-F405-ODOM-V1"
        require(data[512:528] == marker, "wrong loader marker")
    if legacy:
        require((tag, digest(data)) == LEGACY[role], "not a recorded legacy image")
        return
    if central:
        word = struct.pack("<I", tag)
        require(data.count(word) == 1, "central tag missing or ambiguous")
        normalized = data.replace(word, bytes(4))
    else:
        expected = (b"DSD3", 1 if drive else 4, CONSTANTS_HASH, tag)
        require(struct.unpack_from("<4sIII", data, 528) == expected, "wrong role, constants or tag")
        normalized = data[:540] + bytes(4) + data[544:]
    fingerprint = digest(normalized)
    require(int(fingerprint[:8], 16) == tag, "normalized build fingerprint mismatch")
    return fingerprint


def read_image(name, root=RELEASES):
    profiles = {
        CENTRAL_R4: ("central", "central_v3_g474.bin"),
        CENTRAL_R5: ("central", "central_v3_g474.bin"),
        CENTRAL_R6: ("central", "central_v3_g474.bin"),
        CENTRAL_R7: ("central", "central_v3_g474.bin"),
        CENTRAL_R8: ("central", "central_v3_g474.bin"),
        CENTRAL_20261221: ("central", "central_v3_g474.bin"),
        CENTRAL_20261221_R2: ("central", "central_v3_g474.bin"),
        CENTRAL_20261221_R3: ("central", "central_v3_g474.bin"),
        CENTRAL_20261221_R4: ("central", "central_v3_g474.bin"),
        CENTRAL_20261221_R5: ("central", "central_v3_g474.bin"),
        CENTRAL_20261221_R6: ("central", "central_v3_g474.bin"),
        CENTRAL_20261221_R7: ("central", "central_v3_g474.bin"),
        CENTRAL_20261221_R8: ("central", "central_v3_g474.bin"),
        CENTRAL_20261221_R9: ("central", "central_v3_g474.bin"),
        CENTRAL_20261221_R10: ("central", "central_v3_g474.bin"),
        CENTRAL_20261221_R11: ("central", "central_v3_g474.bin"),
        CENTRAL_20261221_R12: ("central", "central_v3_g474.bin"),
        CENTRAL_DEV9: ("central", "central_v3_g474.bin"),
        DRIVE: ("drive", "drive_v3_can_g474.bin"),
        DRIVE_20261221: ("drive", "drive_v3_can_g474.bin"),
        DRIVE_20261221_R2: ("drive", "drive_v3_can_g474.bin"),
        DRIVE_20261221_R3: ("drive", "drive_v3_can_g474.bin"),
        DRIVE_20261221_R4: ("drive", "drive_v3_can_g474.bin"),
        DRIVE_20261221_R5: ("drive", "drive_v3_can_g474.bin"),
        DRIVE_DEV7_A: ("drive", "drive_v3_can_g474.bin"),
        ODOM_100HZ_R4: ("odometry", "odom_v3_can_f405.bin"),
        ODOM_20261221: ("odometry", "odom_v3_can_f405.bin"),
        ODOM_DEV2: ("odometry", "odom_v3_can_f405.bin"),
        ODOM_100HZ_R3: ("odometry", "odom_v3_can_f405.bin"),
        ODOM_100HZ_R2: ("odometry", "odom_v3_can_f405.bin"),
        ODOM_100HZ_R1: ("odometry", "odom_v3_can_f405.bin"),
        ODOM_50HZ: ("odometry", "odom_v3_can_f405.bin"),
        LEGACY_DRIVE: ("drive", "drive_rc_g474.bin"),
        LEGACY_ODOM: ("odometry", "odom_can_f405.bin"),
    }
    role_files = {
        "central": "central_v3_g474.bin",
        "drive": "drive_v3_can_g474.bin",
        "odometry": "odom_v3_can_f405.bin",
    }
    folder = root / name
    m = json.loads((folder / "manifest.json").read_text())
    if name in profiles:
        role, file = profiles[name]
    else:
        role = m["role"]
        require(role in role_files, f"unsupported release role: {role}")
        file = role_files[role]
    require((m["release_id"], m["role"]) == (name, role), "release identity")
    legacy = name in (LEGACY_DRIVE, LEGACY_ODOM)
    raw = read_file(folder, m, file)
    tag = int(m["embedded_build_tag"], 16)
    fingerprint = check_image(role, raw, tag, legacy)
    if legacy:
        loader = read_file(folder, m, "drive_boot_g474.bin" if role == "drive" else "odom_boot_f405.bin")
        require(digest(loader) == LOADERS[role], "unexpected reference loader")
    else:
        require(
            m["constants_hash"] == f"{CONSTANTS_HASH:08x}" and m["normalized_sha256"] == fingerprint,
            "manifest fingerprint",
        )
        if name == ODOM_DEV2:
            # This deployed manifest predates the explicit loader fields.
            require(m["hardware_profile"] == "odom-f405rg-v2-sector4", "wrong DEV2 profile")
        elif role != "central":
            require(
                m["application_only"] is True and m["resident_loader_sha256"] == LOADERS[role],
                "wrong loader profile",
            )
    if legacy:
        require(m["build_id"][:8] == m["embedded_build_tag"], "legacy build tag mismatch")
    else:
        require(m["build_id"] == (digest(raw) if role == "central" else fingerprint), "wrong build ID")
    return Image(name, role, tag, raw, legacy)


def read_current_release_ids(root=None):
    """Return deployed (central, drive, odometry) release IDs from CURRENT.json."""
    index = json.loads(((root or RELEASES) / "CURRENT.json").read_text())
    roles = index["roles"]
    return (
        roles["central"]["release_id"],
        roles["drive"]["release_id"],
        roles["odometry"]["release_id"],
    )


R10_TAG = 0x23bc4eee
R11_TAG = 0xe70bf3c6
PRE_FULLRATE = {
    CENTRAL_R4, CENTRAL_R5, CENTRAL_R6, CENTRAL_R7, CENTRAL_R8, CENTRAL_DEV9,
    CENTRAL_20261221, CENTRAL_20261221_R2, CENTRAL_20261221_R3, CENTRAL_20261221_R4,
    CENTRAL_20261221_R5, CENTRAL_20261221_R6, CENTRAL_20261221_R7,
    CENTRAL_20261221_R8, CENTRAL_20261221_R9,
}


def candidate_central(build=RELEASES.parent / "build/canonical-relay"):
    data = (build / "central_v3_g474.bin").read_bytes()
    symbols = (build / "central_v3_g474.symbols").read_text().splitlines()
    tag, = (int(line.split()[0], 16) for line in symbols if line.endswith(" __v3_tag"))
    require(any(line.endswith(" usb_trace_write") for line in symbols), "missing USB trace support")
    check_image("central", data, tag)
    return Image("local-candidate", "central", tag, data, False)


def release_tag(name, role):
    """Identity for feedback only. Flash/update still requires a verified BIN."""
    try:
        image = read_image(name, RELEASES)
    except FileNotFoundError:
        manifest = json.loads((RELEASES / name / "manifest.json").read_text())
        require((manifest["release_id"], manifest["role"]) == (name, role), "release identity")
        tag = manifest["embedded_build_tag"]
        require(isinstance(tag, str) and len(tag) == 8 and
                all(c in "0123456789abcdefABCDEF" for c in tag), "embedded build tag")
        return int(tag, 16)
    require(image.role == role, "release role")
    return image.tag


# Preserve previously supported sessions even without a deployment index.
KNOWN_PEERS = {
    R10_TAG: ("6c84ad27", "e081dc9c"),
    R11_TAG: ("c4144fb8", "e081dc9c"),
    0xa51f4fca: ("c4144fb8", "e081dc9c"),
    # Fullrate-compatible preview candidates, not deployed release IDs.
    0x8a5cfc23: ("c4144fb8", "e081dc9c"),
    0xd907aa09: ("c4144fb8", "e081dc9c"),
    0x6c341bc2: ("df06af88", "e081dc9c"),
    0x5d8efb4a: ("df06af88", "e081dc9c"),
    0x7f64ec67: ("df06af88", "e081dc9c"),
    0x9af64f34: ("487973be", "e081dc9c"),
    0x7eb7cb37: ("487973be", "e081dc9c"),
    0x34fda41c: ("487973be", "e081dc9c"),
    0x96a79b99: ("487973be", "e081dc9c"),
    0xf8d8338b: ("487973be", "e081dc9c"),
    0x53ebb5b6: ("980fce1c", "e081dc9c"),
    0x165e5bc5: ("c4144fb8", "e081dc9c"),
    0xd8e81b2b: ("c4144fb8", "e081dc9c"),
}


def expected_tags():
    tags = KNOWN_PEERS.copy()
    try:
        central, drive, odom = read_current_release_ids()
        tags[release_tag(central, "central")] = (
            f"{release_tag(drive, 'drive'):08x}", f"{release_tag(odom, 'odometry'):08x}")
    except (OSError, ValueError, KeyError):
        pass
    try:
        tags.setdefault(candidate_central().tag, tags[R11_TAG])
    except (OSError, ValueError):
        pass
    return tags


def fullrate_tags():
    tags = set(KNOWN_PEERS)
    try:
        central = read_current_release_ids()[0]
        if central not in PRE_FULLRATE:
            tags.add(release_tag(central, "central"))
    except (OSError, ValueError, KeyError):
        pass
    try:
        tags.add(candidate_central().tag)
    except (OSError, ValueError):
        pass
    return tags


def enrollment(robot, unit):
    """No UID argument or console output. Check one enrollment against the full SWD readback."""
    require(unit in (1, 2, 3, 4), "unknown unit")
    root = Path(robot) / ".local/firmware"
    drive = unit <= 3
    if drive:
        records = []
        for p in (root / "deployments").glob("swd-can-*/record.json"):
            m = json.loads(p.read_text())
            if m.get("dip") == unit and m.get("status") == "loader_verified":
                records.append(p)
        require(len(records) == 1, f"expected exactly one verified drive ID {unit} enrollment")
        path = records[0]
    else:
        path = root / "can-update-display-20261213/records/odom/record.json"
    meta = json.loads(path.read_text())
    if drive:
        require(meta["release"] == LEGACY_DRIVE, "drive enrollment release")
    else:
        require(meta["phase"] == "install_verified", "ODOM installation not verified")
    uid = (path.parent / "uid.bin").read_bytes()
    require(
        len(uid) == 12 and uid not in (bytes(12), b"\xff" * 12) and uid.hex() == meta["uid"],
        "invalid UID record",
    )
    after = (path.parent / "after.bin").read_bytes()
    role = "drive" if drive else "odometry"
    require(
        len(after) == (512 if drive else 1024) * 1024 and digest(after) == meta["after_sha256"],
        "enrollment full-flash readback mismatch",
    )
    expected_size = 4344 if drive else 4916
    require(
        meta["loader_sha256"] == digest(after[:expected_size]) == LOADERS[role],
        "enrollment does not match installed loader",
    )
    return uid
