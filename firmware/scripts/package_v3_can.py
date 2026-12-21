"""Package the three offline images, without publishing them as deployed."""

import argparse
import json
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tools.constants.robot_constants import CONSTANTS_HASH
from tools.firmware_v3.images import (
    CENTRAL_20261221_R12,
    DRIVE_20261221_R5,
    LOADERS,
    ODOM_20261221,
    RELEASES,
    check_image,
    digest,
    read_image,
    require,
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--central-build", type=Path, default=ROOT / "firmware/build/canonical-relay")
    args = parser.parse_args()
    source = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    for name, role, stem, version in (
        (DRIVE_20261221_R5, "drive", "drive_v3_can_g474", "20261221-r5"),
        (ODOM_20261221, "odometry", "odom_v3_can_f405", "20261221"),
        (CENTRAL_20261221_R12, "central", "central_v3_g474", "20261221-r12"),
    ):
        central = role == "central"
        build = args.central_build if central else ROOT / "firmware/build/canonical-can"
        data = (build / (stem + ".bin")).read_bytes()
        bid = (build / (stem + ".build_id")).read_text().strip()
        tag = bid[:8]
        require(check_image(role, data, int(tag, 16)) == bid, "wrong normalized fingerprint")
        folder = RELEASES / name
        if folder.exists():
            # Release metadata is tracked. Rehydrate a local ARM artifact only
            # from a byte-for-byte matching build.
            target = folder / "artifacts" / (stem + ".bin")
            if not target.exists():
                manifest = json.loads((folder / "manifest.json").read_text())
                require(digest(data) == manifest["artifacts"]["artifacts/" + stem + ".bin"]["sha256"],
                        "build differs from release")
                target.parent.mkdir(exist_ok=True)
                target.write_bytes(data)
            require(read_image(name).data == data, "new release ID required for changed bytes: " + name)
            print("reproduced", name, tag, len(data))
            continue
        key = "artifacts/" + stem + ".bin"
        m = {
            "schema_version": 1,
            "release_id": name,
            "role": role,
            "firmware_version": f"3.0.0-v3.{version}",
            "hardware_profile": {
                "central": "central-v2-stm32g474re",
                "drive": "drive-custom-g474re-dual-bank-can-maintenance-v1",
                "odometry": "odom-f405rg-v2-sector4",
            }[role],
            "purpose": "commissioning",
            "state": "offline candidate only; NOT flashed",
            "source_commit": source,
            "created_utc": datetime.now(UTC).isoformat(),
            "build_recipe": (
                "firmware/canonical/build_central_usb.sh <deps> --can-relay"
                if central
                else "firmware/canonical/build_all_arm.sh --can-apps"
            ),
            "toolchain": "arm-none-eabi-gcc 13.2.1",
            "constants_hash": f"{CONSTANTS_HASH:08x}",
            "build_id": digest(data) if central else bid,
            "normalized_sha256": bid,
            "embedded_build_tag": tag,
            "artifacts": {key: {"sha256": digest(data), "bytes": len(data)}},
            "validation": {"hardware_write": False, "motor_power": False, "motion_test": False},
        }
        if role == "odometry":
            m.update(config_version=8, wheels_hz=100)
        if central:
            peers = [read_image(release) for release in (DRIVE_20261221_R5, ODOM_20261221)]
            for peer in peers:
                require(peer.tag.to_bytes(4, "little") in data, "mixed candidate images")
            m["required_peers"] = {peer.role: peer.release for peer in peers}
        if not central:
            m.update(
                application_only=True,
                resident_loader_sha256=LOADERS[role],
                application_base="0x08040000" if role == "drive" else "0x08010000",
            )
        (folder / "artifacts").mkdir(parents=True)
        (folder / key).write_bytes(data)
        (folder / "manifest.json").write_text(json.dumps(m, indent=2) + "\n")
        (folder / "SHA256SUMS").write_text(f"{digest(data)}  {key}\n")
        read_image(name)
        print("packaged", name, tag, len(data))


if __name__ == "__main__":
    main()
