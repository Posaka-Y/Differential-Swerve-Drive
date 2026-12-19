"""Reproducible source-site inventory for the V3 run and inspection paths.

One line is one site, even for several predicates. Calls can be shared by
several modes. Count stop requests/branches, not all early returns of codecs.
Use --sites to review the actual hits rather than interpreting the count as
a number of independent protection functions.
"""
import argparse
import re
import subprocess
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
FILES = {
    "firmware": [
        "firmware/canonical/" + file for file in (
            "central_v3_app.cpp", "central_v3_app.h", "central_v3_service.cpp", "central_v3_main.cpp",
            "drive_v3_app.c", "drive_v3_main.c", "odom_v3_app.c", "upper_v3_app.c")
    ] + ["central_firmware/src/control/" + name + ".cpp"
         for name in ("central_rt_core", "central_fusion", "operation_controller", "rotation_trial")],
    "operator": ["tools/" + name + ".py" for name in (
        "dev_drive", "ob_demo", "dsd/report", "dsd/__main__", "dsd/inspection", "upper_dm/controller")],
    "trials": ["tools/" + name + ".py" for name in (
        "rotation_trial", "low_speed", "low_speed_can", "low_speed_ground")],
    "ros": ["ros2_ws/src/dsd_ros2/dsd_ros2/" + name + "_node.py"
            for name in ("teleop", "central_bridge", "upper_dm", "mission", "planner")],
}

CPP = re.compile(
    r"\b(?:stop|inhibit)\(|\bio\.coil\(false\)|\bfailed\s*=\s*true|\bother_fault\s*=\s*(?:true|failed)"
    r"|\bstop_requested\s*\|?=\s*(?!\s*false)\S|\|=\s*ESTIMATOR_FATAL|\bstate_\s*=\s*OperationState::Fault"
    r"|\bfault\s*=\s*OperationReason::(?!None)|\baction_\s*=\s*STOP\b|\bfaults\s*\|=")
PYTHON = re.compile(
    r"\braise\b|\breturn 1\b|\bstop\(|\bsend_mode\(link\.STOP|\baction\s*=\s*link\.STOP|"
    r"\bframe\(link\.MODE_REQ, link\.STOP|[\"']FAIL[\"']")


def inventory(rev, sites):
    tracked = set(subprocess.check_output(["git", "ls-tree", "-r", "--name-only", rev],
                                          cwd=ROOT, text=True).splitlines())
    counts = {}
    for group, names in FILES.items():
        counts[group] = 0
        for name in names:
            if name not in tracked:
                continue
            source = subprocess.check_output(["git", "show", f"{rev}:{name}"], cwd=ROOT, text=True)
            py = name.endswith(".py")
            for line_no, line in enumerate(source.splitlines(), 1):
                line = line.partition("#" if py else "//")[0].strip()
                if line.startswith(("void ", "static void ")):
                    line = line.partition("{")[2]  # keep inline bodies
                if line.startswith("def "):
                    continue
                if (PYTHON if py else CPP).search(line):
                    counts[group] += 1
                    if sites:
                        print(rev, group, f"{name}:{line_no}", line, sep="\t")
    print(rev, counts, "total", sum(counts.values()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("revisions", nargs="*", default=["f3698cb", "HEAD"])
    parser.add_argument("--sites", action="store_true")
    args = parser.parse_args()
    for revision in args.revisions:
        inventory(revision, args.sites)
