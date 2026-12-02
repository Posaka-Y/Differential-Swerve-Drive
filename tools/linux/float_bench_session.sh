#!/bin/bash
# Scripted wheels-off-the-ground bench on the installed Central V2 RC image.
# The robot must be on stands with all three wheels clear of the floor.
# The operator presses Options (then hands off) and supervises with Circle / E-stop;
# tools/linux/float_profile.py synthesizes R1 and the sticks after arming.
# 4th arg "grounded": same plan on the floor (straight drive, <=0.40 m planned,
# stop beyond 0.50 m / 10 deg) so float vs ground logs isolate the ground load.
set -euo pipefail
cd "$(dirname "$0")/../.."

wheel_limit=${1:-30}
profile=${2:-default}
drive_tag=${3:-dffe3202}
mode=${4:-float}
if [[ $# -gt 4 || ! $drive_tag =~ ^[0-9a-f]{8}$ || ! $wheel_limit =~ ^(20|30|40)$ || ! $mode =~ ^(float|grounded)$ ]]; then
    echo "Usage: $0 [20|30|40] [default|PLAN.json] [drive-tag] [float|grounded]" >&2
    exit 2
fi

mkdir -p .local/manual-rc
run_dir=$(mktemp -d ".local/manual-rc/$(date +%Y%m%d-%H%M%S)-$mode-XXXXXX")
ground_args=()
[[ $mode == grounded ]] && ground_args=(--grounded-profile)
mkdir "$run_dir/dry"
echo "== float bench logs: $run_dir"
tools/linux/central_v2_restart.sh "$run_dir"
sleep 2
PYTHONPATH=tools/linux .venv/bin/python tools/linux/central_v2_dry_check.py "$run_dir/dry" --drive-tag "$drive_tag"

status=0
.venv/bin/python tools/linux/canable_rc.py --central-v2 --central-v2-manual --manual-heading-profile pi \
    --float-profile "$profile" "${ground_args[@]}" --run --units 1 2 3 --tag "$drive_tag" --central-v2-wheel-rpm "$wheel_limit" \
    --central-v2-spin-feedback --odom-yaw-sign -1 --output "$run_dir/manual.jsonl" || status=$?
.venv/bin/python tools/linux/float_bench_report.py "$run_dir/manual.jsonl" --json "$run_dir/float-report.json" || true
exit $status
