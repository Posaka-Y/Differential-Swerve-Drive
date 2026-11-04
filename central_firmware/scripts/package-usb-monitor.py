"""Snapshot an immutable output-disabled Teensy monitor candidate; no hardware I/O."""
from pathlib import Path
from datetime import datetime, timezone
import argparse
import hashlib
import json
import re
import shutil
import subprocess

root = Path(__file__).resolve().parents[2]
sha = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--environment", choices=("central_usb_monitor", "central_usb_monitor_can2"), default="central_usb_monitor")
    args = parser.parse_args()
    build = root / "central_firmware/build/pio" / args.environment
    sensor_bus = 2 if args.environment.endswith("can2") else 1
    tag = (build / "monitor_build_id.txt").read_text().strip()
    hashes = json.loads((build / "monitor_source_hashes.json").read_text())
    for name, value in hashes.items():
        assert sha(root / name) == value, f"Rebuild required: {name}"
    text = (root / "central_firmware/bringup/usb_monitor_main.cpp").read_text(encoding="utf-8")
    version = re.search(r'central-usb-monitor-([0-9]+\.[0-9]+\.[0-9]+-dev\.[0-9]+)', text).group(1)
    dest = root / f"output/firmware/releases/central-usb-monitor-{version}"
    if dest.exists():
        raise SystemExit("Release exists; refusing overwrite")
    artifacts = {}
    for ext in ("elf", "hex"):
        p = build / f"firmware.{ext}"
        q = dest / f"artifacts/central_usb_monitor_{version}_{tag[:8]}.{ext}"
        q.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(p, q)
        artifacts[q.relative_to(dest).as_posix()] = dict(sha256=sha(q), bytes=q.stat().st_size)
    snapshots = dict(hashes)
    for name in ("central_firmware/scripts/package-usb-monitor.py", "tools/usb/teensy_monitor.py",
                 "docs/communication/MINIPC_USB_CONTROL_V1.md"):
        snapshots[name] = sha(root / name)
    for name in snapshots:
        q = dest / "source" / name
        q.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(root / name, q)
    config = dict(role="central", hardware="Teensy4.1/custom central", purpose="output_disabled",
                  motor_power_pin=2, fixed_motor_power=False, status_r_pin=8,
                  CAN3=dict(nominal_bps=1000000, data_bps=2000000, BRS=True),
                  sensor_can=dict(bus=sensor_bus, bitrate=1000000, classic=True),
                  transmit_whitelist=["CAN3 0x6A1..0x6A3 JG1 telemetry subscription",
                                      f"CAN{sensor_bus} 0x6B4 OD2 telemetry subscription"],
                  USB=dict(protocol="host-usb/1-monitor", max_line_bytes=768,
                           line_timeout_ms=100, input_probe_timeout_ms=150, telemetry_hz=50),
                  run_permission=False, start_handler=False, CAN_motion_handler=False,
                  display_freshness_ms=dict(drive=100, pose=100, imu=150, other=500))
    (dest / "config.json").write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")
    manifest = dict(schema_version=1, release_id=dest.name, firmware_version=version,
                    role="central", purpose="output_disabled", hardware_profile="teensy41-central",
                    created_utc=datetime.now(timezone.utc).isoformat(), build_id=tag,
                    embedded_build_tag=tag[:8], state="candidate", dirty=True,
                    source_commit=subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, text=True).strip(),
                    sources=snapshots, artifacts=artifacts, config_sha256=sha(dest / "config.json"),
                    dependencies=dict(teensy_platform="6.0.0", ArduinoJson="7.4.2"), environment=args.environment,
                    validation=dict(build="PASS; vendor FlexCAN unused-value warnings", target="pending", USB="pending", CAN="pending"),
                    limits=["Not production operation session or RC control",
                            "probe tokens are diagnostic only, not reboot-unique authorization",
                            "Freshness is latched per observed node boot; no RUN decision is made",
                            "Bench subscription counters must exceed each node's previous JG1 watermark; a node restart resets it",
                            "ELF may contain local paths; sanitize before public distribution"])
    (dest / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(dict(release=dest.name, tag=tag[:8], artifacts=artifacts)))


if __name__ == "__main__":
    main()
