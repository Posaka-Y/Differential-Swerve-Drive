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
    parser.add_argument("--environment", choices=("central_usb_monitor", "central_usb_monitor_can2", "central_safety_bench_can2", "central_odom_monitor"), default="central_usb_monitor")
    args = parser.parse_args()
    build = root / "central_firmware/build/pio" / args.environment
    sensor_bus = 2 if args.environment.endswith("can2") else 1
    coil_bench = args.environment == "central_safety_bench_can2"
    odom_only = args.environment == "central_odom_monitor"
    purpose = "coil_only_bench" if coil_bench else "output_disabled"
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
                 "docs/communication/MINIPC_USB_CONTROL_V1.md", "tools/usb/test_teensy_monitor.py", "tools/usb/teensy_coil_test.py",
                 "central_firmware/tests/led_safety_link_test.cpp", "central_firmware/tests/coil_bench_test.cpp",
                 "central_firmware/tests/jig_calibration_test.cpp", "tools/usb/teensy_calibrate.py"):
        snapshots[name] = sha(root / name)
    for name in snapshots:
        q = dest / "source" / name
        q.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(root / name, q)
    config = dict(role="central", hardware="Teensy4.1/custom central", purpose=purpose,
                  motor_power_pin=2, fixed_motor_power=None if coil_bench else False,
                  coil_bench=dict(enabled=coil_bench, max_on_ms=300000, heartbeat_ms=150, attempts_per_boot=1, usb_fault_qualify_us=1000, estop_filter_us=0, external_5v_fault_filter_us=0), status_r_pin=8,
                  CAN3=dict(enabled=not odom_only, nominal_bps=1000000, data_bps=2000000, BRS=True),
                  sensor_can=dict(bus=sensor_bus, bitrate=1000000, classic=True),
                  transmit_whitelist=["CAN3 0x6A1..0x6A3 JG1 telemetry subscription",
                                      "CAN3 0x6B1..0x6B3 / 0x6C1..0x6C3 boot-bound jig calibration only",
                                      f"CAN{sensor_bus} 0x6B4 OD2 telemetry subscription",
                                      f"CAN{sensor_bus} 0x626 LED OPEN; 0x636 BIND; 0x606 automatic ESTOP/unknown-normal STATE; no EVENT"],
                  USB=dict(protocol="host-usb/1-monitor", max_line_bytes=768,
                           line_timeout_ms=100, input_probe_timeout_ms=150, telemetry_hz=50),
                  I2C_probe=dict(bus=0, sda_pin=18, scl_pin=19, clock_hz=100000, addresses=[0x45,0x44,0x41], address_only=True),
                  power_read=dict(address=0x45, registers=[0x3e,0x3f,0,1,4,5], configuration_writes=False, shunt_ohm_nominal=0.0002),
                  calibration=dict(eeprom_boot_generation_bytes=[0,31], arm_deadline_ms=400,
                                   power_lock_until_central_reset=True, per_node_boot_attempts=1),
                  run_permission=False, start_handler=False, CAN_motion_handler=False,
                  display_freshness_ms=dict(drive=100, pose=100, imu=150, other=500))
    config["odom_only"] = odom_only
    if odom_only:
        config["transmit_whitelist"] = [f"CAN{sensor_bus} 0x6B4 OD2 telemetry subscription"]
        config["I2C_probe"]["enabled"] = False
        config["power_read"]["enabled"] = False
        config["calibration"]["enabled"] = False
        config["led_safety_enabled"] = False
        config["USB"]["accepted_requests"] = ["hello", "monitor_reset", "stop"]
    (dest / "config.json").write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")
    manifest = dict(schema_version=1, release_id=dest.name, firmware_version=version,
                    role="central", purpose=purpose, hardware_profile="teensy41-central",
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
