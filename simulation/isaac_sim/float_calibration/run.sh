#!/usr/bin/env bash
# Recreate the simulation-only comparison in a fresh or existing experiment folder.
set -euo pipefail
src=$(cd "$(dirname "$0")" && pwd)
repo=$(git -C "$src" rev-parse --show-toplevel)
export FLOAT_BENCH_WORK=${FLOAT_BENCH_WORK:-"$repo/tmp/float-sync-20261202"}
export OPENBLAS_NUM_THREADS=1
python_bin=${SIM_PYTHON:-python3}
mkdir -p "$FLOAT_BENCH_WORK"
git -C "$repo" archive 0034da76f54642ac29a7aedb0d1d1679136fa839 logs/2026-12-02/float |
    tar -x -C "$FLOAT_BENCH_WORK"
bash "$src/build.sh"
case "${1:-replay}" in
    fit)
        for id in 1 2 3; do
            "$python_bin" "$src/fit_drive.py" "$id"
            "$python_bin" "$src/fit_steer.py" "$id"
        done
        ;;
    replay)
        "$python_bin" - "$src/parameters.json" "$FLOAT_BENCH_WORK" <<'PY'
import json
import sys
from pathlib import Path
parameters = json.loads(Path(sys.argv[1]).read_text())
for axis, units in parameters["axes"].items():
    for unit, values in units.items():
        (Path(sys.argv[2])/f"{axis}-id{unit}.json").write_text(json.dumps(values))
PY
        ;;
    *) echo 'Usage: run.sh [replay|fit]' >&2; exit 2 ;;
esac
"$python_bin" "$src/full.py"
"$python_bin" "$src/full.py" --counterfactual-450
"$python_bin" "$src/repeatability.py"
