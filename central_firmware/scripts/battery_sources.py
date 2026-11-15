Import("env")
from pathlib import Path
import hashlib
import json
root = Path(env.subst("$PROJECT_DIR")).parent
names = ["central_firmware/bringup/battery_monitor_main.cpp",
         "central_firmware/include/monitor/battery_monitor.h",
         "central_firmware/platformio.ini", "central_firmware/scripts/battery_sources.py"]
hashes = {name: hashlib.sha256((root/name).read_bytes()).hexdigest() for name in names}
build = hashlib.sha256((json.dumps(hashes, sort_keys=True)+env.subst("$PIOENV")).encode()).hexdigest()
env.Append(CPPDEFINES=[("BATTERY_BUILD_TAG", "0x"+build[:8]+"U")])
out = Path(env.subst("$BUILD_DIR"));out.mkdir(parents=True, exist_ok=True)
(out/"battery_build_id.txt").write_text(build+"\n")
(out/"battery_source_hashes.json").write_text(json.dumps(hashes, indent=2)+"\n")
