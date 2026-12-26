#!/usr/bin/env python3
"""Build and verify the V3 host/SIL gates offline. Does not access any hardware."""

import argparse
import ast
import ctypes as ct
import hashlib
from importlib import import_module
import itertools
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
LOCAL_LOGS = ROOT / ".local/firmware/tests"
if __name__ == "__main__":
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(ROOT))

from tools.constants import control_gains, gen_robot_constants, robot_constants
from tools.constants.drive_installation import AZIMUTH_DEG
from tools.link import dsd_link as link
from tools.runlog import fortress


def require(test, message):
    if not test:
        raise ValueError(message)


def command(*args, **kwargs):
    return subprocess.run(args, cwd=ROOT, check=True, timeout=180,
                          env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1", "PYTHONOPTIMIZE": "0"}, **kwargs)


def worktree_revision():
    revision = command("git", "rev-parse", "HEAD", text=True, stdout=subprocess.PIPE).stdout.strip()
    dirty = command("git", "status", "--porcelain", stdout=subprocess.PIPE).stdout
    return revision + ("+dirty" if dirty else "")


def build_and_test(build, jobs):
    print(f"[1/4] Clean host build and full CTest, worktree at {worktree_revision()}", flush=True)
    command("cmake", "-S", "central_firmware", "-B", build, "-DDSD_BUILD_SIL=ON",
            "-DCMAKE_BUILD_TYPE=", f"-DPython3_EXECUTABLE={sys.executable}",
            stdout=subprocess.DEVNULL)
    command("cmake", "--build", build, "-j", jobs, stdout=subprocess.DEVNULL)
    ctest = ("ctest", "--test-dir", build)
    tests = json.loads(command(*ctest, "--show-only=json-v1", stdout=subprocess.PIPE).stdout)["tests"]
    names = {test["name"] for test in tests}
    mandatory = {"central_chaos_fuzzer_test", "stationary_hold_sweep", "central_rt_core_test",
                 "central_fusion_test", "operation_controller_test", "central_v3_app_test",
                 "swerve_sil_test", "v3_isaac_bridge_test", "drive_onset_sweep", "drive_asymmetric"}
    require(len(names) >= 28 and mandatory <= names, f"incomplete CTest suite: {mandatory - names}")
    require(not any(p["name"] == "DISABLED" and p["value"] for t in tests for p in t["properties"]),
            "disabled CTest in host suite")
    command(*ctest, "--output-on-failure", "-j", jobs)
    command(sys.executable, "-m", "unittest", "tools.bagpack.test_bagpack",
            "tools.bagpack.test_evaluate", "tools.runlog.test_runlog",
            "tools.constants.test_robot_constants", "tools.test_verify_v3_fortress")


def archive_source(logs, fixtures_only):
    """Resolve optional archive dependencies before spending time on the build."""
    if fixtures_only:
        return None, "--fixtures-only"
    if logs is None and not any(LOCAL_LOGS.glob("2026-12-18_*")):
        return None, "no local Dec 18 archive"
    # imu_wheel_check uses NumPy and imports scipy.spatial via scan_map.
    for module in ("numpy", "scipy.spatial"):
        try:
            import_module(module)
        except ImportError as exc:
            reason = f"{module} unavailable for local archive"
            if logs is not None:
                raise ValueError(
                    f"--logs requires NumPy and SciPy, {reason} ({exc}). "
                    "Try $HOME/isaacsim-env/bin/python tools/verify_v3_fortress.py --logs PATH"
                ) from exc
            return None, reason
    return logs or LOCAL_LOGS, None


def history(build, logs, skip_reason):
    print("[2/4] Dec 18 deterministic fixtures", flush=True)
    fortress.verify(build / "fusion_replay")
    if logs is None:
        print(f"  Real replay SKIP ({skip_reason})")
        return f"real archive SKIPPED ({skip_reason})"
    print("  Dec 18 real archive", flush=True)
    fortress.verify(build / "fusion_replay", logs)
    bag = logs / fortress.R13
    if bag.is_dir():
        from tools.bagpack.evaluate import analyse

        report = analyse(bag, {})[0]
        require(report["run_completed"] is True and report["return_accuracy_passed"] is False
                and report["phase"] == "aborted" and report["verdict"] == "FAIL",
                "R13 hold return misclassified")
        print("  R13 hold completed, return accuracy FAIL (expected)")
        return "real Dec 18 archive EXECUTED, R13 hold EXECUTED"
    print("  Optional R13 hold MCAP unavailable. SKIP.")
    return "real Dec 18 archive EXECUTED, R13 hold SKIPPED"


def options(bridge):
    """Send one short edge per session. TIME_SYNC advances the actual SIL by 10 ms."""
    print("[3/4] Options, duplicate, held and reconnected input")
    wire = bytearray()

    def packet(kind, *fields):
        wire.extend(link.encode(kind, len(wire), link.LAYOUT[kind].pack(*fields)))

    def hello():
        packet(link.HELLO, 0, 0, robot_constants.CONSTANTS_HASH, 0, 0)

    # The mapper itself is pure. Extract just its definition to avoid ROS imports,
    # node startup and any interaction with evdev or DDS.
    path = ROOT / "ros2_ws/src/dsd_ros2/dsd_ros2/teleop_node.py"
    mapper_class, = [n for n in ast.parse(path.read_text()).body
                     if isinstance(n, ast.ClassDef) and n.name == "TeleopMapper"]
    scope = {"link": link}
    exec(compile(ast.Module([mapper_class], []), str(path), "exec"), scope)
    mapper = scope["TeleopMapper"]()

    def pad(pressed=False, expect_arm=False):
        payload, action, _ = mapper.update(options=pressed)
        require(action == (link.ARM if expect_arm else None), f"unexpected mapper action {action}")
        wire.extend(link.encode(link.TELEOP_INPUT, len(wire), payload))

    def arm(seq):
        packet(link.MODE_REQ, link.ARM, seq)

    def step(count):
        for _ in range(count):
            wire.extend(link.encode(link.TIME_SYNC, len(wire), link.SYNC_REQ.pack(0)))

    hello()
    pad(True)
    arm(1)
    step(2)
    pad()
    step(1)
    pad(True, expect_arm=True)
    arm(2)
    arm(2)
    pad()  # released before the control tick, ARM remains a single event
    step(2)
    pad()
    step(2)
    hello()  # reconnect from Ready
    mapper = scope["TeleopMapper"]()
    for seq, ticks in ((1, 6), (2, 7), (3, 2)):
        pad(True)
        arm(seq)
        step(ticks)
    pad()
    step(1)
    pad(True, expect_arm=True)
    arm(4)
    step(2)
    pad()
    step(1)

    data = command(bridge, "--stepped", input=wire, stdout=subprocess.PIPE).stdout
    decoder = link.Decoder()
    packets = decoder.feed(data)
    require(not decoder.drops and not decoder.buf, "invalid SIL telemetry")

    def values(kind):
        return [link.LAYOUT[kind].unpack(p.payload) for p in packets if p.type == kind]

    hellos = values(link.HELLO)
    require([h[-1] for h in hellos] == [0, 1, 1, 2], f"unexpected start epochs: {hellos}")
    require(all(h[2] == robot_constants.CONSTANTS_HASH for h in hellos), "SIL constants mismatch")
    expected = [0]*4 + [1, 2, 2] + [4]*10 + [0]*7 + [1, 2]
    states = [(s[7], s[9]) for s in values(link.STATE_FAST)]
    require(states == [(s, int(s != 0)) for s in expected], f"unexpected state/motor_en: {states}")
    print("  2 fresh edges / 2 starts, no start on held input or reconnect")
    diag, = [p.payload for p in packets if p.type == link.CONTROL_DIAG]
    return diag


def nightly_arguments(folder):
    """Read the actual default lane and its ABI arguments without importing the GPU runtime."""
    path = folder / "v3_overnight.py"
    tree = ast.parse(path.read_text())
    # Only the default dictionary, its key aliases and pure grid() need evaluation.
    selected = []
    for node in tree.body:
        if isinstance(node, ast.ImportFrom) and node.module == "tools.constants.control_gains":
            selected.append(node)
        if isinstance(node, ast.Assign) and ast.unparse(node.targets[0]).split("[")[0] == "DEFAULT":
            selected.append(node)
        if isinstance(node, ast.FunctionDef) and node.name == "grid":
            selected.append(node)
    namespace = {"itertools": itertools}
    exec(compile(ast.Module(selected, []), str(path), "exec"), namespace)
    lane = namespace["grid"]()["v3_default"]
    path = folder / "v3_field_lab.py"
    tree = ast.parse(path.read_text())
    call, = [node for node in ast.walk(tree) if isinstance(node, ast.Call)
             and isinstance(node.func, ast.Attribute) and node.func.attr == "v3_sim_create"]
    args = ast.copy_location(ast.Tuple(call.args[1:-1], ast.Load()), call)
    return eval(compile(ast.Expression(args), str(path), "eval"), {"g": lane})


def parity(build, diag):
    print("[4/4] Generated constants, canonical relay, SIL and V3 default lane")
    command(sys.executable, gen_robot_constants.__file__, "--check")
    gains = json.loads((ROOT / "config/control_gains.json").read_text())
    expected = link.LAYOUT[link.CONTROL_DIAG].pack(
        0, control_gains.GAINS_HASH, *(gains[key] for key in control_gains.GAINS))
    require(diag == expected, "SIL CONTROL_DIAG mismatch")
    lib = ct.CDLL(str(build / "sil/libdsd_v3_sim.so"))
    vec = ct.c_float * 3
    lib.v3_sim_create.argtypes = [vec] + [ct.c_float]*9
    lib.v3_sim_create.restype = ct.c_void_p
    lib.v3_sim_control_diag.argtypes = [ct.c_void_p, ct.c_void_p]
    lib.v3_sim_control_diag.restype = ct.c_uint32
    lib.v3_sim_destroy.argtypes = [ct.c_void_p]
    lib.v3_sim_destroy.restype = None
    # The nightly module positions are in [0, 360); installed angles use signed degrees.
    geometry = ROOT / "tools/linux/figure_eight_steer.py"
    positions, = [ast.literal_eval(n.value) for n in ast.parse(geometry.read_text()).body
                  if isinstance(n, ast.Assign) and ast.unparse(n.targets[0]) == "MODULES"]
    require(tuple(a % 360 for a in positions) == tuple(a % 360 for a in AZIMUTH_DEG),
            "V3 installed angles mismatch")
    args = nightly_arguments(ROOT / "simulation/isaac_sim")
    ctx = lib.v3_sim_create(vec(*positions), *args, 600)
    require(ctx, "V3 configuration rejected")
    try:
        data = ct.create_string_buffer(len(expected))
        tag = lib.v3_sim_control_diag(ctx, data)
        require(tag == robot_constants.CONSTANTS_HASH and data.raw == expected,
                "V3 overnight feedback or robot constants mismatch")
    finally:
        lib.v3_sim_destroy(ctx)
    print(f"  Robot {tag:08x}, feedback {control_gains.GAINS_HASH:08x}, 7/7 values")
    print(f"  Separate nightly drive acceleration FF multiplier {args[-1]:g} (outside feedback parity)")
    for name in ("sil_bridge_cli", "libdsd_v3_sim.so"):
        digest = hashlib.sha256((build / "sil" / name).read_bytes()).hexdigest()
        print(f"  {name} sha256 {digest}")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--logs", type=Path, help="archive root containing 2026-12-18_* (read-only)")
    group.add_argument("--fixtures-only", action="store_true", help="ignore local archives")
    parser.add_argument("-j", type=int, default=min(8, os.cpu_count() or 1))
    args = parser.parse_args(argv)
    if args.j < 1:
        parser.error("jobs must be positive")
    try:
        logs, skip_reason = archive_source(args.logs, args.fixtures_only)
        with TemporaryDirectory(prefix="dsd-fortress-") as tmp:
            build = Path(tmp)
            build_and_test(build, str(args.j))
            coverage = history(build, logs, skip_reason)
            diag = options(build / "sil/sil_bridge_cli")
            parity(build, diag)
    except (OSError, ValueError, KeyError, ImportError, subprocess.SubprocessError) as error:
        print(f"V3 fortress FAIL: {error}", file=sys.stderr)
        return 1
    print(f"V3 fortress PASS (host only, {coverage}, no ARM, hardware, ROS or GPU execution)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
