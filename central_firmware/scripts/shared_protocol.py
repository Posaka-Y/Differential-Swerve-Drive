Import("env")
from pathlib import Path

firmware = Path(env.subst("$PROJECT_DIR")).parent / "firmware"
env.Append(CPPPATH=[str(firmware / "include")])
env.BuildSources("$BUILD_DIR/shared_protocol", str(firmware / "src" / "protocol"),
                 src_filter=["+<drive_can.c>"])
