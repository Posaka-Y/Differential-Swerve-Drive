#!/bin/bash
# Launch a supervised DualSense session on the installed Central V2 RC image.
set -euo pipefail
cd "$(dirname "$0")/../.."
source tools/linux/drive_session_tag.sh

profile=${1:-pi}
wheel_limit=${2:-30}
test_mode=${3:-manual}
drive_tag=$(expected_drive_tag)
if [[ $# -gt 3 || ( $test_mode != manual && $test_mode != top-speed && $test_mode != blended ) || ( $profile != pi && $profile != rate-ff ) || ! $wheel_limit =~ ^(30|40|60|90|120|180|300|450|600)$ ]]; then
    echo "Usage: $0 [pi|rate-ff] [30|40|60|90|120|180|300|450|600] [manual|top-speed|blended]" >&2
    exit 2
fi

mode_args=()
if [[ $test_mode == top-speed ]]; then mode_args=(--manual-top-speed); fi
if [[ $test_mode == blended ]]; then
    cmake -S central_firmware -B central_firmware/build/canable-rc
    cmake --build central_firmware/build/canable-rc --target canable_rc_bridge
    mode_args=(--manual-blended)
fi

mkdir -p .local/manual-rc
run_dir=$(mktemp -d ".local/manual-rc/$(date +%Y%m%d-%H%M%S)-XXXXXX")
mkdir "$run_dir/dry"
echo "== manual RC logs: $run_dir"
tools/linux/central_v2_restart.sh "$run_dir"
sleep 2
PYTHONPATH=tools/linux .venv/bin/python tools/linux/central_v2_dry_check.py "$run_dir/dry" --drive-tag "$drive_tag"

exec .venv/bin/python tools/linux/drive_rc.py --central-v2-manual --manual-heading-profile "$profile" "${mode_args[@]}" \
    --run --units 1 2 3 --tag "$drive_tag" --central-v2-wheel-rpm "$wheel_limit" \
    --central-v2-spin-feedback --odom-yaw-sign -1 --output "$run_dir/manual.jsonl"
