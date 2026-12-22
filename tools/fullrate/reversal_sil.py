"""Compare the compiled candidate's gate to the previous SIL permit on nominal inputs."""

import ctypes
import json
import subprocess
import sys
import tempfile
from pathlib import Path

from simulation.drive_hold import compare


def verify(work):
    fw = work / "firmware"
    with tempfile.TemporaryDirectory(dir=work) as tmp:
        versions = compare.build(Path(tmp))
        lib = Path(tmp) / "candidate.so"
        subprocess.run(
            [
                "cc",
                "-std=c11",
                "-Wall",
                "-Wextra",
                "-Werror",
                "-O2",
                "-shared",
                "-fPIC",
                "-DDSD_SIL_REVERSAL_RELEASE",
                "-DDSD_USE_APP_PERMIT",
                "-I",
                fw / "canonical",
                "-I",
                fw / "include",
                "-I",
                work / "central_firmware/include",
                fw / "canonical/drive_v3_app.c",
                fw / "src/control/unit_controller.c",
                fw / "src/control/can_fault_policy.c",
                fw / "src/config/unit_control_defaults.c",
                fw / "src/protocol/sensor_codec.c",
                fw / "src/protocol/drive_v2.c",
                compare.HERE / "plant.c",
                "-lm",
                "-o",
                lib,
            ],
            check=True,
        )
        fn = ctypes.CDLL(str(lib)).run_unit
        fn.argtypes = versions["C"].argtypes
        fn.restype = ctypes.c_int
        versions["trial"] = fn
        rows = compare.repeated(versions, speeds=(30,))
        for plant in compare.PLANTS:
            by_name = {r["variant"]: r["legs"] for r in rows if r["plant"] == plant}
            if by_name["trial"] != by_name["C"]:
                raise ValueError(f"unexpected response {plant}")
            if [bool(r["correction"]) for r in by_name["trial"]] != [False] + [
                True
            ] * 5:
                raise ValueError(f"unexpected reversal history {plant}")
        return rows


if __name__ == "__main__":
    print(json.dumps(verify(Path(sys.argv[1])), allow_nan=False))
