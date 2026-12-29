"""Rebuild verified DEV6 then build an isolated flat-floor C evaluation image. Never flashes."""

import argparse
import hashlib
import json
import shutil
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FW = ROOT / "firmware"
BASE = FW / "releases/drive-v3-dev6-fullrate-20261220"
BIN = "drive_v3_can_g474.bin"


def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def change(path, old, new):
    text = path.read_text()
    if text.count(old) != 1:
        raise ValueError(f"unexpected source in {path}")
    path.write_text(text.replace(old, new))


def prepare(src, *, rpm_guard=False):
    # This is a dedicated experimental build, never selected by the production recipe.
    dest = FW / "build"
    dest.mkdir(exist_ok=True)
    work = Path(tempfile.mkdtemp(dir=dest, prefix="reversal-"))
    for folder in ["firmware", "central_firmware"]:
        shutil.copytree(
            src / folder, work / folder, ignore=shutil.ignore_patterns("build")
        )
    app = work / "firmware/canonical"
    output = work / "firmware/build/canonical-can"

    def build():
        subprocess.run(["bash", app / "build_all_arm.sh", "--can-apps"], check=True)

    build()
    manifest = json.loads((BASE / "manifest.json").read_text())
    stock = manifest["artifacts"]["artifacts/" + BIN]["sha256"]
    if digest(output / BIN) != stock or digest(BASE / "artifacts" / BIN) != stock:
        raise ValueError("DEV6 binary mismatch")
    for name in (
        "include/control/unit_controller.h",
        "include/control/reversal_release.h",
        "src/control/unit_controller.c",
    ):
        shutil.copyfile(FW / name, work / "firmware" / name)
    build()
    if digest(output / BIN) != stock:
        raise ValueError("default-disabled build changed")
    odom = output / "odom_v3_can_f405.bin"
    base_odom = digest(odom)
    change(
        app / "build_all_arm.sh",
        "    flags[-1]=-DDSD_ODOM_CAN_APP",
        "    unset 'flags[-1]'\n    flags[-1]=-DDSD_ODOM_CAN_APP",
    )
    change(
        app / "build_all_arm.sh",
        "flags+=(-DDSD_DRIVE_CAN_APP)",
        "flags+=(-DDSD_DRIVE_CAN_APP -DDSD_SIL_REVERSAL_RELEASE)",
    )
    change(
        app / "drive_v3_app.c",
        "    unit_controller_update(u,&measured,.001f,&a->output);",
        """    // C evaluation only: release no more than the opposed integral.
    // Cancel stale history on braking, rejoin, reference clamping or feedback loss.
    u->reversal_permitted = a->permitted && !a->local_stop && !a->braking &&
        !a->rejoin && !a->errors && !a->motor_stale && !a->c620_recovering &&
        a->amt.good_ms == ms && ms-a->motor[0].good_ms < 2 && ms-a->motor[1].good_ms < 2 &&
        age <= 5 && (ff || (age==5 && r->wheel_rpm_milli==0 && r->wheel_accel_rpm_milli_s==0)) &&
        !r->steer_rate_mdeg_s && !r->steer_accel_mdeg_s2 && fabsf(wheel)<=30.01f;
    unit_controller_update(u,&measured,.001f,&a->output);""",
    )
    # control() may clear rejoin immediately when the target is already zero.
    # Invalidate history before taking that path, including a missed tick.
    change(
        app / "drive_v3_app.c",
        "    if (a->permitted) control(a,ms,m);",
        """    if (elapsed!=1 || a->rejoin || a->braking || !measured)
        reversal_clear(&a->controller.reversal);
    if (a->permitted) control(a,ms,m);""",
    )
    # Flag in an unused diagnostic bit, latched until the next successful trace.
    main = app / "drive_v3_main.c"
    change(
        main,
        "static v3_drive_trace_t trace;",
        "static v3_drive_trace_t trace;\nstatic bool released_since_trace;",
    )
    change(
        main,
        "    trace.bus=((burst.missed",
        "    trace.bus=(released_since_trace ? 128u : 0u) | ((burst.missed",
    )
    change(
        main,
        " ++trace.missed;\n}",
        " ++trace.missed;\n    else released_since_trace=false;\n}",
    )
    change(
        main,
        "        drive_tick(&app,ms,m);",
        """        drive_tick(&app,ms,m);
        if (!app.permitted) released_since_trace=false;
        else if (app.controller.reversal.delta_raw!=0) released_since_trace=true;""",
    )
    if rpm_guard:
        from tools.fullrate.build_rpm_guard import apply_guard

        apply_guard(work / "firmware", with_release=True)
    sources = [
        app / "drive_v3_app.c",
        work / "firmware/src/control/unit_controller.c",
        work / "firmware/src/control/can_fault_policy.c",
        work / "firmware/src/config/unit_control_defaults.c",
        work / "firmware/src/protocol/sensor_codec.c",
        work / "firmware/src/protocol/drive_v2.c",
    ]
    tests = [
        app / "drive_v3_app_test.c",
        Path(__file__).with_name("reversal_check.c"),
    ]
    if rpm_guard:
        tests.append(Path(__file__).with_name("rpm_guard_test.c"))
    for test in tests:
        binary = work / test.stem
        subprocess.run(
            [
                "cc",
                "-std=c11",
                "-O2",
                "-Wall",
                "-Wextra",
                "-Werror",
                "-DDSD_SIL_REVERSAL_RELEASE",
                "-I",
                app,
                "-I",
                work / "firmware/include",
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
    build()
    if digest(odom) != base_odom:
        raise ValueError("unexpected change to odometry firmware")
    info = {
        "rpm_guard": rpm_guard,
        "purpose": "offline C trial candidate, not deployed",
        "base_sha256": stock,
        "candidate_sha256": digest(output / BIN),
        "tag": (output / "drive_v3_can_g474.build_id").read_text().strip()[:8],
    }
    if info["tag"] in ("00000000", manifest["embedded_build_tag"]):
        raise ValueError("candidate not distinguishable")
    (work / "candidate.json").write_text(json.dumps(info, indent=2) + "\n")
    print(work)
    return work


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("verified_fullrate_tree", type=Path)
    parser.add_argument("--rpm-guard", action="store_true")
    args = parser.parse_args()
    prepare(args.verified_fullrate_tree, rpm_guard=args.rpm_guard)
