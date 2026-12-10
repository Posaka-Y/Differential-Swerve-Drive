#!/usr/bin/env bash
# Launch from the existing mini PC checkout using the verified RC drive image.
set -euo pipefail

repo=${DSD_REPO_DIR:-"$HOME/Desktop/Differential-Swerve-Drive"}
cd "$repo"
case "${1:-}" in
    "") mode=run ;;
    --check) mode=check ;;
    *) echo "Usage: $0 [--check]" >&2; exit 2 ;;
esac

exec 9>.local/manual-rc/codex-nonstop-box.lock
flock -n 9
if pgrep -f '^.*python[^ ]* (-u )?(tools/linux/canable_rc|.local/manual-rc/extension-config-20261210/hold_runner).py ' >/dev/null; then
    echo 'An RC runner is already active' >&2
    exit 1
fi
sha256sum --check --status <<'HASHES'
f2e6b02988c6b3d2d28a21e96dc8eeb7387657c6be94788a16ff72bac735611e  central_firmware/build/canable-rc/libcanable_rc_bridge.so
c18ad8d514e5cf6aadfac5291faeb3ee649f7dcea51d95491ea137dfd33df547  tools/linux/canable_rc.py
HASHES
run=$(mktemp -d ".local/manual-rc/$(date +%Y%m%d-%H%M%S)-rc600-XXXXXX")
mkdir "$run/dry"
echo "RC logs: $run"
if [[ $mode == run ]]; then
    bash tools/linux/central_v2_restart.sh "$run"
fi
PYTHONPATH=tools/linux .venv/bin/python tools/linux/central_v2_dry_check.py "$run/dry" --drive-tag a9ee42c4
if [[ $mode == check ]]; then
    exit 0
fi
PYTHONPATH=tools/linux .venv/bin/python -u tools/linux/canable_rc.py \
    --central-v2 --central-v2-manual --manual-heading-profile pi --run \
    --central-v2-wheel-rpm 600 --units 1 2 3 --tag a9ee42c4 \
    --central-v2-spin-feedback --odom-yaw-sign -1 \
    --alignment .local/firmware/config/canable-rc-alignment.json \
    --output "$run/manual.jsonl" | tee "$run/console.log"
