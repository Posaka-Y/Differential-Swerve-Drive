"""Prepare a separate DEV6 + RPM guard evaluation build. Never flashes."""

import argparse
import json
import shutil
import subprocess
import tempfile
from pathlib import Path

from tools.fullrate.build_reversal import BASE, BIN, FW, change, digest


def apply_guard(fw, *, with_release):
    app = fw / "canonical"
    shutil.copyfile(
        FW / "include/control/c620_rpm_guard.h", fw / "include/control/c620_rpm_guard.h"
    )
    main = app / "drive_v3_main.c"
    change(
        main,
        "static v3_drive_trace_t trace;",
        """#include "control/c620_rpm_guard.h"
static c620_rpm_guard_t rpm_guard[2];
static int16_t received_rpm[2];
static bool rpm_event;
static v3_drive_trace_t trace;""",
    )
    if with_release:
        # C keeps bit 7 for release. A records the guard event in this bit.
        change(main, "static bool rpm_event;\n", "")
    else:
        change(
            main,
            "    trace.bus=((burst.missed",
            "    trace.bus=(rpm_event ? 128u : 0u) | ((burst.missed",
        )
        change(
            main,
            " ++trace.missed;\n}",
            " ++trace.missed;\n    else rpm_event=false;\n}",
        )
    change(
        main,
        "values,m.rpm1,m.rpm2,angles,fresh,sent",
        "values,received_rpm[0],received_rpm[1],angles,fresh,sent",
    )
    change(
        main,
        "            if (i) m.rpm2=rpm; else m.rpm1=rpm;",
        "            received_rpm[i]=rpm;",
    )
    change(
        main,
        "            app.motor[i].good_ms=ms;",
        """            // Keep telemetry raw. The controller and drive STATE share the
            // accepted value. Temperature and bus health are never filtered.
            if (c620_rpm_accept(&rpm_guard[i],ms,trace.rotor_angle[i],rpm,
                    app.permitted && app.controller.profiled && !app.braking &&
                    !app.rejoin && !app.motor_stale && !app.local_stop && !app.errors &&
                    f.data[6]<80)) {
                if (i) m.rpm2=rpm; else m.rpm1=rpm;
                app.motor[i].good_ms=ms;
            } else rpm_event=true;""",
    )
    change(
        main,
        "        drive_tick(&app,ms,m);",
        """        drive_tick(&app,ms,m);
        if (!app.permitted || app.braking || app.rejoin || app.errors) {
            rpm_guard[0]=(c620_rpm_guard_t){0};
            rpm_guard[1]=(c620_rpm_guard_t){0};
        }""",
    )

    if with_release:
        # An untrusted sample cannot qualify a reversal or continue an old one.
        change(
            main,
            "} else rpm_event=true;",
            "} else reversal_clear(&app.controller.reversal);",
        )


def build(source):
    work = Path(tempfile.mkdtemp(prefix="rpm-guard-", dir=FW / "build"))
    for part in ("firmware", "central_firmware"):
        shutil.copytree(
            source / part, work / part, ignore=shutil.ignore_patterns("build")
        )
    fw = work / "firmware"
    app = fw / "canonical"
    output = fw / "build/canonical-can"

    def compile_arm():
        subprocess.run(["bash", app / "build_all_arm.sh", "--can-apps"], check=True)

    compile_arm()
    base = json.loads((BASE / "manifest.json").read_text())
    if digest(output / BIN) != base["artifacts"]["artifacts/" + BIN]["sha256"]:
        raise ValueError("expected unmodified DEV6")
    odom = output / "odom_v3_can_f405.bin"
    previous = digest(odom)
    apply_guard(fw, with_release=False)
    sources = [
        app / "drive_v3_app.c",
        fw / "src/control/unit_controller.c",
        fw / "src/control/can_fault_policy.c",
        fw / "src/config/unit_control_defaults.c",
        fw / "src/protocol/sensor_codec.c",
        fw / "src/protocol/drive_v2.c",
    ]
    for test in (
        app / "drive_v3_app_test.c",
        Path(__file__).with_name("rpm_guard_test.c"),
    ):
        binary = work / test.stem
        subprocess.run(
            [
                "cc",
                "-std=c11",
                "-O2",
                "-Wall",
                "-Wextra",
                "-Werror",
                "-I",
                app,
                "-I",
                fw / "include",
                "-I",
                work / "central_firmware/include",
                *sources,
                test,
                "-lm",
                "-o",
                binary,
            ],
            check=True,
        )
        subprocess.run([binary], check=True)
    compile_arm()
    if previous != digest(odom):
        raise ValueError("odometry changed")
    info = {
        "base": base["embedded_build_tag"],
        "tag": (output / "drive_v3_can_g474.build_id").read_text().strip()[:8],
        "sha256": digest(output / BIN),
        "state": "offline only, not installed",
    }
    (work / "guard.json").write_text(json.dumps(info, indent=2) + "\n")
    print(work, info)
    return work


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    build(parser.parse_args().source)
