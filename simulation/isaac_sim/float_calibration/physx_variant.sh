#!/usr/bin/env bash
set -euo pipefail
src=$(cd "$(dirname "$0")" && pwd)
repo=$(git -C "$src" rev-parse --show-toplevel)
dir="$repo/tmp/isaac-sim-control-build"
cd "$FLOAT_BENCH_WORK"
read -ra flags <<< "$(python3 -c 'import json,sys;print(" ".join("-DSIMSYNC_"+k.upper()+"="+str(v) for k,v in json.load(open(sys.argv[1])).items()))' "$repo/simulation/isaac_sim/steer_tune_response_2026-11-29.json")"
gcc -O3 -fPIC -Ifirmware/include "${flags[@]}" -DRC_DRIVE_COULOMB_FF=450 -c firmware/src/control/drive_rc.c -o rc450.o
python3 - "$dir" "$PWD" <<'PY'
import shlex,subprocess,sys
from pathlib import Path
build,work=map(Path,sys.argv[1:])
args=shlex.split((build/"CMakeFiles/dsd_sim_control.dir/link.txt").read_text())
args[args.index("-o")+1]=str(work/"physx450.so")
args=[str(work/"rc450.o") if arg.endswith("/drive_rc.c.o") else arg for arg in args]
subprocess.run(args,cwd=build,check=True)
PY
