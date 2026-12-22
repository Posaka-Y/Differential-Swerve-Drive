"""Run the exact C guard on each motor's fresh samples, without future samples."""

import ctypes
import json
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np

from tools.fullrate.rpm_spikes import TRIALS

DRIVER = """
#include "control/c620_rpm_guard.h"
void replay(int n,const int32_t in[][3],int32_t out[][2]) {
    c620_rpm_guard_t g={0};
    for(int k=0;k<n;k++) {
        out[k][0]=c620_rpm_accept(&g,in[k][0],in[k][1],in[k][2],true);
        out[k][1]=g.rpm;
    }
}
"""


def run(root):
    fw = Path(__file__).resolve().parents[2] / "firmware"
    (fw / "build").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=fw / "build") as tmp:
        lib = Path(tmp) / "guard.so"
        subprocess.run(
            [
                "cc",
                "-std=c11",
                "-Wall",
                "-Werror",
                "-O2",
                "-I",
                fw / "include",
                "-x",
                "c",
                "-",
                "-shared",
                "-fPIC",
                "-o",
                lib,
            ],
            input=DRIVER,
            text=True,
            check=True,
        )
        replay = ctypes.CDLL(str(lib)).replay
        ptr = np.ctypeslib.ndpointer(np.int32, 2, flags="C_CONTIGUOUS")
        replay.argtypes = [ctypes.c_int, ptr, ptr]
        replay.restype = None
        totals = {}
        for name in TRIALS:
            folder = root / ("cross-cycle-20261220-" + name)
            events = []
            count = 0
            for unit in (1, 2, 3):
                data = np.loadtxt(
                    folder / f"motor_{unit}.csv",
                    delimiter=",",
                    skiprows=1,
                    dtype=np.int64,
                )
                if not np.all(np.diff(data[:, 0]) == 1):
                    raise ValueError("discontinuous log")
                for j in (0, 1):
                    rows = data[data[:, 5 + j] == 1]
                    x = np.ascontiguousarray(
                        rows[:, [0, 13 + j, 11 + j]], dtype=np.int32
                    )
                    y = np.empty((len(x), 2), dtype=np.int32)
                    replay(len(x), x, y)
                    count += len(x)
                    for k in np.flatnonzero(y[:, 0] == 0):
                        events.append(
                            {
                                "unit": unit,
                                "motor": j + 1,
                                "ms": int(x[k, 0]),
                                "raw": x[k - 1 : k + 2, 2].tolist(),
                                "used": y[k - 1 : k + 2, 1].tolist(),
                                "angle": x[k - 1 : k + 2, 1].tolist(),
                            }
                        )
            totals[name] = {"fresh": count, "held": events}
        return totals


if __name__ == "__main__":
    print(json.dumps(run(Path(sys.argv[1])), indent=2))
