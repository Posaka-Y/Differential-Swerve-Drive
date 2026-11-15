Import("env")
from pathlib import Path
import hashlib
import json
root = Path(env.subst("$PROJECT_DIR")).parent
sources = [
    "central_firmware/bringup/usb_monitor_main.cpp",
    "central_firmware/include/protocol/monitor_codec.h",
    "central_firmware/include/control/coil_bench.h",
    "central_firmware/include/control/jig_calibration.h",
    "central_firmware/include/control/fault_input.h",
    "central_firmware/include/control/led_safety_link.h",
    "central_firmware/scripts/monitor_sources.py",
    "central_firmware/platformio.ini",
    "firmware/src/protocol/sensor_codec.c",
    "firmware/include/sensor_codec.h",
]
hashes = {name: hashlib.sha256((root/name).read_bytes()).hexdigest() for name in sources}
build = hashlib.sha256((json.dumps(hashes, sort_keys=True)+env.subst("$PIOENV")).encode()).hexdigest()
env.Append(CPPDEFINES=[("MONITOR_BUILD_TAG", "0x"+build[:8]+"U")])
out = Path(env.subst("$BUILD_DIR"))
out.mkdir(parents=True, exist_ok=True)
(out/"monitor_build_id.txt").write_text(build+"\n", encoding="utf-8")
(out/"monitor_source_hashes.json").write_text(json.dumps(hashes, indent=2)+"\n", encoding="utf-8")
env.Append(CPPPATH=[str(root / "firmware/include")])
env.BuildSources("$BUILD_DIR/shared_monitor", str(root / "firmware/src/protocol"),
                 src_filter=["+<sensor_codec.c>"])
