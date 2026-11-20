#!/bin/bash
# Launch a supervised DualSense session on the installed Central V2 RC image.
set -euo pipefail
cd "$(dirname "$0")/../.."

profile=${1:-pi}
wheel_limit=${2:-30}
test_mode=${3:-manual}
if [[ $# -gt 3 || ( $test_mode != manual && $test_mode != top-speed ) || ( $profile != pi && $profile != rate-ff ) || ! $wheel_limit =~ ^(30|40|60|90|120|180|300|450|600|750|900|1050|1200)$ ]]; then
    echo "Usage: $0 [pi|rate-ff] [30|40|60|90|120|180|300|450|600|750|900|1050|1200] [manual|top-speed]" >&2
    exit 2
fi

if (( wheel_limit > 600 )) && [[ $test_mode != top-speed ]]; then
    echo "Limits above 600 rpm require top-speed mode." >&2
    exit 2
fi
mode_args=()
if [[ $test_mode == top-speed ]]; then mode_args=(--manual-top-speed); fi

mkdir -p .local/manual-rc
run_dir=$(mktemp -d ".local/manual-rc/$(date +%Y%m%d-%H%M%S)-XXXXXX")
mkdir "$run_dir/dry"
echo "== manual RC logs: $run_dir"
tools/linux/central_v2_restart.sh "$run_dir"
sleep 2
PYTHONPATH=tools/linux .venv/bin/python tools/linux/central_v2_dry_check.py "$run_dir/dry"

exec .venv/bin/python tools/linux/canable_rc.py --central-v2 --central-v2-manual --manual-heading-profile "$profile" "${mode_args[@]}" \
    --run --units 1 2 3 --tag 4b498a81 --central-v2-wheel-rpm "$wheel_limit" \
    --central-v2-spin-feedback --odom-yaw-sign -1 --output "$run_dir/manual.jsonl"
