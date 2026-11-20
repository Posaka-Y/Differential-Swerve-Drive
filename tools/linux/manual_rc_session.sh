#!/bin/bash
# Launch a supervised DualSense session on the installed Central V2 RC image.
set -euo pipefail
cd "$(dirname "$0")/../.."

profile=${1:-pi}
if [[ $# -gt 1 || ( $profile != pi && $profile != rate-ff ) ]]; then
    echo "Usage: $0 [pi|rate-ff]" >&2
    exit 2
fi

mkdir -p .local/manual-rc
run_dir=$(mktemp -d ".local/manual-rc/$(date +%Y%m%d-%H%M%S)-XXXXXX")
mkdir "$run_dir/dry"
echo "== manual RC logs: $run_dir"
tools/linux/central_v2_restart.sh "$run_dir"
sleep 2
PYTHONPATH=tools/linux .venv/bin/python tools/linux/central_v2_dry_check.py "$run_dir/dry"

exec .venv/bin/python tools/linux/canable_rc.py --central-v2 --central-v2-manual --manual-heading-profile "$profile" \
    --run --units 1 2 3 --tag 4b498a81 --central-v2-wheel-rpm 20 \
    --central-v2-spin-feedback --odom-yaw-sign -1 --output "$run_dir/manual.jsonl"
