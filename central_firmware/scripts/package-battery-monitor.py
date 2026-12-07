"""Archive an immutable battery monitor candidate. No hardware operations."""
from pathlib import Path
import argparse
from datetime import datetime, timezone
import hashlib
import json
import re
import shutil
import subprocess

ROOT = Path(__file__).resolve().parents[2]


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--validation", type=Path)
    args = ap.parse_args()
    build = ROOT / "central_firmware/build/pio/central_battery_monitor"
    hashes = json.loads((build / "battery_source_hashes.json").read_text())
    for name, digest in hashes.items():
        if sha(ROOT / name) != digest:
            raise SystemExit(f"Embedded source changed; rebuild: {name}")
    text = (ROOT / "central_firmware/bringup/battery_monitor_main.cpp").read_text()
    version = re.search(r'central-battery-monitor-(\d+\.\d+\.\d+-dev\.\d+)', text).group(1)
    tag = (build / "battery_build_id.txt").read_text().strip()
    dest = ROOT / f"output/firmware/releases/central-battery-monitor-{version}"
    if dest.exists():
        raise SystemExit("Release exists; refusing overwrite")
    config = dict(role="battery-monitor", hardware="Teensy4.1/custom central",
                  purpose="two battery inputs before ideal diodes; physical BAT numbering unspecified",
                  addresses=[0x45, 0x44], i2c=dict(bus=0, sda_pin=18, scl_pin=19, clock_hz=100000),
                  sample_period_ms=200, freshness_ms=1000, shunt_ohm_nominal=0.0002,
                  sensor_config_writes=False, eeprom_writes=False, calibrated=False,
                  synchronized_adc_snapshot=False, adc_update_tracked=False,
                  accumulation="per-boot signed trapezoidal mAh/Wh; skip invalid/config-changed/gaps>1000ms",
                  battery_chemistry=None, cell_count=None, capacity_ah=None,
                  low_voltage_threshold=None, soc_supported=False,
                  motor_permission=False, fixed_low_pins=[2, 8], CAN=False, SPI=False, LED_CAN=False,
                  usb=dict(protocol="host-usb/1-battery", max_line_bytes=256,
                           commands=["hello", "snapshot", "raw", "probe", "raw_stop", "pause", "resume", "read44", "read45"]))
    artifacts = {}
    for ext in ("hex", "elf"):
        src = build / f"firmware.{ext}"
        q = dest / f"artifacts/central_battery_monitor_{version}_{tag[:8]}.{ext}"
        q.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, q)
        artifacts[q.relative_to(dest).as_posix()] = dict(sha256=sha(q), bytes=q.stat().st_size)
    sources = dict(hashes)
    for name in ("central_firmware/scripts/package-battery-monitor.py",
                 "central_firmware/tests/battery_monitor_test.cpp", "central_firmware/CMakeLists.txt",
                 "tools/usb/battery_monitor.py", "tools/usb/test_battery_monitor.py",
                 "docs/communication/BATTERY_MONITOR_V1.md"):
        sources[name] = sha(ROOT / name)
    for name in sources:
        q = dest / "source" / name
        q.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / name, q)
    (dest / "config.json").write_text(json.dumps(config, indent=2) + "\n")
    validation = json.loads(args.validation.read_text()) if args.validation else dict(build="PASS", target="pending")
    manifest = dict(schema_version=1, release_id=dest.name, firmware_version=version,
                    build_id=tag, embedded_build_tag=tag[:8], state="candidate", role="central",
                    hardware_profile="teensy41-central", environment="central_battery_monitor",
                    created_utc=datetime.now(timezone.utc).isoformat(), dirty=True,
                    source_commit=subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
                    sources=sources, artifacts=artifacts, config_sha256=sha(dest / "config.json"),
                    dependencies=dict(teensy_platform="6.0.0", ArduinoJson="7.4.2",
                                      framework_arduinoteensy="1.162.0", gcc="15.2.1"),
                    validation=validation,
                    limits=["Monitor only; no operation permission or low-voltage cutoff",
                            "Nominal shunt; no measured current/voltage accuracy calibration",
                            "SOC and battery warning thresholds not configured",
                            "0x44 measurements not yet verified on hardware",
                            "I2C failures observed; no long-term reliability claim",
                            "ELF may contain local build paths; sanitize before public release"])
    (dest / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    (dest / "SHA256SUMS").write_text("".join(
        f"{sha(p)}  {p.relative_to(dest).as_posix()}\n" for p in sorted(dest.rglob("*")) if p.is_file()))
    print(json.dumps(dict(release=dest.name, build=tag[:8], artifacts=artifacts)))


if __name__ == "__main__":
    main()
