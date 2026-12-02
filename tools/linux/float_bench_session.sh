#!/bin/bash
# Scripted wheels-off-the-ground bench on the installed Central V2 RC image.
# The robot must be on stands with all three wheels clear of the floor.
# The operator presses Options (then hands off) and supervises with Circle / E-stop;
# tools/linux/float_profile.py synthesizes R1 and the sticks after arming.
# 4th arg "grounded": same plan on the floor (straight drive, planned travel <= plan max_travel_m,
# default 0.40 m, stop beyond it +0.10 m / 10 deg) so float vs ground logs isolate the ground load.
# ODOM_COUNTS=1 captures F405 encoder counts and checks their reception during the dry run.
set -euo pipefail
cd "$(dirname "$0")/../.."

wheel_limit=${1:-30}
profile=${2:-default}
drive_tag=${3:-dffe3202}
mode=${4:-float}
body=${5:-}
odom_counts=()
case "${ODOM_COUNTS:-0}" in
    0) ;;
    1) odom_counts=(--odom-counts) ;;
    *) echo "ODOM_COUNTS must be 0 or 1" >&2; exit 2 ;;
esac
if [[ $mode == grounded && -z $body ]]; then
    echo "grounded runs must state the body configuration as the 5th arg (e.g. 上半身なし)" >&2
    exit 2
fi
if [[ $# -gt 5 || ! $drive_tag =~ ^[0-9a-f]{8}$ || ! $wheel_limit =~ ^(20|30|40|60|80|100)$ || ( $wheel_limit -gt 40 && $mode != grounded ) || ! $mode =~ ^(float|grounded)$ ]]; then
    echo "Usage: $0 [20|30|40|60|80|100(>40 grounded only)] [default|PLAN.json] [drive-tag] [float|grounded] [body-configuration]" >&2
    exit 2
fi

mkdir -p .local/manual-rc
run_dir=$(mktemp -d ".local/manual-rc/$(date +%Y%m%d-%H%M%S)-$mode-XXXXXX")
ground_args=()
[[ $mode == grounded ]] && ground_args=(--grounded-profile)
mkdir "$run_dir/dry"
echo "== float bench logs: $run_dir"
polarity=$(.venv/bin/python -c 'import json,sys;print(json.dumps(json.load(open(sys.argv[1])).get("drive_polarity")))' .local/firmware/config/canable-rc-alignment.json)
.venv/bin/python - "$run_dir/run_config.json" "$mode" "$body" "$drive_tag" "$profile" "$wheel_limit" "$polarity" "${#odom_counts[@]}" <<'PY'
import json, sys
path, mode, body, tag, plan, cap, pol, counts_requested = sys.argv[1:]
json.dump(dict(configuration=body or None, contact='grounded' if mode == 'grounded' else 'floated',
               drive_tag=tag, plan=plan, wheel_cap_rpm=int(cap), drive_polarity=json.loads(pol),
               odom_counts_requested=counts_requested == "1"),
          open(path, 'w'), ensure_ascii=False, indent=2)
PY
tools/linux/central_v2_restart.sh "$run_dir"
sleep 2
PYTHONPATH=tools/linux .venv/bin/python tools/linux/central_v2_dry_check.py "$run_dir/dry" --drive-tag "$drive_tag" "${odom_counts[@]}"

status=0
lidar_pid=
if [[ $mode == grounded ]]; then
    # Receive-only /scan capture with raw ranges (re-extractable offline); host monotonic clock.
    setsid .local/ros2/run python tools/linux/lidar_wall_capture.py --output "$run_dir/lidar.jsonl" \
        >"$run_dir/lidar.out" 2>&1 &
    lidar_pid=$!
fi
.venv/bin/python tools/linux/canable_rc.py --central-v2 --central-v2-manual --manual-heading-profile pi \
    --float-profile "$profile" "${ground_args[@]}" --run --units 1 2 3 --tag "$drive_tag" --central-v2-wheel-rpm "$wheel_limit" \
    --central-v2-spin-feedback --odom-yaw-sign -1 "${odom_counts[@]}" --output "$run_dir/manual.jsonl" || status=$?
if [[ -n $lidar_pid ]]; then
    kill -INT -- -"$lidar_pid" 2>/dev/null || true
    wait "$lidar_pid" 2>/dev/null || true
    echo "lidar lines: $(wc -l <"$run_dir/lidar.jsonl" 2>/dev/null || echo 0)"
fi
.venv/bin/python tools/linux/float_bench_report.py "$run_dir/manual.jsonl" --json "$run_dir/float-report.json" || true
exit $status
