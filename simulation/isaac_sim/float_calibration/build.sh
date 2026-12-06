#!/usr/bin/env bash
set -eu
src=$(cd "$(dirname "$0")" && pwd)
repo=$(git -C "$src" rev-parse --show-toplevel)
mkdir -p "$FLOAT_BENCH_WORK"
cd "$FLOAT_BENCH_WORK"
git -C "$repo" archive acd6d7b firmware/include firmware/src/control firmware/src/config | tar -x
sources=(firmware/src/control/{drive_rc,unit_controller,drive_closed,motion_profile}.c firmware/src/config/unit_control_defaults.c)
common=(-O3 -shared -fPIC -Ifirmware/include)
gcc "${common[@]}" "$src/float_drive_sil.c" "${sources[@]}" -lm -o float_drive.so
for variant in stock candidate; do
    flags=()
    if [ "$variant" = candidate ]; then
        read -ra flags <<< "$(python3 -c 'import json,sys; print(" ".join("-DSIMSYNC_"+k.upper()+"="+str(v) for k,v in json.load(open(sys.argv[1])).items()))' "$repo/simulation/isaac_sim/steer_tune_response_2026-11-29.json")"
    fi
    gcc "${common[@]}" "${flags[@]}" "$src/float_steer_sil.c" "${sources[@]}" -lm -o "steer-$variant.so"
done
